param([switch]$Cuda)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$runtimePython = Join-Path $env:LOCALAPPDATA 'CA_final\runtime\Scripts\python.exe'
if (-not (Test-Path $runtimePython)) {
  py -3.12 -m venv (Join-Path $env:LOCALAPPDATA 'CA_final\runtime')
  if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 x64 with the py launcher first.' }
}
if ($Cuda) {
  & $runtimePython -m pip install --index-url https://download.pytorch.org/whl/cu130 'torch==2.14.0+cu130' 'torchvision==0.29.0+cu130'
  if ($LASTEXITCODE -ne 0) { throw 'CUDA wheel installation failed.' }
  & $runtimePython -c "import torch; assert torch.cuda.is_available(), 'CUDA device unavailable'"
  if ($LASTEXITCODE -ne 0) { throw 'CUDA device check failed.' }
}
& $runtimePython -m pip install -r (Join-Path $PSScriptRoot 'requirements-runtime.txt')
if ($LASTEXITCODE -ne 0) { throw 'Runtime dependency installation failed; do not start capture.' }
$depthModel = Join-Path $env:LOCALAPPDATA 'CA_final\models\Depth-Anything-V2-Small-hf'
& $runtimePython -c "from huggingface_hub import snapshot_download; import sys; snapshot_download('depth-anything/Depth-Anything-V2-Small-hf', revision='5426e4f0f36572d16453bbda7a8389317b1bef99', allow_patterns=['config.json','preprocessor_config.json','model.safetensors'], local_dir=sys.argv[1])" $depthModel
if ($LASTEXITCODE -ne 0) { throw 'Relative depth model installation failed.' }
& $runtimePython -m pip install pywin32
if ($LASTEXITCODE -ne 0) { throw 'Windows print dependency installation failed.' }
& $runtimePython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }
& $runtimePython (Join-Path $PSScriptRoot 'preflight.py')
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed.' }
Write-Host 'Runtime ready. Select the Windows camera device in TouchDesigner. Printing remains manual.'
