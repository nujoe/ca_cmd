phase=0

def onFrameStart(frame):
    global phase
    import json,traceback
    from pathlib import Path
    try:
        seg=op('/project1/segmentation')
        if phase==0:
            seg.par.Enable=False
            seg.op('input_runtime').module.stop()
            op('/project1/glyph_grid_system').par.Runrgbca=False
        phase+=1
        if phase<4:return
        me.par.active=False
        for name in ['source_frame','instance_masks','out_people','out_silhouettes','color_swatches']:
            n=seg.op(name);n.cook(force=True)
            assert not n.numpyArray(delayed=False).any(),'Camera pixels remain: '+name
        target=Path(project.folder,'CA_final_seed_selection.toe')
        saved=project.save(str(target))
        report={'ok':True,'saved':saved,'path':str(target),'camera_pixels_cleared':True,'camera_enabled':seg.par.Enable.eval(),'ca_enabled':op('/project1/glyph_grid_system').par.Runrgbca.eval()}
    except Exception:
        me.par.active=False
        report={'ok':False,'error':traceback.format_exc()}
    Path(project.folder,'td_pipeline','seed_screen_save.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
