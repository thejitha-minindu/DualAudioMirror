from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


class SourceProjectTests(unittest.TestCase):
    def test_required_build_and_hook_files_exist(self):
        for relative in (
            "build_windows.bat",
            "build_installer.bat",
            "build_msix.bat",
            "CODE_SIGNING_POLICY.md",
            "installer/DualAudioMirror.iss",
            "msix/AppxManifest.xml.template",
            "scripts/build_msix.py",
            ".github/workflows/ci.yml",
            ".github/workflows/release.yml",
            "setup.bat",
            "run.bat",
            "test.bat",
            "assets/icon.ico",
            "assets/icon.png",
            "assets/msix/StoreLogo.png",
            "assets/msix/Square44x44Logo.png",
            "assets/msix/Square150x150Logo.png",
            "assets/msix/Wide310x150Logo.png",
            "assets/msix/SplashScreen.png",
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
        self.assertEqual(ico_header, b"\x00\x00\x01\x00")
        for png_rel in (
            "assets/icon.png",
            "assets/msix/StoreLogo.png",
            "assets/msix/Square44x44Logo.png",
            "assets/msix/Square150x150Logo.png",
            "assets/msix/Wide310x150Logo.png",
            "assets/msix/SplashScreen.png",
        ):
            self.assertEqual((ROOT / png_rel).read_bytes()[:8], b"\x89PNG\r\n\x1a\n", png_rel)

    def test_installer_and_workflows_contain_expected_directives(self):
        iss = (ROOT / "installer/DualAudioMirror.iss").read_text(encoding="utf-8")
        for directive in (
            "PrivilegesRequired=lowest",
            "x64compatible",
            "DualAudioMirror.exe",
            r"assets\icon.ico",
        ):
            self.assertIn(directive, iss)

        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertNotIn("\t", ci)
        self.assertIn("windows-latest", ci)
        self.assertIn("unittest discover", ci)

        release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertNotIn("\t", release)
        self.assertIn("windows-latest", release)
        self.assertIn("build_installer.bat --skip-app-build", release)
        self.assertIn("build_msix.bat --skip-app-build", release)
        self.assertIn("DualAudioMirror-win-x64.msix", release)
        self.assertIn("softprops/action-gh-release@v2", release)
        self.assertIn("SHA256SUMS.txt", release)
        self.assertIn("signpath/github-action-submit-signing-request@v3", release)
        for token in (
            "SIGNPATH_API_TOKEN",
            "SIGNPATH_ORGANIZATION_ID",
            "SIGNPATH_PROJECT_SLUG",
            "SIGNPATH_SIGNING_POLICY_SLUG",
            "Get-AuthenticodeSignature",
        ):
            self.assertIn(token, release)

        policy = (ROOT / "CODE_SIGNING_POLICY.md").read_text(encoding="utf-8")
        self.assertIn("SignPath Foundation", policy)
        self.assertIn("SignPath.io", policy)

    def test_verify_bundle_handles_pe_without_import_table(self):
        class FakePE:
            def __init__(self, _path, fast_load=False):
                self.PE_TYPE = 0x20B
                self.FILE_HEADER = types.SimpleNamespace(Machine=0x8664)
                self.closed = False

            def close(self):
                self.closed = True

        fake_pefile = types.ModuleType("pefile")
        fake_pefile.PE = FakePE
        fake_pefile.OPTIONAL_HEADER_MAGIC_PE_PLUS = 0x20B
        fake_pefile.PEFormatError = ValueError

        spec = importlib.util.spec_from_file_location(
            "verify_bundle_test", ROOT / "scripts/verify_bundle.py"
        )
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"pefile": fake_pefile}):
            spec.loader.exec_module(module)
            imports, arch = module._imports(ROOT / "README.md")
        self.assertEqual(imports, [])
        self.assertEqual(arch, "x64")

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
