from pathlib import Path
import json
import numpy as np
b=op('/project1/seed_selection')
b.op('title').par.text=''
out=b.op('out_seed_selection')
out.cook(force=True)
a=out.numpyArray(delayed=False)[::-1]
assert np.allclose(a[16:80,744:995,:3],1),'Title area is not clear'
assert not op('/project1/segmentation').par.Enable.eval()
assert not op('/project1/glyph_grid_system').par.Runrgbca.eval()
saved=project.save()
report={'ok':True,'saved':saved,'project':project.name,'title':'','title_area_clear':True}
Path(project.folder,'td_pipeline','seed_title_removed.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
out.openViewer()
