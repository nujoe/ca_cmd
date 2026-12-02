"""Small, deterministic RGB-to-CA experiment. No camera or TD dependencies."""
from contextlib import closing
from functools import lru_cache
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sqlite3
import sys
import numpy as np

# Reuse the actual structured seed engine used for the 1024-image experiment.
_spec = importlib.util.spec_from_file_location('structured_glyph_library',
    Path(__file__).resolve().parent.parent / 'td-mcp' / 'glyph_library.py')
_library = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _library
_spec.loader.exec_module(_library)
generate_seed = _library.generate_seed

BIRTH = ((3,), (3,6), (3,6,8), (3,6,7,8))
SURVIVAL = ((2,3), (2,3,8), (2,3,6,8), (2,3,5,6,7,8))
MAPPING_VERSION = 'rgb-ca-2-library1024'


@lru_cache(maxsize=1)
def seed_library():
    folder=Path(__file__).resolve().parent.parent/'td-mcp/generated/glyph_library_1024'
    seeds=np.asarray(json.loads((folder/'seeds.json').read_text()),np.uint8)
    items=json.loads((folder/'manifest.json').read_text())['items']
    if seeds.shape != (1024,36,36) or len(items)!=1024 or not np.isin(seeds,[0,1]).all():
        raise ValueError('Expected 1024 stored binary 36x36 seeds')
    if any(item['index']!=i for i,item in enumerate(items)):
        raise ValueError('Seed manifest order does not match library indices')
    seeds.setflags(write=False)
    return seeds,items


def map_rgb(rgb, sequence):
    if len(rgb) != 3 or any(isinstance(v,bool) or not isinstance(v,(float,int))
                           or not math.isfinite(v) or not 0 <= v <= 1 for v in rgb):
        raise ValueError('RGB must contain three finite values in 0..1')
    if isinstance(sequence,bool) or not isinstance(sequence,int) or not 0 <= sequence < 1000000:
        raise ValueError('Sequence must be an integer in 0..999999')
    index = min(1023,int(rgb[0]*1024))
    _,items=seed_library()
    item=items[index]
    birth, survival = BIRTH[min(3,int(rgb[1]*4))], SURVIVAL[min(3,int(rgb[2]*4))]
    return {'mapping_version':MAPPING_VERSION, 'rgb':list(rgb), 'sequence':sequence,
            'base_structure':item['base_structure'], 'seed_id':item['seed_id'],
            'library_index':index,
            'birth':list(birth), 'survival':list(survival),
            'rule':'B'+''.join(map(str,birth))+'/S'+''.join(map(str,survival))}


def step(state, birth, survival):
    state = np.asarray(state,dtype=np.uint8)
    if state.shape != (36,36) or not np.isin(state,[0,1]).all():
        raise ValueError('CA state must be a binary 36x36 array')
    if any(type(n) is not int or not 0 <= n <= 8 for n in [*birth,*survival]):
        raise ValueError('Neighbor counts must be integers in 0..8')
    padded=np.pad(state,1)
    neighbors=sum(padded[dy:dy+36,dx:dx+36] for dy in range(3) for dx in range(3)
                  if (dy,dx)!=(1,1))
    out=np.where(state,np.isin(neighbors,survival),np.isin(neighbors,birth)).astype(np.uint8)
    out[[0,-1],:]=0; out[:,[0,-1]]=0
    return out


def build_glyph(observation, sequence, steps=5):
    if type(steps) is not int or not 1 <= steps <= 30:
        raise ValueError('Generations must be in 1..30')
    if not isinstance(observation.get('observation_id'),str) or not observation['observation_id']:
        raise ValueError('Missing observation ID')
    result=map_rgb(observation['rgb'],sequence)
    states=[seed_library()[0][result['library_index']].copy()]
    for _ in range(steps):
        states.append(step(states[-1],result['birth'],result['survival']))
    result.update(observation_id=observation['observation_id'],states=states,generations=steps)
    return result


def generation_at(elapsed, seconds, steps):
    if not math.isfinite(seconds) or seconds <= 0 or steps < 1:
        raise ValueError('Positive duration and generations required')
    # Final generation receives a full display interval before committing.
    return min(steps,max(0,int(elapsed/seconds*(steps+1))))


def read_observations(path):
    path=Path(path)
    if not path.is_file(): return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
        return [json.loads(r[0]) for r in db.execute('SELECT payload FROM observations ORDER BY rowid LIMIT 100')]


def completed(path):
    path=Path(path)
    if not path.is_file(): return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
        return [json.loads(r[0]) for r in db.execute('SELECT payload FROM glyphs ORDER BY rowid')]


def save_completed(path, glyph):
    grid=glyph['states'][-1]
    payload={k:v for k,v in glyph.items() if k!='states'}
    payload.update(final_grid=grid.tolist(), seed_grid=glyph['states'][0].tolist(),
                   signature=hashlib.sha256(grid.tobytes()).hexdigest(),
                   completed_at=datetime.now(timezone.utc).isoformat())
    with closing(sqlite3.connect(path,timeout=.2)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS glyphs (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        db.execute('INSERT OR IGNORE INTO glyphs VALUES (?,?)',
                   (glyph['observation_id'],json.dumps(payload,allow_nan=False)))


def archive_grid(records):
    """Top-down array: latest page of 3x15, only completed glyphs."""
    atlas=np.ones((540,108),np.uint8)
    start=((len(records)-1)//45)*45 if records else 0
    for slot,record in enumerate(records[start:start+45]):
        row,col=divmod(slot,3)
        atlas[row*36:(row+1)*36,col*36:(col+1)*36]=1-np.asarray(record['final_grid'],np.uint8)
    return atlas
