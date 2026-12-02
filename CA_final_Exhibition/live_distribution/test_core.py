import unittest,tempfile,json
from pathlib import Path
import numpy as np
try: import core
except ImportError: core=None
class PipelineTests(unittest.TestCase):
 def setUp(self):
  self.assertIsNotNone(core,'Live distribution pipeline is not implemented')
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.store=core.Store(Path(self.temp.name)/'events.sqlite3',capacity=2)
 def person(self,track=1,color=(0,64,255)):
  rgb=np.zeros((10,10,3),np.uint8);rgb[:]=color
  return dict(track_id=track,box=[0,0,10,10],score=.9,**core.measure(rgb,np.ones((10,10),bool)))
 def test_mask_only_and_black(self):
  d=core.measure(np.array([[[0,0,0],[128,64,255],[255,255,255]]],np.uint8),np.array([[True,True,False]]))
  self.assertEqual(d['r_hist'][0],1);self.assertEqual(d['r_hist'][128],1)
  self.assertEqual(d['channel_sums'],[128,64,255]);self.assertEqual(d['pixels'],2)
 def test_capture_window_freeze_and_reentry(self):
  c=core.Collector(self.store,'run')
  for i,t in enumerate([0,.4,.8,1.2,1.6]):c.observe([self.person()],t,str(i))
  self.assertEqual(self.store.snapshot()['count'],0)
  out=c.observe([self.person()],2.,'5');self.assertTrue(out['people'][0]['saved'])
  record=self.store.snapshot()['items'][0];self.assertEqual(sum(record['r_hist']),600)
  self.assertEqual(record['rgb_u8'],[0,64,255]);self.assertEqual(record['generations'],2)
  self.assertEqual(record['mapping_version'],core.OPEN_VERSION)
  c.observe([self.person(color=(255,0,0))],2.4,'6')
  self.assertEqual(self.store.snapshot()['items'][0],record)
  c.observe([],3.,'7');c.observe([self.person()],3.4,'8')
  self.assertEqual(self.store.snapshot()['count'],1)
 def test_loss_resets_and_duplicates_do_not_advance(self):
  c=core.Collector(self.store,'run')
  for i,t in enumerate([0,.4,.8]):c.observe([self.person()],t,str(i))
  c.observe([],1.2,'3');out=c.observe([self.person()],1.6,'4')
  self.assertEqual(out['people'][0]['samples'],1)
  c.observe([self.person()],1.6,'4');self.assertEqual(self.store.snapshot()['count'],0)
  for i,t in enumerate([2.,2.4,2.8,3.2,3.6],5):c.observe([self.person()],t,str(i))
  self.assertEqual(self.store.snapshot()['count'],1)
 def test_new_observation_uses_distributions_and_keeps_legacy_payload(self):
  a=np.full((2,2,3),127,np.uint8)
  flat=core.measure(a,np.ones((2,2),bool))
  a[0,:,1:]=0;a[1,:,1:]=254
  spread=core.measure(a,np.ones((2,2),bool))
  self.assertEqual(flat['channel_sums'],spread['channel_sums'])
  old={k:v for k,v in flat.items() if k not in ('g_hist','b_hist')}
  self.store.accept(dict(old,observation_id='old'))
  frozen=self.store.get('old')
  self.assertEqual(frozen['mapping_version'],core.VERSION)
  self.store.accept(dict(spread,observation_id='old'))
  self.assertEqual(self.store.get('old'),frozen)
  self.store.accept(dict(spread,observation_id='new'))
  new=self.store.get('new')
  self.assertEqual(new['mapping_version'],core.OPEN_VERSION)
  self.assertEqual(new['seed_grid'],frozen['seed_grid'])
  self.assertEqual(new['generations'],10)
  self.assertEqual(core.open_growth_rule(flat['g_hist'],flat['b_hist'])[2],2)
  self.assertEqual(new['states'][-1],new['final_grid'])
  self.assertEqual(new['stroke_from'],7)
  self.assertNotIn('stroke_from',frozen)
  for generation,(prev,nxt) in enumerate(zip(new['states'],new['states'][1:]),1):
   anchor=new['seed_grid'] if generation>=7 else None
   np.testing.assert_array_equal(core.step(prev,new['birth'],new['survival'],stroke_seed=anchor),nxt)
  self.assertEqual(new['signature'],core.signature(new['final_grid']))
 def test_only_a_live_seed_bridge_between_two_base_survivors_is_retained(self):
  for dy,dx in ((0,1),(1,0),(1,1),(1,-1)):
   with self.subTest(dy=dy,dx=dx):
    state=np.zeros((36,36),np.uint8)
    for offset in (-1,0,1):state[16+offset*dy,16+offset*dx]=1
    seed=state.copy()
    self.assertFalse(core.step(state,[],[1])[16,16])
    self.assertTrue(core.step(state,[],[1],stroke_seed=seed)[16,16])
    seed[16+dy,16+dx]=0
    self.assertFalse(core.step(state,[],[1],stroke_seed=seed)[16,16])
    seed=state.copy();state[16,16]=0
    self.assertFalse(core.step(state,[],[0],stroke_seed=seed)[16,16])
 def test_blue_highlights_and_body_choose_different_stops(self):
  green=np.zeros(256,dtype=int);green[64]=100
  for levels,counts,stop in [([15,20,90],[70,10,20],2),
                            ([13,26,40,80],[40,30,15,15],4),
                            ([15,35,90],[25,50,25],6)]:
   blue=np.zeros(256,dtype=int);blue[levels]=counts
   with self.subTest(stop=stop):
    self.assertEqual(core.open_growth_rule(green,blue),([3,5,8],[2,3],stop))
    self.assertEqual(core.open_growth_rule(green,blue*37),([3,5,8],[2,3],stop))
 def test_blue_distribution_can_reach_each_stop_from_two_through_ten(self):
  stops=[]
  for middle in range(6,220):
   blue=np.zeros(256,dtype=int)
   blue[[5,middle,220]]=[25,50,25]
   stops.append(core._blue_generations(blue))
  self.assertEqual(sorted(set(stops)),list(range(2,11)))
  self.assertEqual(stops,sorted(stops))
 def test_backpressure_and_archive(self):
  c=core.Collector(self.store,'run')
  for i,t in enumerate([0,.4,.8,1.2,1.6,2.]):c.observe([self.person(1),self.person(2),self.person(3)],t,str(i))
  self.assertEqual(self.store.snapshot()['count'],2)
  first=self.store.snapshot()['items'][0];self.store.transition(first['observation_id'],'queued','displaying')
  self.store.transition(first['observation_id'],'displaying','print_ready')
  self.assertEqual(self.store.snapshot()['pending'],2)
  self.store.transition(first['observation_id'],'print_ready','archived_preview')
  for i,t in enumerate([2.4,2.8,3.2,3.6,4.,4.4],6):c.observe([self.person(1),self.person(2),self.person(3)],t,str(i))
  self.assertEqual(self.store.snapshot()['count'],3);self.assertEqual(self.store.snapshot()['pending'],2)
  self.assertEqual(self.store.get(first['observation_id'])['signature'],first['signature'])
 def test_restart_and_empty_mask(self):
  c=core.Collector(self.store,'run')
  for i in range(6):c.observe([self.person()],i*.4,str(i))
  r=self.store.snapshot()['items'][0];self.store.transition(r['observation_id'],'queued','displaying')
  self.assertEqual(core.Store(self.store.path,2).get(r['observation_id'])['status'],'displaying')
  with self.assertRaises(ValueError):core.measure(np.zeros((2,2,3),np.uint8),np.zeros((2,2),bool))
 def test_cached_queue_sees_external_transitions_outside_recent_history(self):
  from contextlib import closing
  with closing(self.store.connect()) as db, db:
   for i in range(5):
    status='queued' if i==0 else 'archived_preview'
    db.execute('INSERT INTO events VALUES (?,?,?)',(str(i),json.dumps({'observation_id':str(i),'states':[0]}),status))
  key,view=self.store.snapshot_if_changed(None,2,summary=True)
  self.assertEqual([r['observation_id'] for r in view['items']],['0','3','4'])
  self.assertNotIn('states',view['items'][0])
  self.assertIsNone(self.store.snapshot_if_changed(key,2,summary=True)[1])
  other=core.Store(self.store.path)
  for before,after in [('queued','displaying'),('displaying','print_ready'),('print_ready','archived_preview')]:
   self.assertTrue(other.transition('0',before,after))
   key,view=self.store.snapshot_if_changed(key,2,summary=True)
   self.assertIsNotNone(view)
   self.assertEqual(view,self.store.snapshot(2,summary=True))
  self.assertEqual([r['observation_id'] for r in view['items']],['3','4'])
 def test_1024_exact_experiment_parity(self):
  fixture=Path(__file__).resolve().parents[1]/'experiments/center_seed_20261111/original_r/variable_gb/render-data.json'
  for row in json.loads(fixture.read_text(encoding='utf8'))['rows']:
   glyph=core.generate(row['h'],row['g'],row['b'])
   actual=[np.flatnonzero(np.array(a).ravel()).tolist() for a in glyph['states']]
   self.assertEqual(actual,row['states'],row['id'])

 def test_display_reuses_only_visible_frozen_payloads(self):
  from contextlib import closing
  def add(ident,status):
   with closing(self.store.connect()) as db,db:
    raw=json.dumps(dict(observation_id=ident,states=[[len(ident)]]))
    db.execute('INSERT INTO events VALUES (?,?,?)',(ident,raw,status))
  add('old','queued');add('later','archived_preview');add('recent','archived_preview')
  key,first=self.store.display_snapshot_if_changed(None,2)
  self.assertEqual(first,self.store.snapshot(2))
  same,unchanged=self.store.display_snapshot_if_changed(key,2)
  self.assertIs(same,key);self.assertIsNone(unchanged)
  self.store.transition('old','queued','displaying')
  add('new','queued')
  key,next_view=self.store.display_snapshot_if_changed(key,2)
  self.assertEqual(next_view,self.store.snapshot(2))
  self.assertEqual(set(key.payloads),{'old','recent','new'})
  self.assertIs(next_view['items'][0]['states'],first['items'][0]['states'])
  self.assertEqual(first['items'][0]['status'],'queued')
  self.assertEqual(next_view['items'][0]['status'],'displaying')
  for before,after in [('displaying','print_ready'),('print_ready','archived_preview')]:
   self.store.transition('old',before,after)
  key,view=self.store.display_snapshot_if_changed(key,2)
  self.assertEqual(view,self.store.snapshot(2))
  self.assertEqual(set(key.payloads),{'new','recent'})

 def test_display_reset_and_replaced_database_reusing_same_id(self):
  from contextlib import closing
  from operator_queue import reset_database
  from os import replace
  def add(store,value):
   with closing(store.connect()) as db,db:
    raw=json.dumps(dict(observation_id='same',states=[[value]]))
    db.execute("INSERT INTO events VALUES ('same',?,'archived_preview')",(raw,))
  add(self.store,1)
  key,view=self.store.display_snapshot_if_changed(None)
  for n in (2,3):
   reset_database(self.store.path,backup_path=self.store.path.with_name(f'pre-{n}.db'))
   add(self.store,n)
   key,view=self.store.display_snapshot_if_changed(key)
   self.assertEqual(view,self.store.snapshot())
   self.assertEqual(view['items'][0]['states'],[[n]])
  replacement=core.Store(self.store.path.with_name('replacement.db'),capacity=2)
  add(replacement,4)
  # Same starting schema and no epoch in either of these two files.
  other_key,_=replacement.display_snapshot_if_changed(None)
  third=core.Store(replacement.path.with_name('third.db'),capacity=2);add(third,5)
  replace(third.path,replacement.path)
  _,view=replacement.display_snapshot_if_changed(other_key)
  self.assertEqual(view['items'][0]['states'],[[5]])
  _,fresh=self.store.display_snapshot_if_changed(None)
  self.assertIsNot(fresh['items'][0]['states'],key.payloads['same']['states'])
if __name__=='__main__':unittest.main()
