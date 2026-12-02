"""One-shot patch of the existing generator, preserving legacy nodes and sources."""
def onFrameStart(frame):
    me.par.active=False
    import json,traceback
    from pathlib import Path
    import numpy as np
    b=op('/project1/glyph_grid_system')
    report=op('/project1/segmentation/rgb_inspection')
    try:
        page=next((p for p in b.customPages if p.name=='RGB CA'),None) or b.appendCustomPage('RGB CA')
        if getattr(b.par,'Runrgbca',None) is None:
            page.appendToggle('Runrgbca',label='Run RGB CA')[0].val=False
        b.par.Runrgbca=False
        for name,label,kind,value,low,high in [
            ('Glyphseconds','Seconds Per Glyph','Float',5,1,60),
            ('Cagenerations','CA Generations','Int',5,1,30)]:
            if getattr(b.par,name,None) is None:
                p=getattr(page,'append'+kind)(name,label=label)[0]
                p.val,p.min,p.max,p.clampMin,p.clampMax=value,low,high,True,True
        # Preserve old code/wiring in a text DAT before changing any output.
        backup=b.op('ca_before_rgb')
        if backup is None:
            backup=b.create(textDAT,'ca_before_rgb')
            backup.text=json.dumps({n.name:{'inputs':[i.path for i in n.inputs],
                'text':n.text if n.family=='DAT' and n.type=='text' else None}
                for n in b.children if n!=backup},indent=2)
        right=max(n.nodeX+n.nodeWidth for n in b.children if not n.name.startswith(('rgb_','ca_')))+300
        for i,name in enumerate(['rgb_seed_array','rgb_ca_state','rgb_archive_snapshot']):
            n=b.op(name) or b.create(scriptTOP,name)
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight=right+i*260,600,180,110
            cb=n.par.callbacks.eval()
            cb.text='def onCook(scriptOp):\n    pass\n'
            cb.nodeX,cb.nodeY=right+i*260,350
            n.par.modoutsidecook=True
            gray=np.ones((540,108),np.uint8)*255 if i==2 else np.zeros((36,36),np.uint8)
            pixels=np.empty((*gray.shape,4),np.uint8)
            pixels[:,:,:3]=gray[:,:,None]; pixels[:,:,3]=255
            n.copyNumpyArray(pixels)
            n.viewer=True
        for kind,name,x,y in [(textDAT,'ca_status',right,50),(tableDAT,'ca_current',right+260,50),
                              (tableDAT,'ca_records',right+520,50)]:
            n=b.op(name) or b.create(kind,name)
            n.nodeX,n.nodeY,n.nodeWidth,n.nodeHeight=x,y,180,110
        backup.nodeX,backup.nodeY=right,-250
        def connect(src,dst):
            for c in dst.inputConnectors: c.disconnect()
            dst.inputConnectors[0].connect(src)
        connect(b.op('rgb_seed_array'),b.op('glyph_seed_36'))
        b.op('glyph_seed_36').par.pixeldat.eval().text='''layout(location=0) out vec4 fragColor;
void main(){fragColor=TDOutputSwizzle(texelFetch(sTD2DInputs[0],ivec2(floor(vUV.st*36.0)),0));}
'''
        connect(b.op('rgb_ca_state'),b.op('glyph_ca_out_36'))
        connect(b.op('glyph_ca_out_36'),b.op('glyph_generation_display'))
        b.op('glyph_generation_display').par.pixeldat.eval().text='''layout(location=0) out vec4 fragColor;
void main(){
    vec2 grid=vUV.st*36.0;
    ivec2 cell=ivec2(clamp(floor(grid),vec2(0),vec2(35)));
    float live=texelFetch(sTD2DInputs[0],cell,0).r;
    float line=max(step(fract(grid.x),0.055),step(fract(grid.y),0.055));
    fragColor=TDOutputSwizzle(vec4(vec3(1.0-max(live,line)),1));
}
'''
        connect(b.op('rgb_archive_snapshot'),b.op('glyph_archive_state'))
        b.op('glyph_archive_grid_display').par.pixeldat.eval().text='''layout(location=0) out vec4 fragColor;
void main(){
    ivec2 cell=clamp(ivec2(floor(vUV.st*vec2(108,540))),ivec2(0),ivec2(107,539));
    vec2 grid=vUV.st*vec2(3,15);
    float line=max(step(fract(grid.x),0.035),step(fract(grid.y),0.02));
    float value=min(texelFetch(sTD2DInputs[0],cell,0).r,1.0-line);
    fragColor=TDOutputSwizzle(vec4(vec3(value),1));
}
'''
        connect(b.op('glyph_ca_out_36'),b.op('glyph_system_display'))
        b.op('glyph_system_display').inputConnectors[1].connect(b.op('glyph_archive_state'))
        b.op('glyph_system_display').par.pixeldat.eval().text='''layout(location=0) out vec4 fragColor;
bool gridLine(vec2 grid,vec2 cellSize){
    vec2 edge=min(fract(grid),1.0-fract(grid))*cellSize;
    return any(lessThan(edge,vec2(0.75)));
}
void main(){
    vec2 p=vec2(vUV.x,1.0-vUV.y)*vec2(1024,720);
    vec3 color=vec3(1);
    vec2 a=(p-vec2(40,100))/520.0;
    if(all(greaterThanEqual(a,vec2(0)))&&all(lessThan(a,vec2(1)))){
        ivec2 cell=ivec2(floor(a*36.0));
        float live=texelFetch(sTD2DInputs[0],ivec2(cell.x,35-cell.y),0).r;
        color=vec3(live>0.5||gridLine(a*36.0,vec2(520.0/36.0))?0:1);
    }
    vec2 b=(p-vec2(720,36))/vec2(129.6,648);
    if(all(greaterThanEqual(b,vec2(0)))&&all(lessThan(b,vec2(1)))){
        ivec2 cell=ivec2(floor(b*vec2(108,540)));
        float value=texelFetch(sTD2DInputs[1],ivec2(cell.x,539-cell.y),0).r;
        color=vec3(gridLine(b*vec2(3,15),vec2(43.2))?0:value);
    }
    fragColor=TDOutputSwizzle(vec4(color,1));
}
'''
        for name in ['glyph_seed_36','glyph_ca_out_36','glyph_generation_display','glyph_generation_out',
                     'glyph_archive_state','glyph_archive_grid_display','glyph_grid_out',
                     'glyph_system_display','glyph_system_out']:
            b.op(name).bypass=False
        for name,width,height in [('glyph_generation_display',720,720),
                                  ('glyph_archive_grid_display',216,1080),('glyph_system_display',1024,720)]:
            n=b.op(name)
            n.par.outputresolution='custom'
            n.par.resolutionw,n.par.resolutionh=width,height
        b.op('glyph_sequence_timer_36').par.play=False
        # The old receipt sender samples the obsolete timer. Do not send wrong rows.
        receipt=b.op('receipt_web_bridge/receipt_web_execute')
        if receipt: receipt.par.active=False
        b.op('rule_guide_36').text='''RGB CA experiment v1
R: 16 structured seed families. sequence changes stroke/hole/orientation variations.
G: birth counts [3], [3,6], [3,6,8], [3,6,7,8].
B: survival counts [2,3], [2,3,8], [2,3,6,8], [2,3,5,6,7,8].
G/B quartiles: [0,.25), [.25,.5), [.5,.75), [.75,1].
Rules are an artistic mapping, not properties of people or colors.
Actual generations shown; only the final array is appended to a persistent 3x15 archive.
Run RGB CA pauses/resumes. Seconds and generations apply to the next glyph.
Startup is OFF. Queue empty holds the last result. No automatic replay.
Legacy GPU passes/timer preserved but no longer drive these outputs.
Receipt sender paused until adapted to completed CA records.
'''
        runtime=b.op('rgb_ca_runtime') or b.create(executeDAT,'rgb_ca_runtime')
        runtime.par.active=False
        runtime.nodeX,runtime.nodeY,runtime.nodeWidth,runtime.nodeHeight=right+260,-250,180,110
        runtime.text=Path(project.folder,'td_pipeline','ca_runtime.py').read_text()
        runtime.module.records=None
        runtime.module.active=None
        runtime.module.last_clock=None
        runtime.par.framestart=True
        runtime.par.start=True
        runtime.par.active=True
        for n in b.children:
            if n.isTOP: n.display=(n.name=='glyph_system_out')
        b.allowCooking=True
        report.text=json.dumps({'ok':True,'project':project.name,'runtime':runtime.path})
    except Exception:
        report.text=traceback.format_exc()
