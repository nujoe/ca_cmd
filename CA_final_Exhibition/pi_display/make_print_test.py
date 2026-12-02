"""One 9.5x11-inch sheet of existing glyphs, without captions or borders."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from print_sheet import library_sheet,PAPER_MM


def make_pdf(path):
    data=library_sheet()
    width,height = (value*mm for value in PAPER_MM)
    page=canvas.Canvas(str(path),pagesize=(width,height),pageCompression=1)
    page.setTitle('CA Glyphs - 9.5x11 inch - 5 columns')
    unit=.9*mm
    left,top=(width-180*mm)/2,height-10*mm
    page.setFillColorRGB(0,0,0)
    for index,glyph in enumerate(data['glyphs']):
        for y,row in enumerate(glyph['grid']):
            for x,cell in enumerate(row):
                if cell=='1':
                    page.rect(left+(2+index%5*40+x)*unit,top-(2+index//5*40+y+1)*unit,unit,unit,stroke=0,fill=1)
    page.showPage();page.save()


if __name__=='__main__':
    target=Path(__file__).resolve().parent/'exports/ca_glyphs_80C_9.5x11_5x7.pdf'
    target.parent.mkdir(exist_ok=True)
    make_pdf(target)
    print(target)
