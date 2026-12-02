"""TD scheduler: freeze one observation, show actual generations, commit once."""
import sys
import time
from pathlib import Path
import numpy as np

ROOT=Path(project.folder).parent / 'td_RGB_GLYPHS'
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
import rgb_ca as ca

active=None
records=None
elapsed=0.0
last_clock=None
last_poll=0.0
shown=-1
duration=5.0
frames={}


def paths():
    folder=Path(project.folder,'td_pipeline')
    return folder/'observations.sqlite3', folder/'ca_glyphs.sqlite3'


def upload(name, grid):
    gray=np.asarray(grid,dtype=np.uint8)*255
    pixels=np.empty((*gray.shape,4),np.uint8)
    pixels[:,:,:3]=gray[:,:,None]; pixels[:,:,3]=255
    frames[name]=np.ascontiguousarray(pixels[::-1])
    parent().op(name).cook(force=True)


def update_archive():
    upload('rgb_archive_snapshot',ca.archive_grid(records))
    table=parent().op('ca_records')
    table.clear()
    table.appendRow(['index','observation_id','seed_id','r','g','b','rule','generations','signature'])
    for i,r in enumerate(records,1):
        table.appendRow([i,r['observation_id'],r['seed_id'],*r['rgb'],r['rule'],r['generations'],r['signature']])


def show_settings(glyph, generation):
    table=parent().op('ca_current')
    table.clear()
    table.appendRow(['parameter','value'])
    for key in ('observation_id','seed_id','base_structure','rgb','rule','mapping_version'):
        table.appendRow([key,str(glyph[key])])
    table.appendRow(['generation',generation])
    table.appendRow(['generations',glyph['generations']])
    table.appendRow(['seconds',duration])


def onStart():
    parent().par.Runrgbca=False


def onFrameStart(frame):
    global active,records,elapsed,last_clock,last_poll,shown,duration
    b=parent()
    now=time.monotonic()
    dt=0 if last_clock is None else min(.1,max(0,now-last_clock))
    last_clock=now
    try:
        source,output=paths()
        if records is None:
            records=ca.completed(output)
            update_archive()
            if records:
                upload('rgb_ca_state',records[-1]['final_grid'])
                upload('rgb_seed_array',records[-1]['seed_grid'])
                show_settings(records[-1],records[-1]['generations'])
        if not b.par.Runrgbca.eval():
            b.op('ca_status').text='PAUSED | completed {}'.format(len(records))
            return
        if active is None:
            if now-last_poll < 1: return
            last_poll=now
            done={r['observation_id'] for r in records}
            queued=ca.read_observations(source)
            item=next(((i,r) for i,r in enumerate(queued) if r['observation_id'] not in done),None)
            if item is None:
                b.op('ca_status').text='WAITING | completed {} | no new saved RGB'.format(len(records))
                return
            sequence,observation=item
            active=ca.build_glyph(observation,sequence,int(b.par.Cagenerations.eval()))
            duration=float(b.par.Glyphseconds.eval())
            elapsed,shown=0.0,-1
            upload('rgb_seed_array',active['states'][0])
            for name,counts in [('glyph_birth_rule_36',active['birth']),('glyph_survival_rule_36',active['survival'])]:
                for i in range(9):
                    getattr(b.op(name).par,'const{}value'.format(i)).val=int(i in counts)
        else:
            elapsed+=dt
        generation=ca.generation_at(elapsed,duration,active['generations'])
        if generation != shown:
            upload('rgb_ca_state',active['states'][generation])
            show_settings(active,generation)
            shown=generation
            b.op('ca_status').text='EVOLVING | seed {} | {} | generation {}/{}'.format(
                active['seed_id'],active['rule'],generation,active['generations'])
        if elapsed >= duration:
            ca.save_completed(output,active)
            records=ca.completed(output)
            update_archive()
            b.op('ca_status').text='SAVED | completed {} | seed {}'.format(len(records),active['seed_id'])
            active=None
    except Exception as exc:
        b.par.Runrgbca=False
        b.op('ca_status').text=type(exc).__name__+': '+str(exc)
