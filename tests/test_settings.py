from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from dual_audio_mirror.models import DeviceCatalog, OutputDevice, SourceDevice
from dual_audio_mirror.settings import (
    AppSettings,
    OutputSettings,
    append_error_log,
    load_settings,
    resolve_saved_output,
    resolve_saved_source,
    save_settings,
)


class SettingsTests(unittest.TestCase):
    def test_round_trip_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "settings.json"
            original = AppSettings(
                source_key="loopback:11:CABLE Input [Loopback]",
                source_name="CABLE Input [Loopback]",
                outputs=(
                    OutputSettings("render:2:Wired", "Wired", 64.5, False, 140),
                    OutputSettings("render:3:Bluetooth", "Bluetooth", 48.0, True, 0),
                ),
            )
            self.assertTrue(save_settings(original, path))
            loaded = load_settings(path)
            self.assertEqual(loaded, original)

    def test_missing_and_corrupt_files_return_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.json"
            self.assertEqual(load_settings(missing), AppSettings())

            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(load_settings(corrupt), AppSettings())

            wrong_type = Path(tmp) / "wrong.json"
            wrong_type.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            self.assertEqual(load_settings(wrong_type), AppSettings())

    def test_out_of_range_values_are_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "source_key": 123,
                        "source_name": "Valid",
                        "outputs": [
                            {"key": "a", "name": "A", "volume": 150, "muted": "yes", "delay_ms": 999},
                            {"key": "b", "name": "B", "volume": -20, "muted": True, "delay_ms": -50},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            loaded = load_settings(path)
            self.assertEqual(loaded.source_key, "")
            self.assertEqual(loaded.source_name, "Valid")
            self.assertEqual(loaded.outputs[0].volume, 100.0)
            self.assertEqual(loaded.outputs[0].delay_ms, 500)
            self.assertFalse(loaded.outputs[0].muted)
            self.assertEqual(loaded.outputs[1].volume, 0.0)
            self.assertEqual(loaded.outputs[1].delay_ms, 0)
            self.assertTrue(loaded.outputs[1].muted)

    def test_resolve_saved_devices_key_fallback_ambiguity_and_exclusions(self):
        src_cable = SourceDevice(10, 1, "CABLE Input [Loopback]", "CABLE Input", 2, 48000, is_virtual=True)
        src_unmatched = SourceDevice(11, None, "Orphan [Loopback]", "", 2, 48000)
        out_wired = OutputDevice(2, "Wired", 2, 48000)
        out_bt = OutputDevice(3, "Bluetooth", 2, 48000)
        out_dup1 = OutputDevice(4, "Duplicate", 2, 48000)
        out_dup2 = OutputDevice(5, "Duplicate", 2, 48000)
        out_cable_render = OutputDevice(1, "CABLE Input", 2, 48000, is_virtual=True)
        catalog = DeviceCatalog(
            sources=(src_cable, src_unmatched),
            outputs=(out_cable_render, out_wired, out_bt, out_dup1, out_dup2),
        )

        # Exact key match
        self.assertIs(
            resolve_saved_source(catalog, AppSettings(source_key=src_cable.key, source_name="Other")),
            src_cable,
        )
        # Unambiguous name fallback after index shift
        self.assertIs(
            resolve_saved_source(catalog, AppSettings(source_key="loopback:99:CABLE Input [Loopback]", source_name=src_cable.name)),
            src_cable,
        )
        # Unmatched source rejected
        self.assertIsNone(
            resolve_saved_source(catalog, AppSettings(source_key=src_unmatched.key, source_name=src_unmatched.name))
        )

        # Output exact match & exclusion (prevents feedback or duplicate output)
        self.assertIs(
            resolve_saved_output(catalog, OutputSettings(key=out_wired.key, name=out_wired.name), {1}),
            out_wired,
        )
        self.assertIsNone(
            resolve_saved_output(catalog, OutputSettings(key=out_cable_render.key, name=out_cable_render.name), {1})
        )
        # Unambiguous name fallback after index shift
        self.assertIs(
            resolve_saved_output(catalog, OutputSettings(key="render:99:Bluetooth", name="Bluetooth"), {1, 2}),
            out_bt,
        )
        # Ambiguous duplicate name rejected
        self.assertIsNone(
            resolve_saved_output(catalog, OutputSettings(key="render:99:Duplicate", name="Duplicate"), {1})
        )

    def test_append_error_log_writes_timestamped_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "nested" / "last_error.log"
            append_error_log("First error", log_path)
            append_error_log("Second error", log_path)
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("First error", lines[0])
            self.assertIn("Second error", lines[1])
            self.assertTrue(lines[0].startswith("[20"))


if __name__ == "__main__":
    unittest.main()
