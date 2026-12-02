def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    b = parent()
    try:
        specs = [(webclientDAT, 'inference_http'), (scriptTOP, 'source_frame'),
                 (reorderTOP, 'person_1'), (analyzeTOP, 'rgb_average_1'),
                 (toptoCHOP, 'rgb_channels_1'), (selectTOP, 'camera_in')]
        result = []
        for i, (kind, name) in enumerate(specs):
            n = b.op(name) or b.create(kind, name)
            n.nodeX, n.nodeY = i * 240, 0
            result.append({'name': name, 'pars': {p.name: {'value':str(p.eval()),
                          'menus':p.menuNames} for p in n.pars()}})
        result.append({'callbacks': {n.name:n.text for n in b.children if n.isDAT and 'callbacks' in n.name}})
        result.append({'parentCooking':op('/project1/glyph_grid_system').allowCooking})
        b.op('rgb_inspection').text = json.dumps(result, indent=2)
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
