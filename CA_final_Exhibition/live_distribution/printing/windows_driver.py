"""Explicit Windows GDI fallback. Installed device driver performs raster conversion.
Page-based fallback: EndPage can advance to the next driver-defined page.
Do not promise band-only feed until a custom short form is tested on the device.
"""
import sys

def printers():
 if sys.platform!='win32':raise RuntimeError('Installed Windows drivers are only available on Windows')
 import win32print
 return [p[2] for p in win32print.EnumPrinters(2|4)]
def send(image_path,printer_name,job_name):
 if sys.platform!='win32':raise RuntimeError('Windows driver fallback requires Windows')
 import win32print,win32ui
 from PIL import Image,ImageWin
 if printer_name not in printers():raise ValueError('Exact installed printer name required')
 # Require operator-set one-copy defaults; never silently use a default printer.
 handle=win32print.OpenPrinter(printer_name)
 try:mode=win32print.GetPrinter(handle,2)['pDevMode']
 finally:win32print.ClosePrinter(handle)
 if mode is not None and mode.Copies!=1:raise ValueError('Set this printer driver to one copy first')
 dc=win32ui.CreateDC();started=False
 try:
  dc.CreatePrinterDC(printer_name)
  with Image.open(image_path) as source:img=source.convert('RGB')
  dpi_x,dpi_y=dc.GetDeviceCaps(88),dc.GetDeviceCaps(90)
  printable_w,printable_h=dc.GetDeviceCaps(8),dc.GetDeviceCaps(10)
  # Frozen USB/Pi rows are rasterized at 180 dpi, including older 8-inch rows.
  width=min(round(img.width*dpi_x/180),printable_w)
  height=round(img.height/img.width*width*dpi_y/dpi_x)
  if height>printable_h:raise ValueError('Row does not fit driver paper form')
  job=dc.StartDoc(job_name);started=True
  dc.StartPage();dc.SetStretchBltMode(3)
  ImageWin.Dib(img).draw(dc.GetHandleOutput(),(0,0,width,height))
  dc.EndPage();dc.EndDoc();started=False
  return dict(state='spooled',spool_job_id=job,physical_print_confirmed=False,feed='driver page settings')
 except BaseException:
  if started:
   try:dc.AbortDoc()
   except Exception:pass
  raise
 finally:dc.DeleteDC()
