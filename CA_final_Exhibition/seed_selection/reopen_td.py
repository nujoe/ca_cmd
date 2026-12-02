def onFrameStart(frame):
    me.par.active=False
    import json,traceback
    from pathlib import Path
    import numpy as np
    try:
        b=op('/project1/seed_selection');out=b.op('out_seed_selection')
        out.cook(force=True)
        state=json.loads(b.op('selection_state').text)
        a=out.numpyArray(delayed=False)[::-1]
        runtime=b.op('selection_runtime').module
        seed=runtime.seeds[state['library_index']]
        expected=np.repeat(np.repeat(1-seed,6,0),6,1)
        assert np.max(np.abs(a[336:552,744:960,0]-expected))<.001
        assert not op('/project1/segmentation').par.Enable.eval()
        assert not op('/project1/glyph_grid_system').par.Runrgbca.eval()
        alias=op('/project1/ca_ecology/out_ecology');alias.cook(force=True)
        assert np.array_equal(alias.numpyArray(delayed=False),out.numpyArray(delayed=False))
        errors={n.path:n.errors() for n in b.children if n.errors()};assert not errors,errors
        assert project.name.startswith('CA_final_seed_selection')
        report={'ok':True,'project':project.name,'output_size':[out.width,out.height],'selection':state,'pixel_error':0,'camera_enabled':False,'ca_enabled':False,'errors':errors}
        out.openViewer()
    except Exception:
        report={'ok':False,'error':traceback.format_exc()}
    Path(project.folder,'td_pipeline','seed_screen_reopen.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
