import unittest,tempfile,json,base64
from pathlib import Path
from protocol import canonical, bitmap_packet, encode, feed_packet
from pi_receiver import Spool

class PrintingTests(unittest.TestCase):
 def check_graphics_roundtrip(self,width,height,pixels=None):
  # Includes control-byte values as pixel DATA; decoding must use command lengths.
  if pixels is None:pixels=bytes(0 if (x+y)%7==0 else 255 for y in range(height) for x in range(width))
  p=bitmap_packet('event:1',pixels,width,height)
  raw,advance=encode(p,90)
  out=bytearray([255])*len(pixels);i=0;top=0;widths=[];line_spacing=30;margin=1440
  while i<len(raw):
   if raw[i]==13:top+=line_spacing;i+=1;continue  # panel Auto LF on
   self.assertEqual(raw[i],27)
   if raw[i+1]==ord('3'):line_spacing=raw[i+2];i+=3;continue
   if raw[i+1]==ord('2'):line_spacing=30;i+=2;continue
   if raw[i+1]==ord('P'):i+=2;continue
   if raw[i+1]==ord('Q'):
    margin=18*raw[i+2];self.assertGreater(margin,1440);i+=3;continue
   if raw[i+1]==74:top+=raw[i+2];i+=3;continue
   self.assertEqual(raw[i+1:i+3],b'*\x27')
   w=int.from_bytes(raw[i+3:i+5],'little');widths.append(w);self.assertLessEqual(w,min(width,margin))
   data=raw[i+5:i+5+w*3];i+=5+w*3
   for x in range(w):
    for dy in range(24):
     if data[3*x+dy//8] & (128>>(dy%8)):
      self.assertLess(top+dy,height);out[(top+dy)*width+x]=0
  self.assertEqual(out,pixels);self.assertEqual(advance,90+24*((height+23)//24+1))
  self.assertEqual(90+top,advance)
  return widths
 def test_graphics_roundtrip_and_no_formfeed_command(self):
  for width,height in [(32,25),(1,1),(7,8),(17,49),(37,24),(1512,25)]:
   with self.subTest(width=width,height=height):self.check_graphics_roundtrip(width,height)
 def test_perforation_margin_and_feed(self):
  p=bitmap_packet('x',bytes([255])*1440*320,1440,320)
  _,end=encode(p,1890);self.assertEqual(end,450)
  _,end=encode(feed_packet('feed:1',25.4),1950);self.assertEqual(end,150)
 def test_blank_right_inset_does_not_emit_a_wide_margin_parameter(self):
  for last_x,wide in [(1331,False),(1439,False),(1440,True),(1511,True)]:
   pixels=bytearray([255])*1512;pixels[last_x]=0
   packet=bitmap_packet('wide',pixels,1512,1)
   raw,_=encode(packet,90)
   self.assertEqual(raw.startswith(b'\x1b3\x00\r\x1bP\x1bQ'),wide)
   self.assertEqual(self.check_graphics_roundtrip(1512,1,pixels),[last_x+1])
 def test_trailing_white_columns_and_empty_bands(self):
  width,height=37,96
  pixels=bytearray([255])*(width*height)
  for x,y in [(0,0),(4,0),(7,56),(36,95)]:pixels[y*width+x]=0
  self.assertEqual(self.check_graphics_roundtrip(width,height,pixels),[5,8,37])
  self.assertEqual(self.check_graphics_roundtrip(width,height,bytes([255])*(width*height)),[])
 def test_persistent_duplicate_and_conflict(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=Spool(Path(tmp)/'jobs.db');s.set_position(0);p=feed_packet('x',2);calls=[]
   s.submit(p);s.process(lambda b:calls.append(b));s.submit(p)
   self.assertEqual(Spool(s.path).status('x')['state'],'transferred');self.assertEqual(len(calls),1)
   with self.assertRaises(ValueError):s.submit(feed_packet('x',3))
 def test_partial_failure_blocks_next_and_never_retries(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=Spool(Path(tmp)/'jobs.db');s.set_position(0);s.submit(feed_packet('one',2));s.submit(feed_packet('two',2))
   def fail(data):raise OSError('partial USB write')
   s.process(fail);calls=[];s.process(lambda b:calls.append(b))
   self.assertEqual(s.status('one')['state'],'needs_review');self.assertEqual(s.status('two')['state'],'queued');self.assertFalse(calls)
 def test_crash_sending_requires_review(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=Spool(Path(tmp)/'jobs.db');s.set_position(0);s.submit(feed_packet('one',2))
   with s.connect() as db:db.execute("UPDATE jobs SET state='sending'")
   s=Spool(s.path);s.recover();self.assertEqual(s.status('one')['state'],'needs_review');self.assertIsNone(s.position())
 def test_explicit_align_can_precede_waiting_unaligned_row(self):
  from protocol import align_packet
  with tempfile.TemporaryDirectory() as tmp:
   s=Spool(Path(tmp)/'jobs.db');s.submit(feed_packet('one',2));s.submit(feed_packet('two',2));calls=[]
   s.process(lambda b:calls.append(b));self.assertFalse(calls)
   s.submit(align_packet('align:1'));s.process(lambda b:calls.append(b))
   self.assertEqual(s.status('align:1')['state'],'transferred');self.assertEqual(s.position(),0)
   self.assertEqual(s.status('one')['state'],'queued')
 def test_invalid_packets(self):
  with self.assertRaises(ValueError):feed_packet('x',-1)
  p=bitmap_packet('x',b'\xff'*32,8,4);p['bits']='AA=='
  with self.assertRaises(ValueError):encode(p,0)
if __name__=='__main__':unittest.main()
