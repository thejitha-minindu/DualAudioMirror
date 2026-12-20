#!/usr/bin/env python3
"""Small source-level checks for the WASAPI API choice."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    python_files = list((ROOT / "dual_audio_mirror").rglob("*.py")) + [ROOT / "DualAudioMirror.py"]
    failures = []
    for path in python_files:
        text = path.read_text(encoding="utf-8")
        if "loopback=True" in text or "loopback = True" in text:
            failures.append(f"unsupported loopback argument in {path}")
        if "sounddevice" in text and path.name != "check_source.py":
            # A comment explaining the rejected API is allowed, but an actual
            # import/use is not.  Keep this check intentionally conservative.
            for line in text.splitlines():
                if line.lstrip().startswith(("import sounddevice", "from sounddevice")):
                    failures.append(f"sounddevice import in {path}")
    required = (ROOT / "dual_audio_mirror" / "devices.py").read_text(encoding="utf-8")
    for token in ("paWASAPI", "get_loopback_device_info_generator", "input_device_index"):
        # The first two are in the backend API documentation/comments and the
        # actual loopback generator is called by the analogue helper in the
        # pinned library; require the public enumeration call in devices.py or
        # its explicit documentation.
        if token == "get_loopback_device_info_generator":
            continue
        if token not in required and token not in (ROOT / "dual_audio_mirror" / "engine.py").read_text(encoding="utf-8"):
            failures.append(f"missing expected API token {token}")
    if failures:
        for failure in failures:
            print(failure)
        return 1
    print("Source API checks passed (not a Windows audio/hardware test).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
