"""Install only the third, independent visual in /project1/ca_ecology."""
def onFrameStart(frame):
    me.par.active = False
    import traceback
    try:
        install()
    except Exception:
        op('/project1/segmentation/rgb_inspection').text = traceback.format_exc()


def install():
    import json
    import numpy as np
    from pathlib import Path
    folder = Path(project.folder) / 'td_pipeline'
    b = op('/project1/ca_ecology')
    if b is None:
        raise RuntimeError('Run the project probe first')
    if b.op('ecology_runtime'):
        b.op('ecology_runtime').par.active = False
    def page(name):
        return next((p for p in b.customPages if p.name == name), None) or b.appendCustomPage(name)
    def parameter(pg, kind, name, label, default=None, limits=None, menus=None):
        p = getattr(b.par, name, None)
        if p is None:
            p = getattr(pg, 'append' + kind)(name, label=label)[0]
            if menus:
                p.menuNames, p.menuLabels = menus
            if default is not None:
                p.val = default
            if limits:
                p.min, p.max = limits
                p.clampMin = p.clampMax = True
        return p
    pg = page('Simulation')
    parameter(pg, 'Toggle', 'Run', 'Run Ecology', False)
    parameter(pg, 'Pulse', 'Step', 'Single Generation')
    parameter(pg, 'Float', 'Stepspersec', 'Generations / Second', 12, (1, 30))
    parameter(pg, 'Menu', 'Worldsize', 'World Size (Apply)', 'medium', menus=(
        ['small','medium','large'], ['256 x 144','512 x 288','1024 x 576']))
    parameter(pg, 'Menu', 'Birth', 'Birth Rule (Apply)', 'b3', menus=(
        ['b3','b36','b368','b3678'], ['B3','B36','B368','B3678']))
    parameter(pg, 'Menu', 'Survival', 'Survival Rule (Apply)', 's23', menus=(
        ['s23','s238','s2368','s235678'], ['S23','S238','S2368','S235678']))
    parameter(pg, 'Pulse', 'Applyreset', 'Apply Rules + Clear World')
    pg = page('Input')
    parameter(pg, 'Menu', 'Inputmode', 'Input Mode', 'manual', menus=(
        ['manual','replay','live'], ['Manual Saved','Replay Saved Once','Live New Observations']))
    b.par.Inputmode.menuNames=['manual','replay','live','test']
    b.par.Inputmode.menuLabels=['Manual Saved','Replay Saved Once','Live New Observations','Test RGB Table']
    parameter(pg, 'Pulse', 'Teststart', 'Clear + Prepare Test RGB')
    parameter(pg, 'Pulse', 'Injectnext', 'Inject Next Observation')
    parameter(pg, 'Float', 'Injectinterval', 'Injection Interval (Seconds)', 3, (.5,30))
    parameter(pg, 'Int', 'Copies', 'Seed Copies / Observation', 4, (1,8))
    parameter(pg, 'Pulse', 'Replaystart', 'Clear + Prepare Saved Replay')
    pg = page('Appearance')
    parameter(pg, 'Float', 'Agescale', 'Palette Age (Generations)', 40, (1,300))
    parameter(pg, 'Float', 'Historyretain', 'History Retain / Observation', .99, (0,1))
    parameter(pg, 'Float', 'Historyopacity', 'History Visibility', .45, (0,1))
    parameter(pg, 'Toggle', 'Gridshow', 'Show Cell Grid', False)
    parameter(pg, 'Float', 'Gridopacity', 'Grid Opacity', .15, (0,1))
    if getattr(b.par, 'Backgroundr', None) is None:
        for p, value in zip(pg.appendRGB('Background', label='Background'), (.025,.028,.03)):
            p.val = value
    b.par.Run = False
    def node(kind,name,x,y):
        n = b.op(name) or b.create(kind,name)
        n.bypass = False
        n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight = x,y,180,110
        n.viewer = False
        return n
    def connect(source,target,index=0):
        target.inputConnectors[index].connect(source)
    zero = node(constantTOP,'empty_state',0,600)
    zero.par.colorr=zero.par.colorg=zero.par.colorb=0
    zero.par.alpha=1
    zero.par.outputresolution='custom'
    zero.par.resolutionw,zero.par.resolutionh=512,288
    zero.par.format='rgba32float'
    seed = node(scriptTOP,'seed_input',0,300)
    seed.par.modoutsidecook=True
    callback=seed.par.callbacks.eval()
    callback.text='def onCook(scriptOp):\n    pass\n'
    callback.nodeX,callback.nodeY=0,50
    callback.nodeWidth,callback.nodeHeight=180,110
    callback.bypass=False
    seed.copyNumpyArray(np.zeros((36,36,4),np.float32))
    for name,x in [('state_feedback',260),('history_feedback',1040)]:
        n=node(feedbackTOP,name,x,600)
        connect(zero,n)
        n.par.reset=True
        n.par.format='rgba32float'
    def shader(name,file,x,inputs,uniforms):
        n=node(glslTOP,name,x,300)
        code=n.par.pixeldat.eval()
        code.text=(folder/file).read_text()
        code.nodeX,code.nodeY,code.nodeWidth,code.nodeHeight=x,50,180,110
        code.bypass=False
        for suffix,y in [('info',-800),('compute',-1050)]:
            helper=b.op(name+'_'+suffix)
            if helper:
                helper.nodeX,helper.nodeY,helper.nodeWidth,helper.nodeHeight=x,y,180,110
        for i,source in enumerate(inputs): connect(b.op(source),n,i)
        n.par.format='rgba32float'
        n.par.outputresolution='custom'
        n.par.resolutionw,n.par.resolutionh=512,288
        n.par.inputfiltertype='nearest'
        n.par.filtertype='nearest'
        n.par.errorbehavior='showprevious'
        n.seq.vec.numBlocks=len(uniforms)
        for i,uniform in enumerate(uniforms):
            getattr(n.par,'vec{}name'.format(i)).val=uniform
            for c in 'xyzw': getattr(n.par,'vec{}value{}'.format(i,c)).val=0
        return n
    state=shader('state_step','ecology_state.glsl',520,['state_feedback','seed_input'],['uClock','uRule'])
    state.par.vec1valuex,state.par.vec1valuey=8,12
    n=node(nullTOP,'state_out',780,300); connect(state,n)
    b.op('state_feedback').par.top=n.path
    history=shader('history_step','ecology_history.glsl',1300,['history_feedback','state_out'],['uHistory'])
    n=node(nullTOP,'history_out',1560,300); connect(history,n)
    b.op('history_feedback').par.top=n.path
    palette=node(rampTOP,'palette',1560,600)
    palette.par.outputresolution='custom'
    palette.par.resolutionw,palette.par.resolutionh=256,1
    palette.par.type='horizontal'
    keys=palette.par.dat.eval()
    keys.nodeX,keys.nodeY,keys.nodeWidth,keys.nodeHeight=1560,850,180,110
    keys.bypass=False
    if not b.fetch('palette_initialized',False):
        keys.clear()
        for row in [['pos','r','g','b','a'],[0,.97,.93,.72,1],[.25,.95,.24,.19,1],
                    [.65,.1,.8,.65,1],[1,.22,.38,.85,1]]: keys.appendRow(row)
        b.store('palette_initialized',True)
    display=shader('display','ecology_display.glsl',1820,['state_out','history_out','palette'],['uView','uBackground'])
    display.par.resolutionw,display.par.resolutionh=1024,576
    display.par.format='rgba8fixed'
    for c,p in zip('xyzw',['Agescale','Historyopacity','Gridopacity','Gridshow']):
        getattr(display.par,'vec0value'+c).expr="parent().par."+p
    for c,p in zip('xyz',['Backgroundr','Backgroundg','Backgroundb']):
        getattr(display.par,'vec1value'+c).expr="parent().par."+p
    out=node(nullTOP,'out_ecology',2080,300); connect(display,out)
    out.display=True; out.viewer=True
    b.par.opviewer=out.path
    b.comment='3. Independent CA ecology. Does not alter segmentation or glyph storage.'
    node(tableDAT,'input_records',260,-250)
    test_colors=node(tableDAT,'test_colors',0,-250)
    if not test_colors.text.strip():
        test_colors.clear()
        test_colors.appendRow(['r','g','b'])
        for i in range(12):
            test_colors.appendRow([round(i/11,4),round(((i*5)%12)/11,4),round(((i*7)%12)/11,4)])
    node(textDAT,'status',520,-250)
    runtime=node(executeDAT,'ecology_runtime',780,-250)
    runtime.par.active=False
    runtime.text=(folder/'ecology_runtime.py').read_text()
    runtime.module.initialized=False
    runtime.par.framestart=True
    runtime.par.start=True
    commands=node(parameterexecuteDAT,'ecology_commands',1040,-250)
    commands.text="def onPulse(par):\n    parent().op('ecology_runtime').module.pulse(par.name)\n"
    commands.par.op=b.path
    commands.par.pars='Step Applyreset Injectnext Replaystart Teststart'
    commands.par.onpulse=True
    for name in ('valuechange','valueschanged','expressionchange','exportchange','enablechange','modechange'):
        getattr(commands.par,name).val=False
    commands.par.active=True
    runtime.par.active=True
    op('/project1/segmentation/rgb_inspection').text=json.dumps({'ok':True,'ecology':b.path,'project':project.name})
