@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
set YOLO_OFFLINE=true
set YOLO_AUTOINSTALL=false
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto fail
)
if not exist ".venv\ready.txt" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
  echo ready>".venv\ready.txt"
)
".venv\Scripts\python.exe" run.py --no-bluetooth %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Check Python 3.11 and the messages above. Internet is needed during installation.
pause
exit /b 1
