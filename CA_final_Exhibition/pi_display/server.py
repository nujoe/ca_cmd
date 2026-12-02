"""Read-only display server: only the viewer and the TD state are exposed."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sqlite3
from contextlib import closing
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from display_data import grid_rows, signature
from print_sheet import library_sheet, ready_row
from native_smoke import smoke_job

ROOT = Path(__file__).resolve().parent


class DisplayFeed:
    def __init__(self, path):
        self.path = path
        self.changed = threading.Condition()
        self.cells = None
        self.body = None
        self.sequence = 0

    def refresh(self):
        try:
            data = json.loads(self.path.read_bytes())
        except (ValueError, OSError):
            return
        cells = (data.get('history_epoch',''), data['columns'], data['margin'], data['gap'], data['mode'], data['slots'])
        with self.changed:
            if self.cells != cells:
                self.cells = cells
                self.body = json.dumps(data, separators=(',', ':')).encode()
                self.sequence += 1
                self.changed.notify_all()

    def watch(self):
        if os.name == 'nt':
            try:
                import win32file, win32con, win32event
                handle = win32file.FindFirstChangeNotification(str(self.path.parent), False,
                    win32con.FILE_NOTIFY_CHANGE_FILE_NAME | win32con.FILE_NOTIFY_CHANGE_LAST_WRITE)
                try:
                    while True:
                        self.refresh()
                        if win32event.WaitForSingleObject(handle, 2000) == win32event.WAIT_OBJECT_0:
                            win32file.FindNextChangeNotification(handle)
                finally:
                    win32file.FindCloseChangeNotification(handle)
            except (OSError, ImportError):
                pass
        while True:
            self.refresh()
            time.sleep(.1)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/events':
            self.stream_cells()
            return
        if self.server.display_only and path not in ('/', '/index.html', '/health', '/state', '/history'):
            self.send_error(404)
            return
        if path in ('/', '/index.html'):
            content, mime = (ROOT/'index.html').read_bytes(), 'text/html; charset=utf-8'
        elif path == '/history':
            try:
                after = int(parse_qs(urlsplit(self.path).query).get('after', ['0'])[0])
                if not 0 <= after < 2**63:
                    raise ValueError()
            except ValueError:
                self.send_error(400, 'Invalid cursor')
                return
            try:
                with closing(sqlite3.connect(self.server.history_db.as_uri()+'?mode=ro', uri=True)) as db:
                    rows = db.execute("""SELECT rowid,json_extract(payload,'$.final_grid'),
                        json_extract(payload,'$.signature') FROM events WHERE rowid>?
                        AND status IN ('print_ready','print_transferred','archived_preview')
                        ORDER BY rowid LIMIT 65""", (after,)).fetchall()
                items = []
                for number, raw, checksum in rows[:64]:
                    grid = json.loads(raw)
                    if signature(grid) != checksum:
                        raise ValueError('Signature mismatch')
                    items.append(dict(number=number, grid=grid_rows(grid)))
            except (sqlite3.Error, ValueError, TypeError):
                self.send_error(503, 'History unavailable')
                return
            content = json.dumps(dict(items=items,more=len(rows)>64),separators=(',',':')).encode()
            mime = 'application/json'
        elif path == '/pi-test':
            content, mime = (ROOT/'pi-test.html').read_bytes(), 'text/html; charset=utf-8'
        elif path == '/print':
            content, mime = (ROOT/'print.html').read_bytes(), 'text/html; charset=utf-8'
        elif path == '/print-smoke.bin':
            try:
                content = smoke_job()
            except (OSError,ValueError,KeyError,TypeError):
                self.send_error(503,'Saved glyph verification failed')
                return
            mime = 'application/octet-stream'
        elif path == '/print-library':
            try:
                content = json.dumps(library_sheet(),separators=(',',':')).encode()
            except (OSError,ValueError,KeyError,TypeError):
                self.send_error(503,'Saved glyph verification failed')
                return
            mime = 'application/json'
        elif path == '/print-ready':
            try:
                data = json.loads((ROOT/'.runtime/state.json').read_text())
                content = json.dumps(ready_row(data),separators=(',',':')).encode()
            except (OSError,ValueError,KeyError,TypeError):
                self.send_error(409,'Waiting for five verified final glyphs')
                return
            mime = 'application/json'
        elif path in ('/print-test.pdf','/a4-test.pdf'):
            try:
                content = (ROOT/'exports/ca_glyphs_80C_9.5x11_5x7.pdf').read_bytes()
            except FileNotFoundError:
                self.send_error(503,'Print test PDF is not ready')
                return
            mime = 'application/pdf'
        elif path == '/state':
            try:
                content = (ROOT/'.runtime/state.json').read_bytes()
            except FileNotFoundError:
                self.send_error(503, 'Waiting for TouchDesigner')
                return
            mime = 'application/json'
        elif path == '/health':
            content, mime = json.dumps({'service':'ca-pi-display','ok':True}).encode(), 'application/json'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def stream_cells(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        feed = self.server.feed
        seq = 0
        self.connection.settimeout(10)
        try:
            self.wfile.write(b'retry: 1500\n\n')
            self.wfile.flush()
            print('Viewer connected:', self.client_address[0], flush=True)
            while True:
                with feed.changed:
                    updated = feed.changed.wait_for(lambda: feed.sequence != seq, timeout=15)
                    seq, body = feed.sequence, feed.body
                self.wfile.write(b'data: ' + body + b'\n\n' if updated else b': keepalive\n\n')
                self.wfile.flush()
        except OSError:
            return


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8792)
    parser.add_argument('--bind', default='0.0.0.0')
    parser.add_argument('--display-only', action='store_true')
    parser.add_argument('--history-db', type=Path, default=ROOT.parent/'live_distribution/data/events.sqlite3')
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.bind,args.port),Handler)
    server.display_only = args.display_only
    server.history_db = args.history_db.resolve()
    server.feed = DisplayFeed(ROOT/'.runtime/state.json')
    threading.Thread(target=server.feed.watch, daemon=True).start()
    server.daemon_threads = True
    print('CA display ready on port '+str(args.port),flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
