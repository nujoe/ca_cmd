def onFrameStart(frame):
 me.par.active=False
 import json,traceback,sys
 from pathlib import Path
 root=Path(project.folder).parent;live=root/'live_distribution';report={}
 try:
  p=op('/project1');s=p.op('segmentation');g=p.op('glyph_grid_system');old=p.op('seed_selection')
  s.par.Enable=False;s.op('input_runtime').module.stop();s.op('input_runtime').par.active=False
  g.par.Runrgbca=False;g.op('rgb_ca_runtime').par.active=False
  old.op('selection_runtime').par.active=False
  s.op('input_runtime').text=(live/'td_input.py').read_text(encoding='utf-8');s.op('input_runtime').par.active=True
  s.par.Inferencefps=3;s.par.Observe=3.5;s.par.Capacity=12;s.par.Inputsource='camera'
  for name in ['Observe','Capacity','Colorclusters','Colortolerance']:getattr(s.par,name).enable=False
  g.op('rgb_ca_runtime').text=(live/'td_ca.py').read_text(encoding='utf-8');g.op('rgb_ca_runtime').par.active=True;g.par.Cagenerations.enable=False
  b=p.op('final_pipeline') or p.create(baseCOMP,'final_pipeline')
  def node(kind,name):return b.op(name) or b.create(kind,name)
  def size(n,w=640,h=720):n.par.outputresolution='custom';n.par.resolutionw=w;n.par.resolutionh=h
  runtime=node(executeDAT,'visual_runtime');runtime.par.active=False;runtime.text=(live/'td_visuals.py').read_text(encoding='utf-8');runtime.par.framestart=True
  node(textDAT,'pipeline_status')
  for part in ['capture','seed','glyph']:
   pixels=node(scriptTOP,part+'_pixels');pixels.lock=False;pixels.par.modoutsidecook=False
   pixels.par.callbacks.eval().text="import numpy as np\ndef onCook(scriptOp):\n    a=op('visual_runtime').module.frames.get(scriptOp.name)\n    if a is None:a=np.full((720,640,4),255,np.uint8)\n    scriptOp.copyNumpyArray(a)\n"
   texts=[]
   for suffix,y in [('header',20),('footer',640 if part!='capture' else 550)]:
    text=node(textTOP,part+'_'+suffix);size(text);text.par.font=('Consolas' if sys.platform=='win32' else 'Menlo');text.par.fontsizexunit='pixels';text.par.fontsizex=18;text.par.alignx='left';text.par.aligny='top';text.par.positionunit='pixels';text.par.positionx=24;text.par.positiony=-y;text.par.fontcolorr=0;text.par.fontcolorg=0;text.par.fontcolorb=0;text.par.bgalpha=0;texts.append(text)
   comp=node(compositeTOP,part+'_compose');size(comp)
   next(par for par in comp.pars() if par.isMenu and 'over' in (par.menuNames or [])).val='over'
   for c in comp.inputConnectors:c.disconnect()
   for i,n in enumerate(texts+[pixels]):comp.inputConnectors[i].connect(n)
   out=node(nullTOP,'out_'+part);out.inputConnectors[0].connect(comp);out.par.inputfiltertype='nearest'
  axis=node(textTOP,'seed_axis');size(axis);axis.par.font=('Consolas' if sys.platform=='win32' else 'Menlo');axis.par.fontsizexunit='pixels';axis.par.fontsizex=16;axis.par.text='0                         128                         255';axis.par.alignx='left';axis.par.aligny='top';axis.par.positionunit='pixels';axis.par.positionx=64;axis.par.positiony=-238;axis.par.fontcolorr=0;axis.par.fontcolorg=0;axis.par.fontcolorb=0;axis.par.bgalpha=0
  comp=b.op('seed_compose');comp.inputConnectors[3].connect(axis)
  overview=node(layoutTOP,'out_pipeline');size(overview,1280,480)
  for c in overview.inputConnectors:c.disconnect()
  for i,part in enumerate(['capture','seed','glyph']):overview.inputConnectors[i].connect(b.op('out_'+part))
  overview.par.align='horizlr';overview.par.outputaspect='resolution';overview.par.inputfiltertype='nearest';overview.par.bgcolora=1
  # Repoint the existing second visual while retaining its earlier layout and code.
  sel=old.op('live_distribution_source') or old.create(selectTOP,'live_distribution_source');sel.par.top=b.op('out_seed').path
  old.op('out_seed_selection').inputConnectors[0].connect(sel);sel.nodeX=1400;sel.nodeY=-500;sel.nodeWidth=210;sel.nodeHeight=130
  if not b.customPars:
   page=b.appendCustomPage('Pipeline');page.appendToggle('Capture',label='Camera Capture');page.appendToggle('Generate',label='Run Glyph Growth')
  b.par.Capture=False;b.par.Generate=False
  controls=node(parameterexecuteDAT,'controls');controls.par.op=b.path;controls.par.pars='Capture Generate';controls.par.valuechange=True
  controls.text="def onValueChange(par,prev):\n    if par.name=='Capture':op('/project1/segmentation').par.Enable=bool(par.eval())\n    elif par.name=='Generate':op('/project1/glyph_grid_system').par.Runrgbca=bool(par.eval())\n    return\n"
  startup=node(executeDAT,'startup');startup.par.start=True;startup.text="def onStart():\n    import sys\n    for n in parent().children:\n        if n.type=='textTOP':n.par.font='Consolas' if sys.platform=='win32' else 'Menlo'\n    parent().par.Capture=False\n    parent().par.Generate=False\n    op('/project1/segmentation').par.Enable=False\n    op('/project1/glyph_grid_system').par.Runrgbca=False\n"
  readme=node(textDAT,'README');readme.text='01 out_capture: live person-mask RGB, valid 3.5s window / 5 samples\n02 out_seed: frozen R histogram -> original glyph grammar\n03 out_glyph: G rule + B stop, exact saved arrays\nout_pipeline: these three final visuals only\nControls: Camera Capture / Run Glyph Growth\n12 pending jobs includes print_ready. Start external printing/dispatch.py explicitly.\nOld records are preserved in td_pipeline; new events in live_distribution/data.\n'
  columns=[['capture_pixels','capture_header','capture_footer','capture_compose','out_capture'],['seed_pixels','seed_header','seed_footer','seed_compose','out_seed'],['glyph_pixels','glyph_header','glyph_footer','glyph_compose','out_glyph'],['out_pipeline','pipeline_status','README','controls','startup','visual_runtime']]
  placed=set()
  for col,names in enumerate(columns):
   for row,name in enumerate(names):n=b.op(name);n.nodeX=col*300;n.nodeY=800-row*180;n.nodeWidth=210;n.nodeHeight=110;placed.add(name)
  for i,n in enumerate(n for n in b.children if n.name not in placed):n.nodeX=(i%4)*300;n.nodeY=-450-(i//4)*180;n.nodeWidth=210;n.nodeHeight=110
  for n in b.children:
   if n.isTOP:n.viewer=n.name in ('out_capture','out_seed','out_glyph','out_pipeline');n.display=n==overview
  b.nodeX=max(n.nodeX+n.nodeWidth for n in p.children if n!=b)+300;b.nodeY=0;b.nodeWidth=250;b.nodeHeight=160
  runtime.par.active=True
  report={'ok':True,'project':project.name,'outputs':[b.op('out_'+x).path for x in ['capture','seed','glyph','pipeline']]}
 except Exception:report={'ok':False,'error':traceback.format_exc()}
 (live/'.runtime/setup_result.json').write_text(json.dumps(report,indent=2))
