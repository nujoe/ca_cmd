"""Independent display only; observe the existing CA runtime and saved records."""
import json
import sys
import time
from pathlib import Path
import numpy as np
import sqlite3
from functools import lru_cache
from contextlib import closing

ROOT = Path(project.folder).parent/'pi_display'
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
import display_data

pixels = np.full((256,1024,4),255,np.uint8)
last_tick = 0
last_write = 0
last_content = None
last_snapshot_key = None
revision = 0
replay_start = None
replay_key = None
replay_cache = None
last_source = None
epoch_db = None
cached_epoch = ''
last_stored_epoch = None


def history_epoch(panel, db_path):
    global epoch_db, cached_epoch, last_stored_epoch
    fetch = getattr(panel, 'fetch', None)
    stored = fetch('operator_history_epoch', None) if fetch else None
    if epoch_db != db_path:
        # The project may have saved older COMP storage. The database owns its epoch.
        if not db_path.is_file():
            return ''
        value = ''
        with closing(sqlite3.connect(db_path.as_uri()+'?mode=ro', uri=True, timeout=0)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_meta'").fetchone():
                row = db.execute("SELECT value FROM operator_meta WHERE name='epoch'").fetchone()
                value = row[0] if row else ''
        cached_epoch, epoch_db = value, db_path
    elif stored is not None and stored != last_stored_epoch:
        cached_epoch = stored
        audience_number.cache_clear()
    last_stored_epoch = stored
    return cached_epoch


@lru_cache(maxsize=256)
def audience_number(db_path, ident):
    with closing(sqlite3.connect(db_path.as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute('SELECT rowid FROM events WHERE id=?',(ident,)).fetchone()
    return row[0] if row else None


def onStart():
    global replay_start
    replay_start = None


def onFrameStart(frame):
    global pixels,last_tick,last_write,last_content,revision,replay_start,replay_key,replay_cache,last_source
    global last_snapshot_key
    now = time.monotonic()
    if now-last_tick < .05:
        return
    last_tick = now
    b = parent()
    try:
        engine = op('/project1/glyph_grid_system/rgb_ca_runtime').module
        records = engine.records or []
        source = b.par.Source.eval()
        columns = int(b.par.Columns.eval())
        layout = (source,columns,float(b.par.Seconds.eval()))
        if layout != last_source:
            replay_start = None
            last_source = layout
        active, generation = None,0
        live_cells = None
        if source == 'replay' and records:
            if replay_start is None:
                replay_start = now
            seconds = float(b.par.Seconds.eval())
            elapsed = now-replay_start
            index,local_time = display_data.replay_position(elapsed,seconds,len(records),columns)
            record = records[index]
            key = (record['observation_id'],record['signature'])
            if key != replay_key:
                replay_cache = display_data.replay_states(record,engine.ca.step)
                replay_key = key
            generation = engine.ca.generation_at(local_time,seconds,record['generations'])
            active = dict(record,states=replay_cache)
            visible = records[:index]
        else:
            visible = records
            visuals = op('/project1/final_pipeline/visual_runtime').module
            stamp = getattr(visuals,'last_event_view',None)
            live = engine.active
            if live and stamp and stamp[2] and stamp[0]==live['observation_id']:
                generation = stamp[1]
                states = list(live['states'])
                states[generation] = visuals.drawn_cells
                live_cells = visuals.drawn_cells.tobytes()
                active = dict(live,states=states)
            # Retain row alignment when the CA runtime returns only its recent history.
            info = engine.queue_info
            count = info.get('count',0)-sum(r['status'] in ('queued','displaying') for r in info.get('items',[]))
            take = count % columns if active else ((count-1) % columns+1 if count else 0)
            visible = records[-take:] if take else []
        db = engine.paths()[0]
        epoch = history_epoch(b, db)
        key = (layout, db, epoch, tuple((r['observation_id'], r['signature']) for r in visible),
               (active['observation_id'], active['signature'], generation) if active else None, live_cells)
        if key == last_snapshot_key:
            if now-last_write < 1:
                return
            content = last_content
            data = json.loads(content)
        else:
            data = display_data.snapshot(visible,active,generation,columns)
            for slot in data['slots']:
                slot['number'] = audience_number(db,slot['id'])
            data['mode'] = source
            data['history_epoch'] = epoch
            content = json.dumps(data,separators=(',',':'))
        if content != last_content:
            revision += 1
            gray = 255-np.asarray(display_data.raster(data),np.uint8)*255
            enlarged = np.repeat(np.repeat(gray,4,axis=0),4,axis=1)
            pixels = np.full((256,1024,4),255,np.uint8)
            y,x = (256-enlarged.shape[0])//2,(1024-enlarged.shape[1])//2
            pixels[y:y+enlarged.shape[0],x:x+enlarged.shape[1],:3] = enlarged[:,:,None]
            b.op('strip_pixels').cook(force=True)
            b.op('display_state').text = content
            last_content = content
        if content != getattr(onFrameStart,'written',None) or now-last_write>=1:
            data.update(revision=revision,updated_at=time.time())
            folder = ROOT/'.runtime'
            folder.mkdir(exist_ok=True)
            temporary = folder/'state.tmp'
            temporary.write_text(json.dumps(data,separators=(',',':')))
            temporary.replace(folder/'state.json')
            onFrameStart.written = content
            last_write = now
        b.op('display_status').text = '{} | {} columns | {} | generation {}/{}'.format(
            source.upper(),b.par.Columns.eval(),active['observation_id'] if active else 'latest completed',
            generation,active['generations'] if active else '-')
        last_snapshot_key = key
    except Exception as exc:
        b.op('display_status').text = type(exc).__name__+': '+str(exc)
