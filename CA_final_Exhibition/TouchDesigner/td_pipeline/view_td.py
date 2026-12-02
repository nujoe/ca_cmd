def onFrameStart(frame):
    me.par.active = False
    import json
    b = parent()
    callbacks = [n for n in b.children if n.name.endswith('_callbacks')]
    for i, n in enumerate(callbacks):
        n.nodeX, n.nodeY = -600 + i * 250, -1100
    camera = b.op('camera_in')
    camera.cook(force=True)
    a = camera.numpyArray(delayed=False)
    for n in b.children:
        if n.isTOP or n.isCHOP:
            n.viewer = True
    camera_source = b.op('camera_device')
    b.op('rgb_inspection').text = json.dumps({'camera_range':[float(a.min()),float(a.max())],
        'camera_std':float(a[:,:,:3].std()), 'source_errors':camera_source.errors(),
        'source_size':[camera_source.width,camera_source.height],
        'source_locked':camera_source.lock, 'source_bypass':camera_source.bypass,
        'source_pars':{p.name:str(p.eval()) for p in camera_source.pars()}})
    pane = next((p for p in ui.panes if p.type == PaneType.NETWORKEDITOR), None)
    if pane:
        pane.owner = b
        pane.home()
