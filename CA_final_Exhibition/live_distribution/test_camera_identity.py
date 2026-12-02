import base64
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np

from camera_identity import portrait_levels
from core import Collector, Store
from worker import individual_depth, measure_detections


def crowd_frame():
    masks = np.zeros((3,360,640), dtype=bool)
    masks[0,40:260,80:260] = True
    masks[1,60:290,210:410] = True
    masks[2,90:160,110:140] = True  # No tracking ID; still exclude its pixels.
    detections = [dict(mask=m, track_id=tid, box=box, score=.95) for m,tid,box in
                  zip(masks,(42,7,None),([80,40,260,260],[210,60,410,290],[110,90,140,160]))]
    rgb = np.zeros((360,640,3),np.uint8)
    rgb[masks[0]] = (12,45,210)
    rgb[masks[1]] = (190,150,80)
    people, _ = measure_detections(rgb,detections)
    depth = np.zeros((180,320),np.uint8)
    depth[masks[0,::2,::2]] = 7
    depth[masks[1,::2,::2]] = 23
    depth[masks[2,::2,::2]] = 31
    grid = base64.b64encode(depth.tobytes()).decode()
    return detections, people, grid


class CameraIdentityTests(unittest.TestCase):
    def test_each_glyph_reads_only_its_own_depth(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'events.db'
            store = Store(path)
            collector = Collector(store,'synthetic')
            detections, people, grid = crowd_frame()
            def portrait(p):
                return individual_depth(grid,p,detections,(360,640))
            for tick in range(10):
                packet = collector.observe(people if tick%2==0 else people[::-1], tick*.5,
                                           str(tick), seconds=4.5, depth_grid=grid, individual_depth=portrait)
                if tick < 9:
                    self.assertFalse(any(p['state'] == 'confirmed' for p in packet['people']))
            self.assertEqual(len(packet['people']),2)
            uri = path.as_uri()+'?mode=ro'
            for p in packet['people']:
                ident = p['observation_id']
                d = 7 if p['track_id']==42 else 23
                actual = portrait_levels(uri,ident)
                self.assertEqual(set(np.unique(actual)),{0,d})
                x = 90 if d==7 else 350
                self.assertEqual(actual[30,(639-x)//4],d)
                self.assertEqual(actual[30,(639-240)//4],0)
                self.assertEqual(actual[30,(639-120)//4],0)
            # Historical rows without provenance must not show the old group image.
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("UPDATE events SET payload=json_remove(payload,'$.depth_thumbnail_scope')")
            self.assertIsNone(portrait_levels(uri,packet['people'][0]['observation_id']))
