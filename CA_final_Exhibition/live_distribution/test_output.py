import unittest,tempfile,json
from pathlib import Path
import numpy as np
from core import generate,signature,Store,Collector,measure
from print_preview import FORM_ROW_LEFT,render,render_form_row
class OutputTests(unittest.TestCase):
 def test_paper_rgb_channels_share_scale_and_use_the_measured_bins(self):
  h=np.zeros((3,256),dtype=int)
  h[0,0:2]=[4,8];h[1,128]=6;h[2,255]=3
  r=generate(h[0].tolist(),128,255)
  r.update({c+'_hist':v.tolist() for c,v in zip('rgb',h)},rgb_u8=[1,128,255])
  pixels=np.asarray(render_form_row(r,4,1512))[:,FORM_ROW_LEFT:]
  for row,(x,height) in enumerate([(22,42),(228,21),(430,10)]):
   y=76+(row+1)*51-5-height
   self.assertTrue((pixels[y:y+2,x:x+2]==0).all())
   self.assertEqual(np.count_nonzero(pixels[76+row*51:76+(row+1)*51,22:432]==0),4)
  del r['g_hist']
  legacy=np.asarray(render_form_row(r,4,1512))[:,FORM_ROW_LEFT:]
  self.assertTrue((legacy[127:178,22:80]==0).any())
  self.assertTrue((legacy[127:178,80:432]==255).all())
 def test_print_and_replay_exact_cells(self):
  h=[0]*256;h[100]=100;g=generate(h,200,200)
  g.update(r_hist=h,rgb_u8=[100,200,200],observation_id='test:only',samples=5,pixels=100)
  img=np.asarray(render(g));a=img[65+4:65+288:8,670+4:670+288:8,0]<128
  b=img[65+4:65+288:8,1280+4:1280+288:8,0]<128
  self.assertTrue(np.array_equal(a,g['seed_grid']));self.assertTrue(np.array_equal(b,g['final_grid']))
  g['final_grid'][4][4]^=1
  with self.assertRaises(ValueError):render(g)
 def test_byte_boundaries_and_rule_families(self):
  h=[0]*256;h[0]=10
  for value,rule in [(0,'B3/S23'),(63,'B3/S23'),(64,'B36/S23'),(127,'B36/S23'),(128,'B3/S123'),(191,'B3/S123'),(192,'B36/S123'),(255,'B36/S123')]:
   a=generate(h,value,0);b=generate(h,value,255)
   self.assertEqual(a['rule'],rule);self.assertEqual(a['states'],b['states'][:3]);self.assertEqual(b['generations'],8)
 def test_candidate_four_and_invalid_tracks(self):
  with tempfile.TemporaryDirectory() as tmp:
   store=Store(Path(tmp)/'events.db');c=Collector(store,'test')
   m=measure(np.zeros((10,10,3),np.uint8),np.ones((10,10),bool))
   people=[dict(m,track_id=i,box=[i or 0,0,(i or 0)+10,10],score=.9) for i in [1,2,3,4,5,None]]
   for i in range(6):c.observe(people,i*.4,str(i))
   self.assertEqual(store.snapshot()['count'],4)
 def test_atomic_status_and_no_preview_release_by_default(self):
  with tempfile.TemporaryDirectory() as tmp:
   store=Store(Path(tmp)/'events.db',1)
   o=dict(observation_id='one',**measure(np.zeros((2,2,3),np.uint8),np.ones((2,2),bool)))
   self.assertTrue(store.accept(o));self.assertTrue(store.accept(o))
   self.assertFalse(store.accept(dict(o,observation_id='two')))
   with self.assertRaises(ValueError):store.transition('one','queued','archived_preview')
   self.assertTrue(store.transition('one','queued','displaying'));self.assertFalse(store.transition('one','queued','displaying'))
if __name__=='__main__':unittest.main()
