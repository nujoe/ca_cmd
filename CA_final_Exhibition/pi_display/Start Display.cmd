@echo off
setlocal
set PYTHONUTF8=1
"%LOCALAPPDATA%\CA_final\runtime\Scripts\python.exe" "%~dp0server.py"
if errorlevel 1 pause
