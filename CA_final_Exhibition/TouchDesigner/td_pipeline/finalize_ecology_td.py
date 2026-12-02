stage = 0
started = 0.0


def onFrameStart(frame):
    global stage, started
    import json
    import time
    from pathlib import Path
    b = op('/project1/ca_ecology')
    m = b.op('ecology_runtime').module
    report = op('/project1/segmentation/rgb_inspection')
    try:
        if stage == 0:
            b.par.Teststart.pulse()
            started = time.monotonic()
            stage = 1
        elif stage == 1 and time.monotonic()-started > 1:
            assert m.mode == 'test' and len(m.records) == 12
            assert all(r['observation_id'].startswith('test-') for r in m.records)
            b.par.Agescale = 40
            b.par.Run = True
            stage = 2
        elif stage == 2 and time.monotonic()-started > 16:
            assert m.generation > 50 and m.injected >= 3
            nodes = list(b.children)
            errors = {n.path: n.errors() for n in nodes if n.errors()}
            overlaps = [(a.name,c.name) for i,a in enumerate(nodes) for c in nodes[i+1:]
                        if a.nodeX<c.nodeX+c.nodeWidth and c.nodeX<a.nodeX+a.nodeWidth
                        and a.nodeY<c.nodeY+c.nodeHeight and c.nodeY<a.nodeY+a.nodeHeight]
            assert not errors, errors
            assert not overlaps, overlaps
            pixels = b.op('out_ecology').numpyArray(delayed=False)
            assert float(pixels[:,:,:3].max()-pixels[:,:,:3].min()) > .5
            folder = Path(project.folder)
            b.op('out_ecology').save(str(folder/'td_pipeline'/'ecology_preview.png'))
            me.par.active = False
            project.save(str(folder/'NewProject_three_visuals.toe'))
            result = {'ok': True, 'project': project.name, 'generation':m.generation,
                      'injected':m.injected, 'input':'test_colors (no camera)',
                      'overlaps':overlaps,'errors':errors,'status':b.op('status').text}
            report.text = json.dumps(result)
            (folder/'td_pipeline'/'ecology_final_check.json').write_text(json.dumps(result,indent=2))
            b.op('out_ecology').openViewer()
            stage = 3
    except Exception as exc:
        me.par.active = False
        b.par.Run = False
        report.text = json.dumps({'ok':False,'error':repr(exc),'stage':stage})
