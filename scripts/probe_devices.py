#!/usr/bin/env python3
"""Print the exact WASAPI devices visible to PyAudioWPatch on this PC."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

# Allow running as `python scripts/probe_devices.py` from the project root.
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from dual_audio_mirror.backend import PyAudioWPatchSession
from dual_audio_mirror.devices import enumerate_catalog


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    args = parser.parse_args()
    session = None
    try:
        session = PyAudioWPatchSession()
        catalog = enumerate_catalog(session)
        if args.json:
            print(
                json.dumps(
                    {
                        "wasapi_index": catalog.wasapi_index,
                        "sources": [asdict(item) for item in catalog.sources],
                        "outputs": [asdict(item) for item in catalog.outputs],
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
        else:
            print(f"WASAPI host API index: {catalog.wasapi_index}")
            print("\nLoopback sources (select the [Loopback] mirror, not a microphone):")
            for source in catalog.sources:
                print(
                    f"  [{source.loopback_index}] {source.name} | "
                    f"render={source.render_name or 'UNMATCHED'} | "
                    f"{source.sample_rate} Hz, {source.channels} ch"
                )
            if not catalog.sources:
                print("  (none)")
            print("\nWASAPI rendering endpoints:")
            for output in catalog.outputs:
                print(
                    f"  [{output.index}] {output.name} | "
                    f"{output.sample_rate} Hz, {output.channels} ch | "
                    f"default={output.is_default} virtual={output.is_virtual}"
                )
            if not catalog.outputs:
                print("  (none)")
        return 0
    except Exception as exc:
        print(f"Device probe failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if session is not None:
            try:
                session.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
