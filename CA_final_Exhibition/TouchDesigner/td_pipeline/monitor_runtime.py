"""Read-only diagnostic display; it does not alter collection or CA state."""
import time
import ast

last_update = 0


def onFrameStart(frame):
    global last_update
    now = time.monotonic()
    if now - last_update < .2:
        return
    last_update = now
    b = parent()
    ca = op('/project1/glyph_grid_system')
    live = ['03  RGB / QUEUE', b.op('collection_status').text]
    colors = b.op('confirmed_colors')
    for row in colors.rows()[1:5]:
        values = [c.val for c in row]
        rgb = ' / '.join(str(round(float(v)*255)) if v else '--' for v in values[3:6])
        live.append('ID {}  {}  {}'.format(values[1], values[2], rgb))
    current = {r[0].val:r[1].val for r in ca.op('ca_current').rows()[1:]}
    try:
        rgb = ast.literal_eval(current.get('rgb','[]'))
        rgb_label = ' / '.join(str(round(float(v)*255)) for v in rgb) or '--'
    except (ValueError, SyntaxError, TypeError):
        rgb_label = '--'
    rule = current.get('rule','--')
    live += ['', 'CA RECORD (not live ID)', ca.op('ca_status').text,
             'RGB   ' + rgb_label,
             'R / SEED FAMILY  ' + current.get('base_structure','--'),
             'G / BIRTH  ' + (rule.split('/')[0].removeprefix('B') if '/' in rule else '--'),
             'B / SURVIVAL  ' + (rule.split('/')[1].removeprefix('S') if '/' in rule else '--'),
             'SEED  ' + current.get('seed_id','--'),
             'GEN   ' + current.get('generation','--') + '/' + current.get('generations','--')]
    b.op('monitor_data').par.text = '\n'.join(live)
    b.op('monitor_camera').par.text = '01  ORIGINAL COLOR / LIVE\n' + b.op('input_status').text
    b.op('monitor_silhouette').par.text = '02  REPRESENTATIVE COLOR / LIVE'
    b.op('monitor_glyph').par.text = '04  CA GLYPH / CURRENT RECORD\n' + current.get('observation_id','Waiting for an observation')
