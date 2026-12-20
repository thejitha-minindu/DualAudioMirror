@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "VENV_PYTHON=.venv\Scripts\python.exe"
) else if exist ".venv-build\Scripts\python.exe" (
    set "VENV_PYTHON=.venv-build\Scripts\python.exe"
) else (
    echo Virtual environment not found. Run setup.bat first.
    echo %cmdcmdline% | find /i "/c" >nul
    if not errorlevel 1 pause
    exit /b 1
)

"%VENV_PYTHON%" DualAudioMirror.py %*
exit /b %ERRORLEVEL%
