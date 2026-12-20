@echo off
setlocal
cd /d "%~dp0"

rem Dual Audio Mirror Windows x64 build.  No administrator, Smart App Control,
rem driver-signature, or execution-policy setting is changed by this script.
set "PYTHON=py -3.12-64"
%PYTHON% scripts\check_python.py >nul 2>nul
if not errorlevel 1 goto :python_ok
set "PYTHON=py -3.12"
%PYTHON% scripts\check_python.py >nul 2>nul
if not errorlevel 1 goto :python_ok
set "PYTHON=python"
%PYTHON% scripts\check_python.py >nul 2>nul
if not errorlevel 1 goto :python_ok
echo.
echo Install 64-bit CPython 3.12 from python.org and make sure py.exe or python.exe is on PATH.
echo The audio backend must come from a Windows x64 wheel; cross-compilation is not supported.
exit /b 1

:python_ok
if not exist ".venv-build\Scripts\python.exe" (
    %PYTHON% -m venv .venv-build
    if errorlevel 1 goto :error
)
set "VENV_PYTHON=.venv-build\Scripts\python.exe"
"%VENV_PYTHON%" scripts\check_python.py >nul 2>nul
if errorlevel 1 (
    echo The existing .venv-build uses a different Python. Rename or remove that build environment and rerun.
    exit /b 1
)

"%VENV_PYTHON%" -m pip install --disable-pip-version-check --upgrade pip
if errorlevel 1 goto :error
"%VENV_PYTHON%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
if errorlevel 1 goto :error
"%VENV_PYTHON%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements-build.txt
if errorlevel 1 goto :error
"%VENV_PYTHON%" scripts\check_python.py --check-tk
if errorlevel 1 goto :error

rem Import the native module before analysis so a wrong wheel/architecture fails early.
"%VENV_PYTHON%" -c "import _portaudiowpatch, pyaudiowpatch, tkinter; print('Native audio and Tkinter imports OK')"
if errorlevel 1 goto :error

if not exist build mkdir build
set "PROJECT_ROOT=%CD%"
"%VENV_PYTHON%" -m PyInstaller --noconfirm --clean --onedir --windowed --name DualAudioMirror --icon "%PROJECT_ROOT%\assets\icon.ico" --distpath "%PROJECT_ROOT%\dist" --workpath "%PROJECT_ROOT%\build\pyinstaller" --specpath "%PROJECT_ROOT%\build" --paths "%PROJECT_ROOT%" --collect-submodules dual_audio_mirror --additional-hooks-dir "%PROJECT_ROOT%\pyinstaller_hooks" --add-data "%PROJECT_ROOT%\assets;assets" --add-data "%PROJECT_ROOT%\README.md;." --add-data "%PROJECT_ROOT%\THIRD_PARTY_NOTICES.md;." "%PROJECT_ROOT%\DualAudioMirror.py"
if errorlevel 1 goto :error

"%VENV_PYTHON%" scripts\verify_bundle.py --bundle dist\DualAudioMirror
if errorlevel 1 goto :error

rem A GUI-subsystem executable cannot rely on stdout for this check.  The probe
rem writes a local JSON file, which is validated and then removed.
set "SMOKE_JSON=%TEMP%\DualAudioMirror-probe-%RANDOM%-%RANDOM%.json"
dist\DualAudioMirror\DualAudioMirror.exe --probe-devices --output "%SMOKE_JSON%"
if errorlevel 1 (
    echo Frozen native probe failed. The EXE may be blocked because it is unsigned;
    echo use the source-run option or sign it with a trusted certificate. Do not disable Smart App Control.
    if exist "%SMOKE_JSON%" type "%SMOKE_JSON%"
    del /q "%SMOKE_JSON%" 2>nul
    goto :error
)
"%VENV_PYTHON%" scripts\check_probe.py --input "%SMOKE_JSON%"
if errorlevel 1 (
    del /q "%SMOKE_JSON%" 2>nul
    goto :error
)
del /q "%SMOKE_JSON%" 2>nul

"%VENV_PYTHON%" scripts\make_zip.py --input dist\DualAudioMirror --output dist\DualAudioMirror-win-x64.zip --root-name DualAudioMirror
if errorlevel 1 goto :error

echo.
echo Build, static bundle checks, and frozen device-enumeration smoke test completed.
echo Executable: dist\DualAudioMirror\DualAudioMirror.exe
echo ZIP:       dist\DualAudioMirror-win-x64.zip
echo.
echo This locally built EXE is UNSIGNED. Test it through the source-run option or sign it
echo with your own trusted code-signing certificate before distribution. Do not disable
echo Smart App Control. Real WASAPI/VB-CABLE/Bluetooth audio and hot-plug testing is still required.
exit /b 0

:error
echo.
echo Build failed. Review the error above and build\pyinstaller warnings if present.
exit /b 1
