"""Windows exhibition services used by the TouchDesigner operator panel.

Run with the exhibition Python. Every invocation prints one UTF-8 JSON result.
Only the explicitly selected exhibition queue and the local LQ-2090H are used.
"""
import argparse
from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException
import json
import msvcrt
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from uuid import UUID, uuid4

import psutil

LIVE = Path(__file__).resolve().parent
RUNTIME = LIVE / '.runtime'
PRINTER = Path(os.environ['LOCALAPPDATA']) / 'CA_final/printer_tests'
SENDER = LIVE / 'printing/windows_usb_stability.py'
DISPLAY = LIVE.parent / 'pi_display/server.py'
PI_IP, PORT = '192.0.2.1', 8795
sys.path.insert(0, str(SENDER.parent))


def display_bind_address():
    # Ask Windows which interface reaches the kiosk. UDP connect sends no packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect((PI_IP, PORT))
            return route.getsockname()[0]
    except OSError:
        return '127.0.0.1'


def session_db(path):
    db = Path(path).resolve(strict=True)
    if (db.name != 'events.sqlite3' or db.parent.parent != RUNTIME
            or not db.parent.name.startswith('ca_depth_preview_') or not db.is_file()):
        raise ValueError('Select an existing exhibition session events.sqlite3 inside live_distribution/.runtime')
    with readonly(db) as con:
        con.execute('SELECT id,status FROM events LIMIT 0')
    return db


def readonly(path):
    return closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2))


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}


def write_json(path, data):
    tmp = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        for attempt in range(20):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(.05)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def control_lock():
    with (RUNTIME / 'operator_services.lock').open('a+b') as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError('Another operator action is in progress. Wait for its result.') from exc
        yield


def writer_busy():
    # Windows refuses reads covered by an exclusive byte-range lock. A read
    # probe cannot cause an incoming nonblocking printer writer to lose its lock.
    for path in (PRINTER / 'row-test.lock', LIVE / 'data/printing/dispatcher.lock'):
        try:
            with path.open('rb', buffering=0) as handle:
                handle.read(1)
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def option(args, name, default=None):
    try:
        return args[args.index(name) + 1]
    except (ValueError, IndexError):
        return default


def processes(script):
    matches = []
    for proc in psutil.process_iter(['name']):
        if (proc.info['name'] or '').lower() not in ('python.exe', 'pythonw.exe'):
            continue
        try:
            args = proc.cmdline()
            if any(Path(arg) == script for arg in args[1:] if arg.lower().endswith('.py')):
                matches.append((proc, args))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matches


def spool_state():
    path = PRINTER / 'usb_test.sqlite3'
    if not path.is_file():
        return None, []
    with readonly(path) as con:
        con.execute('BEGIN')
        row = con.execute("SELECT value FROM settings WHERE key='position'").fetchone()
        jobs = con.execute("""SELECT id,state FROM jobs WHERE state IN
                           ('queued','sending','needs_review') ORDER BY rowid""").fetchall()
    position = int(row[0]) if row and row[0] != 'unknown' else None
    return position, [dict(id=ident, state=state) for ident, state in jobs]


def printer_attached():
    # PnP enumeration does not open the USB interface or interfere with the writer.
    try:
        data = subprocess.check_output(
            ['pnputil', '/enum-interfaces', '/enabled', '/class', '{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'],
            timeout=2, creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return data.lower().count(b'usb#vid_04b8&pid_003b#') == 1


def sender_selection(db, found):
    matched = bool(found) and all(Path(option(args, '--test-db', '')).resolve() == db for _, args in found)
    floors = {int(option(args, '--after', 0)) for _, args in found}
    # A Windows venv launches a parent shim with the same command line.
    return matched, next(iter(floors)) if len(floors) == 1 else None


def usb_status(db):
    found = processes(SENDER)
    matched, after = sender_selection(db, found)
    last = read_json(RUNTIME / 'printing.json')
    same_report = bool(last.get('db')) and Path(last['db']) == db
    if found:
        owner_matches = False
        for proc, _ in found:
            try:
                if last.get('pid', proc.pid) == proc.pid and last.get('updated_at', 0) >= proc.create_time() - 1:
                    owner_matches = True
                    break
            except psutil.NoSuchProcess:
                continue
        same_report = matched and owner_matches and ('db' not in last or same_report)
    if not same_report:
        last = {}
    position, jobs = spool_state()
    busy = writer_busy()
    state = last.get('state', 'starting' if found else 'stopped')
    if not found and state not in ('usb_test_stopped','usb_test_stopped_on_error'):
        state = 'stopped'
    attached = printer_attached()
    return dict(running=bool(found), matches_db=matched, attached=attached,
                after=after if found else last.get('after'),
                state=state,
                last_id=last.get('last_id'), error=last.get('error', ''), position=position,
                updated_at=last.get('updated_at'), unresolved=len(jobs), unresolved_jobs=jobs,
                boundary=not (found or busy or jobs), writer_busy=busy,
                stopping=(RUNTIME / 'stop_usb_stability').exists() and bool(found))


def pi_status(db):
    pc_ip = display_bind_address()
    sockets = [s for s in psutil.net_connections(kind='tcp4') if s.laddr.port == PORT]
    owners = {s.pid for s in sockets if s.status == psutil.CONN_LISTEN}
    expected = [(proc, args) for proc, args in processes(DISPLAY)
                if proc.pid in owners and '--display-only' in args and option(args, '--port') == str(PORT)]
    owner = expected[0] if len(owners) == len(expected) == 1 else None
    history = option(owner[1], '--history-db') if owner else None
    healthy = False
    if owner:
        try:
            with closing(HTTPConnection(pc_ip, PORT, timeout=1)) as http:
                http.request('GET', '/health')
                response = http.getresponse()
                data = json.loads(response.read(4096))
                healthy = response.status == 200 and data.get('service') == 'ca-pi-display' and data.get('ok') is True
        except (OSError, ValueError, EOFError, HTTPException):
            pass
    clients = sorted({s.raddr.ip for s in sockets if owner and s.pid == owner[0].pid
                      and s.status == psutil.CONN_ESTABLISHED and s.raddr and s.raddr.ip != pc_ip
                      and not s.raddr.ip.startswith('127.')})
    matches = history is not None and Path(history).resolve() == db
    return dict(healthy=healthy, matches_db=matches, connected=bool(healthy and matches and PI_IP in clients),
                clients=clients, url=f'http://{pc_ip}:{PORT}/', occupied=bool(owners),
                pid=owner[0].pid if owner else None, history_db=history)


def launch(script, args, log):
    with log.open('ab') as output:
        return subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-u', str(script), *args],
                                cwd=script.parent, stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                creationflags=subprocess.CREATE_NO_WINDOW)


def await_start(child, check, label, log):
    until = time.monotonic() + 12
    while time.monotonic() < until:
        if child.poll() is not None:
            with log.open('rb') as handle:
                handle.seek(max(0, log.stat().st_size - 1500))
                lines = handle.read().decode('utf8', errors='replace').splitlines()
            raise RuntimeError(f'{label} exited ({child.returncode}): ' + (lines[-1] if lines else str(log)))
        if check():
            return
        time.sleep(.2)
    raise RuntimeError(f'{label} readiness unconfirmed. Check {log.name} and refresh status.')


def ensure_pi(db):
    status = pi_status(db)
    if status['healthy'] and status['matches_db']:
        return
    if status['occupied']:
        if not status['pid'] or not status['history_db']:
            raise RuntimeError(f'Port {PORT} is already in use by another service')
        # Only replace this project's display-only renderer on its dedicated port.
        session_db(status['history_db'])
        owner = next((proc for proc, args in processes(DISPLAY) if proc.pid == status['pid']
                      and option(args, '--history-db') == status['history_db']
                      and option(args, '--port') == str(PORT) and '--display-only' in args), None)
        if owner is None:
            raise RuntimeError('Pi display owner changed. Refresh status and retry.')
        owner.terminate()
        owner.wait(timeout=5)
    log = db.parent / 'operator_pi.log'
    child = launch(DISPLAY, ['--display-only', '--bind', display_bind_address(), '--port', str(PORT), '--history-db', str(db)], log)
    def ready():
        status = pi_status(db)
        return status['healthy'] and status['matches_db']
    await_start(child, ready, 'Pi display server', log)


def resume_floor(db, reset=False, *, sender_after=None):
    # A reset reuses the path and audience numbers. Read the epoch and queue
    # in one SQLite snapshot even if new arrivals have already filled ID 1.
    with readonly(db) as con:
        con.execute('BEGIN')
        has_meta = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_meta'").fetchone()
        row = con.execute("SELECT value FROM operator_meta WHERE name='epoch'").fetchone() if has_meta else None
        epoch = row[0] if row else ''
        empty = not con.execute('SELECT 1 FROM events LIMIT 1').fetchone()
    path = db.parent / 'operator_usb_cursor.json'
    after = 0
    if sender_after is not None:
        after = sender_after
    elif not reset and not empty:
        saved = read_json(path)
        if saved.get('epoch', '') == epoch:
            after = int(saved.get('after', 0))
    if after < 0:
        raise ValueError('Invalid saved USB starting cursor')
    write_json(path, {'after': after, 'epoch': epoch})
    return after


def ensure_usb(db, reset=False):
    status = usb_status(db)
    if status['attached'] is False:
        raise RuntimeError('LQ-2090H USB interface is disconnected. Reconnect the printer.')
    if status['running']:
        if status['matches_db'] and not status['stopping'] and not reset:
            if status['after'] is None:
                raise RuntimeError('Conflicting USB sender starting cursors')
            resume_floor(db, sender_after=status['after'])
            if status['state'] in ('usb_test_waiting', 'usb_test_sending'):
                return
            raise RuntimeError('USB sender is present but its readiness is unconfirmed. Refresh status.')
        raise RuntimeError('Stop the current USB sender at a row boundary before starting this one')
    if not status['boundary'] or status['position'] is None:
        raise RuntimeError('USB writer busy, unresolved job, or unknown paper position. Check USB and paper.')
    after = resume_floor(db, reset)
    stop = RUNTIME / 'stop_usb_stability'
    stop.unlink(missing_ok=True)
    log = db.parent / 'operator_usb.log'
    def ready():
        current = usb_status(db)
        return current['matches_db'] and current['state'] in ('usb_test_waiting', 'usb_test_sending')
    try:
        child = launch(SENDER, ['--after', str(after), '--test-db', str(db)], log)
        await_start(child, ready, 'USB sender', log)
    except Exception:
        stop.touch()
        raise


def stop_usb(db):
    found = processes(SENDER)
    matched, after = sender_selection(db, found)
    if found and (not matched or after is None):
        raise RuntimeError('A USB sender is using another queue. Select its session to stop safely.')
    # Signal immediately after authenticating the sender. Device enumeration,
    # receipt lookup and Pi health checks must not delay the next row boundary.
    (RUNTIME / 'stop_usb_stability').touch()
    if found:
        resume_floor(db, sender_after=after)
        # A row already in progress has its own 180-second transfer deadline.
        _, alive = psutil.wait_procs([proc for proc, _ in found], timeout=190)
        if alive:
            raise RuntimeError('USB is still finishing its row. Stop remains requested.')
    return bool(found)


def test_packet(ident):
    import numpy as np
    from core import generate, measure
    from PIL import ImageDraw, ImageFont
    from print_preview import render_form_row
    from protocol import bitmap_packet, FORM95_WIDTH
    from runtime_paths import font_path

    rgb = np.empty((32, 32, 3), np.uint8)
    rgb[:, :, 0] = np.arange(32, dtype=np.uint8) * 7
    rgb[:, :, 1:] = [110, 82]
    record = measure(rgb, np.ones((32, 32), bool))
    record.update(generate(record['r_hist'], 110, 82), rgb_u8=[109, 110, 82])
    img = render_form_row(record, 0, FORM95_WIDTH)
    font = ImageFont.truetype(font_path(), 23) if font_path() else ImageFont.load_default(size=23)
    ImageDraw.Draw(img).text((108, 2), 'TEST', font=font, fill=0, anchor='lt')
    return bitmap_packet(ident, img.tobytes(), *img.size)


def manual(action, confirmed, request_id):
    if not confirmed or not request_id:
        raise ValueError('Explicit confirmation and request UUID required')
    ident = f'operator-{action}:' + str(UUID(request_id))
    if processes(SENDER):
        raise RuntimeError('Stop continuous USB printing before the manual action')
    from windows_usb_stability import open_printer
    from windows_usb_row_test import Spool, single_writer, write_row
    from protocol import align_packet, digest
    with single_writer(PRINTER / 'row-test.lock'), single_writer(LIVE / 'data/printing/dispatcher.lock'):
        spool = Spool(PRINTER / 'usb_test.sqlite3')
        spool.recover()
        receipt = spool.status(ident)
        if receipt['state'] == 'transferred':
            return receipt
        position, jobs = spool_state()
        if jobs or receipt['state'] != 'missing':
            raise RuntimeError('Unresolved or previously reviewed USB job. Inspect the paper and receipt.')
        if action == 'test-row' and position is None:
            raise RuntimeError('Unknown paper position. Align the form and confirm alignment before printing.')
        packet = align_packet(ident) if action == 'align' else test_packet(ident)
        with open_printer() as handle:
            spool.submit(packet)
            spool.process(lambda data: write_row(handle, data))
        receipt = spool.status(ident)
        if receipt['state'] != 'transferred' or receipt['hash'] != digest(packet):
            raise RuntimeError(f"USB {receipt['state']}: {receipt.get('detail', '')}. Check physical paper.")
        return receipt


def run(action, db, confirm=False, request_id=None, reset_cursor=False):
    result = dict(ok=False, action=action, db=str(db), message='')
    try:
        db = session_db(db)
        if action != 'status':
            with control_lock():
                if action in ('pi-start', 'start'):
                    ensure_pi(db)
                if action in ('print-start', 'start'):
                    ensure_usb(db, reset_cursor)
                if action == 'stop':
                    result['was_running'] = stop_usb(db)
                    result['usb'] = usb_status(db)
                    if not result['usb']['boundary']:
                        raise RuntimeError('USB has an active writer or unresolved job. Check the paper and receipt before clearing.')
                if action in ('test-row', 'align'):
                    result['receipt'] = manual(action, confirm, request_id)
        result['ok'] = True
    except Exception as exc:
        result['message'] = str(exc)
    for key, get in [('usb', usb_status), ('pi', pi_status)]:
        if key in result:
            continue
        try:
            result[key] = get(db)
        except Exception as exc:
            result['ok'] = False
            result['message'] = (result['message'] + ' ' + str(exc)).strip()
    if result['ok']:
        result['message'] = {
            'status': 'Service status refreshed.', 'start': 'Exhibition services ready.',
            'print-start': 'Continuous USB sender ready.', 'stop': 'USB stopped at a row boundary.',
            'pi-start': 'Pi display server ready.', 'test-row': 'Synthetic test row transferred to USB.',
            'align': 'Printer accepted the confirmed top of form.'
        }[action]
        if action in ('pi-start', 'start') and not result['pi']['connected']:
            result['message'] += ' Pi disconnected. Open ' + result['pi']['url'] + ' on the Pi.'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['status','start','stop','print-start','pi-start','test-row','align'])
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--result', type=Path)
    parser.add_argument('--request-id')
    parser.add_argument('--confirm', action='store_true')
    parser.add_argument('--reset-cursor', action='store_true')
    args = parser.parse_args()
    result = run(args.action, args.db, args.confirm, args.request_id, args.reset_cursor)
    if args.result:
        write_json(args.result, result)
    print(json.dumps(result, ensure_ascii=True), flush=True)
    sys.exit(0 if result['ok'] else 1)
