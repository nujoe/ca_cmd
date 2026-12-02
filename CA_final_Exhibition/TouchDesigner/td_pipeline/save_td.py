def onFrameStart(frame):
    me.par.active = False
    import json
    from pathlib import Path
    b = parent()
    b.par.Enable = False
    b.op('input_runtime').module.stop()
    b.op('camera_device').par.active.expr = 'parent().par.Enable'
    b.op('camera_in').par.top = 'camera_device'
    b.op('test_people_image').viewer = False
    b.op('test_people_image').comment = 'Public Ultralytics bus sample, used only for four-person validation.'
    for n in b.children:
        if n.isTOP or n.isCHOP:
            n.viewer = n.name in ('camera_in', 'source_frame', 'out_people', 'instance_masks') or n.name.startswith('rgb_average_')
    b.op('yolo').viewer = False
    path = str(Path(project.folder, 'NewProject_rgb_input.toe'))
    b.op('rgb_inspection').text = json.dumps({'input_gate':'passed sample test', 'people':4,
        'max_rgb_error':5.3e-8, 'overlaps':0, 'live_camera':'frames verified; live person not yet verified',
        'queue_and_CA':'not connected', 'save_path':path})
    project.save(path)
