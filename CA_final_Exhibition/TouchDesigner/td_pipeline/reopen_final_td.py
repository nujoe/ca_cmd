def onFrameStart(frame):
    me.par.active = False
    from pathlib import Path
    project.load(str(Path(project.folder,'CA_final.toe')))
