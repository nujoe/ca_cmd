import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from app import Experiment
from observations import ObservationQueue
from segmentation import extract_person, png_bytes


def observation_frame(track_ids=(1,), frame_id="session:1"):
    return {
        "run_id": "session", "frame_id": frame_id, "measured_at": "2026-09-29T00:00:00Z",
        "model": "test", "source": "test-image",
        "people": [{"present": True, "ready": True, "track_id": track_id, "slot": slot,
                    "rgb": [0.2, 0.4, 0.6], "stable_rgb": [0.2, 0.4, 0.6],
                    "coverage": 0.2, "pixels": 2, "box": [0, 0, 2, 2],
                    "detection_confidence": 0.9, "stable_seconds": 1.2,
                    "color_space": "camera-encoded RGB / 255"}
                   for slot, track_id in enumerate(track_ids, 1)],
    }


class ExperimentTests(unittest.TestCase):
    def test_camera_open_waits_for_main_loop_and_pending_start_can_be_cancelled(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment(queue_path=Path(directory) / "queue.sqlite3")
            with patch("app.threading.Thread") as worker, patch("app.cv2.VideoCapture") as camera:
                experiment.start()
                worker.assert_not_called()
                camera.assert_not_called()
                experiment.stop()
                experiment.start_pending()
                camera.assert_not_called()
                experiment.start()
                experiment.start_pending()
                camera.assert_called_once_with(0, cv2.CAP_AVFOUNDATION)
                worker.return_value.start.assert_called_once()

    def test_rgb_excludes_background_and_preserves_black_clothing(self):
        rgb = np.array([[[255, 0, 0], [0, 0, 0]], [[0, 255, 0], [255, 255, 255]]], dtype=np.uint8)
        mask = np.array([[1., 1.], [0., 0.]])
        rgba, state = extract_person(rgb, mask)
        self.assertEqual(state["rgb"], [0.5, 0., 0.])
        np.testing.assert_array_equal(rgba[0, :, :3], rgb[0])
        np.testing.assert_array_equal(rgba[:, :, 3], [[255, 255], [0, 0]])
        decoded = cv2.imdecode(np.frombuffer(png_bytes(rgba), np.uint8), cv2.IMREAD_UNCHANGED)
        np.testing.assert_array_equal(decoded, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))

    def test_no_person_is_missing_data_not_black_rgb(self):
        rgb = np.zeros((4, 4, 3), np.uint8)
        _, state = extract_person(rgb, np.zeros((4, 4)))
        self.assertFalse(state["present"])
        self.assertIsNone(state["rgb"])
        with self.assertRaises(ValueError):
            extract_person(rgb, np.ones((2, 2)))
        with self.assertRaises(ValueError):
            extract_person(rgb, np.full((4, 4), np.nan))

    def test_instance_rgb_is_separate(self):
        rgb = np.array([[[255, 0, 0], [0, 0, 255]]], np.uint8)
        _, first = extract_person(rgb, np.array([[1., 0.]]))
        _, second = extract_person(rgb, np.array([[0., 1.]]))
        self.assertEqual(first["rgb"], [1., 0., 0.])
        self.assertEqual(second["rgb"], [0., 0., 1.])

    def test_queue_deduplicates_tracks_is_bounded_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queue.sqlite3"
            queue = ObservationQueue(path, capacity=2)
            self.assertEqual(queue.append_frame(observation_frame((1, 2, 3)))["added"], 2)
            changed = observation_frame((1, 2), "session:2")
            changed["people"][0]["stable_rgb"] = [1., 0., 0.]
            self.assertEqual(queue.append_frame(changed)["added"], 0)
            self.assertEqual(queue.snapshot()["items"][0]["rgb"], [0.2, 0.4, 0.6])
            self.assertEqual(queue.append_frame(observation_frame((3,)))["added"], 0)
            self.assertEqual(ObservationQueue(path).snapshot()["count"], 2)
            with self.assertRaises(ValueError):
                queue.resize(1)
            queue.resize(3)
            queue.append_frame(observation_frame((3,)))
            self.assertEqual([item["track_id"] for item in queue.snapshot()["items"]], [1, 2, 3])

    def test_unstable_detection_is_not_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            queue = ObservationQueue(Path(directory) / "queue.sqlite3")
            frame = observation_frame()
            frame["people"][0]["ready"] = False
            with self.assertRaises(ValueError):
                queue.append_frame(frame)
            self.assertEqual(queue.snapshot()["count"], 0)

    def test_stale_or_stopped_input_does_not_expose_live_rgb(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment(queue_path=Path(directory) / "queue.sqlite3")
            frame = observation_frame()
            experiment.status = "running"
            experiment.frame = {"metadata": frame, "images": {"person": b"test"}}
            experiment.last_time = time.monotonic() - 4
            state = experiment.snapshot(include_images=True)
            self.assertEqual(state["status"], "stale")
            self.assertEqual(state["people"], [])
            self.assertNotIn("images", state)
            experiment.last_time = time.monotonic()
            self.assertEqual(len(experiment.snapshot()["people"]), 1)
            experiment.stop()
            self.assertFalse(experiment.snapshot()["present"])


if __name__ == "__main__":
    unittest.main()
