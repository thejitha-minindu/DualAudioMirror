#!/usr/bin/env python3
"""Check the Windows x64 CPython 3.12 build environment and optional Tcl/Tk."""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-tk", action="store_true", help="also verify Tcl/Tk data before freezing")
    args = parser.parse_args()
    valid = (
        sys.platform == "win32"
        and struct.calcsize("P") == 8
        and sys.version_info[:2] == (3, 12)
    )
    if not valid:
        print(
            "Dual Audio Mirror builds require 64-bit CPython 3.12 on Windows. "
            f"Found platform={sys.platform}, pointer_size={struct.calcsize('P')}, "
            f"version={sys.version}",
            file=sys.stderr,
        )
        return 1
    print(f"Build Python OK: {sys.version.split()[0]} x64")
    if args.check_tk:
        try:
            import tkinter

            tcl = tkinter.Tcl()
            library = Path(tcl.eval("info library"))
            init_tcl = library / "init.tcl"
            if not init_tcl.is_file():
                raise RuntimeError(f"Tcl init script not found: {init_tcl}")
            print(f"Tcl/Tk OK: {tcl.eval('info patchlevel')} ({library})")
        except Exception as exc:
            print(f"Tcl/Tk build check failed: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
