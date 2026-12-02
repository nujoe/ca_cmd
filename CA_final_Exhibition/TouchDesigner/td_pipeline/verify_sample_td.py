def onFrameStart(frame):
    me.par.active = False
    import json, traceback
    import numpy as np
    b = parent()
    try:
        table = b.op('people_rgb')
        assert table.numRows >= 3, 'Need at least two detected people for this sample test'
        errors = []
        for row in range(1, table.numRows):
            reference = [float(table[row, key]) for key in ('r','g','b')]
            n = b.op('rgb_average_' + str(row))
            n.cook(force=True)
            measured = n.numpyArray(delayed=False)[0, 0, :3]
            error = float(np.abs(measured - reference).max())
            assert error < 1e-5, (row, measured, reference)
            errors.append(error)
        nodes = [n for n in b.children if n.name != 'yolo']
        overlaps = []
        for i, a in enumerate(nodes):
            for c in nodes[i+1:]:
                if (a.nodeX < c.nodeX+c.nodeWidth and c.nodeX < a.nodeX+a.nodeWidth
                    and a.nodeY < c.nodeY+c.nodeHeight and c.nodeY < a.nodeY+a.nodeHeight):
                    overlaps.append([a.name,c.name])
        assert not overlaps, overlaps
        failures = {n.name:n.errors() for n in nodes if n.errors()}
        assert not failures, failures
        b.op('rgb_inspection').text = json.dumps({'passed':True,'people':table.numRows-1,
                         'rgb_max_errors':errors,'overlaps':overlaps,'errors':failures})
    except Exception:
        b.op('rgb_inspection').text = traceback.format_exc()
