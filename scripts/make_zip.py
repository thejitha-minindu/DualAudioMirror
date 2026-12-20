#!/usr/bin/env python3
"""Create and integrity-test a ZIP of a directory."""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--root-name", default="DualAudioMirror")
    args = parser.parse_args()
    if not args.input.is_dir():
        print(f"Input is not a directory: {args.input}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(path for path in args.input.rglob("*") if path.is_file())
    with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, Path(args.root_name) / path.relative_to(args.input))
    with zipfile.ZipFile(args.output) as archive:
        bad = archive.testzip()
        if bad:
            print(f"ZIP integrity check failed at {bad}", file=sys.stderr)
            return 1
    print(f"Created and integrity-tested {args.output} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
