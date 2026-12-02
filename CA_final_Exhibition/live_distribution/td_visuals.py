"""Three read-only final visuals from the actual capture and frozen CA data."""
import time,json,base64,zlib,sys
import numpy as np
from pathlib import Path
from contextlib import closing
from functools import lru_cache
import sqlite3
from bisect import bisect_left,insort
ROOT=Path(project.folder).parent/'live_distribution'
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
# TouchDesigner's import hook resolves the adjacent status-text DAT first.
from importlib import import_module
PipelineStatus=import_module('pipeline_status').PipelineStatus
from seed_formation import (SeedFormation, FORMATION_SECONDS, LAST_TICK, SEED_X, SEED_Y,
                            SEED_SCALE, CHART_X, CHART_TITLE_Y)
status_files=PipelineStatus(ROOT/'.runtime')
frames={};last_tick=0
layout_ready=False
last_event_view=None
camera_labels=[]
last_camera_frame=None
camera_histograms=[]
from camera_identity import DEPTH_PALETTE, portrait_levels

def setup_camera_labels(b):
 header=b.op('capture_header')
 template=b.op('capture_footer')
 overlays=[header]
 for slot in range(4):
  pair=[]
  for role,y,size,font in [('id',295,10,'Malgun Gothic'),('values',337,9,'Consolas')]:
   name='capture_{}_{}'.format(role,slot+1)
   label=template if slot==0 and role=='id' else b.op(name)
   if label is None:
    label=b.create(textTOP,name)
    label.nodeX=template.nodeX-500-slot*240
    label.nodeY=template.nodeY-(0 if role=='id' else 200)
    label.viewer=False
   p=label.par
   p.outputresolution='custom';p.resolutionw=640;p.resolutionh=360
   p.font=font;p.fontsizexunit='pixels';p.fontsizex=size
   p.positionunit='pixels';p.positionx=12+slot*154;p.positiony=-y
   p.alignx='left';p.aligny='top';p.fontcolorr=1;p.fontcolorg=1;p.fontcolorb=1;p.bgalpha=0
   p.text=''
   pair.append(label);overlays.append(label)
  camera_labels.append(pair)
 comp=b.op('capture_compose')
 for connector in reversed(list(comp.inputConnectors)):connector.disconnect()
 for index,layer in enumerate(overlays+[b.op('capture_pixels')]):
  comp.inputConnectors[index].connect(layer)

def mask_histograms(rgb,masks,people):
 result=[]
 for slot,person in enumerate(people):
  counts=[person.get(ch+'_hist') for ch in 'rgb']
  if all(c is not None and len(c)==256 for c in counts):
   result.append(np.asarray(counts,np.int64))
  else:
   pixels=rgb[:,:,:3][masks[:,:,slot]>0]
   result.append(np.array([np.bincount(pixels[:,channel],minlength=256) for channel in range(3)]))
 return result

@lru_cache(maxsize=128)
def confirmed_number(database,observation_id):
 with closing(sqlite3.connect(database,uri=True)) as conn:
  row=conn.execute('SELECT rowid FROM events WHERE id=?',(observation_id,)).fetchone()
 return row[0] if row else None

@lru_cache(maxsize=16)
def capture_thumbnail(database,ident):
 levels=portrait_levels(database,ident)
 return None if levels is None else DEPTH_PALETTE[levels]

def draw_camera_card(image,slot,person,counts):
 x=12+slot*154
 area=image[289:359,x-2:x+142,:3]
 area[:]=area//4+12
 image[290:293,x:x+140,:3]=80
 image[290:293,x:x+int(140*person['progress']),:3]=[174,90,62]
 title=person['state'].replace('_',' ').capitalize()
 if person['state']=='observing':
  dots='..' if int(person['stable_seconds']*2)%2==0 else '...'
  title='Measuring RGB'+dots
 elif person['state']=='confirmed':
  title='RGB measured'
 values=[]
 # Fit separated square cells inside each 47-pixel channel slot.
 columns,rows,pitch=22,10,2
 bins=np.add.reduceat(counts,np.arange(columns)*256//columns,axis=1)
 heights=np.rint(rows*bins/max(1,int(bins.max())))
 filled=heights[:,None,:]>=np.arange(rows,0,-1)[None,:,None]
 for ch,(letter,color) in enumerate(zip('RGB',[(232,109,100),(129,208,143),(123,168,242)])):
  left=x+47*ch
  dots=image[333-rows*pitch:333:pitch,left+1:left+columns*pitch:pitch,:3]
  np.copyto(dots,np.asarray(color,np.uint8),where=filled[ch,:,:,None])
  total=int(counts[ch].sum())
  if total:
   lo,hi=np.searchsorted(counts[ch].cumsum(),[(total+9)//10,(9*total+9)//10])
   values.append('{}{}–{}'.format(letter,lo,hi))
  else:values.append(letter+' —')
 return title,''.join(f'{v:<9}' for v in values).rstrip()

MEDIA_WIDTH=160
MEDIA_HEIGHT=90
CELL_PITCH=5
HIST_COLUMNS=MEDIA_WIDTH//CELL_PITCH
HIST_LEVELS=MEDIA_HEIGHT//CELL_PITCH
PANEL_GAP=16
PHOTO_LEFT=(1280-4*MEDIA_WIDTH-3*PANEL_GAP)//2
CHART_RIGHT=tuple(PHOTO_LEFT+MEDIA_WIDTH+i*(MEDIA_WIDTH+PANEL_GAP) for i in (1,2,3))
TITLE_TOP=540
CHART_TOP=561
VALUE_TOP=658
METER_TOP=679
METER_ROW_GAP=29
MAIN_TOP=60

def fit_scenes(b):
 b.op('capture_compose').par.resolutionh=360
 for name,offset in [('capture_header',-4),('capture_footer',-302)]:
  p=b.op(name).par
  p.resolutionh=360;p.fontsizex=11;p.positionx=5 if name=='capture_header' else 12;p.positiony=offset
  p.fontcolorr=1;p.fontcolorg=1;p.fontcolorb=1
 camera_labels.clear()
 setup_camera_labels(b)
 for part in ('seed','glyph'):
  b.op(part+'_compose').par.resolutionw=1280
  for suffix,y in [('header',-8),('footer',-654)]:
   p=b.op(part+'_'+suffix).par
   p.resolutionw=1280;p.positionx=10 if suffix=='header' else 32;p.positiony=y;p.fontsizex=20
 axis=b.op('seed_axis').par
 axis.resolutionw=1280;axis.positionx=56;axis.positiony=-445
 axis.text=''
 p=b.op('seed_header').par
 p.font='Consolas';p.fontsizex=16;p.positionx=CHART_X;p.positiony=-CHART_TITLE_Y
 p.alignx='left';p.aligny='top'
 b.op('seed_footer').par.text=''
 b.op('glyph_footer').par.font='Malgun Gothic'
 footer=b.op('glyph_footer')
 footer.par.positionx=108;footer.par.positiony=-8
 footer.par.fontcolorr=1;footer.par.fontcolorg=1;footer.par.fontcolorb=1
 photo_id=b.op('glyph_photo_id')
 if photo_id is None:
  photo_id=b.copy(footer,name='glyph_photo_id')
  photo_id.nodeX=footer.nodeX;photo_id.nodeY=footer.nodeY-2100
 p=photo_id.par;p.alignx='right';p.positionx=PHOTO_LEFT+MEDIA_WIDTH-1280-4;p.positiony=-CHART_TOP
 p.typeface='Bold';p.fontsizex=16;p.fontcolorr=0;p.fontcolorg=0;p.fontcolorb=0;p.text=''
 layers=[b.op('glyph_header'),footer,photo_id]
 for i,ch in enumerate('rgb'):
  name='glyph_'+ch+'_legend'
  node=b.op(name)
  if node is None:
   node=b.copy(footer,name=name)
   node.nodeX=footer.nodeX+250*(i+1);node.nodeY=footer.nodeY-900
  p=node.par;p.alignx='right';p.positionx=CHART_RIGHT[i]-1280;p.positiony=-VALUE_TOP;p.fontsizex=13
  p.fontcolorr=0;p.fontcolorg=0;p.fontcolorb=0;p.text=''
  layers.append(node)
  name='glyph_'+ch+'_title'
  title=b.op(name)
  if title is None:
   title=b.copy(node,name=name)
   title.nodeX=node.nodeX;title.nodeY=node.nodeY-200
  title.par.alignx='right';title.par.positionx=CHART_RIGHT[i]-1280-4;title.par.positiony=-TITLE_TOP;title.par.typeface='Bold';title.par.fontsizex=16
  title.par.fontcolorr=1;title.par.fontcolorg=1;title.par.fontcolorb=1
  title.par.text=''
  layers.append(title)
 for i,name in enumerate(('birth','survival')):
  name='glyph_'+name+'_meter_label'
  label=b.op(name)
  if label is None:
   label=b.copy(b.op('glyph_g_legend'),name=name)
   label.nodeX=footer.nodeX+250*i;label.nodeY=footer.nodeY-1800
  label.par.alignx='right';label.par.positionx=CHART_RIGHT[1]-1280
  label.par.positiony=-(VALUE_TOP+i*METER_ROW_GAP)
  label.par.fontsizex=12;label.par.text=''
  layers.append(label)
 for i,word in enumerate(('seed','glyph')):
  name='glyph_heading_'+word
  heading=b.op(name)
  if heading is None:
   heading=b.copy(footer,name=name)
   heading.nodeX=footer.nodeX+250*i;heading.nodeY=footer.nodeY-1400
  p=heading.par
  p.alignx='center';p.positionx=-320+640*i;p.positiony=-(MAIN_TOP-35)
  p.typeface='Bold';p.fontsizex=22;p.text=word
  p.fontcolorr=0;p.fontcolorg=0;p.fontcolorb=0
  layers.append(heading)
 comp=b.op('glyph_compose')
 for con in reversed(list(comp.inputConnectors)):con.disconnect()
 for i,layer in enumerate(layers+[b.op('glyph_pixels')]):comp.inputConnectors[i].connect(layer)

def blank():return np.full((720,1280,4),255,np.uint8)
def glyph(dst,grid,x,y,scale,scale_x=None):
 a=255-np.asarray(grid,np.uint8)*255;a=np.repeat(np.repeat(a,scale,0),scale if scale_x is None else scale_x,1)
 dst[y:y+a.shape[0],x:x+a.shape[1],:3]=a[:,:,None]

class SeedGallery:
 def __init__(self,db):
  self.tiles={}
  self.order=[]
  self.event_keys={}
  self.last_rows=None
  self.observation=None
  self.arrived=None
  self.complete_at=None
  self.formation=None
  self.motion=None
  self.selected_index=0
  self.paint_key=None
  source=ROOT.parent/'experiments/center_seed_20261111/original_r/variable_gb/render-data.json'
  for row in json.loads(source.read_text(encoding='utf8'))['rows']:
   grid=np.zeros(1296,np.uint8)
   grid[row['states'][0]]=1
   self.add(grid.reshape(36,36),row['h'])
  import sqlite3
  from contextlib import closing
  if db.is_file():
   with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
    for ident,grid,h in conn.execute("select id,json_extract(payload,'$.seed_grid'),json_extract(payload,'$.r_hist') from events order by rowid"):
     self.event_keys[ident]=self.add(json.loads(grid),json.loads(h))

 def add(self,grid,h):
  grid=np.asarray(grid,dtype=np.uint8)
  key=np.packbits(grid).tobytes()
  if key not in self.tiles:
   median=int(np.searchsorted(np.cumsum(h),(sum(h)+1)//2))
   self.tiles[key]=(median,grid)
   insort(self.order,(median,key))
  return key

 def event_key(self,row):
  ident=row['observation_id']
  if ident not in self.event_keys:self.event_keys[ident]=self.add(row['seed_grid'],row['r_hist'])
  return self.event_keys[ident]
 def sync(self,rows):
  if rows is self.last_rows:return
  for row in rows:self.event_key(row)
  self.last_rows=rows
 def index(self,key):
  return bisect_left(self.order,(self.tiles[key][0],key))

 def draw(self,item,now):
  key=self.event_key(item) if item else None
  columns,pitch=14,45
  target=self.index(key) if key else 0
  ident=item['observation_id'] if item else None
  if self.motion is None or ident!=self.observation:
   self.motion=(now,self.selected_index,target)
   self.observation=ident;self.arrived=None
   self.complete_at=None;self.formation=SeedFormation(item) if item else None
  elif self.motion[2]!=target:
   # A newly catalogued seed can shift the selected tile while this visitor is active.
   self.motion=(*self.motion[:2],target)
  start,origin,end=self.motion
  tick=min(12,max(0,int((now-start)/2.4*12)))
  if tick==12 and self.arrived is None:self.arrived=now
  first_row,first_col=divmod(origin,columns)
  last_row,last_col=divmod(end,columns)
  row=round(first_row+(last_row-first_row)*tick/12)
  col=round(first_col+(last_col-first_col)*tick/12)
  self.selected_index=target if tick==12 else min(row*columns+col,len(self.order)-1)
  row,col=divmod(self.selected_index,columns)
  x,y=col*pitch,row*pitch
  view_height=720
  last_scroll=max(0,((len(self.order)+columns-1)//columns)*pitch-view_height)
  scroll=min(max(0,(row-6)*pitch),last_scroll)
  formation_tick=-1
  if key and self.arrived is not None:
   formation_tick=min(LAST_TICK,int((now-self.arrived)*LAST_TICK/FORMATION_SECONDS))
  fade=(0,92,165,205)[min(tick,3)] if key else 0
  stamp=(ident,key,x,y,scroll,len(self.order),formation_tick,fade)
  if stamp==self.paint_key:return None
  self.paint_key=stamp
  img=blank();view=img[:view_height,12:12+columns*pitch,:3]
  for r in range(scroll//pitch,(scroll+view_height-1)//pitch+1):
   top=r*pitch-scroll+4
   for c,(median,k) in enumerate(self.order[r*columns:(r+1)*columns]):
    lo=max(0,-top);hi=min(36,view_height-top)
    if hi>lo:
     left=c*pitch+4
     ink=0
     if fade and not (self.formation.family_band[0]<=median<=self.formation.family_band[1]):
      # The same stored shape may have been catalogued under a different R value.
      if k!=key or self.arrived is None:ink=fade
     view[top+lo:top+hi,left:left+36]=(255-(255-ink)*self.tiles[k][1][lo:hi])[:,:,None]
  grid=None
  if key:
   lo=y-scroll
   for a,b,l,r in [(lo,lo+2,x,x+pitch),(lo+pitch-2,lo+pitch,x,x+pitch),(lo,lo+pitch,x,x+2),(lo,lo+pitch,x+pitch-2,x+pitch)]:
    if min(b,view_height)>max(a,0):view[max(a,0):min(b,view_height),l:r]=[174,90,62]
   if formation_tick>=0:
    ink=self.formation.seed_ink(formation_tick)
    size=36*SEED_SCALE
    area=img[SEED_Y:SEED_Y+size,SEED_X:SEED_X+size,:3]
    area.reshape(36,SEED_SCALE,36,SEED_SCALE,3)[:]=ink[:,None,:,None,None]
    if formation_tick==LAST_TICK and self.complete_at is None:self.complete_at=now
   elif self.selected_index!=target:
    grid=self.tiles[self.order[self.selected_index][1]][1]
   self.formation.draw_chart(img,formation_tick)
  if grid is not None:
   glyph(img,grid,SEED_X,SEED_Y,SEED_SCALE)
  img[:,651:652,:3]=205
  return img

gallery=None

growth_clock=0
idle_event=None
idle_since=0

drawn_cells=None

def draw_cell_generation(canvas,event,step,phase):
 global drawn_cells
 state=np.asarray(event['states'][step],dtype=np.uint8)
 if phase>0 and step<event['generations']:
  following=np.asarray(event['states'][step+1],dtype=np.uint8)
  ys,xs=np.nonzero(state!=following)
  if ys.size:
   # Reveal adjacent flips together. Every decision uses the same previous generation.
   cy,cx=ys.mean(),xs.mean()
   distance=(ys-cy)**2+(xs-cx)**2
   order=np.argsort(distance,kind='stable')[:round(phase*ys.size)]
   state=state.copy()
   state[ys[order],xs[order]]=following[ys[order],xs[order]]
 glyph(canvas,state,708,MAIN_TOP,13,14)
 drawn_cells=state


class HistogramMotion:
 def __init__(self):
  self.ident=None
  self.started=0.
  self.bars=np.zeros((3,HIST_COLUMNS))
  self.origin=self.bars.copy()
  self.target=self.bars.copy()
  self.available=[False]*3
  self.delay=np.linspace(0,.30,HIST_COLUMNS)[None,:]+np.arange(3)[:,None]*.05

 def advance(self,event,now):
  ident=event['observation_id'] if event else None
  if ident!=self.ident:
   self.ident=ident
   self.started=now
   self.origin=self.bars.copy()
   self.target=np.zeros_like(self.bars)
   edges=np.arange(HIST_COLUMNS)*256//HIST_COLUMNS
   for i,ch in enumerate('rgb'):
    counts=event.get(ch+'_hist') if event else None
    self.available[i]=counts is not None
    if counts is None:self.origin[i]=0
    else:self.target[i]=np.add.reduceat(counts,edges)
   self.target=np.rint(self.target*HIST_LEVELS/max(1,self.target.max()))
  elapsed=max(0.,now-self.started)
  if elapsed>=1.2:
   self.bars=self.target
   return 36
  part=np.clip((elapsed-self.delay)/.8,0,1)
  eased=part*part*(3-2*part)
  self.bars=np.rint(self.origin+(self.target-self.origin)*eased)
  return int(elapsed*30)

histogram_motion=HistogramMotion()


badge_bounds={}

def paint_badge(canvas,node,text,top,left,right,color):
 # Measure only when the string changes. TouchDesigner includes font ascent in its TOP.
 cached=badge_bounds.get(node.name)
 if cached is None or cached[0]!=text or node.par.text.eval()!=text:
  node.par.positionx=right-canvas.shape[1]-4;node.par.positiony=-top;node.par.text=text
  node.cook(force=True)
  alpha=node.numpyArray(delayed=False)[::-1,:,3]
  ys,xs=np.where(alpha>0)
  if not ys.size:return
  # Align the visible ink, including for IDs whose last digit has a different bearing.
  dx=right-3-int(xs.max())
  node.par.positionx=node.par.positionx.eval()+dx
  node.par.positiony=int(ys.min())-2*top
  cached=(text,max(left,int(xs.min())+dx-4),right,int(ys.max()-ys.min())+2)
  badge_bounds[node.name]=cached
 _,x0,x1,height=cached
 canvas[top:top+height,x0:x1,:3]=color


def draw_meter(canvas,x,y,width,ratio):
 columns=width//CELL_PITCH
 ratio=float(np.clip(ratio,0,1))
 filled=round(columns*ratio)
 if 0<ratio<1:
  filled=min(columns-1,max(1,filled))
 # Match the histogram grid: a white leading gutter and a 4px square.
 row=canvas[y+1:y+5,x:x+columns*CELL_PITCH,:3].reshape(4,columns,CELL_PITCH,3)
 row[:]=255
 row[:,:,1:,:]=230
 row[1:3,:,2:4,:]=255
 row[:,columns-filled:,1:,:]=0


# Each digit uses the same 3×5 matrix, drawn at two pixels per cell.
_digit_rows=(
 ('111','101','101','101','111'),('010','110','010','010','111'),
 ('111','001','111','100','111'),('111','001','111','001','111'),
 ('101','101','111','001','001'),('111','100','111','001','111'),
 ('111','100','111','101','111'),('111','001','010','010','010'),
 ('111','101','111','101','111'),('111','101','111','001','111'),
)
DIGITS=(np.array([[list(row) for row in digit] for digit in _digit_rows])=='1').repeat(2,axis=1).repeat(2,axis=2)

def draw_number(canvas,label,right,value,places,top=VALUE_TOP):
 digits=str(value)
 height=18
 width=max(height,8*max(places,len(digits))+4)
 box=canvas[top:top+height,right-width:right,:3]
 box[:]=222
 box[1:-1,1:-1]=255
 left=(width-(8*len(digits)-2))//2
 for digit in digits:
  box[4:14,left:left+6][DIGITS[int(digit)]]=0
  left+=8
 offset=right-canvas.shape[1]-width-5
 if label.par.positionx.eval()!=offset:label.par.positionx=offset


def update_growth(b,engine,now):
 global growth_clock,idle_event,idle_since,last_event_view
 if now-growth_clock<1/30:return
 growth_clock=now
 growing=engine.active is not None and engine.shown>=0
 waiting=engine.active is not None and not growing
 current=(engine.records[-1] if engine.records else None) if waiting else (engine.active or engine.last_event)
 ident=current['observation_id'] if current else None
 total=current['generations'] if current else 0
 replay=False
 if waiting:
  step=total;fraction=0
 elif growing:
  idle_event=None
  step=max(0,engine.shown)
  position=engine.elapsed*(total+1)/max(.001,engine.duration)
  fraction=min(1,max(0,position-step)) if step<total else 0
 else:
  if idle_event!=ident:idle_event=ident;idle_since=now
  elapsed=now-idle_since-3
  position=(elapsed%(total*1.1+3))/1.1 if current and elapsed>=0 else total
  step=min(total,int(position));fraction=position-step if step<total else 0
  replay=step<total
 phase=round(fraction*24)/24
 seed_number=gallery.index(gallery.event_key(current))+1 if current else None
 graph_tick=histogram_motion.advance(current,now)
 stamp=(ident,step,growing,phase,replay,seed_number,graph_tick)
 if last_event_view==stamp:return
 ca=blank()
 if current:
  glyph(ca,current['seed_grid'],68,MAIN_TOP,13,14)
  draw_cell_generation(ca,current,step,phase)
  ca[MAIN_TOP-24:MAIN_TOP+462,639:641,:3]=217
  # Keep the history centered and fit the seed plus up to 12 generations.
  spacing=min(52,(468-36)//max(step,1))
  for i,grid in enumerate(current['states'][:step+1]):
   y=MAIN_TOP+(468-36-step*spacing)//2+i*spacing;glyph(ca,grid,24,y,1)
   if i==step:ca[y:y+36,17:20,:3]=0
  database=engine.paths()[0].as_uri()+'?mode=ro'
  thumb=capture_thumbnail(database,ident)
  number=confirmed_number(database,ident)
  if thumb is not None:ca[CHART_TOP:CHART_TOP+MEDIA_HEIGHT,PHOTO_LEFT:PHOTO_LEFT+MEDIA_WIDTH,:3]=thumb[:,:,None]
  if thumb is not None and number is not None:
   paint_badge(ca,b.op('glyph_photo_id'),f'ID {number}',CHART_TOP,PHOTO_LEFT,PHOTO_LEFT+MEDIA_WIDTH,255)
  else:b.op('glyph_photo_id').par.text=''
  # On the final hold, keep the counts from the last completed transition.
  source_step=step if step<total else max(0,step-1)
  prior=np.asarray(current['states'][source_step],dtype=np.uint8)
  births=np.count_nonzero((prior==0)&(drawn_cells==1))
  survivors=np.count_nonzero((prior==1)&(drawn_cells==1))
  details=['Seed','','Generation']
  for i,ch in enumerate('rgb'):
   right=CHART_RIGHT[i]
   title=ch.upper()+(' distribution' if histogram_motion.available[i] else ' · No histogram')
   paint_badge(ca,b.op('glyph_'+ch+'_title'),title,TITLE_TOP,right-MEDIA_WIDTH,right,0)
   if histogram_motion.available[i]:
    # Columns run from dark to bright. Frequency rises from the bottom baseline.
    levels=histogram_motion.bars[i][None,:]>=np.arange(HIST_LEVELS,0,-1)[:,None]
    chart=ca[CHART_TOP:CHART_TOP+MEDIA_HEIGHT,right-MEDIA_WIDTH:right,:3]
    tiles=chart.reshape(HIST_LEVELS,CELL_PITCH,HIST_COLUMNS,CELL_PITCH,3)
    tiles[:,:CELL_PITCH-1,:,1:,:]=np.where(levels,0,255)[:,None,:,None,None]
    chart[-1]=222
   label=details[i]
   legend=b.op('glyph_'+ch+'_legend')
   if legend.par.text.eval()!=label:
    legend.par.text=label
   if ch=='r':draw_number(ca,legend,right,seed_number,3)
   if ch=='b':draw_number(ca,legend,right,step,1)
  living=max(1,births+survivors)
  for i,(key,caption,count) in enumerate((('birth','New pixels',births),('survival','Surviving pixels',survivors))):
   label=b.op('glyph_'+key+'_meter_label')
   if label.par.text.eval()!=caption:label.par.text=caption
   right=CHART_RIGHT[1]
   draw_number(ca,label,right,count,4,VALUE_TOP+i*METER_ROW_GAP)
   draw_meter(ca,right-MEDIA_WIDTH,METER_TOP+i*METER_ROW_GAP,MEDIA_WIDTH,count/living)
  draw_meter(ca,CHART_RIGHT[2]-MEDIA_WIDTH,METER_TOP,MEDIA_WIDTH,(step+phase)/max(1,total))
 else:
  b.op('glyph_photo_id').par.text=''
  for key in ('birth','survival'):b.op('glyph_'+key+'_meter_label').par.text=''
  for ch in 'rgb':
   for role in ('title','legend'):b.op('glyph_'+ch+'_'+role).par.text=''
 put('glyph_pixels',ca)
 b.op('glyph_footer').par.text=''
 last_event_view=stamp
 if growing and step==total and b.fetch('drawn_final',None)!=ident:
  b.op('out_glyph').cook(force=True);b.store('drawn_final',ident)

def put(name,p):
 frames[name]=np.ascontiguousarray(p[::-1]);parent().op(name).cook(force=True)
def onStart():pass

def onFrameStart(frame):
 global last_tick,layout_ready,last_event_view,last_camera_frame,camera_histograms,gallery
 now=time.monotonic()
 b=parent();engine=op('/project1/glyph_grid_system/rgb_ca_runtime').module
 try:
  if not layout_ready:
   fit_scenes(b)
   layout_ready=True
  if gallery is None:gallery=SeedGallery(engine.paths()[0])
  gallery.sync(engine.queue_info.get('items',[]))
  update_growth(b,engine,now)
  if now-last_tick<.1:return
  last_tick=now;seg=op('/project1/segmentation')
  result=seg.fetch('distribution_result',{})
  inp=seg.op('input_runtime').module
  fresh=bool(seg.par.Enable.eval() and inp.last_good and now-inp.last_good<2)
  people=result.get('people',[]) if fresh else []
  capture=np.full((360,640,4),18,np.uint8);capture[:,:,3]=255
  depth_grid=result.get('depth_grid') if fresh else None
  if depth_grid:
   levels=np.frombuffer(base64.b64decode(depth_grid,validate=True),dtype=np.uint8).reshape(180,320)
   capture.reshape(180,2,320,2,4)[:,:,:,:,:3]=DEPTH_PALETTE[levels[:,::-1]][:,None,:,None,None]
  # input_runtime publishes these two arrays together after validating the reply's frame ID.
  frame_id=result.get('frame_id') if fresh else None
  if frame_id!=last_camera_frame:
   camera_histograms=mask_histograms(inp.frames['source_frame'],inp.frames['instance_masks'],people) if people else []
   last_camera_frame=frame_id
  for slot,(label,numbers) in enumerate(camera_labels):
   title=values=''
   if slot<len(people) and slot<len(camera_histograms):
    title,values=draw_camera_card(capture,slot,people[slot],camera_histograms[slot])
   label.par.text=title;numbers.par.text=values
  current=engine.active or engine.last_event
  seed_image=gallery.draw(current,now)
  if seed_image is not None:
   b.op('seed_header').par.text='R distribution' if current else ''
   put('seed_pixels',seed_image)
  if engine.active and gallery.complete_at is not None and now-gallery.complete_at>=.65:
   ident=engine.active['observation_id']
   if b.fetch('seed_selected',None)!=ident:
    b.op('out_seed').cook(force=True)
    engine.store.remember_seed_number(ident,gallery.selected_index+1)
    b.store('seed_selected',ident)
  generation=engine.shown if engine.active else (current['generations'] if current else 0)
  detected=result.get('detected_count',len(people)) if fresh else 0
  b.op('capture_header').par.text='1 person' if detected==1 else f'{detected} people'
  b.op('glyph_header').par.text=''
  put('capture_pixels',capture)
  state=dict(updated_at=time.time(),frame_id=result.get('frame_id'),camera_live=fresh,processing_ms=result.get('processing_ms'),people=[{k:v for k,v in p.items() if k not in ('mask','r_hist','g_hist','b_hist','channel_sums')} for p in people],queue={k:v for k,v in engine.queue_info.items() if k!='items'},active_id=engine.active['observation_id'] if engine.active else None,generation=generation,current=current,printer=print_state())
  status_files.publish(state,now)
  b.op('pipeline_status').text='Capture → R seed → G growth / B stop | pending {}/12 | {}'.format(engine.queue_info.get('pending',0),state['printer'].get('state','not_started').upper())
 except Exception as e:b.op('pipeline_status').text=type(e).__name__+': '+str(e)


def print_state():
 try:
  p=ROOT/'.runtime/printing.json'
  data=json.loads(p.read_text(encoding='utf-8'))
  if time.time()-data.get('updated_at',0)>15:return dict(state='dispatcher_offline',last=data.get('state'))
  return data
 except Exception:return dict(state='not_started')
