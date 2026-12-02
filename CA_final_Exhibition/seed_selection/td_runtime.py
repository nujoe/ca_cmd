"""Observe the CA engine and render seed selection without saving observations."""
import json,sys,time
from pathlib import Path
import numpy as np
ROOT=Path(project.folder).parent
for folder in [ROOT/'seed_selection',ROOT/'td_RGB_GLYPHS']:
    if str(folder) not in sys.path:sys.path.insert(0,str(folder))
import rgb_ca as ca
import view
seeds,items=ca.seed_library()
base=view.background(seeds)
pixels=base.copy()
last_tick=0
last_poll=0
preview=None
key=None
started=0
last_content=None


def onStart():
    global key
    key=None


def onFrameStart(frame):
    global pixels,last_tick,last_poll,preview,key,started,last_content
    now=time.monotonic()
    if now-last_tick<.1:return
    last_tick=now
    b=parent()
    try:
        engine=op('/project1/glyph_grid_system/rgb_ca_runtime').module
        records=engine.records or []
        if b.par.Source.eval()=='test':
            rgb=[float(getattr(b.par,n).eval())/255 for n in ['Testr','Testg','Testb']]
            data=dict(ca.map_rgb(rgb,0),observation_id='test')
            label='RGB 시험 / 기록하지 않음'
        elif engine.active is not None:
            data=engine.active
            label='현재 글리프의 실제 시드'
        elif records and records[-1].get('mapping_version')==ca.MAPPING_VERSION:
            data=records[-1]
            label='최근 완성 글리프의 실제 시드'
        else:
            if now-last_poll>1 or preview is None:
                observations=ca.read_observations(engine.paths()[0])
                done={r['observation_id'] for r in records}
                preview=next((r for r in observations if r['observation_id'] not in done),observations[-1] if observations else None)
                last_poll=now
            if preview is None:
                b.op('status').text='WAITING | 관객 RGB 대기'
                return
            data=dict(ca.map_rgb(preview['rgb'],0),observation_id=preview['observation_id'])
            label='저장된 RGB로 선택 미리보기'
        index=data.get('library_index')
        legacy=data.get('mapping_version')!=ca.MAPPING_VERSION
        if legacy:
            index=next((i for i,item in enumerate(items) if item['seed_id']==data['seed_id']),None)
        selected=data.get('seed_grid')
        if selected is None and 'states' in data:selected=data['states'][0]
        if selected is None:selected=seeds[index]
        new_key=(data['observation_id'],data['mapping_version'],data['seed_id'],index,tuple(data['rgb']))
        if new_key!=key:key,started=new_key,now
        confirmed=now-started>=.65
        state={'observation_id':data['observation_id'],'rgb':data['rgb'],'seed_id':data['seed_id'],
               'library_index':index,'mapping_version':data['mapping_version'],'rule':data['rule'],
               'birth':data['birth'],'survival':data['survival'],'source_label':label,'confirmed':confirmed}
        content=json.dumps(state,ensure_ascii=False)
        if content==last_content:return
        pixels=view.render(seeds,index,confirmed,np.asarray(selected,np.uint8),base,data['birth'],data['survival'])
        b.op('seed_pixels').cook(force=True)
        r,g,blue=[v*255 for v in data['rgb']]
        b.op('r_value').par.text='r  {:.3f}'.format(r)
        if legacy:
            calc='이전 생성 기록\n관측 순번 + R\n→ seed ID {}'.format(data['seed_id'])
        else:
            calc='{:.3f} ÷ 255\n= {:.6f}\n\n× 1024\n→ {}'.format(r,data['rgb'][0],index)
        b.op('r_mapping').par.text=calc
        b.op('selected_caption').par.text=('R → INDEX {:04d}'.format(index) if confirmed and index is not None else 'R → INDEX')
        b.op('selected_index').par.text='seed ID {}\n36 × 36 cells'.format(data['seed_id'])
        b.op('gb_rules').par.text='g  {:.3f}\n탄생 / {}'.format(g,', '.join(map(str,data['birth'])))
        b.op('survival_rules').par.text='b  {:.3f}\n생존 / {}'.format(blue,', '.join(map(str,data['survival'])))
        b.op('source_label').par.text=label
        b.op('selection_state').text=content
        b.op('status').text='SELECTED | '+data['rule']+' | '+label
        last_content=content
    except Exception as exc:
        b.op('status').text=type(exc).__name__+': '+str(exc)
