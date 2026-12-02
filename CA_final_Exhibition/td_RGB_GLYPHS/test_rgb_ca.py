import tempfile
import unittest
from pathlib import Path
import numpy as np

import rgb_ca as ca


class RGBGlyphTests(unittest.TestCase):
    def test_mapping_and_seed_are_reproducible_and_channels_are_separate(self):
        a = ca.map_rgb([.1,.1,.1], 4)
        self.assertEqual(a, ca.map_rgb([.1,.1,.1],4))
        self.assertEqual(a['library_index'],102)
        self.assertEqual(a['seed_id'],ca.seed_library()[1][102]['seed_id'])
        self.assertEqual(a['seed_id'],ca.map_rgb([.1,.1,.1],5)['seed_id'])
        for channel, key in [(1,'birth'),(2,'survival')]:
            rgb=[.1,.1,.1]; rgb[channel]=.9
            b=ca.map_rgb(rgb,4)
            self.assertEqual(a['seed_id'],b['seed_id'])
            self.assertNotEqual(a[key],b[key])
        for rgb in [[float('nan'),0,0],[2,0,0],[0,0]]:
            with self.assertRaises(ValueError): ca.map_rgb(rgb,0)

    def test_evolution_is_real_and_does_not_mutate_seed(self):
        seed=np.zeros((36,36),np.uint8); seed[17,16:19]=1
        original=seed.copy()
        result=ca.step(seed,[3],[2,3])
        expected=np.zeros_like(seed); expected[16:19,17]=1
        np.testing.assert_array_equal(result,expected)
        np.testing.assert_array_equal(seed,original)
        glyph=ca.build_glyph({'observation_id':'test','rgb':[.4,.6,.8]},3,5)
        self.assertEqual(len(glyph['states']),6)
        self.assertGreater(len({s.tobytes() for s in glyph['states']}),1)
        for before,after in zip(glyph['states'],glyph['states'][1:]):
            np.testing.assert_array_equal(ca.step(before,glyph['birth'],glyph['survival']),after)
        self.assertEqual([ca.generation_at(t,5,5) for t in [0,.9,2,4.9,5]], [0,1,2,5,5])

    def test_archive_is_immutable_ordered_persistent_and_separate_from_source(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'glyphs.sqlite3'
            a=ca.build_glyph({'observation_id':'a','rgb':[.2,.3,.4]},0,5)
            b=ca.build_glyph({'observation_id':'b','rgb':[.8,.7,.6]},1,5)
            self.assertEqual(ca.completed(db),[])
            ca.save_completed(db,a)
            first=ca.completed(db)[0]
            a['states'][-1][:]=0
            ca.save_completed(db,a)
            self.assertEqual(ca.completed(db)[0],first)
            ca.save_completed(db,b)
            rows=ca.completed(db)
            self.assertEqual([r['observation_id'] for r in rows],['a','b'])
            atlas=ca.archive_grid(rows)
            np.testing.assert_array_equal(atlas[:36,:36],1-np.asarray(first['final_grid']))
            self.assertTrue(np.all(atlas[36:]==1))
            self.assertTrue(np.all(atlas[:36,72:]==1))


if __name__=='__main__': unittest.main()
