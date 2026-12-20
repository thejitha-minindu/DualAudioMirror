"""Include PyAudioWPatch's top-level native extension in a frozen app.

PyAudioWPatch 0.2.12.9 places _portaudiowpatch*.pyd beside the Python
package, not inside it.  collect_dynamic_libs('pyaudiowpatch') therefore
cannot discover it.  PyInstaller must also analyze this binary for its DLL
imports; do not replace this with a source build of PortAudio.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules


def hook(hook_api) -> None:
    spec = importlib.util.find_spec("_portaudiowpatch")
    if spec is None or not spec.origin or not Path(spec.origin).is_file():
        raise RuntimeError(
            "PyAudioWPatch is installed, but its top-level _portaudiowpatch "
            "native extension was not found. Use the Windows x64 wheel for the "
            "same CPython version used for this build."
        )
    if not spec.origin.lower().endswith(".pyd"):
        raise RuntimeError(
            f"Expected a Windows .pyd extension, found {spec.origin}. "
            "Cross-building a Windows audio app is not supported."
        )

    hook_api.add_imports("_portaudiowpatch", *collect_submodules("pyaudiowpatch"))
    hook_api.add_binaries([(spec.origin, ".")])
    # Include any future package-local native libraries as well.  The pinned
    # wheel currently has none; the top-level .pyd above is required.
    hook_api.add_binaries(
        collect_dynamic_libs(
            "pyaudiowpatch",
            search_patterns=["*.dll", "*.pyd", "*.dylib", "lib*.so"],
        )
    )
