#!/usr/bin/env python3
"""Verify the architecture and native dependency closure of a Windows bundle.

This is intentionally a static PE check.  It does not execute the app and does
not test WASAPI, a virtual cable, Bluetooth, or physical output devices.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

import pefile


PE_SUFFIXES = {".exe", ".dll", ".pyd"}
SYSTEM_DLL_NAMES = {
    "advapi32.dll",
    "bcrypt.dll",
    "combase.dll",
    "comdlg32.dll",
    "comctl32.dll",
    "cfgmgr32.dll",
    "crypt32.dll",
    "dwmapi.dll",
    "gdi32.dll",
    "imm32.dll",
    "iphlpapi.dll",
    "kernel32.dll",
    "msvcrt.dll",
    "netapi32.dll",
    "nsi.dll",
    "ole32.dll",
    "oleaut32.dll",
    "powrprof.dll",
    "propsys.dll",
    "rpcrt4.dll",
    "secur32.dll",
    "sensapi.dll",
    "setupapi.dll",
    "shell32.dll",
    "shlwapi.dll",
    "sspicli.dll",
    "user32.dll",
    "uxtheme.dll",
    "version.dll",
    "winhttp.dll",
    "wininet.dll",
    "winmm.dll",
    "wintrust.dll",
    "ws2_32.dll",
}
SYSTEM_DLL_PREFIXES = ("api-ms-win-", "ext-ms-")


def _pe_files(bundle: Path) -> List[Path]:
    return sorted(
        (path for path in bundle.rglob("*") if path.is_file() and path.suffix.casefold() in PE_SUFFIXES),
        key=lambda path: str(path).casefold(),
    )


def _imports(path: Path) -> Tuple[List[str], str]:
    try:
        pe = pefile.PE(str(path), fast_load=False)
        try:
            entries = getattr(pe, "DIRECTORY_ENTRY_IMPORT", None) or []
            names = [entry.dll.decode("ascii", errors="replace") for entry in entries]
            is_x64 = pe.PE_TYPE == pefile.OPTIONAL_HEADER_MAGIC_PE_PLUS and pe.FILE_HEADER.Machine == 0x8664
            return names, "x64" if is_x64 else "not-x64"
        finally:
            pe.close()
    except (OSError, pefile.PEFormatError) as exc:
        return [], f"PE parse error: {exc}"


def _is_windows_system_dll(name: str) -> bool:
    lowered = name.casefold()
    if lowered in SYSTEM_DLL_NAMES or lowered.startswith(SYSTEM_DLL_PREFIXES):
        return True
    # On the Windows build machine, also recognize DLLs supplied by Windows
    # itself.  Python, Tcl/Tk, and VC runtime DLLs are deliberately not in this
    # fallback: they must be present in the bundle.
    if os.name == "nt" and not lowered.startswith(("python", "tcl", "tk", "msvcp", "vcruntime", "concrt")):
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        for directory in (root / "System32", root / "SysWOW64"):
            if (directory / name).is_file():
                return True
    return False


def verify_bundle(bundle: Path) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    report: List[str] = [f"Bundle: {bundle}", ""]
    if not bundle.is_dir():
        return [f"Bundle directory does not exist: {bundle}"], report

    pe_files = _pe_files(bundle)
    if not pe_files:
        errors.append("No PE files found in the bundle")
    by_name: Dict[str, List[Path]] = {}
    for path in pe_files:
        by_name.setdefault(path.name.casefold(), []).append(path)

    required_patterns = {
        "PyAudioWPatch native extension": "_portaudiowpatch*.pyd",
        "Tkinter native extension": "_tkinter*.pyd",
        "Python runtime DLL": "python*.dll",
    }
    for description, pattern in required_patterns.items():
        matches = list(bundle.rglob(pattern))
        if not matches:
            errors.append(f"Missing {description} matching {pattern}")
        else:
            report.append(f"Found {description}: " + ", ".join(str(path.relative_to(bundle)) for path in matches))

    # Tcl/Tk data is required by the standard Python.org Windows interpreter.
    # Some custom Python builds statically link Tcl/Tk; the import scan below
    # still checks whatever that build actually needs.
    for data_name in ("init.tcl", "tk.tcl"):
        if not list(bundle.rglob(data_name)):
            errors.append(f"Missing Tcl/Tk data file {data_name}")

    for path in pe_files:
        imports, architecture = _imports(path)
        relative = path.relative_to(bundle)
        report.append(f"\n{relative} [{architecture}]")
        if architecture != "x64":
            errors.append(f"{relative} is not a 64-bit x64 PE file ({architecture})")
        if architecture.startswith("PE parse error"):
            errors.append(f"{relative}: {architecture}")
            continue
        for name in imports:
            lowered = name.casefold()
            if lowered in by_name:
                destination = "bundled"
            elif _is_windows_system_dll(name):
                destination = "Windows system"
            else:
                destination = "MISSING"
                errors.append(f"{relative}: unresolved non-system import {name}")
            report.append(f"  {name} -> {destination}")

    report.append("\nResult: " + ("FAIL" if errors else "PASS (static checks only)"))
    if errors:
        report.append("\nErrors:")
        report.extend(f"  - {error}" for error in errors)
    return errors, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path, help="PyInstaller onedir directory")
    parser.add_argument("--report", type=Path, help="report path (default: BUNDLE/bundle-report.txt)")
    args = parser.parse_args()
    errors, report = verify_bundle(args.bundle)
    report_path = args.report or args.bundle / "bundle-report.txt"
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"Could not write report {report_path}: {exc}", file=sys.stderr)
        return 2
    print("\n".join(report))
    print(f"Report written to {report_path}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
