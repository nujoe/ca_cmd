"""Enable the existing local pipeline and add a read-only four-stage monitor."""
def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    from pathlib import Path
    b = parent()
    try:
        b.par.Enable = False
        b.op('input_runtime').par.active = False
        if not b.op('input_runtime').bypass:
            worker = getattr(b.op('input_runtime').module,'process',None)
            if worker is not None and worker.poll() is None:
                worker.terminate()
                worker.wait(timeout=2)
        b.op('input_runtime').text = Path(project.folder,'td_pipeline','td_runtime.py').read_text()
        def configure_frame(n, runtime):
            n.par.callbacks.eval().text = ("import numpy as np\ndef onCook(scriptOp):\n"
                "    pixels = op('"+runtime+"').module.frames.get(scriptOp.name)\n"
                "    if pixels is None: pixels = np.zeros((36,36,4),np.uint8)\n"
                "    scriptOp.copyNumpyArray(pixels)\n")
            n.lock = False
            n.par.modoutsidecook = False
        for n in b.children:
            if n.name != 'yolo':
                n.bypass = False
            if n.type == 'script':
                configure_frame(n, 'input_runtime')
        b.op('input_runtime').par.active = False
        b.op('input_runtime').module.stop()
        def node(kind, name):
            return b.op(name) or b.create(kind, name)
        def size(n, w, h):
            n.par.outputresolution = 'custom'
            n.par.resolutionw, n.par.resolutionh = w,h
            n.par.outputaspect = 'resolution'
        page = next(p for p in b.customPages if p.name == 'Capture Color')
        b.par.Inputsource.menuNames = ['camera','sample','external']
        b.par.Inputsource.menuLabels = ['Live Camera','Test Image (isolated queue)','External TOP']
        if getattr(b.par,'Externaltop',None) is None:
            page.appendTOP('Externaltop', label='External Camera TOP')
        blank = node(constantTOP,'camera_blank')
        size(blank,640,360)
        external = node(selectTOP,'camera_external')
        external.par.top.expr = "parent().par.Externaltop.eval() or op('camera_blank')"
        selected = node(selectTOP,'camera_source')
        selected.par.top.expr = "{'camera':'camera_device','sample':'test_people_image','external':'camera_external'}[parent().par.Inputsource.eval()]"
        fit = node(fitTOP,'camera_fit')
        fit.inputConnectors[0].connect(selected)
        size(fit,640,360)
        fit.par.fit = 'fitbest'
        fit.par.bgcolora = 1
        b.op('camera_in').par.top.expr = "'camera_fit'"
        b.op('camera_device').par.active.expr = "parent().par.Enable and parent().par.Inputsource == 'camera'"
        b.op('camera_device').par.device = next(v for v in b.op('camera_device').par.device.menuNames if 'FaceTime' in v)
        b.par.Inputsource = 'camera'
        b.par.Capacity = max(24, b.par.Capacity.eval())
        runtime = b.op('input_runtime')
        runtime.text = Path(project.folder,'td_pipeline','td_runtime.py').read_text()
        runtime.par.framestart = True
        runtime.par.active = True
        runtime.module.clear_result()
        ca = op('/project1/glyph_grid_system')
        ca.op('rgb_ca_runtime').bypass = False
        ca.op('rgb_ca_runtime').par.active = False
        ca.op('rgb_ca_runtime').text = Path(project.folder,'td_pipeline','ca_runtime.py').read_text()
        ca.op('rgb_ca_runtime').par.active = True
        ca.par.Runrgbca = True
        for name in ['rgb_seed_array','rgb_ca_state','rgb_archive_snapshot']:
            configure_frame(ca.op(name), 'rgb_ca_runtime')
            ca.op(name).bypass = False
        glyph = node(selectTOP,'monitor_glyph_source')
        glyph.par.top = ca.op('glyph_generation_out').path
        for name, source in [('monitor_camera','out_people'),('monitor_silhouette','out_silhouettes'),
                             ('monitor_glyph','monitor_glyph_source')]:
            fitted = node(fitTOP,name+'_fit')
            fitted.inputConnectors[0].connect(b.op(source))
            size(fitted,512,360)
            fitted.par.fit = 'fitbest'
            fitted.par.bgcolora = 1
            # Reserved header space, not a change to the exhibition outputs.
            fitted.par.sx, fitted.par.sy = .9,.8
            fitted.par.ty = -.07
            if name == 'monitor_glyph':
                fitted.par.inputfiltertype = 'nearest'
            text = node(textTOP,name)
            text.inputConnectors[0].connect(fitted)
            size(text,512,360)
        data = node(textTOP,'monitor_data')
        size(data,512,360)
        data.par.bgalpha = 1
        for name in ['monitor_camera','monitor_silhouette','monitor_data','monitor_glyph']:
            text = b.op(name)
            text.par.font = 'Menlo'
            text.par.fontsizexunit = 'pixels'
            text.par.fontsizex = 14
            text.par.alignx,text.par.aligny = 'left','top'
            text.par.positionx,text.par.positiony = 14,-14
            text.par.wordwrap = True
        view = node(layoutTOP,'pipeline_view')
        for c in view.inputConnectors:
            c.disconnect()
        for i,name in enumerate(['monitor_camera','monitor_silhouette','monitor_data','monitor_glyph']):
            view.inputConnectors[i].connect(b.op(name))
        view.par.align = 'gridrows'
        view.par.rowlayout = 'exact'
        view.par.numrows = 2
        view.par.bgcolora = 1
        size(view,1024,720)
        monitor = node(executeDAT,'monitor_runtime')
        monitor.par.active = False
        monitor.text = Path(project.folder,'td_pipeline','monitor_runtime.py').read_text()
        monitor.par.framestart = True
        monitor.par.active = True
        groups = [
            ['camera_device','test_people_image','camera_external','camera_blank'],
            ['camera_source','camera_fit','camera_in'],
            ['input_runtime','inference_http','inference_http_callbacks','source_frame','instance_masks'],
            ['out_people','out_silhouettes','color_swatches','people_rgb','confirmed_colors','saved_colors','input_status','collection_status'],
            ['person_1','person_2','person_3','person_4'],
            ['rgb_average_1','rgb_average_2','rgb_average_3','rgb_average_4'],
            ['rgb_channels_1','rgb_channels_2','rgb_channels_3','rgb_channels_4'],
            ['out_rgb_1','out_rgb_2','out_rgb_3','out_rgb_4'],
            ['monitor_camera_fit','monitor_silhouette_fit','monitor_glyph_source','monitor_glyph_fit'],
            ['monitor_camera','monitor_silhouette','monitor_data','monitor_glyph'],
            ['pipeline_view','monitor_runtime','rgb_setup','rgb_inspection']]
        placed = set()
        for col,names in enumerate(groups):
            for row,name in enumerate(names):
                n = b.op(name)
                n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = col*260,600-row*170,180,100
                placed.add(name)
        for i,n in enumerate(n for n in b.children if n.name not in placed):
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = (i%8)*260,-1050-(i//8)*170,180,100
        for n in b.children:
            if n.isTOP:
                n.display = n == view
        b.par.Enable = True
        b.op('rgb_inspection').text = json.dumps({'ok':True,'viewer':view.path,'capacity':b.par.Capacity.eval()})
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
