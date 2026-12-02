"""One synthetic exhibition row on an attached LQ-2090H. Preview by default."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

import numpy as np
import win32event
import win32file
import pywintypes

from dispatch import Dispatcher, single_writer
from core import measure
from pi_receiver import Spool
from protocol import align_packet, encode


GUID = '{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'
ROOT = Path(os.environ['LOCALAPPDATA']) / 'CA_final' / 'printer_tests'
GET_ID = 0x220034
GET_STATUS = 0x220030


def device_path():
    data = subprocess.check_output(['pnputil', '/enum-interfaces', '/class', GUID])
    paths = re.findall(rb'\\\\\?\\USB#VID_04B8&PID_003B#[^\r\n ]+', data, re.I)
    if len(paths) != 1:
        raise RuntimeError(f'Expected one LQ-2090H USB interface, found {len(paths)}')
    return paths[0].decode('ascii')


def ready(handle):
    reply = win32file.DeviceIoControl(handle, GET_STATUS, None, 4)
    if not reply or reply[0] & 0x38 != 0x18:
        raise RuntimeError(f'Printer offline, paper out or error: {reply.hex()}')
    return reply[0]


def write_row(handle, data):
    deadline = time.monotonic() + 180
    for start in range(0, len(data), 4096):
        ready(handle)
        block = data[start:start + 4096]
        op = pywintypes.OVERLAPPED()
        event = win32event.CreateEvent(None, True, False, None)
        op.hEvent = event
        try:
            code, count = win32file.WriteFile(handle, block, op)
            if code == 997:
                remaining = max(0, int((deadline - time.monotonic()) * 1000))
                if win32event.WaitForSingleObject(op.hEvent, remaining) != 0:
                    win32file.CancelIo(handle)
                    try:
                        win32file.GetOverlappedResult(handle, op, True)
                    except pywintypes.error:
                        pass
                    raise TimeoutError(f'USB write timeout after {start} acknowledged bytes')
                count = win32file.GetOverlappedResult(handle, op, True)
            if code not in (0, 997) or count != len(block):
                raise OSError(f'Incomplete USB write at {start}: {code}, {count}')
        finally:
            event.Close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send', action='store_true')
    parser.add_argument('--paper-aligned', action='store_true')
    args = parser.parse_args()
    if args.send and not args.paper_aligned:
        parser.error('Confirm paper is at the start of a form before sending.')
    with single_writer(ROOT / 'row-test.lock'):
        sample = Dispatcher(ROOT, {'route': 'pi'})  # Same frozen ESC/P packet as Pi.
        job = 'SYNTHETIC-USB-ROW-001'
        if sample.events.get(job) is None:
            rgb = np.empty((32, 32, 3), np.uint8)
            rgb[:, :, 0] = np.arange(32, dtype=np.uint8) * 7
            rgb[:, :, 1:] = [110, 82]
            sample.events.accept(dict(observation_id=job, samples=5, **measure(rgb, np.ones((32,32), bool))))
        if sample.events.get(job)['status'] == 'queued':
            assert sample.tick()['state'] == 'idle'
            sample.events.transition(job, 'queued', 'displaying')
        if sample.events.get(job)['status'] == 'displaying':
            assert sample.tick()['state'] == 'idle'
            sample.events.transition(job, 'displaying', 'print_ready')
        row = sample.prepare(sample.events.get(job))
        packet = json.loads(row[3])
        spool = Spool(ROOT / 'usb_test.sqlite3')
        spool.recover()
        path = device_path()
        handle = win32file.CreateFile(path, win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                                      0, None, win32file.OPEN_EXISTING, win32file.FILE_FLAG_OVERLAPPED, None)
        try:
            identity = win32file.DeviceIoControl(handle, GET_ID, None, 1024)
            if b'MDL:LQ-2090H;' not in identity:
                raise RuntimeError('Unexpected printer identity')
            print(f'LQ-2090H status={ready(handle):#04x}; preview={row[4]}', flush=True)
            if args.send and spool.status(job)['state'] == 'missing':
                spool.set_position(0)
                spool.submit(packet)
            if args.send and spool.status(job)['state'] == 'queued':
                init, _ = encode(align_packet('operator-aligned'), None)
                spool.process(lambda data: write_row(handle, init + data))
            print(json.dumps(spool.status(job)), flush=True)
        finally:
            handle.Close()


if __name__ == '__main__':
    main()
