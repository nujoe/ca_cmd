"""A loopback-only camera experiment. Inference never runs inside TouchDesigner."""

import argparse
import base64
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import signal
import sqlite3
import threading
import time
from urllib.parse import urlsplit
import uuid

import cv2
import numpy as np

from segmentation import PersonSegmenter, extract_person, png_bytes
from observations import ObservationQueue

ROOT = Path(__file__).parent
MAX_FRAME_AGE = 2.0


class Experiment:
    def __init__(self, camera=0, width=640, fps=5, image=None, device="cpu", image_size=320, queue_path=None):
        self.camera, self.width, self.fps = camera, width, fps
        self.image = image
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.start_requested = False
        self.threshold = 0.45
        self.frame = None
        self.error = None
        self.status = "stopped"
        self.last_time = 0.0
        self.run_id = None
        self.device, self.image_size = device, image_size
        self.queue = ObservationQueue(queue_path or ROOT / "captures" / "observations.sqlite3")
        self.auto_collect = True
        self.track_samples = {}

    def start(self):
        with self.lock:
            if self.start_requested or (self.thread and self.thread.is_alive()):
                if self.stop_event.is_set():
                    raise ValueError("Camera is still stopping; try again shortly.")
                return
            self.stop_event.clear()
            self.frame, self.error, self.last_time = None, None, 0.0
            self.track_samples.clear()
            self.status = "starting"
            self.run_id = uuid.uuid4().hex
            self.start_requested = True

    def start_pending(self):
        # AVFoundation's first permission request must run on the main thread.
        with self.lock:
            if not self.start_requested:
                return
            self.start_requested = False
            camera = None
            try:
                if not self.image:
                    camera = cv2.VideoCapture(self.camera, cv2.CAP_AVFOUNDATION)
                    if not camera.isOpened():
                        raise RuntimeError("Camera unavailable. Allow camera access in macOS, then press Start again. Check camera index if permission is already enabled.")
                    camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, round(self.width * 3 / 4))
                    camera.set(cv2.CAP_PROP_FPS, self.fps)
                self.thread = threading.Thread(target=self.run, args=(camera,), daemon=True, name="camera-inference")
                self.thread.start()
            except Exception as exc:
                if camera is not None:
                    camera.release()
                self.error = f"{type(exc).__name__}: {exc}"
                self.status = "error"

    def stop(self):
        with self.lock:
            self.stop_event.set()
            self.start_requested = False
            self.frame = None
            self.status = "stopping" if self.thread and self.thread.is_alive() else "stopped"

    def snapshot(self, include_images=False):
        with self.lock:
            age = time.monotonic() - self.last_time if self.last_time else None
            state = {
                "status": self.status, "error": self.error, "threshold": self.threshold,
                "source": "test-image" if self.image else "camera", "age_seconds": age,
                "auto_collect": self.auto_collect,
            }
            if self.frame and self.status == "running" and age <= MAX_FRAME_AGE:
                state.update(self.frame["metadata"])
                if include_images:
                    state["images"] = {
                        key: base64.b64encode(value).decode("ascii")
                        for key, value in self.frame["images"].items()
                    }
            else:
                state.update(present=False, people=[])
                if self.status == "running":
                    state["status"] = "stale"
            return state

    def run(self, camera=None):
        model = None
        try:
            model = PersonSegmenter(device=self.device, image_size=self.image_size)
            still = cv2.imread(str(self.image)) if self.image else None
            if self.image and still is None:
                raise ValueError("Test image could not be read.")
            frame_index = 0
            while not self.stop_event.is_set():
                started = time.monotonic()
                ok, bgr = (True, still) if self.image else camera.read()
                if not ok or bgr is None:
                    raise RuntimeError("Camera stopped delivering frames. Stop and restart the camera.")
                if bgr.shape[1] > self.width:
                    size = (self.width, max(1, round(bgr.shape[0] * self.width / bgr.shape[1])))
                    bgr = cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                with self.lock:
                    threshold = self.threshold
                detections = model.people(rgb, confidence=threshold)
                union = np.zeros(rgb.shape[:2], dtype=bool)
                people = []
                for slot, detection in enumerate(detections, start=1):
                    rgba, person = extract_person(rgb, detection["mask"], threshold=0.5, min_fraction=0.001)
                    union |= rgba[:, :, 3] > 0
                    person.update(slot=slot, box=detection["box"], detection_confidence=detection["score"],
                                  track_id=detection["track_id"], ready=False, stable_seconds=0, stable_rgb=None)
                    track_id = detection["track_id"]
                    if person["present"] and track_id is not None:
                        track = self.track_samples.get(track_id)
                        if track is None or started - track["last"] > max(0.8, 2 / self.fps):
                            track = {"first": started, "last": started, "values": deque(maxlen=30), "count": 0}
                            self.track_samples[track_id] = track
                        track["last"] = started
                        track["count"] += 1
                        track["values"].append((started, person["rgb"]))
                        while track["values"] and started - track["values"][0][0] > 1.2:
                            track["values"].popleft()
                        person["stable_seconds"] = round(started - track["first"], 2)
                        person["stable_rgb"] = np.mean([value for _, value in track["values"]], axis=0).tolist()
                        person["ready"] = person["stable_seconds"] >= 1 and track["count"] >= 3
                    people.append(person)
                self.track_samples = {key: value for key, value in self.track_samples.items() if started - value["last"] < 2}
                rgba, _ = extract_person(rgb, union.astype(np.float32), threshold=0.5)
                metadata = {"people": people, "present": any(p["present"] for p in people), "threshold": threshold}
                images = {
                    "original": png_bytes(rgb),
                    "person": png_bytes(rgba),
                    "mask": png_bytes(rgba[:, :, 3]),
                }
                frame_index += 1
                elapsed = time.monotonic() - started
                metadata.update(
                    frame_id=f"{self.run_id}:{frame_index}", width=rgb.shape[1], height=rgb.shape[0],
                    run_id=self.run_id,
                    processing_ms=round(elapsed * 1000, 2),
                    model="yolo11n-seg (official v8.3.0 weights)",
                    source="test-image" if self.image else "camera",
                    measured_at=datetime.now(timezone.utc).isoformat(),
                )
                with self.lock:
                    if self.stop_event.is_set():
                        break
                    # Only the newest completed frame is retained; no accumulating frame queue.
                    self.frame = {"metadata": metadata, "images": images}
                    self.last_time = time.monotonic()
                    self.status = "running"
                    if self.auto_collect and any(person["ready"] for person in people):
                        self.queue.append_frame(metadata)
                self.stop_event.wait(max(0, 1 / self.fps - elapsed))
        except Exception as exc:
            with self.lock:
                self.error = f"{type(exc).__name__}: {exc}"
                self.status = "error"
                self.frame = None
        finally:
            if camera is not None:
                camera.release()
            if model:
                model.close()
            with self.lock:
                if self.status != "error":
                    self.status = "stopped"
                self.frame = None


def handler_for(experiment):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass

        def allowed(self):
            expected = f"127.0.0.1:{self.server.server_port}"
            origin = self.headers.get("Origin")
            return self.headers.get("Host") == expected and origin in (None, f"http://{expected}")

        def send(self, code, body, content_type="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if not self.allowed():
                return self.send(403, {"error": "Only same-origin loopback access is allowed."})
            path = urlsplit(self.path).path
            if path in ("/", "/output"):
                return self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path in ("/api/frame", "/api/state"):
                return self.send(200, experiment.snapshot(include_images=path == "/api/frame"))
            if path == "/api/queue":
                try:
                    return self.send(200, experiment.queue.snapshot())
                except sqlite3.Error as exc:
                    return self.send(500, {"error": f"Observation storage error: {exc}"})
            if path == "/health":
                state = experiment.snapshot()
                return self.send(200, {"service": "td_RGB_GLYPHS", "camera_status": state["status"]})
            return self.send(404, {"error": "Not found."})

        def do_POST(self):
            if not self.allowed() or self.headers.get("Content-Type") != "application/json":
                return self.send(403, {"error": "Same-origin application/json requests only."})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError("Request must be 1-1024 bytes.")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                path = urlsplit(self.path).path
                if path == "/api/start":
                    experiment.start()
                elif path == "/api/stop":
                    experiment.stop()
                elif path == "/api/threshold":
                    value = data.get("value")
                    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0.05 <= value <= 0.95:
                        raise ValueError("Threshold must be between 0.05 and 0.95.")
                    with experiment.lock:
                        experiment.threshold = value
                elif path == "/api/capacity":
                    experiment.queue.resize(data.get("value"))
                    return self.send(200, experiment.queue.snapshot())
                elif path == "/api/auto":
                    if not isinstance(data.get("value"), bool):
                        raise ValueError("Expected a boolean auto-collect value.")
                    with experiment.lock:
                        experiment.auto_collect = data["value"]
                else:
                    return self.send(404, {"error": "Not found."})
                self.send(200, experiment.snapshot())
            except (ValueError, TypeError, UnicodeDecodeError) as exc:
                self.send(400, {"error": str(exc)})
            except (OSError, sqlite3.Error) as exc:
                self.send(500, {"error": f"Storage or device error: {exc}"})

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--fps", type=int, default=5)
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    parser.add_argument("--image-size", type=int, choices=(320, 480, 640), default=320)
    parser.add_argument("--image", type=Path, help="Use a test still image instead of a camera; never presented as live.")
    parser.add_argument("--queue-path", type=Path, help="Optional separate observation database for testing.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 160 <= args.width <= 1280 or not 1 <= args.fps <= 30 or args.camera < 0:
        parser.error("Use port 1-65535, width 160-1280, fps 1-30, and a non-negative camera index.")
    cv2.setNumThreads(1)
    queue_path = args.queue_path or (ROOT / ".runtime" / "test_observations.sqlite3" if args.image else None)
    experiment = Experiment(args.camera, args.width, args.fps, args.image, args.device, args.image_size, queue_path)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(experiment))
    except OSError as exc:
        parser.exit(1, f"Could not bind port {args.port}: {exc}. Select another --port.\n")
    def terminate(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    server.service_actions = experiment.start_pending
    print(f"Open http://127.0.0.1:{args.port} (camera starts only when requested)", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        experiment.stop()
        if experiment.thread:
            experiment.thread.join(timeout=3)
        server.server_close()


if __name__ == "__main__":
    main()
