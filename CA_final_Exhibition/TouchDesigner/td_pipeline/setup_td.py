"""Install input-only network in the work copy, without changing CA rules."""
def onFrameStart(frame):
    me.par.active = False
    from pathlib import Path
    import json, traceback
    import numpy as np
    b = parent()
    try:
        def node(kind, name, x, y):
            n = b.op(name) or b.create(kind, name)
            n.nodeX, n.nodeY = x, y
            n.nodeWidth, n.nodeHeight = 160, 90
            return n
        old = b.op('yolo')
        for name in ('Objecttrackingenabled','Posetrackingenabled','Segmentationenabled','Depthenabled'):
            getattr(old.par, name).val = False
        old.op('webrender1').par.active = False
        old.allowCooking = False
        old.nodeX, old.nodeY = -600, -850
        old.comment = 'Preserved original plugin. Class masks merge people; disabled for instance RGB experiment.'
        if getattr(b.par, 'Enable', None) is None:
            page = b.appendCustomPage('RGB Input')
            page.appendToggle('Enable', label='Enable Person Input')[0].val = False
            fps = page.appendFloat('Inferencefps', label='Inference FPS')[0]
            fps.val, fps.min, fps.max, fps.clampMin, fps.clampMax = 5, 1, 10, True, True
            conf = page.appendFloat('Confidence', label='Person Confidence')[0]
            conf.val, conf.min, conf.max, conf.clampMin, conf.clampMax = .45, .1, .95, True, True
        device = node(videodeviceinTOP, 'camera_device', -850, 260)
        device.par.driver = 'avfoundation'
        device.par.device = op('/project1/glyph_grid_system/videodevin1').par.device.eval()
        device.par.active.expr = 'parent().par.Enable'
        camera = node(selectTOP, 'camera_in', -600, 260)
        camera.par.top = device.path
        camera.par.outputresolution = 'custom'
        camera.par.resolutionw, camera.par.resolutionh = 640, 360
        camera.par.outputaspect = 'resolution'
        camera.par.format = 'rgba8fixed'
        for index, (name, x, y) in enumerate([('source_frame', -320, 260), ('instance_masks', -320, 60), ('out_people', -40, 260)]):
            n = node(scriptTOP, name, x, y)
            callbacks = n.par.callbacks.eval()
            callbacks.text = 'def onCook(scriptOp):\n    pass\n'
            callbacks.nodeX, callbacks.nodeY = -600 + index * 250, -1100
            n.par.modoutsidecook = True
            n.copyNumpyArray(np.zeros((360, 640, 4), np.uint8))
        for i, channel in enumerate(['red','green','blue','alpha'], 1):
            y = -(i - 1) * 190
            person = node(reorderTOP, 'person_' + str(i), 260, y)
            person.inputConnectors[0].connect(b.op('source_frame'))
            person.inputConnectors[1].connect(b.op('instance_masks'))
            person.par.outputalpha, person.par.outputalphachan = 'input2', channel
            avg = node(analyzeTOP, 'rgb_average_' + str(i), 510, y)
            avg.inputConnectors[0].connect(person)
            avg.par.op, avg.par.mask, avg.par.analyzechannel = 'average', 'alpha', 'independent'
            avg.par.format = 'rgba32float'
            channels = node(toptoCHOP, 'rgb_channels_' + str(i), 760, y)
            channels.par.top = avg.path
            channels.par.outputcolorspace = 'passthrough'
            out = node(nullCHOP, 'out_rgb_' + str(i), 1010, y)
            out.inputConnectors[0].connect(channels)
            out.comment = 'Only valid when matching slot is present in people_rgb. Track IDs are temporary.'
        node(tableDAT, 'people_rgb', 1260, 0)
        node(textDAT, 'input_status', 1260, 260).text = 'OFF'
        http = node(webclientDAT, 'inference_http', -320, -570)
        http.par.timeout = 7000
        callbacks = http.par.callbacks.eval()
        callbacks.nodeX, callbacks.nodeY = -40, -570
        callbacks.text = "def onResponse(dat, code, headers, data, id):\n    op('input_runtime').module.response(dat, code, headers, data, id)\ndef onError(dat, id, url, error):\n    op('input_runtime').module.error(dat, id, url, error)\n"
        runtime = node(executeDAT, 'input_runtime', -600, -570)
        runtime.par.active = False
        runtime.text = Path(project.folder, 'td_pipeline', 'td_runtime.py').read_text()
        runtime.par.framestart, runtime.par.start, runtime.par.exit = True, True, True
        runtime.par.active = True
        runtime.module.clear_result()
        for i, n in enumerate([n for n in b.children if n.name.endswith('_callbacks')]):
            n.nodeX, n.nodeY = -600 + i * 300, -1100
        me.nodeX, me.nodeY = 260, -850
        b.op('rgb_inspection').nodeX, b.op('rgb_inspection').nodeY = 510, -850
        b.op('rgb_inspection').text = json.dumps({'ok': True, 'created': len(b.children)})
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
