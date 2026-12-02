@echo off
set PYTHONUTF8=1
"%LOCALAPPDATA%\CA_final\runtime\Scripts\python.exe" "%~dp0printing\dispatch.py" dispatch --send --watch
pause
