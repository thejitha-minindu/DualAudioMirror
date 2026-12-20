@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "VENV_PYTHON=.venv\Scripts\python.exe"
) else if exist ".venv-build\Scripts\python.exe" (
    set "VENV_PYTHON=.venv-build\Scripts\python.exe"
) else (
    echo Virtual environment not found. Run setup.bat first.
    call :maybe_pause
    exit /b 1
)

echo Running unit tests ...
"%VENV_PYTHON%" -m unittest discover -s tests -v
if errorlevel 1 goto :error

echo.
echo Running source API checks ...
"%VENV_PYTHON%" scripts\check_source.py
if errorlevel 1 goto :error

echo.
echo All tests and source checks passed.
call :maybe_pause
exit /b 0

:error
echo.
echo [ERROR] Tests or checks failed. Review the output above.
call :maybe_pause
exit /b 1

:maybe_pause
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 pause
exit /b 0
