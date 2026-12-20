@echo off
setlocal
cd /d "%~dp0"

rem Build the Windows x64 Microsoft Store MSIX package (run in a NORMAL, non-admin terminal).
set "SKIP_APP_BUILD=0"
set "EXTRA_ARGS="

:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--skip-app-build" (
    set "SKIP_APP_BUILD=1"
    shift
    goto :parse_args
)
set "EXTRA_ARGS=%EXTRA_ARGS% %1"
shift
goto :parse_args

:args_done
if "%SKIP_APP_BUILD%"=="1" goto :check_exe
call "%~dp0build_windows.bat"
if errorlevel 1 exit /b 1

:check_exe
if not exist "dist\DualAudioMirror\DualAudioMirror.exe" goto :missing_exe
if not exist ".venv-build\Scripts\python.exe" goto :missing_venv

.venv-build\Scripts\python.exe scripts\build_msix.py%EXTRA_ARGS%
if errorlevel 1 exit /b 1

exit /b 0

:missing_exe
echo [ERROR] dist\DualAudioMirror\DualAudioMirror.exe not found.
echo Run build_windows.bat first, or run build_msix.bat without --skip-app-build.
exit /b 1

:missing_venv
echo [ERROR] .venv-build\Scripts\python.exe not found.
echo Run build_windows.bat first.
exit /b 1
