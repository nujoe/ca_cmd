"""One-shot read-only inspection, executed by a temporary TD Execute DAT."""

def onFrameStart(frame):
    me.par.active = False
    import json
    import traceback
    report = op("/project1/segmentation/rgb_inspection")
    if report is None:
        report = op("/project1/segmentation").create(textDAT, "rgb_inspection")
    report.nodeX, report.nodeY = -500, -600
    try:
        def describe(node):
            result = {"path": node.path, "type": node.type,
                      "inputs": [n.path for n in node.inputs],
                      "position": [node.nodeX, node.nodeY],
                      "errors": node.errors(), "warnings": node.warnings()}
            pars = node.customPars if node.isCOMP else node.pars()
            result["parameters"] = {p.name: str(p.eval()) for p in pars}
            if node.isTOP:
                result["size"] = [node.width, node.height, node.depth]
            if node.isDAT:
                result["text"] = node.text[:2500]
            return result
        paths = ["/project1/segmentation/yolo", "/project1/segmentation/yolo/synched_frame",
                 "/project1/segmentation/yolo/segmentation1", "/project1/segmentation/yolo/objects",
                 "/project1/segmentation/yolo/segmentation_data",
                 "/project1/segmentation/yolo/webrender1",
                 "/project1/glyph_grid_system/videodevin1"]
        report.text = json.dumps({"ok": True, "nodes": [describe(op(p)) for p in paths]}, indent=2)
    except Exception:
        report.text = json.dumps({"ok": False, "error": traceback.format_exc()})
