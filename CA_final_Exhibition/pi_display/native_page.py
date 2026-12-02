"""One 9.5x11-inch ESC/P sheet matching the existing PDF layout."""
from pathlib import Path
from print_sheet import library_sheet


def page_job():
    glyphs=library_sheet()['glyphs']
    # Keep the proven 60-dpi command; rounded cell edges approximate 0.9 mm.
    dot=lambda mm: round(mm*60/25.4)
    left=dot((241.3-180)/2)
    top=dot(10)
    width=left+dot(180)
    height=((top+dot(252)+7)//8)*8
    assert width/60*25.4 < 220 and height/60*25.4 < 279.4
    pixels=[bytearray(width) for _ in range(height)]
    for index,glyph in enumerate(glyphs):
        for y,row in enumerate(glyph['grid']):
            for x,cell in enumerate(row):
                gx=2+(index%5)*40+x
                gy=2+(index//5)*40+y
                x0,x1=left+dot(gx*.9),left+dot((gx+1)*.9)
                y0,y1=top+dot(gy*.9),top+dot((gy+1)*.9)
                if cell=='1':
                    for yy in range(y0,y1):
                        pixels[yy][x0:x1]=b'\x01'*(x1-x0)
                assert pixels[y0][x0]==int(cell)
    # Initialize, set 11-inch form, cancel perforation skip, unidirectional.
    data=bytearray(b'\x1b@\x1bC\x00\x0b\x1bO\x1bU\x01\x1b3\x18\r')
    start=len(data)
    for y in range(0,height,8):
        data.extend(bytes((27,42,0,width%256,width//256)))
        data.extend(sum(pixels[y+b][x] << (7-b) for b in range(8)) for x in range(width))
        data.extend(b'\r\n')
    data.extend(b'\x1b2\x1bU\x00\x0c')
    # Decode every emitted column to catch packing and spacing errors.
    offset=start
    for y in range(0,height,8):
        assert data[offset:offset+5]==bytes((27,42,0,width%256,width//256))
        for x,value in enumerate(data[offset+5:offset+5+width]):
            for b in range(8):
                assert ((value>>(7-b))&1)==pixels[y+b][x]
        assert data[offset+5+width:offset+7+width]==b'\r\n'
        offset+=width+7
    assert data[offset:]==b'\x1b2\x1bU\x00\x0c'
    assert len(glyphs)==35
    return bytes(data)


if __name__=='__main__':
    target=Path(__file__).resolve().parent/'exports/ca_glyphs_80C_5x7.escp'
    target.write_bytes(page_job())
    print(target, target.stat().st_size, 'bytes; 35 glyphs; one form feed; raster verified')
