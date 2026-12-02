"""Measure a Windows display rehearsal. Logs contain counters, never camera frames."""
import argparse
import csv
import ctypes
import json
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import time

import psutil
import win32api
import win32con
import win32file
import win32gui
import win32process


ROOT = Path(__file__).resolve().parent
INTERVAL = 30


def read_state():
    folder = ROOT / '.runtime'
    candidates = [p for p in (folder/'heartbeat.json', folder/'state.json') if p.exists()]
    if not candidates:
        raise FileNotFoundError('Waiting for the first pipeline state')
    # A rehearsal can also be run with an earlier TOE that updates only state.json.
    path = max(candidates, key=lambda p: p.stat().st_mtime_ns)
    # Allow TouchDesigner to atomically replace the file while this handle is open.
    handle = win32file.CreateFile(str(path), win32con.GENERIC_READ,
                                  win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
                                  None, win32con.OPEN_EXISTING, 0, None)
    try:
        size = win32file.GetFileSize(handle)
        return json.loads(win32file.ReadFile(handle, size)[1])
    finally:
        handle.Close()


def display_coverage(pid):
    monitors = [win32api.GetMonitorInfo(m)['Monitor'] for m, _, _ in win32api.EnumDisplayMonitors()]
    windows = []

    def collect(handle, _):
        if (win32process.GetWindowThreadProcessId(handle)[1] == pid and
                win32gui.IsWindowVisible(handle) and not win32gui.IsIconic(handle) and
                win32gui.GetWindowText(handle).startswith('/perform')):
            windows.append(win32gui.GetWindowRect(handle))

    win32gui.EnumWindows(collect, None)
    return sum(any(l <= x and t <= y and r >= xx and b >= yy for l, t, r, b in windows)
               for x, y, xx, yy in monitors)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--td-pid', type=int, required=True)
    parser.add_argument('--worker-pid', type=int, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--hours', type=float, default=10)
    parser.add_argument('--expect-usb-printing', action='store_true')
    args = parser.parse_args()
    if args.hours <= 0:
        parser.error('hours must be positive')
    ctypes.windll.user32.SetProcessDPIAware()
    td, worker = psutil.Process(args.td_pid), psutil.Process(args.worker_pid)
    db = args.database.resolve(strict=True)
    cmd = worker.cmdline()
    if (td.name().lower() != 'touchdesigner.exe' or str(ROOT / 'worker.py') not in cmd or
            '--parent-pipe' not in cmd or Path(cmd[cmd.index('--queue-path') + 1]).resolve() != db or
            db == ROOT / 'data/events.sqlite3'):
        raise RuntimeError('The rehearsal must target the identified test database and camera worker')
    args.output.mkdir(parents=True, exist_ok=False)
    start = datetime.now().astimezone()
    begin = time.monotonic()
    duration = args.hours * 3600
    status = dict(start=start.isoformat(timespec='seconds'),
                  scheduled_end=(start + timedelta(seconds=duration)).isoformat(timespec='seconds'),
                  status='running', samples=0, flagged_samples=0, peak_worker_mib=0, peak_td_mib=0,
                  td_pid=td.pid, worker_pid=worker.pid)
    last_frame = None
    previous = begin
    with (args.output / 'samples.csv').open('x', encoding='utf8', newline='') as log:
        writer = None
        while True:
            now = time.monotonic()
            row = dict(time=datetime.now().astimezone().isoformat(timespec='seconds'),
                       elapsed_s=round(now-begin, 1), worker_mib=None, td_mib=None,
                       screens=None, frame=None, camera_live=None, state_age_s=None,
                       inference_ms=None, observations=None, pending=None, printer=None, issue='')
            issues = []
            ended = False
            try:
                if not worker.is_running() or not td.is_running():
                    ended = True
                    raise RuntimeError('original process exited')
                row['worker_mib'] = round(worker.memory_info().private / 2**20, 1)
                row['td_mib'] = round(td.memory_info().private / 2**20, 1)
                status['peak_worker_mib'] = max(status['peak_worker_mib'], row['worker_mib'])
                status['peak_td_mib'] = max(status['peak_td_mib'], row['td_mib'])
                if row['worker_mib'] >= 12*1024:
                    # Only this rehearsal worker is eligible. Do not let a second
                    # runaway allocation exhaust Windows or touch the printer.
                    worker.terminate()
                    ended = True
                    raise RuntimeError('camera test stopped at 12 GiB private memory')
                row['screens'] = display_coverage(td.pid)
                state = read_state()
                row.update(frame=state.get('frame_id'), camera_live=state['camera_live'],
                           state_age_s=round(time.time()-state['updated_at'], 2),
                           inference_ms=state.get('processing_ms'), pending=state['queue']['pending'],
                           printer=state['printer']['state'])
                if not row['camera_live'] or row['state_age_s'] > 5 or not row['frame'] or row['frame'] == last_frame:
                    issues.append('camera heartbeat')
                last_frame = row['frame']
                if row['screens'] != 3:
                    issues.append('display coverage')
                stopped = (ROOT/'.runtime/stop_usb_stability').is_file()
                expected = ('usb_test_waiting', 'usb_test_sending') if args.expect_usb_printing else ('not_started', 'dispatcher_offline', 'stopped')
                if row['printer'] not in expected or stopped == args.expect_usb_printing:
                    issues.append('print state')
                with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=2)) as conn:
                    row['observations'] = conn.execute('SELECT count(*) FROM events').fetchone()[0]
            except Exception as exc:
                issues.append(str(exc))
            if now-previous > INTERVAL*2:
                issues.append('sampling gap')
            previous = now
            row['issue'] = ' | '.join(issues)
            if writer is None:
                writer = csv.DictWriter(log, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            log.flush()
            status['samples'] += 1
            status['flagged_samples'] += bool(issues)
            status['latest'] = row
            if ended:
                status['status'] = 'interrupted'
            elif now-begin >= duration:
                status['status'] = 'completed_with_gaps' if status['flagged_samples'] else 'completed'
            tmp = args.output / 'status.tmp'
            tmp.write_text(json.dumps(status, indent=2), encoding='utf8')
            tmp.replace(args.output / 'status.json')
            if status['status'] != 'running':
                return
            time.sleep(max(0, min(now+INTERVAL, begin+duration)-time.monotonic()))


if __name__ == '__main__':
    main()
