import base64
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np

from core import Collector, Store, measure


def detection(track, position=0, color=None, confidence=.9):
    if color is None:
        color = (track, 64, 170)
    rgb = np.full((4, 4, 3), color, dtype=np.uint8)
    return dict(track_id=track, box=[position, 0, position+4, 4], score=confidence,
                **measure(rgb, np.ones((4, 4), dtype=bool)))


class CrowdTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name)/'crowd.sqlite3', capacity=12)
        self.collector = Collector(self.store, 'crowd', summary=True)

    def observe(self, people, tick, collect=True):
        return self.collector.observe(people, tick / 2, str(tick), collect=collect, seconds=3.5)

    def test_admit_in_first_detection_order_and_release_each_slot_once(self):
        order = [7, 2, 11, 9, 1, 12, 3, 10, 4, 8, 6, 5]
        for tick in range(24):
            visible = order if tick % 2 == 0 else order[::-1]
            people = [detection(track, i*5) for i, track in enumerate(visible)]
            frame = self.observe(people, tick)
            self.assertEqual(len(frame['people']), 4)
            self.assertEqual([p['slot'] for p in frame['people']], [1, 2, 3, 4])
            if tick == 0:
                self.assertEqual([p['track_id'] for p in frame['people']], order[:4])
            self.assertLessEqual(sum(p['state']=='observing' for p in frame['people']), 4)
        items = self.store.snapshot()['items']
        self.assertEqual([r['track_id'] for r in items], order)
        self.assertTrue(all(r['samples']==8 and r['stable_seconds']==3.5 for r in items))
        self.assertTrue(all(r['rgb_u8']==[r['track_id'],64,170] for r in items))
        again = self.observe(people, 24)
        self.assertTrue(again['collection_full'])
        self.assertEqual(again['queue']['count'], 12)

    def test_last_free_place_goes_to_the_earliest_eligible_visit(self):
        self.store.capacity = 1
        first, second = detection(32, 10), detection(11, 0)
        self.observe([first], -1, collect=False)
        for tick in range(8):
            self.observe([second, first], tick)
        row, = self.store.snapshot()['items']
        self.assertEqual(row['track_id'], 32)
        for tick in range(8, 11):
            self.assertEqual(self.observe([second, first], tick)['queue']['count'], 1)
        event = row['observation_id']
        self.assertTrue(self.store.transition(event, 'queued', 'displaying'))
        self.assertTrue(self.store.transition(event, 'displaying', 'print_ready'))
        self.assertTrue(self.store.transition(event, 'print_ready', 'archived_preview'))
        for tick in range(11, 18):
            self.assertEqual(self.observe([first, second], tick)['queue']['count'], 1)
        self.assertEqual(self.observe([first, second], 18)['queue']['count'], 2)

    def test_duplicate_mask_for_one_track_contributes_one_sample_per_frame(self):
        weak = detection(9, 0, (210,0,0), .5)
        strong = detection(9, 2, (0,255,0), .9)
        for tick in range(8):
            frame = self.observe([weak,strong] if tick%2 else [strong,weak], tick)
        row, = self.store.snapshot()['items']
        self.assertEqual((row['samples'],row['pixels'],row['rgb_u8']), (8,128,[0,255,0]))
        self.assertEqual(len(frame['people']),1)

    def test_worker_measures_one_mask_per_track_and_preserves_depth_foreground(self):
        import worker
        rgb = np.zeros((20, 20, 3), dtype=np.uint8)
        rgb[:, 5:10] = [0, 255, 0]

        def mask(track, left, right, score):
            values = np.zeros((20, 20), dtype=bool)
            values[:, left:right] = True
            return dict(track_id=track, box=[left, 0, right, 20], score=score, mask=values)

        weak = mask(9, 0, 5, .5)
        strong = mask(9, 5, 10, .9)
        second = mask(2, 10, 15, .9)
        untracked = mask(None, 15, 19, .9)
        tiny = mask(9, 19, 20, .99)
        tiny['mask'][1:] = False
        with patch.object(worker, 'measure', wraps=measure) as measured:
            people, foreground = worker.measure_detections(rgb, [weak, second, untracked, strong, tiny])
        self.assertEqual(measured.call_count, 2)
        self.assertEqual([p['track_id'] for p in people], [9, 2])
        self.assertEqual(people[0]['channel_sums'], [0, 100*255, 0])
        self.assertEqual(people[0]['box'], strong['box'])
        self.assertTrue(foreground[:, :19].all())
        self.assertFalse(foreground[:, 19].any())

    def test_detached_specks_excluded_from_depth_and_rgb_but_thin_limbs_survive(self):
        from worker import measure_detections
        person = np.zeros((100, 100), dtype=bool)
        person[20:70, 20:60] = True
        person[35, 2:20] = True
        person[72:76, 61:65] = True
        noisy = person.copy()
        noisy[0:3, 0:3] = True
        noisy[99, 99] = True
        rgb = np.full((100, 100, 3), 255, dtype=np.uint8)
        rgb[person] = [0, 19, 37]
        detection = dict(track_id=1, box=[0, 0, 100, 100], score=.9, mask=noisy)
        people, foreground = measure_detections(rgb, [detection])
        self.assertTrue(noisy[0,0])
        np.testing.assert_array_equal(foreground, person)
        saved = np.unpackbits(np.frombuffer(base64.b64decode(people[0]['mask']), dtype=np.uint8))
        np.testing.assert_array_equal(saved.reshape(person.shape), person)
        self.assertEqual(people[0]['channel_sums'], [int(person.sum())*v for v in (0, 19, 37)])

    def test_duplicate_confidence_tie_keeps_the_first_detection(self):
        first = detection(7, 0, (10, 20, 30))
        other = detection(7, 5, (190, 180, 170))
        frame = self.observe([first, other], 0)
        person, = frame['people']
        self.assertEqual(person['box'], first['box'])
        self.assertEqual(person['samples'], 1)

    def test_worker_limits_pixel_work_without_changing_slots_or_saved_glyphs(self):
        import worker
        reference = Collector(Store(self.store.path.with_name('reference.db')), 'crowd', summary=True)
        rgb = np.random.default_rng(23).integers(0, 256, (10, 48, 3), dtype=np.uint8)
        tracks = []
        for i in range(12):
            mask = np.zeros(rgb.shape[:2], np.float32)
            mask[:, i*4:i*4+4] = 1
            tracks.append(dict(track_id=i, box=[i*4, 0, i*4+4, 10], score=.9, mask=mask))
        for tick in range(56):
            now = tick / 2
            frame = tracks[::-1] if tick % 2 else tracks[:]
            if tick in (4, 34, 35, 36, 37, 38):
                frame = [p for p in frame if p['track_id'] != 0]
            frame = [dict(p, box=[48-p['box'][2],0,48-p['box'][0],10]) for p in frame] if tick % 3 else frame
            frame.append(dict(tracks[-1], track_id=1, score=.2))
            full, foreground = worker.measure_detections(rgb, frame)
            expected = reference.observe(full, now, str(tick), seconds=4.5)
            with patch.object(worker, 'measure', wraps=measure) as measured:
                people, actual_foreground = worker.measure_detections(
                    rgb, frame, lambda visible: self.collector.frame_slots(visible, now)[1])
            self.assertEqual(measured.call_count, len(expected['people']))
            self.assertLessEqual(measured.call_count, 4)
            np.testing.assert_array_equal(actual_foreground, foreground)
            actual = self.collector.observe(people, now, str(tick), seconds=4.5)
            self.assertEqual(actual['people'], expected['people'])
            self.assertEqual(actual['collection_full'], expected['collection_full'])
        rows = self.store.snapshot()['items']
        baseline = reference.store.snapshot()['items']
        self.assertEqual(len(rows), 12)
        self.assertEqual([{k:v for k,v in row.items() if k != 'captured_at'} for row in rows],
                         [{k:v for k,v in row.items() if k != 'captured_at'} for row in baseline])

    def test_occlusion_resets_unconfirmed_measurement_but_preserves_confirmed_visit(self):
        visitor, other = detection(18), detection(12, 5)
        for tick in range(7):
            self.observe([visitor,other],tick)
        self.observe([other],7)
        for tick in range(8,15):
            self.assertEqual(self.observe([visitor,other],tick)['queue']['count'],1)
        self.assertEqual(self.observe([visitor],15)['queue']['count'],2)
        self.observe([other,visitor],16)
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*),count(DISTINCT id) FROM events').fetchone(),(2,2))

    def test_capacity_change_between_count_and_save_returns_queue_full(self):
        self.store.capacity=1
        p=detection(1); outsider=dict(detection(2),observation_id='external')
        for tick in range(7):
            self.observe([p],tick)
        accept=self.store.accept
        def take_final_place(obs,depth_grid=None):
            self.assertTrue(accept(outsider))
            return accept(obs,depth_grid)
        with patch.object(self.store,'accept',side_effect=take_final_place):
            result=self.observe([p],7)
        self.assertEqual(result['queue']['pending'],1)
        self.assertTrue(result['collection_full'])
        self.assertEqual(result['people'][0]['state'],'queue_full')
        self.assertFalse(result['people'][0]['confirmed'])

    def test_camera_depth_rejects_distant_and_occluded_people_before_rgb_measurement(self):
        from worker import prepare_masks, mark_near_people, measure_tracks
        from core import detections_by_track
        rgb = np.zeros((180, 320, 3), np.uint8)
        depths = np.full((180, 320), 4, np.uint8)
        depths[:, 210:] = 25
        def person(track, x, y, w, h):
            mask = np.zeros(depths.shape, bool)
            mask[y:y+h, x:x+w] = True
            return dict(track_id=track, box=[x,y,x+w,y+h], score=.95, mask=mask)
        detections = [person(i, i*35, 20, 30, 100) for i in range(5)]
        detections += [person(5, 210, 35, 40, 95), person(6, 270, 100, 30, 30),
                       person(7, 220, 45, 25, 65)]
        valid, foreground = prepare_masks(rgb.shape[:2], detections)
        tracked = detections_by_track(valid)
        mark_near_people(tracked, valid, depths, rgb.shape[:2], {}, 0)
        people = measure_tracks(rgb, tracked, lambda v:self.collector.frame_slots(v,0)[1])
        self.assertEqual([p['track_id'] for p in people if 'r_hist' in p], [5])
        self.assertEqual(len(tracked), 8)
        self.assertTrue(foreground[60, 10])
        for tick in range(10):
            response = self.collector.observe(people,tick/2,str(tick),seconds=4.5)
            self.assertEqual(json.loads(json.dumps(response,allow_nan=False))['people'][0]['in_range'], True)
        self.assertEqual([r['track_id'] for r in self.store.snapshot()['items']], [5])

    def test_leaving_near_zone_restarts_timer_but_saved_visit_is_not_duplicated(self):
        near = dict(detection(1), in_range=True)
        far = dict(track_id=1, box=near['box'], score=near['score'], in_range=False)
        for tick in range(6):
            self.observe([near],tick)
        self.assertEqual(self.observe([far],6)['people'], [])
        for tick in range(7,14):
            self.assertEqual(self.observe([near],tick)['queue']['count'], 0)
        self.assertEqual(self.observe([near],14)['queue']['count'], 1)
        for tick in range(15,24):
            self.assertEqual(self.observe([far],tick)['people'], [])
        for tick in range(24,34):
            self.assertEqual(self.observe([near],tick)['queue']['count'], 1)

    def test_near_depth_hold_applies_only_to_a_recent_visitor_already_in_range(self):
        from worker import mark_near_people
        shape = (180, 320)
        mask = np.zeros(shape, bool)
        mask[50:130, 50:80] = True
        p = dict(track_id=2, box=[50,50,80,130], mask=mask)
        for level, visits, expected in (
            (10, {}, False), (11, {}, True),
            (9, {2:dict(in_range=True,last=9.9)}, True),
            (8, {2:dict(in_range=True,last=9.9)}, False),
            (10, {2:dict(in_range=False,last=9.9)}, False),
            (10, {2:dict(in_range=True,last=1)}, False),
        ):
            with self.subTest(level=level, visits=visits):
                levels = np.full(shape, level, np.uint8)
                mark_near_people({2:p}, [p], levels, shape, visits, 10)
                self.assertEqual(p['in_range'], expected)
