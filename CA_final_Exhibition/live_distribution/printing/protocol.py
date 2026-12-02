"""Versioned 180-dpi ESC/P 24-pin packets. No ESC/POS, FF, cut or USB reset."""
import base64,hashlib,json,math
VERSION=1
FORM=1980  # 11 inches at 180 dpi
FORM95_WIDTH=84*18  # Whole 10-cpi columns inside the 9.5-inch tractor form.
MAX_ROW_WIDTH=1525  # Previously frozen packets can be wider.
MARGIN=90  # 0.5 inch above/below perforations; must calibrate physical TOF
_DARK_DIGIT=b'1'*128+b'0'*128
_BYTE_PIXELS=tuple(bytes((value>>bit)&1 for bit in range(7,-1,-1)) for value in range(256))

def canonical(p):return json.dumps(p,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(p):return hashlib.sha256(canonical(p)).hexdigest()
def validate(p):
 if p.get('version')!=VERSION or not isinstance(p.get('id'),str) or not 1<=len(p['id'])<=200:raise ValueError('Invalid packet identity')
 kind=p.get('kind')
 if kind=='row':
  w,h=p['width'],p['height']
  if type(w)is not int or type(h)is not int or not 1<=w<=MAX_ROW_WIDTH or not 1<=h<=600:raise ValueError('Invalid raster size')
  bits=base64.b64decode(p['bits'],validate=True)
  if len(bits)!=(w*h+7)//8:raise ValueError('Invalid raster data')
 elif kind=='feed':
  if type(p.get('dots'))is not int or not 1<=p['dots']<=1800:raise ValueError('Feed must be 1..1800 dots')
 elif kind!='align':raise ValueError('Unknown packet kind')
 return p

def bitmap_packet(id,pixels,width,height):
 if len(pixels)!=width*height:raise ValueError('Raster size mismatch')
 bits=bytearray()
 for start in range(0,len(pixels),8192):
  block=pixels[start:start+8192]
  if isinstance(block,(bytes,bytearray)):
   digits=block.translate(_DARK_DIGIT)
  else:
   digits=bytes(49 if value<128 else 48 for value in block)
  digits+=b'0'*(-len(digits)%8)
  bits.extend(int(digits,2).to_bytes(len(digits)//8,'big'))
 return validate(dict(version=VERSION,id=id,kind='row',width=width,height=height,bits=base64.b64encode(bits).decode()))
def feed_packet(id,mm):
 if not math.isfinite(mm) or not 0<mm<=254:raise ValueError('Feed range: >0..254 mm')
 return validate(dict(version=VERSION,id=id,kind='feed',dots=max(1,round(mm/25.4*180))))
def align_packet(id):return dict(version=VERSION,id=id,kind='align')
def advance(dots):
 out=bytearray()
 while dots:
  n=min(255,dots);out.extend(b'\x1bJ'+bytes([n]));dots-=n
 return bytes(out)
def encode(p,position):
 validate(p)
 if p['kind']=='align':
  # Operator first physically sets TOF. Initialization ONLY for this explicit action.
  return b'\x1b@\x1bP\x1bC\x00\x0b\x1bO\x1bU\x01\x1bl\x00\x1b3\x00\r\x1b2',0
 if position is None:raise ValueError('Align physical top of form before printing')
 if p['kind']=='feed':return b'\x1b3\x00\r'+advance(p['dots'])+b'\x1b2',(position+p['dots'])%FORM
 w,h=p['width'],p['height'];bits=base64.b64decode(p['bits']);bandheight=((h+23)//24)*24;total=bandheight+24
 if position<MARGIN:before=MARGIN-position
 elif position+total>FORM-MARGIN:before=FORM-position+MARGIN
 else:before=0
 # CR flushes graphics. A panel configured for automatic LF must not advance
 # the form in addition to the explicit ESC J distances.
 out=bytearray(b'\x1b3\x00\r')
 margin_offset=len(out)
 widest_band=0
 out.extend(advance(before))
 for top in range(0,h,24):
  # Each printer column is three vertical bytes. Expand only the current
  # row into byte lanes, then combine up to eight rows per vertical byte.
  band=bytearray(3*w)
  for group in range(3):
   first_y=top+group*8
   columns=0
   for y in range(first_y,min(h,first_y+8)):
    offset,skip=divmod(y*w,8)
    packed=bits[offset:((y+1)*w+7)//8]
    row=b''.join(map(_BYTE_PIXELS.__getitem__,packed))[skip:skip+w]
    columns |= int.from_bytes(row,'big') << (7-(y-first_y))
   band[group::3]=columns.to_bytes(w,'big')
  # The head returns to the left margin after every 24-pin band.
  # Drop only complete trailing white columns; retain the original paper motion.
  used_columns=(len(band.rstrip(b'\x00'))+2)//3
  if used_columns:
   widest_band=max(widest_band,used_columns)
   out.extend(b'\x1b*\x27'+used_columns.to_bytes(2,'little'))
   out.extend(memoryview(band)[:3*used_columns])
  out.extend(b'\r'+advance(24))
 out.extend(advance(24))
 out.extend(b'\x1b2')
 if widest_band>1440:
  # Only actual graphics beyond the normal 80 columns require a wider margin.
  out[margin_offset:margin_offset]=b'\x1bP\x1bQ'+bytes([(widest_band+17)//18])
 return bytes(out),(position+before+total)%FORM
