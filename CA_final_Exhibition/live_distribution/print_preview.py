"""One-person row from immutable arrays; produces a PNG, sends nothing to printer."""
from pathlib import Path
import argparse
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from runtime_paths import font_path
from core import Store,signature
ROOT=Path(__file__).resolve().parent
GRAPH_WIDTH=432
CELL_DOTS=7
# 9.5-inch stock, 14 mm tractor strips, head origin 13 mm from the left edge.
# The installed form prints toward the right, so allow more room on the glyph side.
TRACTOR_STRIP_MM=14
HEAD_ORIGIN_DOTS=round(13*180/25.4)
FORM_ROW_LEFT=round((TRACTOR_STRIP_MM+3)*180/25.4)-HEAD_ORIGIN_DOTS
FORM_ROW_RIGHT=round(9.5*180)-round((TRACTOR_STRIP_MM+8)*180/25.4)-HEAD_ORIGIN_DOTS

def seed_label(record):
 number=record.get('seed_number')
 return f'seed {number}' if number is not None else 'seed'

def draw_id(draw,xy,number,font):
 draw.text(xy,f'ID {int(number)}',font=font,fill='black',anchor='lt',stroke_width=1,stroke_fill='black')

def draw_rgb_distribution(draw,record,x,top,width,row_height,font):
 """Draw the measured channel envelopes on a common scale at ribbon resolution."""
 histograms=[]
 for ch in 'rgb':
  counts=record.get(ch+'_hist')
  histograms.append(None if counts is None else np.asarray(counts,np.int64).reshape(128,2).sum(axis=1))
 peak=max([1]+[int(h.max()) for h in histograms if h is not None])
 graph_x=x+22
 last_x=x+width-2
 for row,(letter,hist) in enumerate(zip('RGB',histograms)):
  middle=top+row*row_height+row_height//2
  draw.text((x,middle),letter,font=font,fill='black',anchor='lm')
  if hist is None:
   draw.text((graph_x,middle),'N/A',font=font,fill='black',anchor='lm')
   continue
  bottom=top+(row+1)*row_height-5
  for i in np.flatnonzero(hist):
   dx=graph_x+round(int(i)*(last_x-graph_x)/127)
   dy=bottom-round(int(hist[i])*(row_height-9)/peak)
   draw.rectangle((dx,dy,dx+1,dy+1),fill='black')
 for fraction,label,anchor in [(0,'0','lt'),(128/255,'128','mt'),(1,'255','rt')]:
  dx=graph_x+round(fraction*(last_x+1-graph_x))
  draw.text((dx,top+3*row_height+6),label,font=font,fill='black',anchor=anchor)

def glyph_panel(grid,title,font,height):
 grid=np.asarray(grid,np.uint8)
 cols=np.flatnonzero(grid.any(axis=0))
 ink_width=CELL_DOTS*int(cols[-1]-cols[0]+1) if cols.size else 0
 width=max(ink_width,font.getbbox(title)[2])
 panel=Image.new('L',(width,height),255)
 ImageDraw.Draw(panel).text((0,2),title,font=font,fill=0,anchor='lt')
 if cols.size:
  cells=Image.fromarray(255-255*grid[:,cols[0]:cols[-1]+1])
  panel.paste(cells.resize((ink_width,grid.shape[0]*CELL_DOTS),Image.Resampling.NEAREST),(width-ink_width,32))
 left,_,right,_=panel.point(lambda p:255 if p<128 else 0).getbbox()
 return panel.crop((left,0,right,height))

def render_form_row(record, audience_number, width):
 """Render directly on the 180-dpi tractor form. Preserve all occupied CA cells."""
 if signature(record['final_grid'])!=record['signature']:raise ValueError('Final signature mismatch')
 img=Image.new('L',(width,288),'white')
 draw=ImageDraw.Draw(img)
 face=font_path()
 font=ImageFont.truetype(face,23) if face else ImageFont.load_default(size=23)
 small=ImageFont.truetype(face,18) if face else ImageFont.load_default(size=18)
 left=FORM_ROW_LEFT
 draw_id(draw,(left+1,2),audience_number,font)
 draw.text((left,45),'RGB DISTRIBUTION',font=font,fill=0,anchor='lt')
 draw_rgb_distribution(draw,record,left,76,GRAPH_WIDTH,51,small)
 draw.text((left,262),'RGB '+str(record['rgb_u8']),font=font,fill=0,anchor='lt')
 seed=glyph_panel(record['seed_grid'],seed_label(record),font,img.height)
 final=glyph_panel(record['final_grid'],'glyph',font,img.height)
 arrow=Image.new('L',(64,img.height),255)
 pen=ImageDraw.Draw(arrow)
 pen.line((0,158,63,158),fill=0,width=3)
 pen.line([(53,149),(63,158),(53,167)],fill=0,width=3)
 # Anchor the last inked column to the right inset, even for narrow glyphs.
 x=img.crop((0,0,left+GRAPH_WIDTH,img.height)).point(lambda p:255 if p<128 else 0).getbbox()[2]
 panels=(seed,arrow,final)
 space=min(width,FORM_ROW_RIGHT)-x-sum(panel.width for panel in panels)
 if space<0:raise ValueError('Print panels exceed the available width')
 gap,extra=divmod(space,3)
 for i,panel in enumerate(panels):
  x+=gap+(i<extra)
  img.paste(panel,(x,0))
  x+=panel.width
 return img.point(lambda p:0 if p<128 else 255)

def render(record, audience_number=None, *, mode='RGB'):
 if signature(record['final_grid'])!=record['signature']:raise ValueError('Final signature mismatch')
 img=Image.new(mode,(1800,400),'white');d=ImageDraw.Draw(img)
 font=ImageFont.truetype(font_path(),22) if font_path() else ImageFont.load_default(size=22)
 small=ImageFont.truetype(font_path(),16) if font_path() else ImageFont.load_default(size=16)
 if audience_number is not None:draw_id(d,(31,4),audience_number,font)
 d.text((30,45),'RGB DISTRIBUTION',fill='black',font=font)
 draw_rgb_distribution(d,record,30,86,GRAPH_WIDTH,62,small)
 d.text((30,310),'RGB '+str(record['rgb_u8']),fill='black',font=font)
 for x,key,label in [(670,'seed_grid',seed_label(record)),(1280,'final_grid','glyph')]:
  d.text((x,20),label,fill='black',font=font)
  a=Image.fromarray(255-np.asarray(record[key],np.uint8)*255).resize((288,288),Image.Resampling.NEAREST);img.paste(a,(x,65))
 d.text((1040,195),'->',fill='black',font=font)
 return img
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--id',required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 store=Store(ROOT/'data/events.sqlite3');r=store.get(args.id)
 if not r:raise SystemExit('Unknown observation')
 from contextlib import closing
 with closing(store.connect()) as db:number=db.execute('SELECT rowid FROM events WHERE id=?',(args.id,)).fetchone()[0]
 args.output.parent.mkdir(parents=True,exist_ok=True);render(r,number).save(args.output);print(args.output)
