def onFrameStart(frame):
    me.par.active = False
    import json,traceback
    from pathlib import Path
    b = parent()
    try:
        assert not b.par.Enable.eval()
        ca = op('/project1/glyph_grid_system')
        assert not ca.par.Runrgbca.eval()
        assert b.op('pipeline_view') is not None
        for name in ['source_frame','instance_masks','out_people','out_silhouettes','color_swatches']:
            n = b.op(name)
            assert not n.lock
            n.cook(force=True)
            assert not n.numpyArray().any(), name
        errors = {n.path:n.errors() for n in b.children if n.name!='yolo' and n.errors()}
        assert not errors, errors
        result = {'passed':True,'project':project.name,'camera_off_on_reopen':True,'camera_pixels_absent':True}
        b.par.Enable = True
        ca.par.Runrgbca = True
        b.op('pipeline_view').openViewer()
    except Exception:
        result = {'passed':False,'error':traceback.format_exc()}
    b.op('rgb_inspection').text = json.dumps(result)
    Path(project.folder,'td_pipeline','live_reopen_check.json').write_text(json.dumps(result,indent=2))
