"""Versioned, local mask-distribution pipeline. No camera or printer side effects."""
from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone
import importlib.util,sys,json,hashlib,sqlite3,math
import base64,zlib
from copy import deepcopy
from dataclasses import dataclass
import numpy as np

VERSION='original-r-distribution-g-growth-b-stop-1'
OPEN_VERSION='r-distribution-g-open36-b2to10-stroke-v5'
STROKE_FROM=7
OPEN_BIRTH=((3,), (3,7), (3,6), (3,6,7), (3,5), (3,5,8))
OPEN_SURVIVAL=((2,3), (2,3,7), (2,3,5), (1,2,3), (2,3,4), (1,2,3,6))
# Frozen open_blend calibration, 2026-11-28. The audience history is never
# consulted to choose a rule for a new observation.
G_BRIGHT_EDGES=(.15618992962943243,.19896398871507115,.23594839137040463,.2933365075297157,.3639462887864108)
G_CONTRAST_EDGES=(.15229203178394363,.24259918177628373,.35649438153551977,.49344431973039793,.6190476190476191)
# Fixed venue calibration, 2026-12-01. Use the same blue contrast score across
# nine stops. The eight edges are the 14/26/38/50/61/72/83/93 percentiles
# of 36 current-session histograms (90% weight) and 31 prior venue ones (10%).
B_STOP_EDGES=(.28995,.33541,.37645,.42038,.54339,.62415,.69955,.91272)
CHANNEL_CODES=np.arange(256)
VISIT_GRACE_SECONDS=2.
RULES=[([3],[2,3]),([3,6],[2,3]),([3],[1,2,3]),([3,6],[1,2,3])]
ENGINE=Path(__file__).resolve().parent/'seed_engine'
sys.path.insert(0,str(ENGINE))
from engine import seed_from_histogram,BASE_NAMES

def detections_by_track(people):
 # Replacing a value keeps the track's first position in this frame.
 selected={}
 for person in people:
  track=person.get('track_id')
  if track is None:continue
  if track not in selected or person['score']>selected[track]['score']:
   selected[track]=person
 return selected

def measure(rgb,mask):
 if rgb.dtype!=np.uint8 or rgb.ndim!=3 or rgb.shape[2]!=3 or mask.shape!=rgb.shape[:2]:raise ValueError('RGB/mask mismatch')
 if not np.isfinite(mask).all():raise ValueError('Invalid mask')
 pixels=rgb[mask.astype(bool)]
 if not len(pixels):raise ValueError('Empty person mask')
 sums=pixels.sum(axis=0,dtype=np.int64).tolist()
 hist=[np.bincount(channel,minlength=256).tolist() for channel in pixels.T]
 return dict(r_hist=hist[0],g_hist=hist[1],b_hist=hist[2],channel_sums=sums,pixels=len(pixels),rgb=(np.array(sums)/(len(pixels)*255)).tolist(),coverage=len(pixels)/mask.size)

def signature(grid):return hashlib.sha256(np.asarray(grid,np.uint8).tobytes()).hexdigest()

def step(state,birth,survival,*,stroke_seed=None):
 a=np.asarray(state,np.uint8)
 if a.shape!=(36,36) or not np.isin(a,[0,1]).all():raise ValueError('Invalid CA grid')
 p=np.pad(a,1);n=sum(p[y:y+36,x:x+36] for y in range(3) for x in range(3) if (x,y)!=(1,1))
 out=np.where(a,np.isin(n,survival),np.isin(n,birth)).astype(np.uint8)
 out[:3]=0;out[-3:]=0;out[:,:3]=0;out[:,-3:]=0
 if stroke_seed is not None:
  seed=np.asarray(stroke_seed,np.uint8)
  # Read both ends from the unmodified generation. A retained pixel cannot
  # rescue its neighbor on the same tick, or bring back a dead stroke.
  ends=np.pad(out & seed,1)
  bridge=((ends[1:-1,:-2] & ends[1:-1,2:]) | (ends[:-2,1:-1] & ends[2:,1:-1]) |
          (ends[:-2,:-2] & ends[2:,2:]) | (ends[2:,:-2] & ends[:-2,2:]))
  out |= a & seed & bridge
 return out

def _probabilities(hist):
 counts=np.asarray(hist)
 if counts.shape!=(256,) or counts.dtype.kind not in 'iu' or np.any(counts<0) or not counts.any():
  raise ValueError('Expected 256 nonnegative pixel counts with positive mass')
 p=counts.astype(float)
 return p/p.sum()

def _distribution(hist):
 p=_probabilities(hist)
 low,median,upper,high=np.searchsorted(np.cumsum(p),(.1,.5,.75,.9))
 contrast=(high-low)/(high+low+12.)
 light=np.sqrt(upper/255.)
 return p,low,median,high,contrast,light

def _blue_generations(hist):
 cumulative=np.cumsum(_probabilities(hist))
 # Average the actual codes in each rank band. A bin on a boundary contributes
 # only the part of its probability mass inside the band.
 def band_mean(start,end):
  mass=np.diff(np.clip(cumulative,start,end),prepend=start)
  return float(CHANNEL_CODES @ mass)/(end-start)
 low=band_mean(.05,.15)
 middle=band_mean(.40,.60)
 high=band_mean(.85,.95)
 # Limit brightness compensation so bright masks can still span many stops.
 lower_contrast=(middle-low)/(min(middle,96.)+16.)
 full_contrast=(high-low)/(min(high+low,192.)+24.)
 score=.85*lower_contrast+.15*full_contrast
 return 2+int(np.searchsorted(B_STOP_EDGES,score,side='right'))

def open_growth_rule(g_hist,b_hist):
 p,low,median,high,g_contrast,g_light=_distribution(g_hist)
 tail_start=min(255,median+max(1,median-low))
 ramp=max(5.,.12*(high-low))
 tail=float(np.dot(p,np.clip(.5+(CHANNEL_CODES-tail_start)/(2*ramp),0,1)))
 g_bright=.82*tail+.18*g_light
 birth=OPEN_BIRTH[np.searchsorted(G_BRIGHT_EDGES,g_bright,side='right')]
 survival=OPEN_SURVIVAL[np.searchsorted(G_CONTRAST_EDGES,g_contrast,side='right')]
 return list(birth),list(survival),_blue_generations(b_hist)

def generate(hist,g,b,*,g_hist=None,b_hist=None):
 if any(type(x) is not int or not 0<=x<=255 for x in [g,b]):raise ValueError('G/B must be bytes')
 seed,params=seed_from_histogram(hist)
 if g_hist is None and b_hist is None:
  version=VERSION
  birth,survival=RULES[g//64];stop=2+math.floor(6*b/255+.5)
 else:
  version=OPEN_VERSION
  birth,survival,stop=open_growth_rule(g_hist,b_hist)
 states=[seed]
 stroke={'stroke_from':STROKE_FROM} if version==OPEN_VERSION else {}
 for generation in range(1,stop+1):
  anchor=seed if stroke and generation>=STROKE_FROM else None
  states.append(step(states[-1],birth,survival,stroke_seed=anchor).tolist())
 return dict(mapping_version=version,seed_id='R-'+signature(seed)[:12],base_structure=BASE_NAMES[params['base']],seed_params=params,seed_grid=seed,states=states,final_grid=states[-1],signature=signature(states[-1]),birth=birth,survival=survival,rule='B'+''.join(map(str,birth))+'/S'+''.join(map(str,survival)),generations=stop,**stroke)

def validate_observation(o):
 h=o['r_hist'];n=o['pixels'];s=o['channel_sums']
 if type(n)is not int or n<=0 or len(h)!=256 or any(type(x)is not int or x<0 for x in h) or sum(h)!=n:raise ValueError('Invalid histogram mass')
 if len(s)!=3 or any(type(x)is not int or not 0<=x<=n*255 for x in s) or s[0]!=sum(i*x for i,x in enumerate(h)):raise ValueError('Invalid channel sums')
 if not isinstance(o['observation_id'],str) or not o['observation_id']:raise ValueError('Invalid event ID')

VISIBLE_EVENTS="""rowid IN (SELECT rowid FROM events WHERE status NOT IN ('archived_preview','print_transferred')
                  UNION ALL SELECT rowid FROM (SELECT rowid FROM events ORDER BY rowid DESC LIMIT ?))"""

@dataclass(eq=False)
class DisplayRevision:
 """Only the current display window owns references to these read-only payloads."""
 source: tuple
 window: tuple
 payloads: dict

def _queue_window(db,limit):
 count=db.execute('SELECT count(*) FROM events').fetchone()[0]
 pending=db.execute("SELECT count(*) FROM events WHERE status NOT IN ('archived_preview','print_transferred')").fetchone()[0]
 ids=tuple(db.execute(f"SELECT id,status FROM events WHERE {VISIBLE_EVENTS} ORDER BY rowid",(limit,)))
 return count,pending,ids

class Store:
 def __init__(self,path,capacity=12):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.capacity=capacity
  with closing(self.connect()) as db,db:
   db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY,payload TEXT NOT NULL,status TEXT NOT NULL)')
   db.execute('CREATE TABLE IF NOT EXISTS displayed_seeds (event_id TEXT PRIMARY KEY, seed_number INTEGER NOT NULL CHECK(seed_number > 0))')
   db.execute('CREATE INDEX IF NOT EXISTS events_by_status ON events(status)')
   db.execute("CREATE INDEX IF NOT EXISTS events_pending ON events(status) WHERE status NOT IN ('archived_preview','print_transferred')")
 def connect(self):return sqlite3.connect(self.path,timeout=2)
 def accept(self,observation,depth_grid=None):
  validate_observation(observation)
  rgb=[s/observation['pixels'] for s in observation['channel_sums']];u8=[math.floor(x+.5) for x in rgb]
  for i,key in enumerate(('g_hist','b_hist'),1):
   if key in observation:
    counts=observation[key]
    if sum(counts)!=observation['pixels'] or sum(v*n for v,n in enumerate(counts))!=observation['channel_sums'][i]:
     raise ValueError('Channel histogram differs from measured pixels')
  growth=generate(observation['r_hist'],u8[1],u8[2],g_hist=observation.get('g_hist'),b_hist=observation.get('b_hist'))
  payload=dict(observation,**growth,rgb=[x/255 for x in rgb],rgb_u8=u8,mean_rgb=[x/255 for x in rgb],captured_at=datetime.now(timezone.utc).isoformat(),rgb_method='pooled original mask pixels across valid observation window',color_space='TD encoded RGB / 255, not calibrated linear light')
  with closing(self.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   if db.execute('SELECT 1 FROM events WHERE id=?',(payload['observation_id'],)).fetchone():return True
   count=db.execute("SELECT count(*) FROM events WHERE status NOT IN ('archived_preview','print_transferred')").fetchone()[0]
   if count>=self.capacity:return False
   db.execute('INSERT INTO events VALUES (?,?,?)',(payload['observation_id'],json.dumps(payload,allow_nan=False),'queued'))
   if depth_grid is not None:
    levels=(depth_grid if isinstance(depth_grid,np.ndarray) else
            np.frombuffer(base64.b64decode(depth_grid,validate=True),np.uint8).reshape(180,320))
    thumbnail=zlib.compress(levels[::2,::-2].tobytes(),1)
    db.execute('CREATE TABLE IF NOT EXISTS depth_thumbnails (event_id TEXT PRIMARY KEY, levels BLOB NOT NULL)')
    db.execute('INSERT INTO depth_thumbnails VALUES (?,?)',(payload['observation_id'],thumbnail))
  return True
 def pending_count(self):
  with closing(self.connect()) as db:
   return db.execute("SELECT count(*) FROM events WHERE status NOT IN ('archived_preview','print_transferred')").fetchone()[0]
 def snapshot(self,limit=100,*,summary=False):
  return self.snapshot_if_changed(None,limit,summary=summary)[1]
 def snapshot_if_changed(self,previous,limit=100,*,summary=False):
  # The camera response needs only the visitor table. Leave the full grids on disk.
  payload="json_remove(payload,'$.states','$.seed_grid','$.final_grid','$.r_hist','$.g_hist','$.b_hist')" if summary else 'payload'
  with closing(self.connect()) as db:
   db.execute('BEGIN')
   count,pending,ids=_queue_window(db,limit)
   # Frozen payloads never change. A new ID or a queue transition invalidates the view.
   revision=(self.path,self.capacity,limit,summary,count,pending,ids)
   if revision==previous:return revision,None
   rows=db.execute(f"SELECT {payload},status FROM events WHERE {VISIBLE_EVENTS} ORDER BY rowid",(limit,)).fetchall()
  return revision,dict(capacity=self.capacity,count=count,pending=pending,items=[dict(json.loads(p),status=s) for p,s in rows])
 def display_snapshot_if_changed(self,previous,limit=100):
  """TD treats the nested arrays as read-only. Passing None starts a fresh window."""
  before=self.path.stat()
  with closing(self.connect()) as db:
   db.execute('BEGIN')
   count,pending,ids=_queue_window(db,limit)
   after=self.path.stat()
   identity=(after.st_dev,after.st_ino)
   if identity!=(before.st_dev,before.st_ino):
    # A file replacement raced the open. Neither window may reuse this snapshot.
    identity=object()
   schema=db.execute('PRAGMA schema_version').fetchone()[0]
   epoch=None
   if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_meta'").fetchone():
    epoch=db.execute("SELECT value FROM operator_meta WHERE name='epoch'").fetchone()
   source=(self.path,identity,schema,epoch)
   window=(self.capacity,limit,count,pending,ids)
   cached={}
   if previous is not None and previous.source==source:
    if previous.window==window:return previous,None
    cached=previous.payloads
   payloads={ident:cached[ident] for ident,_ in ids if ident in cached}
   missing=[ident for ident,_ in ids if ident not in cached]
   for start in range(0,len(missing),500):
    batch=missing[start:start+500]
    placeholders=','.join('?' for _ in batch)
    for ident,raw in db.execute(f'SELECT id,payload FROM events WHERE id IN ({placeholders})',batch):
     payloads[ident]=json.loads(raw)
  items=[dict(payloads[ident],status=status) for ident,status in ids]
  return DisplayRevision(source,window,payloads),dict(capacity=self.capacity,count=count,pending=pending,items=items)
 def get(self,id):
  with closing(self.connect()) as db:
   row=db.execute('SELECT e.payload,e.status,s.seed_number FROM events e LEFT JOIN displayed_seeds s ON s.event_id=e.id WHERE e.id=?',(id,)).fetchone()
  if row is None:return None
  record=dict(json.loads(row[0]),status=row[1])
  if row[2] is not None:record['seed_number']=row[2]
  return record
 def remember_seed_number(self,id,number):
  """Freeze the one-based gallery selection independently of the observation arrays."""
  with closing(self.connect()) as db,db:
   db.execute("""INSERT OR IGNORE INTO displayed_seeds(event_id,seed_number)
                 SELECT id,? FROM events WHERE id=? AND status IN ('displaying','print_ready')""",(number,id))
 def transition(self,id,expected,target):
  if (expected,target) not in [('queued','displaying'),('displaying','print_ready'),('print_ready','archived_preview'),('print_ready','print_transferred')]:raise ValueError('Invalid transition')
  with closing(self.connect()) as db,db:
   changed=db.execute('UPDATE events SET status=? WHERE id=? AND status=?',(target,id,expected)).rowcount
  return bool(changed)

class Collector:
 def __init__(self,store,run_id,source="TD camera",*,summary=False):
  self.store=store;self.source=source;self.run_id=run_id;self.tracks={};self.serial=0;self.last_time=None;self.last_frame=None;self.summary=summary
  self.queue_revision=None;self.queue_summary=None
 def output_queue(self):
  if not self.summary:return self.store.snapshot()
  self.queue_revision,updated=self.store.snapshot_if_changed(self.queue_revision,summary=True)
  if updated is not None:self.queue_summary=updated
  return deepcopy(self.queue_summary)
 def frame_slots(self,visible,now):
  # Preview this frame without touching visit state: inference can still go stale.
  visible={tid:p for tid,p in visible.items() if p.get('in_range',True)}
  saved={tid:s['saved'] for tid,s in self.tracks.items()
         if tid in visible and now-s['last']<=VISIT_GRACE_SECONDS}
  for tid in visible:
   saved.setdefault(tid,False)
  eligible=[tid for tid in saved if not saved[tid]][:4]
  shown=sorted(saved,key=lambda tid:(tid not in eligible,visible[tid]['box'][0]))[:4]
  return eligible,shown
 def observe(self,people,now,frame_id,collect=True,depth_grid=None,seconds=2.,individual_depth=None):
  if not math.isfinite(seconds) or not .5<=seconds<=5:raise ValueError("Invalid observation window")
  if not math.isfinite(now):raise ValueError('Invalid capture time')
  if self.last_time is not None and (now<=self.last_time or frame_id==self.last_frame):return dict(people=[],queue=self.output_queue(),duplicate=True)
  self.last_time=now;self.last_frame=frame_id
  visible=detections_by_track(people)
  for track in list(self.tracks):
   s=self.tracks[track]
   left_zone=track in visible and not visible[track].get('in_range',True)
   if now-s['last']>VISIT_GRACE_SECONDS or (left_zone and not s['saved']):del self.tracks[track]
   elif track not in visible and not s.get('saved'):s['start']=None;s['samples']=0
  for tid,p in visible.items():
   if tid not in self.tracks and p.get('in_range',True):
    self.serial+=1;self.tracks[tid]=dict(first=now,last=now,start=None,samples=0,id=f'{self.run_id}:track:{tid}:visit:{self.serial}',saved=False)
  # New visits are inserted once and expired visits are removed. Use that same
  # arrival order for candidate selection and for claiming the last queue place.
  visits=[tid for tid in self.tracks if tid in visible]
  eligible,slots=self.frame_slots(visible,now)
  pending=self.store.pending_count();output={}
  for tid in visits:
   p=visible[tid];s=self.tracks[tid]
   s['in_range']=p.get('in_range',True)
   gap=now-s['last'];s['last']=now
   status='confirmed' if s['saved'] else 'waiting'
   if not s['saved'] and tid in eligible and collect and pending<self.store.capacity:
    if s['start'] is None or gap>.8 or now-s['start']>8:
     s.update(start=now,samples=0,h=[0]*256,gb=[[0]*256,[0]*256],sums=[0]*3,pixels=0)
    validate_observation(dict(p,observation_id=s['id']))
    s['h']=[a+b for a,b in zip(s['h'],p['r_hist'])];s['sums']=[a+b for a,b in zip(s['sums'],p['channel_sums'])];s['pixels']+=p['pixels'];s['samples']+=1
    if s['gb'] is not None:
     if 'g_hist' in p and 'b_hist' in p:
      for k,key in enumerate(('g_hist','b_hist')):
       s['gb'][k]=[a+b for a,b in zip(s['gb'][k],p[key])]
     else:s['gb']=None
    status='observing'
    if now-s['start']>=seconds-1e-9 and s['samples']>=5:
     o=dict(observation_id=s['id'],track_id=tid,r_hist=s['h'],channel_sums=s['sums'],pixels=s['pixels'],samples=s['samples'],stable_seconds=now-s['start'],frame_id=frame_id,box=p['box'],detection_confidence=p['score'],source=self.source,coverage=p['coverage'])
     if s['gb'] is not None:o['g_hist'],o['b_hist']=s['gb']
     thumbnail=depth_grid
     if individual_depth is not None:
      thumbnail=individual_depth(p)
      o['depth_thumbnail_scope']='person'
     if self.store.accept(o,thumbnail):
      s['saved']=True;s['fixed']=self.store.get(s['id'])['rgb'];s['duration']=now-s['start'];pending+=1;status='confirmed'
     else:
      # Another writer filled the queue before this transaction acquired it.
      pending=self.store.capacity
      s['start']=None;s['samples']=0;status='queue_full'
   elif not s['saved']:
    s['start']=None;s['samples']=0;status='queue_full' if pending>=self.store.capacity else ('paused' if not collect else 'waiting')
   if tid not in slots:continue
   duration=s.get('duration',0 if s['start'] is None else now-s['start'])
   p=dict(p,state=status,progress=1 if s['saved'] else min(duration/seconds,s['samples']/5,.99),samples=s['samples'],stable_seconds=duration,saved=s['saved'],confirmed=s['saved'],stable_rgb=s.get('fixed'),display_rgb=s.get('fixed',p['rgb']),dominant_fraction=0,observation_id=s['id'])
   output[tid]=p
  shown=[output[tid] for tid in slots]
  for slot,person in enumerate(shown,1):person['slot']=slot
  queue=self.output_queue()
  return dict(people=shown,queue=queue,collection_full=queue['pending']>=queue['capacity'])

def generation_at(elapsed,seconds,steps):
 return min(steps,max(0,int(elapsed/seconds*(steps+1))))

def archive_grid(records):
 atlas=np.ones((540,108),np.uint8)
 for slot,r in enumerate(records[-45:]):
  row,col=divmod(slot,3);atlas[row*36:(row+1)*36,col*36:(col+1)*36]=1-np.asarray(r['final_grid'],np.uint8)
 return atlas
