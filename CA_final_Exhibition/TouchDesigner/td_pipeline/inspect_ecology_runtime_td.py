def onFrameStart(frame):
    me.par.active=False
    import json
    b=op('/project1/ca_ecology')
    m=b.op('ecology_runtime').module
    nodes=list(b.children)
    overlaps=[]
    for i,a in enumerate(nodes):
        for c in nodes[i+1:]:
            if a.nodeX<c.nodeX+c.nodeWidth and c.nodeX<a.nodeX+a.nodeWidth and a.nodeY<c.nodeY+c.nodeHeight and c.nodeY<a.nodeY+a.nodeHeight:
                overlaps.append([a.name,c.name])
    result={'state':b.op('status').text,'overlaps':overlaps,
            'nodes':[(n.name,n.type,n.nodeX,n.nodeY) for n in nodes],
            'errors':{n.name:n.errors() for n in nodes if n.errors()},
            'source_count':len(m.records),'seen_count':len(m.seen),
            'benchmark':b.op('benchmark').module.result,
            'segmentation_status':op('/project1/segmentation/collection_status').text}
    op('/project1/segmentation/rgb_inspection').text=json.dumps(result)
