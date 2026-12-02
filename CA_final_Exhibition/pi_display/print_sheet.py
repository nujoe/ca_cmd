"""Validated continuous-paper test data; no printer access or database writes."""
import hashlib
import json
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parent
PAPER_MM = (241.3,279.4)


def checked_grid(rows, expected):
    if len(rows) != 36 or any(len(row) != 36 or set(row)-{'0','1'} for row in rows):
        raise ValueError('Invalid 36x36 glyph')
    digest = hashlib.sha256(bytes(int(v) for row in rows for v in row)).hexdigest()
    if not isinstance(expected,str) or len(expected) not in (16,64) or not digest.startswith(expected):
        raise ValueError('Saved glyph signature mismatch')
    return digest


def library_sheet():
    folder = ROOT.parent/'td-mcp/generated/glyph_library_1024'
    arrays = json.loads((folder/'glyphs.json').read_text())
    manifest = json.loads((folder/'manifest.json').read_text())
    glyphs = []
    for index,grid in enumerate(arrays[:35]):
        rows = [''.join(str(v) for v in row) for row in grid]
        record = manifest['items'][index]
        digest = checked_grid(rows,record['signature'])
        glyphs.append({'id':'library-'+str(index),'seed_id':record['seed_id'],
                       'grid':rows,'signature':digest})
    if len(glyphs) != 35:
        raise ValueError('35 saved glyphs are required')
    return {'columns':5,'rows':7,'glyphs':glyphs,'source':'saved-library-1024','paper_mm':list(PAPER_MM)}


def ready_row(data, now=None):
    now = time.time() if now is None else now
    if not 0 <= now-data.get('updated_at',0) <= 4:
        raise ValueError('Waiting for live TouchDesigner data')
    slots = data.get('slots',[])
    if data.get('columns') != 5 or len(slots) != 5:
        raise ValueError('Waiting for five glyphs')
    glyphs = []
    for slot in slots:
        if type(slot.get('generations')) is not int or not 1 <= slot['generations'] <= 30 or slot.get('generation') != slot['generations']:
            raise ValueError('Waiting for final generations')
        digest = checked_grid(slot['grid'],slot['final_signature'])
        glyphs.append({'id':slot['id'],'seed_id':slot['seed_id'],'grid':slot['grid'],'signature':digest})
    # shortcut: repeat one captured row for this single-sheet test; collect seven unique rows for exhibition printing.
    return {'columns':5,'rows':7,'glyphs':glyphs*7,'source':'captured-row-repeated','paper_mm':list(PAPER_MM)}
