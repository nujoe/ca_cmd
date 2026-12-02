"""Explicit operator-started output dispatcher, independent of TouchDesigner frames."""
import argparse,contextlib,hashlib,json,os,re,shlex,sqlite3,subprocess,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import Store
from print_preview import render,render_form_row
from protocol import FORM95_WIDTH,bitmap_packet,feed_packet,align_packet,canonical,digest
from PIL import Image

@contextlib.contextmanager
def single_writer(path):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('a+b') as f:
  f.seek(0);f.write(b'0');f.flush();f.seek(0)
  if os.name=='nt':
   import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  else:
   import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  yield

def remote(config,command,packet=None,id=None,outcome=None):
 host=config['pi_host'];script=config['pi_script']
 if not re.fullmatch(r'[a-zA-Z0-9_.-]+@[a-zA-Z0-9_.:-]+',host):raise ValueError('Expected user@host')
 if not script.startswith('/'):raise ValueError('Pi script must be an absolute path')
 args=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=5']
 if config.get('ssh_identity'):args+=['-i',str(Path(config['ssh_identity']).expanduser())]
 parts=['python3',script,command]
 if id:parts+=['--id',id]
 if outcome:parts+=['--outcome',outcome]
 args += [host,shlex.join(parts)]
 r=subprocess.run(args,input=canonical(packet) if packet else None,capture_output=True,timeout=630)
 if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1500:])
 return json.loads(r.stdout)

class Dispatcher:
 def __init__(self,root,config):
  self.root=Path(root);self.config=config;self.folder=self.root/'data/printing';self.folder.mkdir(parents=True,exist_ok=True)
  self.path=self.folder/'deliveries.sqlite3';self.events=Store(self.root/'data/events.sqlite3')
  with self.connect() as db:db.execute('CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY,route TEXT,state TEXT,packet TEXT,png TEXT,detail TEXT)')
 @contextlib.contextmanager
 def connect(self):
  with contextlib.closing(sqlite3.connect(self.path, timeout=5)) as db, db:
   yield db
 def prepare(self,record,audience_number=None):
  id=record['observation_id']
  with self.connect() as db:old=db.execute('SELECT * FROM deliveries WHERE id=?',(id,)).fetchone()
  name=hashlib.sha256(id.encode()).hexdigest();png=self.folder/(name+'.png')
  if old:
   # The frozen filename is derived from the event ID on every platform.
   # Historical rows store a full path from the machine that prepared the PNG.
   event_id, route, state, packet, _, detail = old
   return event_id, route, state, packet, str(png), detail
  # Shared immutable print bitmap for both routes. Uniform integer glyph cells.
  if audience_number is None:
   with contextlib.closing(self.events.connect()) as db:
    row=db.execute('SELECT rowid FROM events WHERE id=?',(id,)).fetchone()
   if not row:raise ValueError('Missing audience number for print row')
   audience_number=row[0]
  if self.config.get('form','9.5x11')=='9.5x11':
   img=render_form_row(record,audience_number,FORM95_WIDTH)
  else:
   img=render(record,audience_number,mode='L').resize((1440,320),Image.Resampling.NEAREST)
   for x,key in [(536,'seed_grid'),(1024,'final_grid')]:
    img.paste(255,(x,52,x+231,52+231))
    import numpy as np
    glyph=Image.fromarray(255-np.asarray(record[key],dtype=np.uint8)*255).resize((216,216),Image.Resampling.NEAREST)
    img.paste(glyph,(x,52))
   img=img.point(lambda p:0 if p<128 else 255)
  img.save(png)
  packet=bitmap_packet(id,img.tobytes(),*img.size);packet['png_sha256']=hashlib.sha256(png.read_bytes()).hexdigest()
  route=self.config['route']
  if route not in ('pi','windows_driver'):raise ValueError('Route must be pi or windows_driver')
  row=(id,route,'prepared',canonical(packet).decode(),str(png),'')
  with self.connect() as db:db.execute('INSERT INTO deliveries VALUES (?,?,?,?,?,?)',row)
  return row
 def update(self,id,state,detail):
  with self.connect() as db:db.execute('UPDATE deliveries SET state=?,detail=? WHERE id=?',(state,json.dumps(detail),id))
 def tick(self,send=False):
  with contextlib.closing(self.events.connect()) as db:
   row=db.execute("SELECT id FROM events WHERE status='print_ready' ORDER BY rowid LIMIT 1").fetchone()
  if row is None:return dict(state='idle')
  item=self.events.get(row[0])
  id,route,state,packet,png,detail=self.prepare(item);p=json.loads(packet)
  if not send:
   if hashlib.sha256(Path(png).read_bytes()).hexdigest()!=p['png_sha256']:raise ValueError('Frozen bitmap changed')
   return dict(state='preview',id=id,route=route,png=png)
  if state=='submitted':
   self.events.transition(id,'print_ready','print_transferred');return dict(state='submitted',id=id,route=route)
  if state=='needs_review':return dict(state=state,id=id,route=route,detail=detail)
  if route!=self.config['route']:
   if state!='prepared':raise ValueError('Job bound to '+route+'; resolve it before switching routes')
   route=self.config['route']
   if route not in ('pi','windows_driver'):raise ValueError('Invalid route')
   with self.connect() as db:db.execute('UPDATE deliveries SET route=? WHERE id=?',(route,id))
  if state=='sending' and route=='windows_driver':
   self.update(id,'needs_review',{'error':'Windows submission interrupted; check spooler and paper'})
   return dict(state='needs_review',id=id)
  if hashlib.sha256(Path(png).read_bytes()).hexdigest()!=p['png_sha256']:raise ValueError('Frozen bitmap changed')
  self.update(id,'sending',{'started':time.time()})
  try:
   if route=='pi':result=remote(self.config,'submit',p)
   else:
    from windows_driver import send as win_send
    result=win_send(png,self.config['windows_printer'],'CA '+id)
   if route=='pi' and result.get('hash')!=digest(p):raise ValueError('Pi receipt hash mismatch')
   state=result['state']
   if state in ('transferred','confirmed','spooled'):
    self.update(id,'submitted',result);self.events.transition(id,'print_ready','print_transferred')
   elif state in ('needs_review','cancelled'):self.update(id,'needs_review',result)
   else:self.update(id,'waiting',result)
   return dict(result,route=route)
  except Exception as exc:
   # Re-submit identical Pi ID is safe because receiver persists claims before USB.
   # Windows has no equivalent receipt protocol: no automatic resubmission.
   self.update(id,'waiting' if route=='pi' else 'needs_review',{'error':str(exc)})
   return dict(state='waiting' if route=='pi' else 'needs_review',id=id,error=str(exc),route=route)
 def resolve(self,id,outcome):
  with self.connect() as db:r=db.execute('SELECT route,state FROM deliveries WHERE id=?',(id,)).fetchone()
  if not r:raise ValueError('Unknown delivery')
  if r[1]=='submitted':raise ValueError('Already submitted; preserve history')
  if r[0]=='pi':
   result=remote(self.config,'resolve',id=id,outcome=outcome)
   if result['state'] not in ('missing','cancelled','confirmed'):raise ValueError('Pi job still unresolved')
  if outcome=='printed':
   self.update(id,'submitted',{'operator':'confirmed printed'});self.events.transition(id,'print_ready','print_transferred')
  else:
   # Do not reuse Pi ID after cancelled receipt. Windows fallback only, explicit operator confirmation.
   if self.config['route']!='windows_driver':raise ValueError('After unprinted resolution choose windows_driver backup; Pi retry requires a new reviewed job')
   with self.connect() as db:db.execute("UPDATE deliveries SET route='windows_driver',state='prepared',detail='Operator confirmed no output on Pi' WHERE id=?",(id,))

def main():
 a=argparse.ArgumentParser();a.add_argument('command',choices=['dispatch','status','feed','align','printers','resolve']);a.add_argument('--config',type=Path,default=Path(__file__).with_name('config.json'));a.add_argument('--send',action='store_true');a.add_argument('--watch',action='store_true');a.add_argument('--mm',type=float);a.add_argument('--id');a.add_argument('--outcome',choices=['printed','unprinted']);a.add_argument('--confirm-paper-aligned',action='store_true');a.add_argument('--confirm-paper-checked',action='store_true');args=a.parse_args()
 if args.command=='printers':
  from windows_driver import printers
  print(json.dumps(printers()));return
 config=json.loads(args.config.read_text(encoding='utf-8'))
 with single_writer(ROOT/'data/printing/dispatcher.lock'):
  d=Dispatcher(ROOT,config)
  if args.command=='resolve':
   if not args.confirm_paper_checked or not args.id or not args.outcome:raise ValueError('Check physical paper and queues, then provide ID/outcome/confirmation')
   d.resolve(args.id,args.outcome);return
  if args.command in ('feed','align'):
   if config['route']!='pi':raise ValueError('Manual band feed is Pi-only; Windows driver feed requires device validation')
   if args.command=='align' and not args.confirm_paper_aligned:raise ValueError('Physically align TOF first')
   id=args.id or args.command+':'+uuid.uuid4().hex
   p=feed_packet(id,args.mm) if args.command=='feed' else align_packet(id)
   print(json.dumps({'id':id,'action':p,'sending':args.send}),flush=True)
   print(json.dumps(remote(config,'submit',p) if args.send else {'preview_only':True}));return
  if args.command=='status':
   with d.connect() as db:rows=db.execute('SELECT id,route,state,detail FROM deliveries ORDER BY rowid DESC LIMIT 20').fetchall()
   print(json.dumps({'local':rows,'pi':remote(config,'status') if config['route']=='pi' else None}));return
  while True:
   result=d.tick(send=args.send);result['updated_at']=time.time();status=ROOT/'.runtime/printing.json';status.parent.mkdir(exist_ok=True)
   temp=status.with_suffix('.tmp');temp.write_text(json.dumps(result),encoding='utf-8');temp.replace(status)
   print(json.dumps(result),flush=True)
   if not args.watch:break
   time.sleep(2)
if __name__=='__main__':main()
