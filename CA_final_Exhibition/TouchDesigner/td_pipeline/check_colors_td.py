def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    import numpy as np
    b = parent()
    try:
        nodes = [n for n in b.children if n.name != 'yolo']
        overlaps = []
        for i,a in enumerate(nodes):
            for c in nodes[i+1:]:
                if (a.nodeX < c.nodeX+c.nodeWidth and c.nodeX < a.nodeX+a.nodeWidth
                    and a.nodeY < c.nodeY+c.nodeHeight and c.nodeY < a.nodeY+a.nodeHeight):
                    overlaps.append([a.name,c.name])
        pixels = b.op('out_silhouettes').numpyArray(delayed=False)
        active = pixels[:,:,3] > .5
        unique = np.unique(np.rint(pixels[active,:3]*255).astype(np.uint8),axis=0)
        errors = {n.name:n.errors() for n in nodes if n.errors()}
        assert active.any(), 'No silhouette pixels'
        assert len(unique) <= 4, 'Silhouettes must be flat colors'
        assert not overlaps, overlaps
        assert not errors, errors
        report = {'passed':True, 'project':project.name,'status':b.op('input_status').text,
                  'collection':b.op('collection_status').text, 'silhouette_pixels':int(active.sum()),
                  'flat_colors':unique.tolist(), 'saved_rows':b.op('saved_colors').numRows-1,
                  'overlaps':overlaps,'errors':errors}
        b.op('rgb_inspection').text = json.dumps(report)
        for n in b.children:
            if n.isTOP:
                n.display = n.name == 'out_silhouettes'
        pane = next((p for p in ui.panes if p.type == PaneType.NETWORKEDITOR),None)
        if pane:
            pane.owner = b
            pane.home()
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
