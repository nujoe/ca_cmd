def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    b = parent()
    try:
        nodes = []
        for n in b.children:
            if n.name == 'yolo':
                continue
            row = {'name': n.name, 'errors':n.errors(), 'xy':[n.nodeX,n.nodeY],
                   'size':[n.nodeWidth,n.nodeHeight]}
            if n.isTOP:
                n.cook(force=True)
                row['resolution'] = [n.width,n.height]
            if n.isCHOP:
                row['channels'] = {c.name:float(c[0]) for c in n.chans()}
            nodes.append(row)
        b.op('rgb_inspection').text = json.dumps({'status': b.op('input_status').text,
            'people': b.op('people_rgb').text, 'nodes': nodes}, indent=2)
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
