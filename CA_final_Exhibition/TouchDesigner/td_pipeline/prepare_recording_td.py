def onFrameStart(frame):
    me.par.active=False
    import json
    b=op('/project1/glyph_grid_system')
    n=b.op('ca_movie_record') or b.create(moviefileoutTOP,'ca_movie_record')
    n.par.record=False
    n.inputConnectors[0].connect(b.op('glyph_system_out'))
    n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight=b.op('rgb_ca_runtime').nodeX+520,-250,180,110
    op('/project1/segmentation/rgb_inspection').text=json.dumps({
        p.name:{'value':str(p.eval()),'names':p.menuNames,'labels':p.menuLabels} for p in n.pars()})
