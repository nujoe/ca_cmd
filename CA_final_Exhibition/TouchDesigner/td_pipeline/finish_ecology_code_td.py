def onFrameStart(frame):
    me.par.active=False
    import importlib
    from pathlib import Path
    b=op('/project1/ca_ecology')
    b.par.Run=False
    n=b.op('ecology_runtime')
    n.par.active=False
    importlib.reload(n.module.ecology)
    n.text=(Path(project.folder)/'td_pipeline'/'ecology_runtime.py').read_text()
    n.module.initialized=False
    n.par.active=True
    for name,x in [('state_step',520),('history_step',1300),('display',1820)]:
        for suffix,y in [('info',-800),('compute',-1050)]:
            helper=b.op(name+'_'+suffix)
            if helper:
                helper.nodeX,helper.nodeY,helper.nodeWidth,helper.nodeHeight=x,y,180,110
    b.comment='3. Independent CA ecology. Segmentation and glyph archive are separate.'
