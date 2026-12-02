def onFrameStart(frame):
    me.par.active=False
    import json
    import os
    b=op('/project1/ca_ecology')
    b.par.Replaystart.pulse()
    report={'pid':os.getpid(),'project':project.name,
            'controls':{path:{p.name:str(p.eval()) for p in op(path).customPars}
                        for path in ('/project1/segmentation','/project1/glyph_grid_system')},
            'other_errors':{n.path:n.errors() for path in ('/project1/segmentation','/project1/glyph_grid_system')
                            for n in op(path).children if n.errors()},
            'flags':{path:{'bypass':op(path).bypass,'active':op(path).par.active.eval()}
                     for path in ('/project1/segmentation/input_runtime','/project1/glyph_grid_system/rgb_ca_runtime')}}
    op('/project1/segmentation/rgb_inspection').text=json.dumps(report)
