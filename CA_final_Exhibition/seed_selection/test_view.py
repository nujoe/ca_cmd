import unittest
import numpy as np
import view

class SeedViewTests(unittest.TestCase):
    def test_selected_pixels_are_exact_and_input_is_immutable(self):
        self.assertTrue(callable(getattr(view,'render',None)))
        seeds=np.zeros((1024,36,36),np.uint8)
        seeds[899,3:29:2,4:31:3]=1
        original=seeds.copy()
        image=view.render(seeds,899)
        expected=np.repeat(np.repeat(255-seeds[899]*255,6,0),6,1)
        np.testing.assert_array_equal(image[336:552,744:960,0],expected)
        np.testing.assert_array_equal(seeds,original)
        self.assertEqual(image.shape,(720,1280,4))
        self.assertTrue(np.all(image[330:336,738:966,:3]==255))

    def test_no_border_and_legacy_seed_is_preserved(self):
        self.assertTrue(callable(getattr(view,'render',None)))
        seeds=np.zeros((1024,36,36),np.uint8)
        a=view.render(seeds,0,confirmed=False)
        self.assertTrue(np.all(a[330:336,738:966,:3]==255))
        legacy=np.eye(36,dtype=np.uint8)
        b=view.render(seeds,None,selected_seed=legacy)
        expected=np.repeat(np.repeat(255-legacy*255,6,0),6,1)
        np.testing.assert_array_equal(b[336:552,744:960,0],expected)
        with self.assertRaises(ValueError):view.render(seeds,1024)

class FullHeightAtlasTests(unittest.TestCase):
    def test_atlas_reaches_top_and_bottom_with_larger_tiles(self):
        seeds=np.ones((1024,36,36),np.uint8)
        image=view.render(seeds,1000,confirmed=False)
        self.assertTrue(np.all(image[9:29,9:29,:3]==0))
        self.assertTrue(np.all(image[691:711,9:29,:3]==0))

class RuleDiagramTests(unittest.TestCase):
    def test_active_neighbor_counts_have_dark_marks(self):
        seeds=np.zeros((1024,36,36),np.uint8)
        image=view.render(seeds,0,birth=[3,6],survival=[2,3])
        self.assertEqual(int(image[450,1018+3*18,0]),0)
        self.assertEqual(int(image[450,1018+4*18,0]),210)
        self.assertEqual(int(image[540,1018+2*18,0]),0)
        self.assertEqual(int(image[540,1018+6*18,0]),210)
