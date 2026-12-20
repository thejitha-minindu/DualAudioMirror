from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Set, Tuple

from .devices import output_by_key, source_by_key
from .models import DeviceCatalog, OutputDevice, SourceDevice


@dataclass(frozen=True)
class OutputSettings:
    key: str = ""
    name: str = ""
    volume: float = 80.0
    muted: bool = False
    delay_ms: int = 0


@dataclass(frozen=True)
class AppSettings:
    source_key: str = ""
    source_name: str = ""
    outputs: Tuple[OutputSettings, OutputSettings] = (
        OutputSettings(),
        OutputSettings(),
    )


def default_settings_path() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else (Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CONFIG_HOME")
        root = Path(base) if base else (Path.home() / ".config")
    return root / "DualAudioMirror" / "settings.json"


def _clamp_volume(value: Any, default: float = 80.0) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return default
    if numeric != numeric:  # NaN check
        return default
    return max(0.0, min(100.0, numeric))


def _clamp_delay(value: Any, default: int = 0) -> int:
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0, min(500, numeric))


def _safe_str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _parse_output(raw: Any) -> OutputSettings:
    if not isinstance(raw, dict):
        return OutputSettings()
    muted = raw.get("muted", False)
    return OutputSettings(
        key=_safe_str(raw.get("key")),
        name=_safe_str(raw.get("name")),
        volume=_clamp_volume(raw.get("volume", 80.0)),
        muted=bool(muted) if isinstance(muted, (bool, int)) else False,
        delay_ms=_clamp_delay(raw.get("delay_ms", 0)),
    )


def load_settings(path: Optional[Path] = None) -> AppSettings:
    target = path if path is not None else default_settings_path()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return AppSettings()
    if not isinstance(payload, dict):
        return AppSettings()

    raw_outputs = payload.get("outputs")
    if isinstance(raw_outputs, list) and len(raw_outputs) >= 2:
        out0 = _parse_output(raw_outputs[0])
        out1 = _parse_output(raw_outputs[1])
    elif isinstance(raw_outputs, list) and len(raw_outputs) == 1:
        out0 = _parse_output(raw_outputs[0])
        out1 = OutputSettings()
    else:
        out0 = OutputSettings()
        out1 = OutputSettings()

    return AppSettings(
        source_key=_safe_str(payload.get("source_key")),
        source_name=_safe_str(payload.get("source_name")),
        outputs=(out0, out1),
    )


def save_settings(settings: AppSettings, path: Optional[Path] = None) -> bool:
    target = path if path is not None else default_settings_path()
    payload = {
        "source_key": settings.source_key,
        "source_name": settings.source_name,
        "outputs": [
            asdict(
                OutputSettings(
                    key=out.key,
                    name=out.name,
                    volume=_clamp_volume(out.volume),
                    muted=bool(out.muted),
                    delay_ms=_clamp_delay(out.delay_ms),
                )
            )
            for out in settings.outputs
        ],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp_path: Optional[Path] = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".settings-", suffix=".tmp", dir=str(target.parent)
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_path, target)
        return True
    except OSError:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def resolve_saved_source(
    catalog: DeviceCatalog, saved: AppSettings
) -> Optional[SourceDevice]:
    if saved.source_key:
        by_key = source_by_key(catalog, saved.source_key)
        if by_key is not None and by_key.render_index is not None:
            return by_key
    if saved.source_name:
        matches = [
            source
            for source in catalog.sources
            if source.name == saved.source_name and source.render_index is not None
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def resolve_saved_output(
    catalog: DeviceCatalog,
    saved: OutputSettings,
    excluded_indexes: Set[int],
) -> Optional[OutputDevice]:
    if saved.key:
        by_key = output_by_key(catalog, saved.key)
        if by_key is not None and by_key.index not in excluded_indexes:
            return by_key
    if saved.name:
        matches = [
            output
            for output in catalog.outputs
            if output.name == saved.name and output.index not in excluded_indexes
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def append_error_log(message: str, path: Optional[Path] = None) -> None:
    """Append a timestamped error entry to last_error.log for troubleshooting."""
    target = path if path is not None else (default_settings_path().parent / "last_error.log")
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"[{timestamp}] {message.strip()}\n"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # Keep the log file compact if it ever grows large.
        if target.is_file() and target.stat().st_size > 262_144:
            existing = target.read_text(encoding="utf-8", errors="replace").splitlines()
            trimmed = "\n".join(existing[-200:]) + "\n"
            target.write_text(trimmed + line, encoding="utf-8")
        else:
            with target.open("a", encoding="utf-8") as handle:
                handle.write(line)
    except OSError:
        pass
