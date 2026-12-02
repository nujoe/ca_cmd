"""Run in segmentation/rgb_setup; verify the actual installed TD network."""
def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    from pathlib import Path
    import sqlite3
    import numpy as np
    b = parent()
    try:
        assert b.op('camera_external') is not None, 'Missing external-camera adapter'
        assert 'external' in b.par.Inputsource.menuNames
        assert b.op('camera_in').inputs or b.op('camera_in').par.top.eval()
        assert b.op('pipeline_view') is not None, 'Missing pipeline viewer'
        view = b.op('pipeline_view')
        assert len(view.inputs) == 4, 'Viewer needs four connected stages'
        overlaps = []
        nodes = list(b.children)
        for i, a in enumerate(nodes):
            for c in nodes[i+1:]:
                if (a.nodeX < c.nodeX+c.nodeWidth and c.nodeX < a.nodeX+a.nodeWidth
                    and a.nodeY < c.nodeY+c.nodeHeight and c.nodeY < a.nodeY+a.nodeHeight):
                    overlaps.append([a.name,c.name])
        assert not overlaps, overlaps
        errors = {n.name:n.errors() for n in nodes if n.name != 'yolo' and n.errors()}
        assert not errors, errors
        assert b.op('input_status').text.startswith('LIVE'), b.op('input_status').text
        assert not b.op('input_runtime').bypass
        ca = op('/project1/glyph_grid_system')
        assert ca.par.Runrgbca.eval()
        assert b.op('source_frame').numpyArray().shape == (360,640,4)
        for name in ['source_frame','instance_masks','out_people','out_silhouettes']:
            n = b.op(name)
            assert not n.lock, name
            n.cook(force=True)
            np.testing.assert_allclose(n.numpyArray(), b.op('input_runtime').module.frames[name]/255, atol=1/255)
        assert view.width == 1024 and view.height == 720
        pixels = view.numpyArray()
        assert pixels is not None and np.ptp(pixels[:,:,:3]) > .1
        current = {r[0].val:r[1].val for r in ca.op('ca_current').rows()[1:]}
        folder = Path(project.folder,'td_pipeline')
        with sqlite3.connect('file:'+str(folder/'observations.sqlite3')+'?mode=ro',uri=True) as db:
            observation = json.loads(db.execute('SELECT payload FROM observations WHERE id=?',
                                                (current['observation_id'],)).fetchone()[0])
        with sqlite3.connect('file:'+str(folder/'ca_glyphs.sqlite3')+'?mode=ro',uri=True) as db:
            glyph = json.loads(db.execute('SELECT payload FROM glyphs WHERE id=?',
                                         (current['observation_id'],)).fetchone()[0])
        assert observation['rgb'] == glyph['rgb']
        assert observation['source'] == 'TD camera'
        assert glyph['seed_id'] == int(current['seed_id'])
        assert glyph['rule'] == current['rule']
        result = {'passed': True, 'project':project.name, 'overlaps':overlaps,
                  'input':b.par.Inputsource.eval(), 'status':b.op('input_status').text,
                  'collection':b.op('collection_status').text,
                  'ca':op('/project1/glyph_grid_system/ca_status').text,
                  'view_size':[view.width,view.height], 'matched_record':current['observation_id'],
                  'rgb':observation['rgb'], 'seed_id':glyph['seed_id'],'rule':glyph['rule']}
    except Exception:
        result = {'passed':False, 'error':traceback.format_exc()}
    b.op('rgb_inspection').text = json.dumps(result)
    Path(project.folder,'td_pipeline','live_pipeline_check.json').write_text(json.dumps(result,indent=2))
