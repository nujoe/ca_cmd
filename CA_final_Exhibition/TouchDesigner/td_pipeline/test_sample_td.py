def onFrameStart(frame):
    me.par.active = False
    b = parent()
    n = b.op('test_people_image') or b.create(moviefileinTOP, 'test_people_image')
    n.nodeX, n.nodeY = -850, 60
    from pathlib import Path
    n.par.file = str(Path(project.folder).parent / 'td_RGB_GLYPHS/.runtime/bus.jpg')
    n.viewer = True
    b.op('camera_in').par.top = n.path
    b.op('rgb_inspection').text = 'Public sample image selected temporarily; restore camera_device after test.'
