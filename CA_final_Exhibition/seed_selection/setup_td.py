"""One-shot install using the existing MacTD bridge Execute DAT."""
def onFrameStart(frame):
    me.par.active=False
    import json,sys,traceback,importlib
    from pathlib import Path
    root=Path(project.folder).parent
    report={}
    try:
        p=op('/project1')
        engine=p.op('glyph_grid_system/rgb_ca_runtime').module
        if engine.active is not None:
            raise RuntimeError('An existing glyph is active; finish it before switching the mapping')
        p.op('glyph_grid_system').par.Runrgbca=False
        engine.ca=importlib.reload(engine.ca)
        old=p.op('ca_ecology')
        old.par.Run=False
        for n in old.children:
            if n.isDAT and hasattr(n.par,'active'):n.par.active=False
            if n.isTOP:n.viewer=False
        b=p.op('seed_selection') or p.create(baseCOMP,'seed_selection')
        if not b.customPars:
            page=b.appendCustomPage('Selection')
            source=page.appendMenu('Source',label='Source')[0]
            source.menuNames=['live','test'];source.menuLabels=['Live / saved RGB preview','Test RGB (read-only)']
            source.val='live'
            for name,value in [('Testr',224),('Testg',128),('Testb',128)]:
                par=page.appendFloat(name,label=name[4:].upper()+' test')[0]
                par.val,par.min,par.max,par.clampMin,par.clampMax=value,0,255,True,True
        def node(kind,name):return b.op(name) or b.create(kind,name)
        runtime=node(executeDAT,'selection_runtime');runtime.par.active=False
        if str(root/'seed_selection') not in sys.path:sys.path.insert(0,str(root/'seed_selection'))
        if 'view' in sys.modules:importlib.reload(sys.modules['view'])
        runtime.text=(root/'seed_selection/td_runtime.py').read_text(encoding='utf-8')
        runtime.par.framestart=True;runtime.par.start=True
        for name in ['status','selection_state']:node(textDAT,name)
        top=node(scriptTOP,'seed_pixels');top.lock=False
        cb=top.par.callbacks.eval()
        cb.text="def onCook(scriptOp):\n    scriptOp.copyNumpyArray(op('selection_runtime').module.pixels[::-1].copy())\n"
        top.par.modoutsidecook=False
        labels=[
            ('title','',744,16,52,'Times New Roman'),
            ('library_caption','1024 seeds\n36 × 36',1016,24,16,'Menlo'),
            ('selected_caption','R → INDEX',744,283,18,'Menlo'),
            ('selected_index','',1016,296,16,'Menlo'),
            ('r_value','r',744,100,45,'Times New Roman'),
            ('r_mapping','',1016,100,17,'Menlo'),
            ('ruler_labels','0',744,240,14,'Menlo'),
            ('ruler_max','1023',1210,240,14,'Menlo'),
            ('gb_rules','',1016,390,17,'Apple SD Gothic Neo'),
            ('survival_rules','',1016,480,17,'Apple SD Gothic Neo'),
            ('birth_neighbors','0  1  2  3  4  5  6  7  8',1016,466,10,'Menlo'),
            ('survival_neighbors','0  1  2  3  4  5  6  7  8',1016,556,10,'Menlo'),
            ('description','R은 최초의 배치를 고른다.\nG · B는 주변 8칸을 살펴\n탄생과 생존을 결정한다.',744,604,16,'Apple SD Gothic Neo'),
            ('source_label','',744,680,12,'Apple SD Gothic Neo'),
        ]
        texts=[]
        for name,text,x,y,size,font in labels:
            n=node(textTOP,name)
            n.par.outputresolution='custom';n.par.resolutionw=1280;n.par.resolutionh=720
            n.par.text=text;n.par.font=font;n.par.fontsizexunit='pixels';n.par.fontsizex=size
            n.par.alignx='left';n.par.aligny='top';n.par.positionunit='pixels'
            n.par.positionx=x;n.par.positiony=-y
            n.par.fontcolorr=0;n.par.fontcolorg=0;n.par.fontcolorb=0;n.par.fontalpha=1;n.par.bgalpha=0
            texts.append(n)
        comp=node(compositeTOP,'compose')
        next(par for par in comp.pars() if par.isMenu and 'over' in (par.menuNames or [])).val='over'
        comp.par.outputresolution='custom';comp.par.resolutionw=1280;comp.par.resolutionh=720
        for connector in comp.inputConnectors:connector.disconnect()
        for i,n in enumerate(texts+[top]):comp.inputConnectors[i].connect(n)
        out=node(nullTOP,'out_seed_selection');out.inputConnectors[0].connect(comp)
        out.par.inputfiltertype='nearest'
        for i,n in enumerate(b.children):
            n.nodeX=(i%4)*280;n.nodeY=1000-(i//4)*230;n.nodeWidth=210;n.nodeHeight=130
            if n.isTOP:n.viewer=(n==out);n.display=(n==out)
        others=[n for n in p.children if n not in [b,me,p.op('seed_text_probe')]]
        edge=max(n.nodeX+n.nodeWidth for n in others)+300
        b.nodeX=edge;b.nodeY=max(n.nodeY for n in others);b.nodeWidth=220;b.nodeHeight=140
        me.nodeX=edge;me.nodeY=b.nodeY-330;me.nodeWidth=220;me.nodeHeight=140
        probe=p.op('seed_text_probe')
        if probe:probe.destroy()
        select=old.op('seed_selection_source') or old.create(selectTOP,'seed_selection_source')
        select.par.top=out.path
        select.nodeX=max(n.nodeX+n.nodeWidth for n in old.children if n!=select)+280
        select.nodeY=0;select.nodeWidth=210;select.nodeHeight=130
        select.viewer=False
        alias=old.op('out_ecology')
        for connector in alias.inputConnectors:connector.disconnect()
        alias.inputConnectors[0].connect(select)
        alias.display=True;alias.viewer=False
        p.op('pi_glyph_display').par.Source='live'
        p.op('glyph_grid_system/rule_guide_36').text='RGB CA v2: R chooses one of 1024 stored seeds using floor(R*1024), clamped at1023. G/B use four birth/survival bins. No sequence variation. Saved historical seeds are preserved. Mapping is an artistic translation, not a property of people.'
        runtime.module.base=runtime.module.view.background(runtime.module.seeds)
        runtime.module.pixels=runtime.module.base.copy()
        runtime.module.key=None;runtime.module.last_content=None;runtime.module.last_tick=0
        runtime.par.active=True;runtime.module.onFrameStart(frame)
        out.cook(force=True)
        out.openViewer()
        report={'ok':True,'project':project.name,'output':out.path,'alias':alias.path,'status':b.op('status').text,'size':[out.width,out.height]}
    except Exception:
        report={'ok':False,'error':traceback.format_exc()}
    Path(project.folder,'td_pipeline','seed_screen_setup_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
