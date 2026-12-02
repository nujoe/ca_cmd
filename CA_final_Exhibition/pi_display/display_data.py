"""One binary array contract for the TD strip and Raspberry Pi browser."""
import hashlib
import math

_TO_TEXT=bytes.maketrans(b'\x00\x01',b'01')
_TO_CELLS=bytes.maketrans(b'01',b'\x00\x01')

def grid_rows(grid):
    if len(grid) != 36:
        raise ValueError('Expected a 36x36 glyph')
    rows = []
    for row in grid:
        if len(row) != 36:
            raise ValueError('Expected a 36x36 glyph')
        try:
            cells = bytes(row)
        except (TypeError, ValueError):
            cells = None
        if cells is None or len(cells) != 36:
            if any(value not in (0, 1) for value in row):
                raise ValueError('Glyph cells must be binary')
            cells = bytes(map(int, row))
        if cells.count(0) + cells.count(1) != 36:
            raise ValueError('Glyph cells must be binary')
        rows.append(cells.translate(_TO_TEXT).decode('ascii'))
    return rows


def _rows_signature(rows):
    return hashlib.sha256(''.join(rows).encode('ascii').translate(_TO_CELLS)).hexdigest()


def signature(grid):
    return _rows_signature(grid_rows(grid))


def replay_states(record, step):
    states = [record['seed_grid']]
    stroke_from = record.get('stroke_from')
    for generation in range(1, record['generations'] + 1):
        options = {'stroke_seed': states[0]} if stroke_from is not None and generation >= stroke_from else {}
        states.append(step(states[-1], record['birth'], record['survival'], **options).tolist())
    if signature(states[-1]) != record['signature'] or grid_rows(states[-1]) != grid_rows(record['final_grid']):
        raise ValueError('Replay does not match the saved final glyph')
    return states


def snapshot(records, active, generation, columns):
    if type(columns) is not int or columns not in (4, 5):
        raise ValueError('Columns must be 4 or 5')
    completed = [record for record in records if active is None or record['observation_id'] != active['observation_id']]
    start = (len(completed)//columns if active is not None else max(0,len(completed)-1)//columns)*columns
    items = [(record, record['final_grid'], record['generations'], True) for record in completed[start:]]
    if active is not None:
        if not 0 <= generation <= active['generations']:
            raise ValueError('Generation is outside the glyph states')
        items.append((active, active['states'][generation], generation, False))
    slots = []
    for record, grid, gen, complete in items[-columns:]:
        expected = record.get('signature') or signature(record['states'][-1])
        rows = grid_rows(grid)
        actual = _rows_signature(rows)
        if complete and actual != expected:
            raise ValueError('Completed glyph signature mismatch')
        slots.append({'id':record['observation_id'], 'seed_id':record['seed_id'],
                      'rgb':record['rgb'], 'rule':record['rule'], 'generation':gen,
                      'generations':record['generations'], 'complete':complete,
                      'grid':rows, 'signature':actual, 'final_signature':expected})
    return {'version':1, 'columns':columns, 'margin':2, 'gap':4, 'slots':slots}


def replay_position(elapsed, seconds, count, columns, hold=1):
    if not math.isfinite(elapsed) or elapsed < 0 or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('Replay needs finite nonnegative time and positive duration')
    if type(count) is not int or count < 1 or columns not in (4,5) or hold < 0:
        raise ValueError('Invalid replay row settings')
    remaining = elapsed % (count*seconds + math.ceil(count/columns)*hold)
    for start in range(0,count,columns):
        size = min(columns,count-start)
        duration = size*seconds
        if remaining < duration:
            return start+int(remaining//seconds),remaining%seconds
        if remaining < duration+hold:
            return start+size-1,seconds
        remaining -= duration+hold


def raster(data):
    columns, margin, gap = data['columns'], data['margin'], data['gap']
    width = columns*36 + (columns-1)*gap + 2*margin
    image = [[0]*width for _ in range(36+2*margin)]
    for index, slot in enumerate(data['slots']):
        x = margin + index*(36+gap)
        for y,row in enumerate(slot['grid']):
            image[y+margin][x:x+36] = [int(cell) for cell in row]
    return image
