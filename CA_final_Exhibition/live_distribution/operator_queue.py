"""Manage the selected exhibition event DB after capture, growth and USB writers pause."""
import os
import sqlite3
import tempfile
from uuid import uuid4
from contextlib import closing, contextmanager
from pathlib import Path


@contextmanager
def _locked_events(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if [row[1] for row in db.execute('PRAGMA table_info(events)')] != ['id', 'payload', 'status']:
            raise ValueError('Expected an exhibition events database')
        unknown = db.execute("""SELECT status FROM events WHERE status NOT IN
                                ('queued','displaying','print_ready','archived_preview','print_transferred')
                                LIMIT 1""").fetchone()
        if unknown:
            raise ValueError(f'Unknown event status {unknown[0]!r}')
        yield db


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def _last_number(db):
    last = db.execute('SELECT coalesce(max(rowid),0) FROM events').fetchone()[0]
    if _has_table(db, 'operator_skipped'):
        skipped = db.execute('SELECT coalesce(max(number),0) FROM operator_skipped').fetchone()[0]
        return max(last, skipped)
    return last


def _backup_locked(path, destination):
    """A separate reader sees the last commit while our IMMEDIATE transaction excludes writers."""
    destination = Path(destination).resolve()
    if destination in {path, *(Path(str(path) + ext) for ext in ('-journal', '-wal', '-shm'))}:
        raise ValueError('Backup path must be separate from the source and its SQLite files')
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.partial', delete=False) as f:
        staging = Path(f.name)
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as reader:
            with closing(sqlite3.connect(staging)) as writer:
                reader.backup(writer)
                writer.execute('PRAGMA journal_mode=DELETE')
                if writer.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise ValueError('Backup failed SQLite integrity check')
        # Publish a complete, standalone file without replacing an older archive.
        if os.name == 'nt':
            os.rename(staging, destination)
        else:
            os.link(staging, destination)
    finally:
        staging.unlink(missing_ok=True)
    return str(destination)


def _install_skip_archive(db):
    db.execute("""CREATE TABLE IF NOT EXISTS operator_skipped (
                  number INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)""")
    # The running camera inserts three unnamed columns. Keep its table and write
    # protocol intact while reserving previously assigned public row numbers.
    db.execute("""CREATE TRIGGER IF NOT EXISTS operator_check_insert BEFORE INSERT ON events BEGIN
                  SELECT raise(ABORT, 'Observation was previously skipped')
                  WHERE EXISTS (SELECT 1 FROM operator_skipped WHERE id=NEW.id);
                  SELECT raise(ABORT, 'Audience numbers exhausted')
                  WHERE EXISTS (SELECT 1 FROM events WHERE rowid=9223372036854775807)
                     OR EXISTS (SELECT 1 FROM operator_skipped WHERE number=9223372036854775807);
                  END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS operator_reserve_numbers AFTER INSERT ON events
                  WHEN NEW.rowid <= (SELECT max(number) FROM operator_skipped)
                  BEGIN
                    UPDATE events SET rowid=(SELECT max(number)+1 FROM operator_skipped)
                    WHERE rowid=NEW.rowid;
                  END""")


def clear_queue(db_path, *, current_id=None, backup_path=None):
    """Remove waiting work and retain completed glyphs in display history.

    current_id is the internal observation ID of the live visual, including a
    final frame whose print receipt is pending. Every displaying row is held.
    last_number is a historical maximum, not a safe printer restart cursor.
    """
    if current_id is not None and (not isinstance(current_id, str) or not current_id):
        raise ValueError('current_id must be an observation ID')
    path = Path(db_path).resolve(strict=True)
    with _locked_events(path) as db:
        last = _last_number(db)
        protected = [dict(number=number, id=ident, status=status) for number, ident, status in
                     db.execute("""SELECT rowid,id,status FROM events WHERE status='displaying'
                                   OR (id=? AND status IN ('queued','print_ready')) ORDER BY rowid""",
                                (current_id,))]
        backup = _backup_locked(path, backup_path) if backup_path is not None else None
        if db.execute("SELECT 1 FROM events WHERE status='queued' AND id IS NOT ? LIMIT 1",
                      (current_id,)).fetchone():
            _install_skip_archive(db)
            # Keep thumbnails keyed by id. TD and the Pi only show records in events.
            db.execute("""INSERT INTO operator_skipped(number,id,payload)
                          SELECT rowid,id,payload FROM events WHERE status='queued' AND id IS NOT ?""",
                       (current_id,))
        queued = db.execute("DELETE FROM events WHERE status='queued' AND id IS NOT ?",
                            (current_id,)).rowcount
        ready = db.execute("""UPDATE events SET status='archived_preview'
                              WHERE status='print_ready' AND id IS NOT ?""", (current_id,)).rowcount
    return dict(queued_cleared=queued, ready_cleared=ready, protected=protected,
                last_number=last, backup=backup)


def reset_database(db_path, *, backup_path):
    """Archive all observations, then clear event state in place and restart numbering at 1.

    The caller first drains any current glyph and its USB receipt, blocks new
    captures, and resets external display caches and the sender cursor separately.
    """
    if backup_path is None:
        raise ValueError('A new backup path is required')
    path = Path(db_path).resolve(strict=True)
    with _locked_events(path) as db:
        active = db.execute("""SELECT rowid,status FROM events
                               WHERE status IN ('displaying','print_ready') LIMIT 1""").fetchone()
        if active:
            raise ValueError(f'Cannot reset while audience ID {active[0]} is {active[1]}')
        last = _last_number(db)
        backup = _backup_locked(path, backup_path)
        for table in ('displayed_seeds', 'depth_thumbnails'):
            if _has_table(db, table):
                db.execute(f'DELETE FROM {table}')
        count = db.execute('DELETE FROM events').rowcount
        if _has_table(db, 'operator_skipped'):
            count += db.execute('DELETE FROM operator_skipped').rowcount
        epoch=uuid4().hex
        db.execute('CREATE TABLE IF NOT EXISTS operator_meta (name TEXT PRIMARY KEY,value TEXT NOT NULL)')
        db.execute("INSERT OR REPLACE INTO operator_meta VALUES ('epoch',?)",(epoch,))
    return dict(events_cleared=count, last_number=last, backup=backup, epoch=epoch)
