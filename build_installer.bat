@echo off
setlocal
cd /d "%~dp0"

rem Build the Windows x64 Inno Setup installer (run in a NORMAL, non-admin terminal).
set "SKIP_APP_BUILD=0"
if /i "%~1"=="--skip-app-build" set "SKIP_APP_BUILD=1"

if "%SKIP_APP_BUILD%"=="0" (
    call "%~dp0build_windows.bat"
    if errorlevel 1 exit /b 1
)

if not exist "dist\DualAudioMirror\DualAudioMirror.exe" (
    echo [ERROR] dist\DualAudioMirror\DualAudioMirror.exe not found.
    echo Run build_windows.bat first (or run build_installer.bat without --skip-app-build).
    exit /b 1
)

set "APP_VERSION=0.1.0"
if exist ".venv-build\Scripts\python.exe" (
    for /f "usebackq delims=" %%V in (`".venv-build\Scripts\python.exe" -c "import dual_audio_mirror; print(dual_audio_mirror.__version__)"`) do (
        set "APP_VERSION=%%V"
    )
)

set "ISCC="
for /f "usebackq delims=" %%P in (`where ISCC.exe 2^>nul`) do (
    if not defined ISCC set "ISCC=%%P"
)
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" (
    set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
    set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
)
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" (
    set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
)

if not defined ISCC (
    echo.
    echo [ERROR] Inno Setup 6 (ISCC.exe) was not found.
    echo Install it via winget:
    echo   winget install JRSoftware.InnoSetup
    echo Or download from:
    echo   https://jrsoftware.org/isdl.php
    exit /b 1
)

echo Building installer version %APP_VERSION% using: %ISCC%
"%ISCC%" /DMyAppVersion=%APP_VERSION% /DMySourceDir="%CD%\dist\DualAudioMirror" "%CD%\installer\DualAudioMirror.iss"
if errorlevel 1 (
    echo.
    echo [ERROR] Installer build failed.
    exit /b 1
)

echo.
echo Installer built successfully:
echo   dist\DualAudioMirror-Setup-win-x64.exe
echo.
echo NOTE: This locally built installer is UNSIGNED until Phase 3 code signing is configured.
echo Windows Smart App Control may block unsigned executables; use setup.bat + run.bat if blocked.
exit /b 0
