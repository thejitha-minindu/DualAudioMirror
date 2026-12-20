from __future__ import annotations

import unittest

from dual_audio_mirror.models import DeviceCatalog, OutputDevice, SourceDevice
from dual_audio_mirror.probe import catalog_to_dict
from dual_audio_mirror.scanner import catalog_from_dict


class ScannerTests(unittest.TestCase):
    def test_catalog_json_round_trip(self):
        original = DeviceCatalog(
            wasapi_index=3,
            sources=(
                SourceDevice(10, 1, "CABLE Input [Loopback]", "CABLE Input", 2, 48000, True, True),
            ),
            outputs=(OutputDevice(2, "Wired headphones", 2, 44100),),
        )
        restored = catalog_from_dict(catalog_to_dict(original))
        self.assertEqual(restored, original)

    def test_invalid_probe_payload_is_rejected(self):
        with self.assertRaises(RuntimeError):
            catalog_from_dict({"sources": [], "outputs": []})
        with self.assertRaises(RuntimeError):
            catalog_from_dict({"wasapi_index": 1, "sources": [{"bad": 1}], "outputs": []})


if __name__ == "__main__":
    unittest.main()
