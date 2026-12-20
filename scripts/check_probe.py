#!/usr/bin/env python3
"""Validate the JSON emitted by a frozen device-probe smoke test."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("error"):
            raise ValueError(str(payload.get("error") if isinstance(payload, dict) else payload))
        if not isinstance(payload.get("sources"), list) or not isinstance(payload.get("outputs"), list):
            raise ValueError("sources and outputs must be lists")
        if "wasapi_index" not in payload:
            raise ValueError("missing wasapi_index")
        for item in payload["sources"] + payload["outputs"]:
            if not isinstance(item, dict) or "name" not in item:
                raise ValueError("device entry is missing a name")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Frozen probe validation failed: {exc}", file=sys.stderr)
        return 1
    print(
        "Frozen probe OK: "
        f"{len(payload['sources'])} loopback source(s), "
        f"{len(payload['outputs'])} render output(s). "
        "This does not test streaming or physical audio hardware."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
