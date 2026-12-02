def onFrameStart(frame):
 me.par.active=False
 import json
 from pathlib import Path
 paths=['/project1','/project1/segmentation','/project1/glyph_grid_system','/project1/seed_selection','/project1/pi_glyph_display']
 data={'project':project.name,'folder':project.folder,'nodes':[]}
 for path in paths:
  n=op(path)
  if n:data['nodes'].append({'path':path,'params':{p.name:str(p.eval()) for p in n.customPars},'children':[{'path':c.path,'type':c.type,'inputs':[i.path for i in c.inputs],'error':c.errors()} for c in n.children]})
 Path('/private/tmp/ca_live_20261111/td_inspection.json').write_text(json.dumps(data,indent=2))
