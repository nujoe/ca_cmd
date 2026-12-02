import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import operator_queue
from core import Store


class QueueControlsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'events.sqlite3'
        self.backup = self.path.parent / 'archive' / 'before.sqlite3'
        self.store = Store(self.path)

    def add(self, ident, status='queued'):
        observation = dict(observation_id=ident, pixels=1, channel_sums=[0, 64, 128],
                           r_hist=[1] + [0] * 255)
        self.assertTrue(self.store.accept(observation))
        with closing(self.store.connect()) as db, db:
            db.execute('UPDATE events SET status=? WHERE id=?', (status, ident))
            return db.execute('SELECT rowid FROM events WHERE id=?', (ident,)).fetchone()[0]

    def read(self, sql, path=None):
        with closing(sqlite3.connect(path or self.path)) as db:
            return db.execute(sql).fetchall()

    def test_clear_preserves_active_completed_history_and_arrays(self):
        self.add('delivered', 'print_transferred')
        self.add('completed', 'print_ready')
        self.add('active', 'displaying')
        self.add('waiting')
        self.add('just-finished', 'print_ready')
        self.store.remember_seed_number('completed', 81)
        before = self.store.get('completed')
        result = operator_queue.clear_queue(self.path, current_id='just-finished',
                                            backup_path=self.backup)
        self.assertEqual((result['queued_cleared'], result['ready_cleared'], result['last_number']),
                         (1, 1, 5))
        self.assertEqual(result['protected'], [
            dict(number=3, id='active', status='displaying'),
            dict(number=5, id='just-finished', status='print_ready')])
        self.assertEqual(self.store.get('completed'), dict(before, status='archived_preview'))
        self.assertEqual(self.store.pending_count(), 2)
        self.assertEqual(self.read("SELECT id FROM events WHERE status IN "
                                   "('print_transferred','archived_preview','print_ready') ORDER BY rowid"),
                         [('delivered',), ('completed',), ('just-finished',)])
        self.assertEqual(self.read('SELECT number,id,payload FROM operator_skipped'),
                         self.read("SELECT rowid,id,payload FROM events WHERE id='waiting'", self.backup))
        self.assertEqual(len(self.read("SELECT 1 FROM events WHERE status='print_ready'", self.backup)), 2)

    def test_old_worker_keeps_numbers_across_repeated_empty_queues(self):
        self.assertEqual(self.add('first'), 1)
        self.assertEqual(self.add('second'), 2)
        self.assertEqual(operator_queue.clear_queue(self.path)['last_number'], 2)
        self.assertEqual(self.store.snapshot()['items'], [])
        self.assertEqual(self.store.pending_count(), 0)
        self.assertEqual(self.add('third'), 3)
        self.assertEqual(operator_queue.clear_queue(self.path)['last_number'], 3)
        self.assertEqual(operator_queue.clear_queue(self.path)['queued_cleared'], 0)
        self.assertEqual(self.add('fourth'), 4)
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'skipped'):
            self.add('second')
        self.assertEqual(self.read('SELECT rowid,id FROM events'), [(4, 'fourth')])

    def test_reset_rejects_in_flight_and_unacknowledged_display(self):
        self.add('current', 'displaying')
        for status in ('displaying', 'print_ready'):
            with self.subTest(status=status):
                with self.assertRaisesRegex(ValueError, 'displaying|print_ready'):
                    operator_queue.reset_database(self.path, backup_path=self.backup)
                self.assertEqual(self.store.get('current')['status'], status)
                self.assertFalse(self.backup.exists())
            if status == 'displaying':
                self.store.transition('current', 'displaying', 'print_ready')

    def test_backup_and_reset_with_wal_and_attached_metadata(self):
        with closing(self.store.connect()) as db:
            db.execute('PRAGMA journal_mode=WAL')
        self.add('done', 'print_ready')
        self.store.remember_seed_number('done', 22)
        self.add('skip')
        with closing(self.store.connect()) as db, db:
            db.execute('CREATE TABLE depth_thumbnails(event_id TEXT PRIMARY KEY,levels BLOB NOT NULL)')
            db.execute("INSERT INTO depth_thumbnails VALUES ('skip', X'0001')")
        operator_queue.clear_queue(self.path)
        self.add('late')
        inode = os.stat(self.path).st_ino
        with closing(self.store.connect()) as reader:
            reader.execute('BEGIN')
            self.assertEqual(reader.execute('SELECT count(*) FROM events').fetchone()[0], 2)
            result = operator_queue.reset_database(self.path, backup_path=self.backup)
            self.assertEqual(reader.execute('SELECT count(*) FROM events').fetchone()[0], 2)
        self.assertEqual(inode, os.stat(self.path).st_ino)
        epoch = result['epoch']
        self.assertRegex(epoch, r'^[a-f0-9]{32}$')
        self.assertEqual(result, dict(events_cleared=3, last_number=3, backup=str(self.backup.resolve()),
                                      epoch=epoch))
        read_epoch = "SELECT value FROM operator_meta WHERE name='epoch'"
        self.assertEqual(self.read(read_epoch), [(epoch,)])
        self.assertEqual(self.read("SELECT name FROM sqlite_master WHERE name='operator_meta'", self.backup), [])
        for table, count in [('events', 2), ('operator_skipped', 1),
                             ('displayed_seeds', 1), ('depth_thumbnails', 1)]:
            self.assertEqual(self.read(f'SELECT count(*) FROM {table}'), [(0,)])
            self.assertEqual(self.read(f'SELECT count(*) FROM {table}', self.backup), [(count,)])
        self.assertEqual(self.read('SELECT * FROM depth_thumbnails', self.backup), [('skip', b'\x00\x01')])
        self.assertEqual(self.read('PRAGMA integrity_check', self.backup), [('ok',)])
        self.assertEqual(self.add('new-visitor'), 1)
        second_backup = self.backup.with_name('next-session.sqlite3')
        second = operator_queue.reset_database(self.path, backup_path=second_backup)
        self.assertNotEqual(second['epoch'], epoch)
        self.assertEqual(self.read(read_epoch, second_backup), [(epoch,)])
        self.assertEqual(self.read(read_epoch), [(second['epoch'],)])

    def test_backup_under_writer_lock_refuses_overwrite_or_missing_input(self):
        self.add('one')
        original = operator_queue._backup_locked

        def attempted_write(path, dest):
            with closing(sqlite3.connect(path, timeout=0)) as contender:
                with self.assertRaisesRegex(sqlite3.OperationalError, 'locked'):
                    contender.execute("UPDATE events SET status='displaying'")
            return original(path, dest)

        with patch.object(operator_queue, '_backup_locked', side_effect=attempted_write):
            operator_queue.clear_queue(self.path, backup_path=self.backup)
        self.add('two')
        with self.assertRaises(FileExistsError):
            operator_queue.reset_database(self.path, backup_path=self.backup)
        self.assertEqual(self.store.get('two')['status'], 'queued')
        self.assertEqual(self.read('SELECT id FROM events', self.backup), [('one',)])
        absent = self.path.with_name('missing.sqlite3')
        with self.assertRaises((FileNotFoundError, sqlite3.OperationalError)):
            operator_queue.clear_queue(absent)
        self.assertFalse(absent.exists())

    def test_rowid_exhaustion_cannot_reuse_numbers(self):
        self.add('last')
        with closing(self.store.connect()) as db, db:
            db.execute('UPDATE events SET rowid=9223372036854775807')
        operator_queue.clear_queue(self.path)
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'exhausted'):
            self.add('overflow')

    def test_reset_rolls_back_all_tables_if_sql_fails_after_backup(self):
        self.add('complete', 'displaying')
        self.store.remember_seed_number('complete', 13)
        self.store.transition('complete', 'displaying', 'print_ready')
        self.store.transition('complete', 'print_ready', 'print_transferred')
        with closing(self.store.connect()) as db, db:
            db.execute("""CREATE TRIGGER fail_reset BEFORE DELETE ON events BEGIN
                          SELECT raise(ABORT, 'test interruption'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'test interruption'):
            operator_queue.reset_database(self.path, backup_path=self.backup)
        for path in (self.path, self.backup):
            self.assertEqual(self.read('SELECT id,status FROM events', path),
                             [('complete', 'print_transferred')])
            self.assertEqual(self.read('SELECT * FROM displayed_seeds', path), [('complete', 13)])

    def test_unknown_state_and_unsafe_destination_fail_before_mutation(self):
        self.add('awaiting', 'needs_review')
        with self.assertRaisesRegex(ValueError, 'Unknown event status'):
            operator_queue.clear_queue(self.path, backup_path=self.backup)
        self.assertFalse(self.backup.exists())
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE events SET status='queued'")
        with self.assertRaisesRegex(ValueError, 'Backup path'):
            operator_queue.reset_database(self.path, backup_path=str(self.path) + '-journal')
        self.assertEqual(self.store.get('awaiting')['status'], 'queued')


if __name__ == '__main__':
    unittest.main()
