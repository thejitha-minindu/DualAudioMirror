from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SourceProjectTests(unittest.TestCase):
    def test_required_build_and_hook_files_exist(self):
        for relative in (
            "build_windows.bat",
            "setup.bat",
            "run.bat",
            "test.bat",
            "assets/icon.ico",
            "assets/icon.png",
            "scripts/create_shortcuts.ps1",
            "requirements.txt",
            "requirements-build.txt",
            "pyinstaller_hooks/hook-pyaudiowpatch.py",
            "scripts/verify_bundle.py",
            "scripts/check_probe.py",
            "scripts/make_source_zip.py",
        ):
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_icon_assets_have_valid_headers(self):
        ico_header = (ROOT / "assets/icon.ico").read_bytes()[:4]
        png_header = (ROOT / "assets/icon.png").read_bytes()[:8]
        self.assertEqual(ico_header, b"\x00\x00\x01\x00")
        self.assertEqual(png_header, b"\x89PNG\r\n\x1a\n")

    def test_no_sounddevice_backend_or_unsupported_argument(self):
        for path in (ROOT / "dual_audio_mirror").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("import sounddevice", text)
            self.assertNotIn("from sounddevice", text)
            self.assertNotIn("loopback=True", text)
            self.assertNotIn("loopback = True", text)

    def test_audio_backend_is_pinned_to_verified_wheel_version(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("PyAudioWPatch==0.2.12.9", requirements)
        build = (ROOT / "requirements-build.txt").read_text(encoding="utf-8")
        self.assertIn("pyinstaller==6.22.3", build)


if __name__ == "__main__":
    unittest.main()
