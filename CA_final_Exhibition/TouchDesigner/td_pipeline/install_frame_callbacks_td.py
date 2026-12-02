"""Use Script TOP onCook, never serialize camera frames in locked operators."""
def onFrameStart(frame):
    me.par.active = False
    from pathlib import Path
    import json, traceback
    try:
        b = parent()
        b.par.Enable = False
        b.op('input_runtime').module.stop()
        ca = op('/project1/glyph_grid_system')
        ca.par.Runrgbca = False
        for base,runtime,filename,names in [
            (b,'input_runtime','td_runtime.py',['source_frame','instance_masks','out_people','out_silhouettes','color_swatches']),
            (ca,'rgb_ca_runtime','ca_runtime.py',['rgb_seed_array','rgb_ca_state','rgb_archive_snapshot'])]:
            base.op(runtime).par.active = False
            base.op(runtime).text = Path(project.folder,'td_pipeline',filename).read_text()
            for name in names:
                n = base.op(name)
                cb = n.par.callbacks.eval()
                cb.text = ("import numpy as np\ndef onCook(scriptOp):\n"
                           "    pixels = op('"+runtime+"').module.frames.get(scriptOp.name)\n"
                           "    if pixels is None:\n"
                           "        pixels = np.zeros((36,36,4),np.uint8)\n"
                           "    scriptOp.copyNumpyArray(pixels)\n")
                n.lock = False
                n.par.modoutsidecook = False
            base.op(runtime).par.active = True
        b.op('input_runtime').module.stop()
        ca.op('rgb_ca_runtime').module.onFrameStart(frame)
        b.op('rgb_inspection').text = json.dumps({'ok':True,'unlocked_callbacks':True})
    except Exception:
        parent().op('rgb_inspection').text = traceback.format_exc()
