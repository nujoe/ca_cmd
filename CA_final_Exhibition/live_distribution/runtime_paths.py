"""Local, non-cloud Python environment; project can move between Mac and Windows."""
import os,sys
from pathlib import Path

def runtime_dir():
 if sys.platform=='win32':return Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'CA_final/runtime'
 if sys.platform=='darwin':return Path.home()/'Library/Caches/CA_final/runtime'
 return Path(os.environ.get('XDG_CACHE_HOME',Path.home()/'.cache'))/'CA_final/runtime'
def python_path():
 override=os.environ.get('CA_RUNTIME_PYTHON')
 return Path(override) if override else runtime_dir()/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')

def configure_inference_cache():
 if sys.platform == 'win32':
  cache = runtime_dir().parent / 'cache'
  for key, folder in [('YOLO_CONFIG_DIR', 'ultralytics'), ('MPLCONFIGDIR', 'matplotlib')]:
   path = Path(os.environ.setdefault(key, str(cache / folder)))
   path.mkdir(parents=True, exist_ok=True)

def inference_device():
 if sys.platform == 'win32':
  import torch
  if torch.cuda.is_available():
   return 'cuda:0'
 return 'cpu'
def font_path():
 for p in [Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts/consola.ttf',Path('/System/Library/Fonts/Menlo.ttc'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf')]:
  if p.is_file():return str(p)
 return None
