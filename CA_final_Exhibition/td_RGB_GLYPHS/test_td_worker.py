"""Protocol checks without loading a model or opening a camera."""
import base64
import json
import unittest
import tempfile
from pathlib import Path

import numpy as np

import td_worker
from td_worker import decode_frame, encode_people
import segmentation
import observations


class TDWorkerTests(unittest.TestCase):
    def test_dominant_color_is_largest_group_not_brightest_or_background(self):
        rgb = np.full((20, 20, 3), [0, 255, 0], np.uint8)
        mask = np.zeros((20, 20), bool)
        mask[:10] = True
        rgb[:7] = [30, 30, 30]
        rgb[7:10] = [240, 0, 0]
        result = segmentation.representative_color(rgb, mask, clusters=3)
        np.testing.assert_allclose(result['representative_rgb'], np.full(3, 30/255))
        self.assertAlmostEqual(result['dominant_fraction'], .7)
        rgb[:10] = 0
        np.testing.assert_array_equal(segmentation.representative_color(rgb, mask)['representative_rgb'], [0,0,0])

    def test_observation_freezes_and_queue_stops_without_stopping_people(self):
        with tempfile.TemporaryDirectory() as d:
            q = observations.ObservationQueue(Path(d)/'observations.sqlite3', capacity=1)
            collector = observations.RepresentativeCollector(q)
            def frame(color, track=1):
                return {'frame_id':'run:1','people':[{'track_id':track, 'rgb':[.3,.3,.3],
                    'representative_rgb':color, 'dominant_fraction':.7, 'present':True,
                    'coverage':.2,'pixels':100,'box':[0,0,10,10], 'score':.9,
                    'color_space':'TD RGB /255'}]}
            for t in (0,.25,.5,.75):
                r = collector.observe(frame([.8,.1,.1]), t, 'run')
                self.assertFalse(r['people'][0]['confirmed'])
            r = collector.observe(frame([.8,.1,.1]), 1.01, 'run')
            self.assertTrue(r['people'][0]['confirmed'])
            self.assertEqual(r['queue']['count'],1)
            before = q.snapshot()['items']
            r = collector.observe(frame([0,0,1]),1.25,'run')
            np.testing.assert_allclose(r['people'][0]['display_rgb'],[.8,.1,.1])
            self.assertGreaterEqual(r['people'][0]['stable_seconds'],1)
            for t in (2,2.25,2.5,2.75,3.01):
                r = collector.observe(frame([0,0,1],track=2),t,'run')
            self.assertTrue(r['people'][0]['confirmed'])
            self.assertFalse(r['people'][0]['saved'])
            self.assertTrue(r['collection_full'])
            self.assertEqual(q.snapshot()['items'],before)
            self.assertIn('dominant', before[0]['rgb_method'])
            self.assertEqual(observations.ObservationQueue(q.path).snapshot()['items'],before)

    def test_disappearance_and_color_changes_restart_observation(self):
        with tempfile.TemporaryDirectory() as d:
            c = observations.RepresentativeCollector(observations.ObservationQueue(Path(d)/'q.db'))
            def frame(color):
                return {'frame_id':'run:1','people':[{'track_id':1,'present':True,
                         'representative_rgb':color,'rgb':color}]}
            c.observe(frame([1,0,0]),0,'run',collect=False)
            c.observe(frame([1,0,0]),.7,'run',collect=False)
            r = c.observe(frame([0,0,1]),1.1,'run',collect=False)
            self.assertFalse(r['people'][0]['confirmed'])
            c.observe({'frame_id':'run:2','people':[]},1.2,'run',collect=False)
            r = c.observe(frame([0,0,1]),2,'run',collect=False)
            self.assertEqual(r['people'][0]['stable_seconds'],0)

    def packet(self, rgb):
        return json.dumps({"frame_id": "test:7", "width": rgb.shape[1],
                           "height": rgb.shape[0], "confidence": 0.45,
                           "rgb": base64.b64encode(rgb.tobytes()).decode()}).encode()

    def test_frame_and_independent_masks_preserve_black_pixels(self):
        rgb = np.full((4, 6, 3), 255, np.uint8)
        rgb[:, :2] = [255, 0, 0]
        rgb[0, 0] = [0, 0, 0]
        rgb[:, 4:] = [0, 0, 255]
        frame_id, decoded, confidence = decode_frame(self.packet(rgb))
        np.testing.assert_array_equal(decoded, rgb)
        self.assertEqual(frame_id, "test:7")
        masks = [np.zeros((4, 6)), np.zeros((4, 6))]
        masks[0][:, :2] = 1
        masks[1][:, 4:] = 1
        detections = [{"mask": m, "track_id": i + 10, "score": 0.9,
                       "box": [0, 0, 2, 4]} for i, m in enumerate(masks)]
        result = encode_people(frame_id, decoded, detections)
        self.assertEqual(result["frame_id"], frame_id)
        self.assertEqual([p["track_id"] for p in result["people"]], [10, 11])
        np.testing.assert_allclose(result["people"][0]["rgb"], [7/8, 0, 0])
        np.testing.assert_allclose(result["people"][1]["rgb"], [0, 0, 1])
        for person, mask in zip(result["people"], masks):
            bits = np.unpackbits(np.frombuffer(base64.b64decode(person["mask"]), np.uint8))
            np.testing.assert_array_equal(bits[:24].reshape(4, 6), mask)
        self.assertEqual(encode_people(frame_id, decoded, [])["people"], [])

    def test_bad_packet_rejected_before_model(self):
        packet = json.loads(self.packet(np.zeros((4, 6, 3), np.uint8)))
        for key, value in [("width", 100000), ("height", True),
                           ("rgb", "bad"), ("confidence", float("nan")),
                           ("frame_id", "")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                decode_frame(json.dumps({**packet, key: value}).encode())

    def test_collection_settings_reject_invalid_values(self):
        for key, value in [('capacity',0),('capacity',True),('seconds',float('nan')),
                           ('tolerance',-1),('clusters',9),('collect','yes')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                td_worker.decode_options({key:value})


if __name__ == "__main__":
    unittest.main()
