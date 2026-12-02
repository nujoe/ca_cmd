def onFrameStart(frame):
    me.par.active = False
    import json,traceback
    from pathlib import Path
    import numpy as np
    try:
        b = op('/project1/pi_glyph_display')
        runtime = b.op('display_runtime').module
        data = json.loads(b.op('display_state').text)
        top = b.op('out_pi_strip')
        top.cook(force=True)
        actual = np.rint(top.numpyArray()[::-1,:,:3]*255).astype(np.uint8)
        np.testing.assert_array_equal(actual,runtime.pixels[:,:,:3])
        gray = 255-np.asarray(runtime.display_data.raster(data),np.uint8)*255
        h,w = gray.shape
        y,x = (256-h*4)//2,(1024-w*4)//2
        np.testing.assert_array_equal(actual[y:y+h*4:4,x:x+w*4:4,0],gray)
        overlaps = []
        for container in [b,op('/project1')]:
            nodes = list(container.children)
            for i,a in enumerate(nodes):
                for c in nodes[i+1:]:
                    if a.nodeX<c.nodeX+c.nodeWidth and c.nodeX<a.nodeX+a.nodeWidth and a.nodeY<c.nodeY+c.nodeHeight and c.nodeY<a.nodeY+a.nodeHeight:
                        if container == b or a == b or c == b:
                            overlaps.append([a.path,c.path])
        assert not overlaps,overlaps
        errors = {n.path:n.errors() for n in b.children if n.errors()}
        assert not errors,errors
        result = {'passed':True,'columns':data['columns'],'mode':data['mode'],
                  'slots':len(data['slots']),'overlaps':overlaps,'size':[top.width,top.height],
                  'td_pixels_equal_transmitted_arrays':True,'status':b.op('display_status').text}
    except Exception:
        result = {'passed':False,'error':traceback.format_exc()}
    parent().op('rgb_inspection').text = json.dumps(result)
    Path(project.folder).parent.joinpath('pi_display','.runtime','td_check.json').write_text(json.dumps(result,indent=2))
