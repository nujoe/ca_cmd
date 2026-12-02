def onFrameStart(frame):
    me.par.active=False
    from pathlib import Path
    b=op('/project1/ca_ecology')
    n=b.op('benchmark_status') or b.create(textDAT,'benchmark_status')
    n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight=520,-550,180,110
    n=b.op('benchmark') or b.create(executeDAT,'benchmark')
    n.par.active=False
    n.text=(Path(project.folder)/'td_pipeline'/'benchmark_ecology_td.py').read_text()
    n.bypass=False
    n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight=260,-550,180,110
    n.par.framestart=True
    n.par.active=True
