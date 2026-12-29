@echo off
setlocal
cd /d "%~dp0"
echo Image Sorter - creating isolated Python 3.12 environment
where py >nul 2>&1
if errorlevel 1 goto missing
py -3.12 -c "import sys; print(sys.version)" || goto missing
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto failed
".venv\Scripts\python.exe" -m pip install "torch>=2.6" torchvision --index-url https://download.pytorch.org/whl/cpu || goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
".venv\Scripts\python.exe" -m pip check || goto failed
echo Setup complete. Run Run.bat.
pause
exit /b 0
:missing
echo Python 3.12 is required for this isolated environment.
echo Install it from https://www.python.org/downloads/ and include the Python launcher.
echo Your existing Python installation does not need to be removed.
pause
exit /b 1
:failed
echo Installation failed. Check the error above and your internet connection.
pause
exit /b 1
