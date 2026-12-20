from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from .models import DeviceCatalog, OutputDevice, SourceDevice


PROJECT_ROOT = Path(__file__).resolve().parents[1]
_ACTIVE_PROCESSES: set[subprocess.Popen] = set()
_ACTIVE_PROCESS_LOCK = threading.Lock()


def cancel_scans() -> None:
    """Terminate probe children when the main window is closing."""

    with _ACTIVE_PROCESS_LOCK:
        processes = list(_ACTIVE_PROCESSES)
    for process in processes:
        if process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass


def catalog_from_dict(payload: Dict[str, Any]) -> DeviceCatalog:
    """Validate and reconstruct the small dataclass catalog exchanged by a probe."""

    try:
        return DeviceCatalog(
            wasapi_index=payload["wasapi_index"],
            sources=tuple(SourceDevice(**item) for item in payload["sources"]),
            outputs=tuple(OutputDevice(**item) for item in payload["outputs"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"The device probe returned an invalid catalog: {exc}") from exc


def _command(output: Path) -> tuple[list[str], Optional[str]]:
    if getattr(sys, "frozen", False):
        # DualAudioMirror.py handles this flag before importing Tkinter.
        return [sys.executable, "--probe-devices", "--output", str(output)], None
    # The source tree is the working directory so -m works even when the user
    # launched DualAudioMirror.py from another directory.
    return [
        sys.executable,
        "-m",
        "dual_audio_mirror.probe",
        "--output",
        str(output),
    ], str(PROJECT_ROOT)


def scan_devices(timeout: float = 20.0) -> DeviceCatalog:
    """Return a freshly enumerated catalog without disturbing active streams.

    PortAudio caches its device list in each process.  A fresh child process
    avoids the parent's Python-side cache while the parent's streams remain
    open.  Whether WASAPI itself refreshes its native list after a hot-plug still
    needs validation on Windows; no explicit refresh binding is assumed here.
    A file is used instead of stdout because the frozen executable is built with
    the Windows GUI subsystem.
    """

    descriptor, name = tempfile.mkstemp(prefix="dual-audio-mirror-probe-", suffix=".json")
    os.close(descriptor)
    output = Path(name)
    try:
        command, cwd = _command(output)
        options: Dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
            "text": True,
            "cwd": cwd,
        }
        if os.name == "nt":
            options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = None
        try:
            try:
                process = subprocess.Popen(command, **options)
            except OSError as exc:
                raise RuntimeError(f"Could not start the device probe: {exc}") from exc
            with _ACTIVE_PROCESS_LOCK:
                _ACTIVE_PROCESSES.add(process)
            try:
                _, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                process.communicate()
                raise RuntimeError("The device probe timed out; refresh again.") from exc
            except OSError as exc:
                raise RuntimeError(f"Device probe communication failed: {exc}") from exc
            completed = subprocess.CompletedProcess(
                command, process.returncode, stdout=None, stderr=stderr
            )
        finally:
            if process is not None:
                with _ACTIVE_PROCESS_LOCK:
                    _ACTIVE_PROCESSES.discard(process)

        try:
            payload = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            detail = (completed.stderr or "").strip()
            suffix = f" {detail}" if detail else ""
            raise RuntimeError(
                f"The device probe did not return a readable result (exit {completed.returncode}).{suffix}"
            ) from exc
        if not isinstance(payload, dict):
            raise RuntimeError("The device probe returned a non-object result.")
        if payload.get("error"):
            raise RuntimeError(str(payload["error"]))
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip()
            raise RuntimeError(
                f"The device probe failed with exit code {completed.returncode}."
                + (f" {detail}" if detail else "")
            )
        return catalog_from_dict(payload)
    finally:
        try:
            output.unlink()
        except OSError:
            pass
