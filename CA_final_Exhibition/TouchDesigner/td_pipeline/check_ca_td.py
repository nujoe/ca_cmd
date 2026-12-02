"""Verify live TD pixels against immutable arrays, without saving camera images."""
def onFrameStart(frame):
    me.par.active=False
    import json,traceback
    import numpy as np
    b=op('/project1/glyph_grid_system')
    try:
        runtime=b.op('rgb_ca_runtime').module
        records=runtime.ca.completed(runtime.paths()[1])
        names=['rgb_seed_array','rgb_ca_state','rgb_archive_snapshot','glyph_seed_36',
               'glyph_ca_out_36','glyph_generation_display','glyph_generation_out',
               'glyph_archive_state','glyph_archive_grid_display','glyph_grid_out',
               'glyph_system_display','glyph_system_out','rgb_ca_runtime']
        errors={}
        pixels={}
        for name in names:
            node=b.op(name)
            node.cook(force=True)
            if node.errors(): errors[name]=node.errors()
            if node.isTOP:
                a=node.numpyArray(delayed=False)
                pixels[name]={'size':[node.width,node.height],
                              'bypass':node.bypass,'lock':node.lock,
                              'gray_pixels':int(((a[:,:,0]>.01)&(a[:,:,0]<.99)).sum()),
                              'black_pixels':int((a[:,:,0]<.5).sum()),
                              'white_pixels':int((a[:,:,0]>.5).sum())}
        assert not errors,errors
        assert all(not b.op(n).bypass for n in names), 'Active CA display chain is bypassed'
        assert pixels['glyph_system_out']['size']==[1024,720], 'Wrong combined display resolution'
        assert pixels['glyph_generation_out']['size']==[720,720], 'Wrong generation display resolution'
        assert pixels['glyph_system_out']['gray_pixels']==0, 'Combined output must stay crisp binary black/white'
        actual=(b.op('rgb_archive_snapshot').numpyArray(delayed=False)[::-1,:,0]>.5).astype(np.uint8)
        np.testing.assert_array_equal(actual,runtime.ca.archive_grid(records))
        state=(b.op('rgb_ca_state').numpyArray(delayed=False)[::-1,:,0]>.5).astype(np.uint8)
        expected=runtime.active['states'][runtime.shown] if runtime.active is not None else records[-1]['final_grid']
        np.testing.assert_array_equal(state,expected)
        overlaps=[]
        new=[n for n in b.children if n.name.startswith(('rgb_','ca_'))]
        for a in new:
            for c in b.children:
                if a==c: continue
                if (a.nodeX<c.nodeX+c.nodeWidth and c.nodeX<a.nodeX+a.nodeWidth
                    and a.nodeY<c.nodeY+c.nodeHeight and c.nodeY<a.nodeY+a.nodeHeight):
                    overlaps.append([a.name,c.name])
        assert not overlaps,overlaps
        result={'passed':True,'status':b.op('ca_status').text,'records':len(records),
                'unique_results':len({r['signature'] for r in records}),
                'rules':sorted({r['rule'] for r in records}),'pixels':pixels,'overlaps':overlaps}
        op('/project1/segmentation/rgb_inspection').text=json.dumps(result)
        pane=next((p for p in ui.panes if p.type==PaneType.NETWORKEDITOR),None)
        if pane:
            pane.owner=b
            pane.home()
    except Exception:
        op('/project1/segmentation/rgb_inspection').text=traceback.format_exc()
