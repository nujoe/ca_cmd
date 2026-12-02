def onFrameStart(frame):
    me.par.active = False
    import json
    b = parent()
    b.op('pipeline_view').openViewer()
    ca = op('/project1/glyph_grid_system')
    b.op('rgb_inspection').text = json.dumps({
        'colors':[[c.val for c in row] for row in b.op('confirmed_colors').rows()],
        'current':[[c.val for c in row] for row in ca.op('ca_current').rows()],
        'monitor':b.op('monitor_data').par.text.eval(),
        'errors':{n.path:n.errors() for n in b.children if n.name!='yolo' and n.errors()},
        'ca_errors':{n.path:n.errors() for n in ca.children if n.errors()}})
