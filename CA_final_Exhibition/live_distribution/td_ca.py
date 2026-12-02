"""Display frozen distribution glyphs; never recompute historical RGB records."""
import sys,time,json
from pathlib import Path
import numpy as np
ROOT=Path(project.folder).parent/'live_distribution'
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
import core as ca
active=None;records=[];elapsed=0.;last_clock=None;last_poll=0.;shown=-1;duration=5.;frames={};store=None;queue_info={};last_event=None

from operator_settings import database as operator_database
SESSION_DB=operator_database(ROOT,ROOT/'data/events.sqlite3')
def paths():return SESSION_DB,SESSION_DB
def upload(name,grid):
 gray=np.asarray(grid,np.uint8)*255;p=np.empty((*gray.shape,4),np.uint8);p[:,:,:3]=gray[:,:,None];p[:,:,3]=255
 frames[name]=np.ascontiguousarray(p[::-1]);parent().op(name).cook(force=True)
def onStart():parent().par.Runrgbca=False

queue_revision=None
def refresh_records(b):
 global queue_revision,queue_info,records,last_event
 revision,updated=store.display_snapshot_if_changed(queue_revision)
 if updated is None:return
 queue_info=updated
 records=[r for r in queue_info['items'] if r['status'] in ('print_ready','archived_preview','print_transferred')]
 if records:
  last_event=records[-1]
  if active is None:
   upload('rgb_seed_array',last_event['seed_grid']);upload('rgb_ca_state',last_event['final_grid'])
 upload('rgb_archive_snapshot',ca.archive_grid(records))
 table=b.op('ca_records');table.clear();table.appendRow(['index','observation_id','seed_id','r','g','b','rule','generations','signature'])
 for i,r in enumerate(records):table.appendRow([i+1,r['observation_id'],r['seed_id'],*r['rgb'],r['rule'],r['generations'],r['signature']])
 queue_revision=revision

def onFrameStart(frame):
 global active,records,elapsed,last_clock,last_poll,shown,duration,store,queue_info,last_event
 now=time.monotonic();dt=0 if last_clock is None else min(.1,max(0,now-last_clock));last_clock=now;b=parent()
 try:
  if store is None:store=ca.Store(paths()[0])
  if now-last_poll>.5:
   refresh_records(b);last_poll=now
  if not b.par.Runrgbca.eval():b.op('ca_status').text='PAUSED | pending {}'.format(queue_info.get('pending',0));return
  if active is None:
   item=next((r for r in queue_info.get('items',[]) if r['status']=='displaying'),None) or next((r for r in queue_info.get('items',[]) if r['status']=='queued'),None)
   if item is None:
    b.op('ca_status').text='WAITING | pending {} / 12 | printer via external dispatcher'.format(queue_info.get('pending',0));return
   if item['status']=='queued':
    if b.fetch('operator_queue_hold',False) or not store.transition(item['observation_id'],'queued','displaying'):return
   active=item;last_event=item;duration=float(b.par.Glyphseconds.eval());elapsed=0;shown=-1;upload('rgb_seed_array',active['seed_grid'])
   for name,counts in [('glyph_birth_rule_36',active['birth']),('glyph_survival_rule_36',active['survival'])]:
    for i in range(9):getattr(b.op(name).par,'const{}value'.format(i)).val=int(i in counts)
  if shown<0:
   if op('/project1/final_pipeline').fetch('seed_selected',None)!=active['observation_id']:
    b.op('ca_status').text='Selecting seed'
    return
  else:elapsed+=dt
  generation=ca.generation_at(elapsed,duration,active['generations'])
  if generation!=shown:
   upload('rgb_ca_state',active['states'][generation]);shown=generation
   t=b.op('ca_current');t.clear();t.appendRow(['parameter','value'])
   for k in ['observation_id','seed_id','base_structure','rgb','rule','mapping_version','generations']:t.appendRow([k,str(active[k])])
   t.appendRow(['generation',generation]);t.appendRow(['seconds',duration])
  b.op('ca_status').text='GROWING | {} | t{} / {} | B STOP'.format(active['rule'],shown,active['generations'])
  if elapsed>=duration and op('/project1/final_pipeline').fetch('drawn_final',None)==active['observation_id']:
   store.transition(active['observation_id'],'displaying','print_ready');last_event=store.get(active['observation_id']);active=None;last_poll=0
   b.op('ca_status').text='PRINT READY | saved arrays; awaiting print dispatcher'
 except Exception as e:
  b.par.Runrgbca=False;b.op('ca_status').text=type(e).__name__+': '+str(e)
