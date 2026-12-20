from __future__ import annotations

import ctypes
import os
import threading
from typing import Any


_COINIT_MULTITHREADED = 0x0
_S_OK = 0x0
_S_FALSE = 0x1


# PortAudio keeps process-global initialization and device-list state.  Its
# initialization is not thread-safe, so every native call made by this
# application goes through this reentrant lock.  Stream callbacks do not call
# these methods; they only pass PCM through queues.
native_api_lock = threading.RLock()


class AudioBackendError(RuntimeError):
    """An audio backend could not be loaded or initialized."""


class BackendSession:
    """Small adapter around one PyAudio/PyAudioWPatch instance.

    A session is created, used, and terminated on one worker thread.  Native
    calls are serialized across sessions because PortAudio also has global
    state.  Keeping each PyAudio object on its owning thread avoids sharing a
    Python stream object between threads; the lock prevents concurrent native
    initialization and stream management calls.
    """

    module: Any
    pa: Any

    def open(self, **kwargs: Any) -> Any:
        with native_api_lock:
            return self.pa.open(**kwargs)

    def start_stream(self, stream: Any) -> Any:
        with native_api_lock:
            return stream.start_stream()

    def stop_stream(self, stream: Any) -> Any:
        with native_api_lock:
            return stream.stop_stream()

    def close_stream(self, stream: Any) -> Any:
        with native_api_lock:
            return stream.close()

    def is_stream_active(self, stream: Any) -> bool:
        with native_api_lock:
            return bool(stream.is_active())

    def terminate(self) -> None:
        with native_api_lock:
            if getattr(self, "_terminated", False):
                return
            self.pa.terminate()
            self._terminated = True


class PyAudioWPatchSession(BackendSession):
    """Windows-only session backed by the pinned PyAudioWPatch API."""

    def __init__(self) -> None:
        self._terminated = False
        self._com_initialized = False
        if os.name != "nt":
            raise AudioBackendError(
                "PyAudioWPatch WASAPI capture is available only on Windows. "
                "The DSP and lifecycle tests can still run on other systems."
            )
        # Initialize COM in MTA on this worker thread before touching PortAudio
        # WASAPI.  Packaged/MSIX and background threads otherwise hit -9999
        # Unanticipated host error on some audio/Bluetooth endpoints.
        try:
            hr = ctypes.windll.ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
            hr_u32 = hr & 0xFFFFFFFF
            self._com_initialized = hr_u32 in (_S_OK, _S_FALSE)
        except (AttributeError, OSError):
            self._com_initialized = False

        # Import and initialize while holding the same lock used by all other
        # sessions.  Two workers must never call Pa_Initialize concurrently.
        try:
            with native_api_lock:
                try:
                    import pyaudiowpatch as module
                except (ImportError, OSError) as exc:
                    raise AudioBackendError(
                        "Could not load PyAudioWPatch and its native _portaudiowpatch "
                        f"module: {exc}. Install the Windows x64 wheel in the virtual environment."
                    ) from exc

                self.module = module
                try:
                    self.pa = module.PyAudio()
                except (OSError, IOError) as exc:
                    raise AudioBackendError(f"Could not initialize WASAPI: {exc}") from exc
        except BaseException:
            self._release_com()
            raise

    def _release_com(self) -> None:
        if not self._com_initialized:
            return
        self._com_initialized = False
        try:
            ctypes.windll.ole32.CoUninitialize()
        except (AttributeError, OSError):
            pass

    def terminate(self) -> None:
        try:
            super().terminate()
        finally:
            self._release_com()
