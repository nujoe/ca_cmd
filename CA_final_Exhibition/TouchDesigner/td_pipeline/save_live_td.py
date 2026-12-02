"""Save without serializing camera pixels into locked Script TOPs."""
phase = 0

def onFrameStart(frame):
    global phase
    import json, traceback
    from pathlib import Path
    b = parent()
    try:
        if phase == 0:
            b.par.Enable = False
            b.op('input_runtime').module.stop()
            op('/project1/glyph_grid_system').par.Runrgbca = False
            b.op('input_runtime').text = Path(project.folder,'td_pipeline','td_runtime.py').read_text()
        phase += 1
        if phase < 4:
            return
        me.par.active = False
        for name in ['source_frame','instance_masks','out_people','out_silhouettes','color_swatches']:
            b.op(name).cook(force=True)
            assert not b.op(name).numpyArray().any(), 'Camera data still present: '+name
        b.op('monitor_runtime').module.last_update = 0
        b.op('monitor_runtime').module.onFrameStart(frame)
        target = Path(project.folder,'CA_final_camera_rgb.toe')
        saved = project.save(str(target))
        b.op('rgb_inspection').text = json.dumps({'saved':saved,'path':str(target),'camera_pixels_cleared':True})
    except Exception:
        me.par.active = False
        b.op('rgb_inspection').text = traceback.format_exc()
