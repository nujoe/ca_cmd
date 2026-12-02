"""Run a supervised continuous LQ-2090H test against an explicitly selected test queue."""
import argparse
import json
import os
import time
from contextlib import closing, contextmanager
from pathlib import Path

from windows_usb_row_test import (Dispatcher, GET_ID, ROOT, Spool, device_path, ready,
                                 single_writer, win32file, write_row)
from core import Store, signature
from protocol import digest

LIVE = Path(__file__).resolve().parents[1]
STOP = LIVE / '.runtime/stop_usb_stability'
STATUS = LIVE / '.runtime/printing.json'


def report(state, **fields):
    data = dict(state=state, updated_at=time.time(), **fields)
    tmp = STATUS.with_suffix('.tmp')
    tmp.write_text(json.dumps(data), encoding='utf8')
    for attempt in range(20):
        try:
            tmp.replace(STATUS)
            return
        except PermissionError:
            if attempt == 19:
                print("Status refresh deferred: file in use", flush=True)
                return
            time.sleep(.05)


@contextmanager
def open_printer():
    handle = win32file.CreateFile(device_path(), win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                                  0, None, win32file.OPEN_EXISTING, win32file.FILE_FLAG_OVERLAPPED, None)
    try:
        if b'MDL:LQ-2090H;' not in win32file.DeviceIoControl(handle, GET_ID, None, 1024):
            raise RuntimeError('Unexpected printer')
        ready(handle)
        yield handle
    finally:
        handle.Close()


def monitor(db, after):
    store = Store(db)
    spool = Spool(ROOT / 'usb_test.sqlite3')
    spool.recover()
    with spool.connect() as con:
        if con.execute("SELECT 1 FROM jobs WHERE state IN ('needs_review','queued','sending')").fetchone():
            raise RuntimeError('Resolve previous USB job before starting a run')
    if spool.position() is None:
        raise RuntimeError('Unknown continuous paper position')
    dispatcher = Dispatcher(ROOT, {'route': 'pi', 'form': '9.5x11'})
    session = dict(db=str(Path(db).resolve()), pid=os.getpid(), after=after)
    with open_printer() as handle:
        cursor, sent = after, 0
        next_report = 0
        print('armed after', after, flush=True)
        while not STOP.exists():
            if time.monotonic() >= next_report:
                report('usb_test_waiting', **session, last_id=cursor, rows=sent)
                next_report = time.monotonic() + 1
            with closing(store.connect()) as con:
                item = con.execute("""SELECT rowid,id,status FROM events WHERE rowid>?
                                   AND status NOT IN ('archived_preview','print_transferred')
                                   ORDER BY rowid LIMIT 1""",
                                   (cursor,)).fetchone()
            if not item or item[2] in ('queued','displaying'):
                time.sleep(.15)
                continue
            number, ident, status = item
            record = store.get(ident)
            if (status != 'print_ready' or record['source'] != 'TD camera'
                    or record['stable_seconds'] < 3.5 or signature(record['states'][-1]) != record['signature']
                    or signature(record['final_grid']) != record['signature']):
                raise RuntimeError(f'Unexpected camera job or final glyph for ID {number}')
            delivery = dispatcher.prepare(record,number)
            packet = json.loads(delivery[3])
            receipt = spool.status(ident)
            if receipt['state'] == 'missing':
                if delivery[2] != 'prepared':
                    raise RuntimeError(f'Missing USB receipt for prior delivery of ID {number}; check paper')
                ready(handle)
                if STOP.exists():
                    break
                report('usb_test_sending', **session, last_id=cursor, id=number, rows=sent)
                spool.submit(packet)
                spool.process(lambda data: write_row(handle, data))
                receipt = spool.status(ident)
            if receipt['state'] not in ('transferred','confirmed') or receipt['hash'] != digest(packet):
                raise RuntimeError(f'Check receipt for ID {number}: {receipt}')
            dispatcher.update(ident,'submitted',receipt)
            store.transition(ident,'print_ready','print_transferred')
            cursor, sent = number, sent+1
            print(time.strftime('%Y-%m-%d %H:%M:%S'), number, ident, receipt['detail'], spool.position(), flush=True)
            next_report = 0
        report('usb_test_stopped', **session, last_id=cursor, rows=sent)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after', required=True, type=int)
    parser.add_argument('--test-db', required=True, type=Path)
    args = parser.parse_args()
    if not args.test_db.is_file() or not args.test_db.parent.name.startswith('ca_depth_preview_'):
        parser.error('Expected existing isolated camera test database')
    with single_writer(ROOT / 'row-test.lock'), single_writer(LIVE/'data/printing/dispatcher.lock'):
        try:
            monitor(args.test_db, args.after)
        except Exception as exc:
            report('usb_test_stopped_on_error', db=str(args.test_db.resolve()), pid=os.getpid(),
                   after=args.after, error=str(exc))
            raise
