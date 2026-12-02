@echo off
setlocal
chcp 65001 >nul
echo 1. 직전 씬 - 시드 탐색
echo 2. 현재 씬 - R 분포와 시드 형성
echo 3. 닫기
choice /c 123 /n /m "선택 [1/2/3] "
if errorlevel 3 exit /b 0
if errorlevel 2 (set "version=current") else (set "version=previous")
if exist "%LOCALAPPDATA%\CA_final\runtime\Scripts\python.exe" (
  "%LOCALAPPDATA%\CA_final\runtime\Scripts\python.exe" -B -X utf8 "%~dp0backups\scene_switch_20261126\switch.py" %version%
) else (
  py -3.12 -B -X utf8 "%~dp0backups\scene_switch_20261126\switch.py" %version%
)
set "status=%errorlevel%"
pause
exit /b %status%
