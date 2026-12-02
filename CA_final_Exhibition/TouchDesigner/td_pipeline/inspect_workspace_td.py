def onFrameStart(frame):
    me.par.active = False
    import json
    from pathlib import Path
    nodes = [n for n in op('/project1').findChildren()
             if '/mactd_' not in n.path]
    dats, files = [], []
    for n in nodes:
        if n.isDAT and '/Users/' in n.text:
            dats.append({'path':n.path,'lines':[s for s in n.text.splitlines() if '/Users/' in s]})
        for p in n.pars():
            if str(p.style) in ('File','Folder'):
                try:
                    value = str(p.eval())
                except Exception:
                    files.append({'node':n.path,'parameter':p.name,'unresolved':True,'expression':p.expr})
                    continue
                if value:
                    files.append({'node':n.path,'parameter':p.name,'value':value,
                                  'mode':str(p.mode),'expression':p.expr})
    report = {'project':project.name,'folder':project.folder,'dats':dats,'files':files,
              'top_level':[n.path for n in op('/project1').children]}
    Path(project.folder,'td_pipeline','workspace_inspection.json').write_text(json.dumps(report,indent=2))
    parent().op('rgb_inspection').text = json.dumps(report)
