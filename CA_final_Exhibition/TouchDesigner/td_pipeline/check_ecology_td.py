def onFrameStart(frame):
    me.par.active = False
    import json
    b = op('/project1/ca_ecology')
    report = {'project': project.name, 'status': b.op('status').text,
              'errors': {n.path: n.errors() for n in b.children if n.errors()},
              'commands': {p.name: str(p.eval()) for p in b.op('ecology_commands').pars()},
              'tops': {}}
    for name in ('state_out','history_out','out_ecology'):
        n = b.op(name)
        n.cook(force=True)
        a = n.numpyArray(delayed=False)
        report['tops'][name] = {'size': [n.width,n.height], 'range': [float(a.min()),float(a.max())],
            'nonzero_r': int((a[:,:,0]>.5).sum()), 'cook_ms': n.cookTime,
            'gpu_ms': getattr(n,'gpuCookTime',None), 'bypass': n.bypass}
    op('/project1/segmentation/rgb_inspection').text = json.dumps(report)
