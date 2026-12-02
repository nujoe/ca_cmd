def onFrameStart(frame):
    me.par.active = False
    import traceback
    try:
        inspect()
    except Exception:
        op('/project1/segmentation/rgb_inspection').text = traceback.format_exc()


def inspect():
    import json
    from pathlib import Path
    b = op('/project1/ca_ecology')
    if b is None:
        target = Path(project.folder) / 'NewProject_three_visuals.toe'
        if target.exists():
            raise RuntimeError('Work copy exists; inspect before overwriting')
        project.save(str(target))
        b = op('/project1').create(baseCOMP, 'ca_ecology')
        b.nodeX = max(n.nodeX + n.nodeWidth for n in op('/project1').children if n != b) + 350
        b.nodeY = 0
    for kind, name in [(feedbackTOP, 'state_feedback'), (glslTOP, 'state_step'),
                       (rampTOP, 'palette'), (constantTOP, 'empty_state')]:
        if b.op(name) is None:
            b.create(kind, name)
    data = {'project': project.name, 'folder': project.folder,
            'nodes': {}}
    for name in ('state_feedback', 'state_step', 'palette', 'empty_state'):
        n = b.op(name)
        data['nodes'][name] = {p.name: {'value': str(p.eval()), 'menu': p.menuNames}
                              for p in n.pars() if p.name in ('reset', 'resetpulse', 'top', 'format',
                              'outputresolution', 'resolutionw', 'resolutionh', 'type', 'pixeldat',
                              'vec0name', 'vec0valuex', 'color0name', 'inputfiltertype', 'filtertype',
                              'errorbehavior', 'ramp', 'rampdat', 'dat', 'colorr', 'color0r')}
    op('/project1/segmentation/rgb_inspection').text = json.dumps(data)
