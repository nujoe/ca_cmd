import hashlib
import json
from pathlib import Path
import unittest
import numpy as np
import rgb_ca as ca

class SeedLibraryTests(unittest.TestCase):
    def test_all_1024_bins_use_exact_saved_arrays(self):
        folder=Path(ca.__file__).resolve().parent.parent/'td-mcp/generated/glyph_library_1024'
        seeds=json.loads((folder/'seeds.json').read_text())
        items=json.loads((folder/'manifest.json').read_text())['items']
        for i in range(1024):
            glyph=ca.build_glyph({'observation_id':'test','rgb':[(i+.5)/1024,0,0]},17,1)
            self.assertEqual(glyph.get('library_index'),i)
            self.assertEqual(glyph['seed_id'],items[i]['seed_id'])
            np.testing.assert_array_equal(glyph['states'][0],seeds[i])
        self.assertEqual(len({hashlib.sha256(np.asarray(x,np.uint8).tobytes()).digest() for x in seeds}),1024)

    def test_endpoints_sequence_independence_and_original_rgb(self):
        a=ca.map_rgb([224/255,.5,.5],0)
        b=ca.map_rgb([224/255,.5,.5],999)
        self.assertEqual(a.get('library_index'),899)
        self.assertEqual(a['seed_id'],b['seed_id'])
        self.assertEqual(a['rgb'][0],224/255)
        self.assertEqual(ca.map_rgb([0,0,0],0).get('library_index'),0)
        self.assertEqual(ca.map_rgb([1,1,1],0).get('library_index'),1023)
        self.assertNotEqual(a['mapping_version'],'rgb-ca-1')

    def test_gb_bins_are_independent_of_seed(self):
        for i in range(4):
            g=ca.map_rgb([.5,(i+.5)/4,0],0)
            b=ca.map_rgb([.5,0,(i+.5)/4],0)
            self.assertEqual(g['birth'],list(ca.BIRTH[i]))
            self.assertEqual(b['survival'],list(ca.SURVIVAL[i]))
            self.assertEqual(g['seed_id'],b['seed_id'])
