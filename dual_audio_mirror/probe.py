from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Sequence

from .backend import PyAudioWPatchSession
from .devices import enumerate_catalog
from .models import DeviceCatalog


def catalog_to_dict(catalog: DeviceCatalog) -> dict:
    """Convert a catalog to a JSON-safe representation for the parent UI."""

    return {
        "wasapi_index": catalog.wasapi_index,
        "sources": [asdict(item) for item in catalog.sources],
        "outputs": [asdict(item) for item in catalog.outputs],
    }


def _write_payload(payload: dict, output: Optional[Path]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if output is not None:
        output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Enumerate devices in a fresh process and emit JSON.

    This entry point deliberately does not import Tkinter.  A frozen, windowed
    application can launch itself with --probe-devices and receive the result
    through --output without needing a console window.
    """

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON to this file instead of stdout")
    args = parser.parse_args(argv)
    output = args.output
    session = None
    try:
        session = PyAudioWPatchSession()
        catalog = enumerate_catalog(session)
        _write_payload(catalog_to_dict(catalog), output)
        return 0
    except Exception as exc:
        try:
            _write_payload({"error": str(exc)}, output)
        except Exception:
            print(f"Device probe failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if session is not None:
            try:
                session.terminate()
            except Exception as exc:
                print(f"Could not terminate probe audio session: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
