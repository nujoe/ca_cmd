"""Pi-only durable single writer. SSH stdin JSON; stdlib, no printer driver needed."""
import argparse,array,json,os,select,sqlite3,sys,time
from contextlib import closing, contextmanager
from pathlib import Path
from protocol import canonical,digest,validate,encode
DEFAULT=Path.home()/'.local/state/ca_printing/jobs.sqlite3'
class Spool:
 def __init__(self,path=DEFAULT):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
  with self.connect() as db:
   db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, hash TEXT, packet TEXT, state TEXT, detail TEXT)')
   db.execute('CREATE INDEX IF NOT EXISTS jobs_by_state ON jobs(state)')
   db.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)')
 @contextmanager
 def connect(self):
  with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
   yield db
 def position(self):
  with self.connect() as db:r=db.execute("SELECT value FROM settings WHERE key='position'").fetchone()
  return int(r[0]) if r and r[0]!='unknown' else None
 def set_position(self,n):
  with self.connect() as db:db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('position',str(n) if n is not None else 'unknown'))
 def recover(self):
  with self.connect() as db:
   if db.execute("SELECT 1 FROM jobs WHERE state='sending'").fetchone():
    db.execute("UPDATE jobs SET state='needs_review',detail='Interrupted writer; do not retry automatically' WHERE state='sending'")
    db.execute("INSERT OR REPLACE INTO settings VALUES ('position','unknown')")
 def status(self,id=None):
  with self.connect() as db:
   if id:
    r=db.execute('SELECT id,hash,state,detail FROM jobs WHERE id=?',(id,)).fetchone()
    return dict(zip(['id','hash','state','detail'],r)) if r else {'id':id,'state':'missing'}
   rows=db.execute('SELECT id,hash,state,detail FROM jobs ORDER BY rowid DESC LIMIT 20').fetchall()
  return dict(position=self.position(),jobs=[dict(zip(['id','hash','state','detail'],r)) for r in rows])
 def submit(self,p):
  validate(p);h=digest(p)
  with self.connect() as db:
   db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT hash FROM jobs WHERE id=?',(p['id'],)).fetchone()
   if old:
    if old[0]!=h:raise ValueError('Same job ID with different payload')
   else:
    if p['kind']!='align' and db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','sending')").fetchone()[0]>=2:raise ValueError('Pi queue full (2); retry same ID later')
    db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(p['id'],h,canonical(p).decode(),'queued',''))
  return self.status(p['id'])
 def process(self,writer):
  # Caller MUST hold shared file lock. Claim persisted before physical side effect.
  with self.connect() as db:
   db.execute('BEGIN IMMEDIATE')
   if db.execute("SELECT 1 FROM jobs WHERE state='needs_review'").fetchone():return
   setting=db.execute("SELECT value FROM settings WHERE key='position'").fetchone()
   position=int(setting[0]) if setting and setting[0]!='unknown' else None
   with closing(db.execute("SELECT id,packet FROM jobs WHERE state='queued' ORDER BY rowid")) as rows:
    row=next((r for r in rows if position is not None or json.loads(r[1])['kind']=='align'),None)
   if not row:return
   p=json.loads(row[1])
   raw,end=encode(p,position)
   db.execute("UPDATE jobs SET state='sending' WHERE id=?",(row[0],))
  try:
   writer(raw)
   with self.connect() as db:
    db.execute("UPDATE jobs SET state='transferred',detail=? WHERE id=?",(json.dumps({'bytes':len(raw),'physical_print_confirmed':False}),row[0]))
    db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('position',str(end)))
  except BaseException as exc:
   with self.connect() as db:
    db.execute("UPDATE jobs SET state='needs_review',detail=? WHERE id=?",(str(exc),row[0]))
    db.execute("INSERT OR REPLACE INTO settings VALUES ('position','unknown')")
   if not isinstance(exc,Exception):raise
 def resolve(self,id,outcome):
  if outcome not in ('printed','unprinted'):raise ValueError('Invalid resolution')
  with self.connect() as db:
   db.execute("UPDATE jobs SET state=?,detail='Operator confirmed; realign paper before next job' WHERE id=? AND state IN ('queued','needs_review')",('confirmed' if outcome=='printed' else 'cancelled',id))
   db.execute("INSERT OR REPLACE INTO settings VALUES ('position','unknown')")
  return self.status(id)

def usb_write(data):
 import fcntl
 identity=Path('/sys/class/usbmisc/lp0/device/ieee1284_id').read_text()
 if 'MDL:LQ-2090H;' not in identity:raise ValueError('Expected Epson LQ-2090H; refusing other device')
 fd=os.open('/dev/usb/lp0',os.O_WRONLY|os.O_NONBLOCK);sent=0;deadline=time.monotonic()+600
 try:
  while sent<len(data):
   if time.monotonic()>deadline:raise TimeoutError('USB deadline; bytes sent='+str(sent))
   status=array.array('i',[0]);fcntl.ioctl(fd,0x060b,status,True)
   if status[0]&0x20 or not status[0]&0x10 or not status[0]&0x08:raise OSError('Paper out/offline/error; bytes sent='+str(sent))
   if not select.select([],[fd],[],2)[1]:continue
   try:n=os.write(fd,data[sent:sent+4096])
   except BlockingIOError:continue
   if n<=0:raise OSError('Zero write')
   sent+=n
 finally:os.close(fd)

def main():
 import fcntl
 a=argparse.ArgumentParser();a.add_argument('command',choices=['submit','status','run','resolve']);a.add_argument('--id');a.add_argument('--outcome',choices=['printed','unprinted']);a.add_argument('--spool',type=Path,default=DEFAULT);args=a.parse_args()
 with open('/tmp/td_lq2090h_print.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);s=Spool(args.spool);s.recover()
  if args.command=='submit':
   raw=sys.stdin.buffer.read(2000001)
   if len(raw)>2000000:raise ValueError('Packet too large')
   p=json.loads(raw);s.submit(p);s.process(usb_write);result=s.status(p['id'])
  elif args.command=='run':s.process(usb_write);result=s.status()
  elif args.command=='resolve':result=s.resolve(args.id,args.outcome)
  else:result=s.status(args.id)
  print(json.dumps(result))
if __name__=='__main__':main()
