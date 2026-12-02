"""Run once through segmentation/rgb_setup in the currently opened project."""
def onFrameStart(frame):
    me.par.active = False
    import json,traceback
    from pathlib import Path
    try:
        root = Path(project.folder).parent/'pi_display'
        p = op('/project1')
        b = p.op('pi_glyph_display') or p.create(baseCOMP,'pi_glyph_display')
        if not b.customPars:
            page = b.appendCustomPage('Display')
            columns = page.appendInt('Columns',label='Columns')[0]
            columns.val,columns.min,columns.max,columns.clampMin,columns.clampMax = 5,4,5,True,True
            source = page.appendMenu('Source',label='Source')[0]
            source.menuNames,source.menuLabels = ['live','replay'],['Live CA','Replay Saved Glyphs']
            source.val = 'live'
            seconds = page.appendFloat('Seconds',label='Replay Seconds Per Glyph')[0]
            seconds.val,seconds.min,seconds.max,seconds.clampMin,seconds.clampMax = 5,2,60,True,True
        def node(kind,name,x,y):
            n = b.op(name) or b.create(kind,name)
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = x,y,180,100
            return n
        runtime = node(executeDAT,'display_runtime',0,260)
        runtime.par.active = False
        runtime.text = (root/'td_runtime.py').read_text()
        runtime.par.framestart,runtime.par.start = True,True
        top = node(scriptTOP,'strip_pixels',260,260)
        top.lock = False
        top.par.callbacks.eval().text = "def onCook(scriptOp):\n    scriptOp.copyNumpyArray(op('display_runtime').module.pixels[::-1].copy())\n"
        top.par.callbacks.eval().nodeX,top.par.callbacks.eval().nodeY = 260,60
        top.par.callbacks.eval().nodeWidth,top.par.callbacks.eval().nodeHeight = 180,100
        top.par.modoutsidecook = False
        out = node(nullTOP,'out_pi_strip',520,260)
        out.inputConnectors[0].connect(top)
        out.par.inputfiltertype = 'nearest'
        node(textDAT,'display_status',0,60)
        node(textDAT,'display_state',520,60)
        for n in b.children:
            if n.isTOP:
                n.display = n == out
                n.viewer = True
        # Place the new component beyond existing node bounds.
        others = [n for n in p.children if n != b]
        b.nodeX = max(n.nodeX+n.nodeWidth for n in others)+300
        b.nodeY,b.nodeWidth,b.nodeHeight = max(n.nodeY for n in others),220,140
        runtime.par.active = True
        runtime.module.onFrameStart(frame)
        out.openViewer()
        result = {'ok':True,'component':b.path,'status':b.op('display_status').text,'project':project.name}
    except Exception:
        result = {'ok':False,'error':traceback.format_exc()}
    parent().op('rgb_inspection').text = json.dumps(result)
