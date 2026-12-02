def onFrameStart(frame):
    me.par.active=False
    import json,traceback,hashlib
    import numpy as np
    from pathlib import Path
    report={}
    b=op('/project1/seed_selection')
    runtime=b.op('selection_runtime').module
    previous=(b.par.Source.eval(),b.par.Testr.eval(),b.par.Testg.eval(),b.par.Testb.eval())
    try:
        tests=[]
        for r,g,blue,index,birth,survival in [(0,0,0,0,[3],[2,3]),(224,128,128,899,[3,6,8],[2,3,6,8]),(255,255,255,1023,[3,6,7,8],[2,3,5,6,7,8])]:
            b.par.Source='test';b.par.Testr=r;b.par.Testg=g;b.par.Testb=blue
            runtime.last_tick=0;runtime.onFrameStart(frame)
            state=json.loads(b.op('selection_state').text)
            assert state['library_index']==index,state
            assert state['birth']==birth and state['survival']==survival,state
            n=b.op('out_seed_selection');n.cook(force=True)
            a=n.numpyArray(delayed=False)[::-1]
            for y,counts in [(450,birth),(540,survival)]:
                for i in range(9):
                    expected_mark=0 if i in counts else 210/255
                    assert abs(float(a[y,1018+i*18,0])-expected_mark)<.001,(y,i)
            seed=runtime.seeds[index]
            expected=np.repeat(np.repeat(1-seed,6,0),6,1)
            actual=a[336:552,744:960,0]
            assert np.max(np.abs(actual-expected))<.001,(index,float(np.max(np.abs(actual-expected))))
            tests.append({'r':r,'g':g,'b':blue,'index':index,'rule':state['rule'],'pixel_error':float(np.max(np.abs(actual-expected)))})
        def overlaps(nodes):
            result=[]
            for i,a in enumerate(nodes):
                for z in nodes[i+1:]:
                    if min(a.nodeX+a.nodeWidth,z.nodeX+z.nodeWidth)>max(a.nodeX,z.nodeX) and min(a.nodeY+a.nodeHeight,z.nodeY+z.nodeHeight)>max(a.nodeY,z.nodeY):result.append([a.path,z.path])
            return result
        overlap=overlaps(list(b.children))
        assert not overlap,overlap
        errors={n.path:n.errors() for n in b.children if n.errors()}
        assert not errors,errors
        alias=op('/project1/ca_ecology/out_ecology')
        assert len(alias.inputs)==1,'Ecology output alias is not connected'
        alias.cook(force=True)
        assert np.array_equal(alias.numpyArray(delayed=False),b.op('out_seed_selection').numpyArray(delayed=False)),'Alias pixels do not match new screen'
        engine=op('/project1/glyph_grid_system/rgb_ca_runtime').module
        sample=engine.ca.build_glyph({'observation_id':'isolated-check','rgb':[224/255,128/255,128/255]},15,5)
        assert sample['library_index']==899
        for before,after in zip(sample['states'],sample['states'][1:]):
            assert np.array_equal(engine.ca.step(before,sample['birth'],sample['survival']),after)
        report={'ok':True,'project':project.name,'tests':tests,'overlaps':overlap,'errors':errors,'mapping_version':engine.ca.MAPPING_VERSION,'camera_enabled':op('/project1/segmentation').par.Enable.eval(),'ca_enabled':op('/project1/glyph_grid_system').par.Runrgbca.eval(),'alias_inputs':[n.path for n in op('/project1/ca_ecology/out_ecology').inputs],'license':str(getattr(app,'license','unknown')),'frame_rate':float(me.time.rate),'ca_generations_verified':5}
    except Exception:
        report={'ok':False,'error':traceback.format_exc()}
    finally:
        b.par.Source,b.par.Testr,b.par.Testg,b.par.Testb=previous
        runtime.last_tick=0;runtime.last_content=None;runtime.onFrameStart(frame)
    Path(project.folder,'td_pipeline','seed_screen_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
