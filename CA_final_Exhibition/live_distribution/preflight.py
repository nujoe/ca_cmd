"""No camera/USB access or output. Verify local runtime imports and saved model."""
import json,sys,shutil
from pathlib import Path
from runtime_paths import configure_inference_cache, inference_device, python_path
configure_inference_cache()
import numpy
from core import generate
ROOT=Path(__file__).resolve().parent
model=ROOT.parent/'td_RGB_GLYPHS/models/yolo11n-seg.pt'
if not model.is_file():raise SystemExit('Missing local segmentation model: '+str(model))
h=[0]*256;h[128]=100;r=generate(h,128,128)
sys.path.insert(0, str(model.parents[1]))
from segmentation import PersonSegmenter
segmenter = PersonSegmenter(model_path=model, device=inference_device())
try:
 segmenter.people(numpy.zeros((320, 320, 3), dtype=numpy.uint8))
 device = str(segmenter.model.predictor.device)
finally:
 segmenter.close()
print(json.dumps(dict(ok=True,platform=sys.platform,python=sys.executable,configured_python=str(python_path()),local_model=str(model),device=device,ssh_available=bool(shutil.which('ssh')),rule=r['rule'],stop=r['generations'])))
