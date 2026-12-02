"""Loopback-only YOLO adapter. TD owns the camera; frames are never saved."""
import base64
import argparse
import json
import math
import threading
import time
import uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from segmentation import PersonSegmenter, extract_person, representative_color
from observations import ObservationQueue, RepresentativeCollector

LIMIT = 2_000_000


def decode_frame(body):
    return parse_frame_request(body)[1:]


def parse_frame_request(body):
    if len(body) > LIMIT:
        raise ValueError("Frame request too large")
    try:
        p = json.loads(body)
        w, h = p["width"], p["height"]
        if type(w) is not int or type(h) is not int or not (1 <= w <= 640 and 1 <= h <= 640):
            raise ValueError("Frame dimensions must be within 640x640")
        frame_id, confidence = p["frame_id"], p["confidence"]
        if not isinstance(frame_id, str) or not 1 <= len(frame_id) <= 100:
            raise ValueError("Invalid frame ID")
        if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 < confidence <= 1:
            raise ValueError("Invalid confidence")
        data = base64.b64decode(p["rgb"], validate=True)
        if len(data) != w * h * 3:
            raise ValueError("RGB byte count does not match dimensions")
        return p, frame_id, np.frombuffer(data, np.uint8).reshape(h, w, 3), confidence
    except (KeyError, TypeError, UnicodeError) as exc:
        raise ValueError("Invalid frame packet") from exc


def decode_options(packet):
    defaults = {'capacity':12, 'seconds':1.0, 'tolerance':.08, 'clusters':3, 'collect':True}
    values = {key:packet.get(key, value) for key,value in defaults.items()}
    for key, low, high in [('capacity',1,100),('clusters',2,6)]:
        if type(values[key]) is not int or not low <= values[key] <= high:
            raise ValueError('Invalid '+key)
    for key, low, high in [('seconds',.5,5),('tolerance',.01,.5)]:
        value = values[key]
        if type(value) not in (int,float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError('Invalid '+key)
    if type(values['collect']) is not bool:
        raise ValueError('Invalid collect flag')
    return values


def encode_people(frame_id, rgb, detections, clusters=3):
    people = []
    for detection in detections[:4]:
        _, stats = extract_person(rgb, detection["mask"], threshold=0.5)
        if not stats["present"]:
            continue
        stats['color_space'] = 'TD source RGB /255; no physical color calibration'
        dominant = representative_color(rgb, detection['mask'] >= .5, clusters)
        people.append({**stats, **dominant, "track_id": detection["track_id"],
                       "box": detection["box"], "score": detection["score"],
                       "mask": base64.b64encode(np.packbits(detection["mask"] >= 0.5)).decode()})
    return {"ok": True, "frame_id": frame_id, "width": rgb.shape[1],
            "height": rgb.shape[0], "people": people}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--queue-path', type=Path, required=True)
    parser.add_argument('--source', choices=['camera','sample','external'], default='camera')
    args = parser.parse_args()
    queue = ObservationQueue(args.queue_path)
    collector = RepresentativeCollector(queue)
    run_id = uuid.uuid4().hex
    model = PersonSegmenter()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, payload):
            data = json.dumps(payload, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            return (self.headers.get("Host") in ("127.0.0.1:8791", "localhost:8791")
                    and not self.headers.get("Origin"))

        def do_GET(self):
            self.reply(200 if self.allowed() and self.path == "/health" else 404,
                       {"service": "td-person-segmentation", "model": "yolo11n-seg", "device": "cpu"})

        def do_POST(self):
            if not self.allowed() or self.path != "/infer":
                return self.reply(403, {"ok": False, "error": "Local TD requests only"})
            if not lock.acquire(blocking=False):
                return self.reply(409, {"ok": False, "error": "Inference busy"})
            try:
                self.connection.settimeout(5)
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= LIMIT:
                    raise ValueError("Invalid body size")
                body = self.rfile.read(size)
                packet, frame_id, rgb, confidence = parse_frame_request(body)
                options = decode_options(packet)
                if options['capacity'] != queue.snapshot()['capacity']:
                    queue.resize(options['capacity'])
                start = time.monotonic()
                result = encode_people(frame_id, rgb, model.people(rgb, confidence), options.pop('clusters'))
                options.pop('capacity')
                if time.monotonic() - start > 3:
                    raise ValueError('Inference too old to accept an observation')
                result = collector.observe(result, time.monotonic(), run_id,
                    source='TD '+args.source, **options)
                result["processing_ms"] = round((time.monotonic() - start) * 1000, 1)
                self.reply(200, result)
            except ValueError as exc:
                self.reply(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self.reply(500, {"ok": False, "error": str(exc)})
            finally:
                lock.release()

    # ponytail: one model/one in-flight frame; no inference queue for this single TD client.
    server = ThreadingHTTPServer(("127.0.0.1", 8791), Handler)
    server.daemon_threads = True
    print("TD segmentation worker ready on 127.0.0.1:8791", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        model.close()


if __name__ == "__main__":
    main()
