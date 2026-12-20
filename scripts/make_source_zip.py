#!/usr/bin/env python3
"""Create a clean, integrity-tested source ZIP of this project."""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {
    ".arena",
    ".cache",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    ".venv-build",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "out",
    "target",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def project_files() -> list[Path]:
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.suffix.casefold() in EXCLUDED_SUFFIXES or path.suffix.casefold() == ".zip":
            continue
        files.append(path)
    return sorted(files, key=lambda path: str(path.relative_to(ROOT)).casefold())


QUICKSTART_TEXT = """Dual Audio Mirror - Quick Install Guide (Windows 10/11 64-bit)
==============================================================

RECOMMENDED METHOD (works on every Windows PC, even with Smart App Control)
---------------------------------------------------------------------------
1. Install 64-bit Python 3.12 (one-time):
   https://www.python.org/downloads/
   IMPORTANT: Check "Add python.exe to PATH" during installation.
   Keep default components (including Tcl/Tk).

2. Extract this entire ZIP to a folder (for example, C:\\DualAudioMirror).

3. Run setup (NO Administrator needed):
   Double-click setup.bat  (or run in a normal Command Prompt):
       cd /d "C:\\path\\to\\DualAudioMirror"
       setup.bat
   This also creates Start Menu and Desktop shortcuts (no console window).

4. Run the app (NO Administrator needed):
   Open "Dual Audio Mirror" from Start Menu or Desktop, or run:
       cd /d "C:\\path\\to\\DualAudioMirror"
       run.bat
   Your selected devices, volume, mute, and Sync delay are saved automatically.

AUDIO SOURCE SETUP
------------------
- Option A (Recommended): Install VB-CABLE from https://vb-audio.com/Cable/
  (VB-CABLE's driver installer is the ONLY step that needs Administrator once.)
  Set Windows Sound Output to "CABLE Input", then select "CABLE Input [Loopback]"
  as the source inside Dual Audio Mirror.
- Option B (No extra driver): Select your existing "Speaker (...) [Loopback]"
  as the source, then pick two different headphone outputs (wired + Bluetooth).

SYNCING BLUETOOTH + WIRED HEADPHONES
------------------------------------
- Bluetooth naturally lags behind wired (~200-280 ms normal, ~100-150 ms in
  Gaming / Low-Latency Mode if your earbuds support it).
- While audio is playing, increase "Sync delay" on the WIRED output using the
  slider or -10 / +10 buttons until both outputs play together.

OPTIONAL COMMANDS (all in a normal, non-admin terminal)
-------------------------------------------------------
- Run tests and checks:
      test.bat
- Build a standalone Windows EXE ZIP (optional; unsigned EXEs may be blocked
  by Smart App Control):
      build_windows.bat

For full details and troubleshooting, open README.md.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT.parent / "DualAudioMirror-source.zip",
        help="destination ZIP (default: beside the project directory)",
    )
    parser.add_argument(
        "--quickstart",
        action="store_true",
        help="include a plain-text HOW_TO_INSTALL.txt guide inside the ZIP",
    )
    args = parser.parse_args()
    files = project_files()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, Path("DualAudioMirror") / path.relative_to(ROOT))
        if args.quickstart:
            archive.writestr(
                "DualAudioMirror/HOW_TO_INSTALL.txt",
                QUICKSTART_TEXT.replace("\n", "\r\n"),
            )
    with zipfile.ZipFile(args.output) as archive:
        bad = archive.testzip()
        if bad:
            print(f"ZIP integrity check failed at {bad}")
            return 1
        names = archive.namelist()
    required = {
        "DualAudioMirror/README.md",
        "DualAudioMirror/CODE_SIGNING_POLICY.md",
        "DualAudioMirror/DualAudioMirror.py",
        "DualAudioMirror/requirements.txt",
        "DualAudioMirror/build_windows.bat",
        "DualAudioMirror/build_installer.bat",
        "DualAudioMirror/build_msix.bat",
        "DualAudioMirror/installer/DualAudioMirror.iss",
        "DualAudioMirror/msix/AppxManifest.xml.template",
        "DualAudioMirror/scripts/build_msix.py",
        "DualAudioMirror/setup.bat",
        "DualAudioMirror/run.bat",
        "DualAudioMirror/test.bat",
        "DualAudioMirror/assets/icon.ico",
        "DualAudioMirror/assets/icon.png",
        "DualAudioMirror/assets/msix/StoreLogo.png",
        "DualAudioMirror/assets/msix/Square44x44Logo.png",
        "DualAudioMirror/assets/msix/Square150x150Logo.png",
        "DualAudioMirror/assets/msix/Wide310x150Logo.png",
        "DualAudioMirror/assets/msix/SplashScreen.png",
        "DualAudioMirror/scripts/create_shortcuts.ps1",
    }
    if args.quickstart:
        required.add("DualAudioMirror/HOW_TO_INSTALL.txt")
    missing = required.difference(names)
    if missing:
        print(f"Source ZIP is missing required files: {sorted(missing)}")
        return 1
    total_files = len(files) + (1 if args.quickstart else 0)
    print(f"Created and integrity-tested {args.output} ({total_files} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
