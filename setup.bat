@echo off
setlocal
cd /d "%~dp0"

rem One-time setup for Dual Audio Mirror (run in a NORMAL, non-admin terminal or double-click).
set "PYTHON="
py -3.12-64 scripts\check_python.py --check-tk >nul 2>nul
if not errorlevel 1 (
    set "PYTHON=py -3.12-64"
    goto :python_ok
)
py -3.12 scripts\check_python.py --check-tk >nul 2>nul
if not errorlevel 1 (
    set "PYTHON=py -3.12"
    goto :python_ok
)
python scripts\check_python.py --check-tk >nul 2>nul
if not errorlevel 1 (
    set "PYTHON=python"
    goto :python_ok
)

echo.
echo [ERROR] Could not find 64-bit Python 3.12 with Tcl/Tk.
echo.
echo Install 64-bit Python 3.12 from:
echo   https://www.python.org/downloads/
echo During installation, check "Add python.exe to PATH".
echo Then run setup.bat again.
call :maybe_pause
exit /b 1

:python_ok
echo Using Python command: %PYTHON%
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    %PYTHON% -m venv .venv
    if errorlevel 1 goto :error
)

set "VENV_PYTHON=.venv\Scripts\python.exe"
"%VENV_PYTHON%" scripts\check_python.py --check-tk
if errorlevel 1 (
    echo.
    echo [ERROR] The existing .venv does not use 64-bit Python 3.12 with Tcl/Tk.
    echo Delete the .venv folder and run setup.bat again.
    call :maybe_pause
    exit /b 1
)

echo.
echo Upgrading pip ...
"%VENV_PYTHON%" -m pip install --disable-pip-version-check --upgrade pip
if errorlevel 1 goto :error

echo.
echo Installing runtime requirements ...
"%VENV_PYTHON%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
if errorlevel 1 goto :error

echo.
echo Verifying PyAudioWPatch and Tkinter ...
"%VENV_PYTHON%" -c "import _portaudiowpatch, pyaudiowpatch, tkinter; print('Audio backend and Tkinter OK')"
if errorlevel 1 goto :error

echo.
echo Creating Start Menu and Desktop shortcuts ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\create_shortcuts.ps1"
if errorlevel 1 (
    echo [WARNING] Could not create shortcuts automatically. You can still launch with run.bat.
)

echo.
echo Setup complete!
echo Launch Dual Audio Mirror from Start Menu, Desktop, or with: run.bat
call :maybe_pause
exit /b 0

:error
echo.
echo [ERROR] Setup failed. Review the error output above.
call :maybe_pause
exit /b 1

:maybe_pause
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 pause
exit /b 0
