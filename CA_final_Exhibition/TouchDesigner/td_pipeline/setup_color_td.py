"""Extend only the existing input network; keep CA and user settings intact."""
def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    from pathlib import Path
    import numpy as np
    b = parent()
    try:
        assert not b.par.Enable.eval(), 'Stop input before updating the runtime'
        page = next((p for p in b.customPages if p.name == 'Capture Color'), None) or b.appendCustomPage('Capture Color')
        if getattr(b.par,'Inputsource',None) is None:
            source = page.appendMenu('Inputsource', label='Input Source')[0]
            source.menuNames, source.menuLabels = ['camera','sample'], ['Live Camera','Test Image']
            source.val = 'camera'
        if getattr(b.par,'Collect',None) is None:
            page.appendToggle('Collect',label='Auto Collect')[0].val = True
        for name, label, kind, value, low, high in [
            ('Capacity','Collection Limit','Int',12,1,100),
            ('Observe','Observe Seconds','Float',1,.5,5),
            ('Colorclusters','Color Groups','Int',3,2,6),
            ('Colortolerance','Color Stability Tolerance','Float',.08,.01,.5)]:
            if getattr(b.par,name,None) is None:
                p = getattr(page,'append'+kind)(name,label=label)[0]
                p.val,p.min,p.max,p.clampMin,p.clampMax = value,low,high,True,True
        b.op('camera_in').par.top.expr = "'camera_device' if parent().par.Inputsource == 'camera' else 'test_people_image'"
        b.op('camera_device').par.active.expr = "parent().par.Enable and parent().par.Inputsource == 'camera'"
        for i, (name,x,y) in enumerate([('out_silhouettes',260,500),('color_swatches',510,500)]):
            n = b.op(name) or b.create(scriptTOP,name)
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = x,y,160,90
            n.par.callbacks.eval().text = 'def onCook(scriptOp):\n    pass\n'
            n.par.callbacks.eval().nodeX,n.par.callbacks.eval().nodeY = 700+i*300,-1100
            n.par.modoutsidecook = True
            n.copyNumpyArray(np.zeros((360,640,4) if i==0 else (32,256,4),np.uint8))
            n.viewer = True
        for kind,name,x,y in [(tableDAT,'confirmed_colors',760,500),(tableDAT,'saved_colors',1260,-300),
                               (textDAT,'collection_status',1260,500)]:
            n = b.op(name) or b.create(kind,name)
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = x,y,160,90
        b.op('input_runtime').text = Path(project.folder,'td_pipeline','td_runtime.py').read_text()
        b.op('input_runtime').module.clear_result()
        b.op('out_silhouettes').comment = 'Neutral gray while observing. Frozen dominant color once confirmed; shape remains live.'
        b.op('saved_colors').comment = 'Persistent immutable queue. Live-camera and sample-image databases are separate.'
        b.op('rgb_inspection').text = json.dumps({'ok':True,'project':project.name,'nodes':len(b.children)})
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
