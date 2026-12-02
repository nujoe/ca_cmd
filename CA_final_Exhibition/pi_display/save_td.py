def onFrameStart(frame):
    me.par.active = False
    from pathlib import Path
    import json,traceback
    try:
        b = op('/project1/pi_glyph_display')
        assert not any(n.errors() for n in b.children)
        assert b.par.Columns.eval() == 5
        assert b.par.Source.eval() == 'live'
        target = Path(project.folder,'CA_final_pi_display.toe')
        saved = project.save(str(target))
        result = {'saved':saved,'path':str(target),'default_mode':'live','columns':5}
    except Exception:
        result = {'saved':False,'error':traceback.format_exc()}
    parent().op('rgb_inspection').text = json.dumps(result)
