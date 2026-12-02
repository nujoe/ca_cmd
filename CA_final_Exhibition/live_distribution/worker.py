"""TD camera owns capture; local inference and distribution persistence only."""
import sys,json,time,base64,uuid,threading,argparse,os,socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import cv2
import numpy as np
from runtime_paths import configure_inference_cache, inference_device
configure_inference_cache()
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'td_RGB_GLYPHS'))
from segmentation import PersonSegmenter
from td_worker import parse_frame_request,LIMIT
from core import Store,Collector,VISIT_GRACE_SECONDS,detections_by_track,measure

# Levels 1..32 are the existing scene-relative inverse-depth display values.
# Use a softer hold threshold so small frame-to-frame changes do not reset the timer.
NEAR_ENTER_LEVEL, NEAR_HOLD_LEVEL = 11, 9
NEAR_ENTER_HEIGHT, NEAR_HOLD_HEIGHT = .25, .22
NEAR_ENTER_AREA, NEAR_HOLD_AREA = .035, .03

def clean_person_mask(mask):
 """Remove tiny detached islands without thinning the connected silhouette."""
 binary=mask.astype(np.uint8)
 x,y,w,h=cv2.boundingRect(binary)
 if not w:return mask
 count,labels,stats,_=cv2.connectedComponentsWithStats(binary[y:y+h,x:x+w],connectivity=8)
 if count<=2:return mask
 areas=stats[1:,cv2.CC_STAT_AREA]
 # At most 64 pixels, and at most 0.5% of this person's largest piece.
 limit=min(64,int(areas.max())//200)
 if not np.any(areas<=limit):return mask
 keep=np.r_[False,areas>limit]
 mask[y:y+h,x:x+w]=keep[labels]
 return mask

def prepare_masks(shape,detections):
 foreground=np.zeros(shape,dtype=bool)
 valid=[]
 for detection in detections:
  mask=clean_person_mask(detection['mask']>=.5)
  if 100*np.count_nonzero(mask)<mask.size:continue
  foreground |= mask
  valid.append(dict(detection,mask=mask))
 return valid,foreground

def mark_near_people(tracked,valid,levels,shape,visits,now):
 """Classify each instance using only depth cells owned by that person."""
 if not tracked:return
 size=(levels.shape[1],levels.shape[0])
 def coverage(detection):
  mask=detection['mask'].astype(np.uint8)*255
  return cv2.resize(mask,size,interpolation=cv2.INTER_AREA)
 covers={track:coverage(detection) for track,detection in tracked.items()}
 owners=np.zeros(levels.shape,dtype=np.uint8)
 for cover in covers.values():owners += cover>0
 for detection in valid:
  if detection.get('track_id') is None:owners += coverage(detection)>0
 usable=(owners==1)&(levels>0)
 for track,detection in tracked.items():
  visit=visits.get(track)
  holding=bool(visit and visit.get('in_range') and now-visit['last']<=VISIT_GRACE_SECONDS)
  height=(detection['box'][3]-detection['box'][1])/shape[0]
  cover=covers[track]
  large_enough=(height >= (NEAR_HOLD_HEIGHT if holding else NEAR_ENTER_HEIGHT) or
                cover.mean() >= 255*(NEAR_HOLD_AREA if holding else NEAR_ENTER_AREA))
  # A lone distant visitor may still be the closest object in a mostly empty scene.
  detection['in_range']=False
  if not large_enough:continue
  samples=levels[usable & (cover>=192)]
  cutoff=NEAR_HOLD_LEVEL if holding else NEAR_ENTER_LEVEL
  detection['in_range']=bool(samples.size>=36 and 2*np.count_nonzero(samples>=cutoff)>=samples.size)

def measure_tracks(rgb,tracked,select_slots=None):
 slots=({track for track,p in tracked.items() if p.get('in_range',True)}
        if select_slots is None else select_slots(tracked))
 people=[]
 for track,detection in tracked.items():
  person=dict(track_id=track,box=detection['box'],score=detection['score'])
  if 'in_range' in detection:person['in_range']=detection['in_range']
  if track in slots:
   mask=detection['mask']
   person.update(mask=base64.b64encode(np.packbits(mask)).decode(),**measure(rgb,mask))
  people.append(person)
 return people

def measure_detections(rgb,detections,select_slots=None):
 valid,foreground=prepare_masks(rgb.shape[:2],detections)
 return measure_tracks(rgb,detections_by_track(valid),select_slots),foreground

def individual_depth(grid,person,detections,shape):
 """Keep only depth cells fully covered by this instance and free of any other detection."""
 h,w=shape
 mask=np.unpackbits(np.frombuffer(base64.b64decode(person['mask']),np.uint8),count=h*w).reshape(h,w).astype(bool)
 for detection in detections:
  if detection.get('track_id')!=person['track_id']:
   mask &= detection['mask']<.5
 coverage=cv2.resize(mask.astype(np.float32),(320,180),interpolation=cv2.INTER_AREA)
 levels=np.frombuffer(base64.b64decode(grid),np.uint8).reshape(180,320)
 return np.where(coverage>=1.,levels,0)

class LocalServer(ThreadingHTTPServer):
 allow_reuse_address=os.name!='nt'
 allow_reuse_port=False

 def server_bind(self):
  if os.name=='nt':
   self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
  super().server_bind()


def main():
 parser=argparse.ArgumentParser();parser.add_argument('--queue-path',type=Path,required=True);parser.add_argument('--source',choices=['camera','sample','external'],default='camera');parser.add_argument('--relative-depth',action='store_true')
 parser.add_argument('--parent-pipe',action='store_true',help='Exit when the launching TouchDesigner closes stdin')
 args=parser.parse_args()
 stopped=threading.Event()
 if args.parent_pipe:
  def watch_parent():
   try:sys.stdin.buffer.read(1)
   finally:stopped.set()
  threading.Thread(target=watch_parent,daemon=True).start()
 lock = threading.Lock()
 def infer(raw):
  packet,fid,rgb,confidence=parse_frame_request(raw)
  captured=packet.get('captured_monotonic');now=time.monotonic()
  if type(captured) not in (int,float) or not 0<=now-captured<=2:raise ValueError('Stale camera frame')
  if type(packet.get('collect'))is not bool:raise ValueError('Invalid collect flag')
  start=time.monotonic()
  detections=list(model.people(rgb,confidence))
  valid,foreground=prepare_masks(rgb.shape[:2],detections)
  tracked=detections_by_track(valid)
  levels=depth.levels(rgb,foreground) if depth is not None else None
  depth_grid=base64.b64encode(levels).decode('ascii') if levels is not None else None
  if args.source=='camera' and tracked:
   mark_near_people(tracked,valid,levels,rgb.shape[:2],collector.tracks,captured)
  people=measure_tracks(rgb,tracked,lambda tracks:collector.frame_slots(tracks,captured)[1])
  if time.monotonic()-captured>2:raise ValueError('Inference too old to confirm')
  portrait=(lambda person:individual_depth(depth_grid,person,detections,rgb.shape[:2])) if depth_grid else None
  result=collector.observe(people,captured,fid,collect=packet['collect'],depth_grid=depth_grid,
                           seconds=packet.get('seconds',3.5),individual_depth=portrait)
  if depth_grid is not None:result['depth_grid']=depth_grid
  if args.source=='camera':
   result['detected_count']=len(tracked)+sum(d.get('track_id') is None for d in valid)
  result['queue']['items']=[{k:v for k,v in row.items() if k in ('observation_id','track_id','rgb','mean_rgb','captured_at','status')} for row in result['queue']['items']]
  result.update(ok=True,frame_id=fid,width=rgb.shape[1],height=rgb.shape[0],processing_ms=round((time.monotonic()-start)*1000,1),source=args.source)
  return result

 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def reply(self,code,p):
   data=json.dumps(p,allow_nan=False).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
  def allowed(self):return self.headers.get('Host') in ('127.0.0.1:8793','localhost:8793') and not self.headers.get('Origin')
  def do_GET(self):self.reply(200 if self.allowed() and self.path=='/health' else 404,{'service':'distribution-live','ready':True,'device':device})
  def do_POST(self):
   if not self.allowed() or self.path!='/infer':return self.reply(403,{'ok':False,'error':'Local TD only'})
   if not lock.acquire(False):return self.reply(409,{'ok':False,'error':'Inference busy'})
   try:
    self.connection.settimeout(5);size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=LIMIT:raise ValueError('Invalid request size')
    self.reply(200,executor.submit(infer,self.rfile.read(size)).result())
   except Exception as exc:self.reply(400,dict(ok=False,error=str(exc)))
   finally:lock.release()
 # Reserve the port before loading either model. GPU inference always runs on
 # one long-lived thread, even though each HTTP connection has its own handler.
 with LocalServer(('127.0.0.1',8793),Handler) as server:
  if stopped.is_set():return
  store=Store(args.queue_path);collector=Collector(store,uuid.uuid4().hex,source="TD "+args.source,summary=True)
  device=inference_device()
  image_size=640 if args.source=='camera' and device.startswith('cuda') else 320
  model=PersonSegmenter(device=device,image_size=image_size)
  try:
   depth=None
   if args.relative_depth or args.source=='camera':
    from relative_depth import RelativeDepth
    depth=RelativeDepth(device)
   with ThreadPoolExecutor(max_workers=1,thread_name_prefix='inference') as executor:
    server.timeout=.25
    print(f'Distribution worker ready on 127.0.0.1:8793 (person input {image_size}, {device})',flush=True)
    while not stopped.is_set():server.handle_request()
  finally:model.close()
if __name__=='__main__':main()
