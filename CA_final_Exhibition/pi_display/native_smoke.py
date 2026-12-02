"""One saved glyph as ESC/P graphics; no device access or form feed."""
from print_sheet import library_sheet


def encode_smoke(rows):
    if len(rows) != 36 or any(len(r) != 36 or set(r)-{'0','1'} for r in rows):
        raise ValueError('Expected a binary 36x36 glyph')
    pixels = [[int(v) for v in row for _ in range(2)] for row in rows for _ in range(2)]
    # 24-pin ESC/P: eight 60-dpi dots occupy 24/180 inch vertically.
    result = bytearray(b'\x1b@\x1bU\x01\x1b3\x18\r')
    for y in range(0,72,8):
        result.extend(b'\x1b*\x00\x48\x00')
        result.extend(sum(pixels[y+b][x] << (7-b) for b in range(8)) for x in range(72))
        result.extend(b'\r\n')
    result.extend(b'\x1b2\x1bU\x00')
    return bytes(result)


def smoke_job():
    return encode_smoke(library_sheet()['glyphs'][0]['grid'])
