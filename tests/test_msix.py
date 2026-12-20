from __future__ import annotations

import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load_build_msix():
    spec = importlib.util.spec_from_file_location(
        "build_msix_test", ROOT / "scripts/build_msix.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MsixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_build_msix()

    def test_normalize_msix_version(self):
        self.assertEqual(self.mod.normalize_msix_version("0.1.0"), "0.1.0.0")
        self.assertEqual(self.mod.normalize_msix_version("v1.2.3"), "1.2.3.0")
        self.assertEqual(self.mod.normalize_msix_version("2.4.6.9"), "2.4.6.0")
        for bad in ("", "1.2", "abc", "1.2.3-beta", "70000.0.0"):
            with self.assertRaises(ValueError):
                self.mod.normalize_msix_version(bad)

    def test_render_manifest_escapes_xml_and_produces_valid_xml(self):
        template = (ROOT / "msix/AppxManifest.xml.template").read_text(encoding="utf-8")
        rendered = self.mod.render_manifest(
            template,
            identity_name="Pub.App&Test",
            publisher="CN=User <Test>",
            publisher_display_name='Acme & "Co"',
            version="v1.3.5",
        )
        root = ET.fromstring(rendered.encode("utf-8"))
        ns = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10"}
        identity = root.find("m:Identity", ns)
        self.assertIsNotNone(identity)
        self.assertEqual(identity.attrib["Name"], "Pub.App&Test")
        self.assertEqual(identity.attrib["Publisher"], "CN=User <Test>")
        self.assertEqual(identity.attrib["Version"], "1.3.5.0")
        self.assertEqual(identity.attrib["ProcessorArchitecture"], "x64")
        pub_display = root.find("m:Properties/m:PublisherDisplayName", ns)
        self.assertEqual(pub_display.text, 'Acme & "Co"')
        cap_ns = {
            "m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
            "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
        }
        run_full_trust = root.find("m:Capabilities/rescap:Capability[@Name='runFullTrust']", cap_ns)
        mic_cap = root.find("m:Capabilities/m:DeviceCapability[@Name='microphone']", cap_ns)
        self.assertIsNotNone(run_full_trust)
        self.assertIsNotNone(mic_cap)

    def test_stage_msix_copies_bundle_and_assets_and_excludes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundle = tmp_path / "bundle"
            (bundle / "_internal").mkdir(parents=True)
            (bundle / "DualAudioMirror.exe").write_bytes(b"MZ")
            (bundle / "_internal" / "lib.dll").write_bytes(b"DLL")
            (bundle / "bundle-report.txt").write_text("report", encoding="utf-8")

            staging = tmp_path / "staging"
            manifest = self.mod.stage_msix(
                bundle_dir=bundle,
                assets_dir=ROOT / "assets/msix",
                template_path=ROOT / "msix/AppxManifest.xml.template",
                staging_dir=staging,
                identity_name="Test.DualAudioMirror",
                publisher="CN=Test",
                publisher_display_name="Test Publisher",
                version="0.1.0",
            )
            self.assertTrue(manifest.is_file())
            self.assertTrue((staging / "DualAudioMirror.exe").is_file())
            self.assertTrue((staging / "_internal" / "lib.dll").is_file())
            self.assertFalse((staging / "bundle-report.txt").exists())
            for asset in self.mod.MSIX_ASSETS:
                self.assertTrue((staging / "Assets" / asset).is_file(), asset)


if __name__ == "__main__":
    unittest.main()
