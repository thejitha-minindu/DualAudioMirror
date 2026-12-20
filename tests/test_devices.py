from __future__ import annotations

import unittest

from dual_audio_mirror.devices import (
    default_outputs,
    default_source,
    enumerate_catalog,
    make_route,
    output_by_key,
    route_signature,
)
from dual_audio_mirror.models import DeviceCatalog, OutputDevice, RouteConfig, SourceDevice


class FakeModule:
    paWASAPI = 7


class FakePA:
    def __init__(self, devices, default_output=0):
        self.devices = devices
        self.default_output = default_output

    def get_host_api_info_by_type(self, _type):
        return {"index": 3, "defaultOutputDevice": self.default_output}

    def get_device_info_generator_by_host_api(self, *, host_api_type):
        assert host_api_type == FakeModule.paWASAPI
        return iter(self.devices)

    def get_wasapi_loopback_analogue_by_dict(self, render):
        for device in self.devices:
            if device.get("isLoopbackDevice") and render["name"] in device["name"]:
                return device
        raise LookupError("no analogue")


class FakeSession:
    module = FakeModule()

    def __init__(self, devices):
        self.pa = FakePA(devices)


def render(index, name, channels=2, rate=48000):
    return {
        "index": index,
        "name": name,
        "isLoopbackDevice": False,
        "maxOutputChannels": channels,
        "maxInputChannels": 0,
        "defaultSampleRate": rate,
    }


def loopback(index, name, channels=2, rate=48000):
    return {
        "index": index,
        "name": name,
        "isLoopbackDevice": True,
        "maxOutputChannels": 0,
        "maxInputChannels": channels,
        "defaultSampleRate": rate,
    }


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.devices = [
            render(0, "Speakers (Realtek)"),
            render(1, "CABLE Input (VB-Audio Virtual Cable)"),
            render(2, "Bluetooth Headphones", channels=2, rate=44100),
            loopback(10, "Speakers (Realtek) [Loopback]"),
            loopback(11, "CABLE Input (VB-Audio Virtual Cable) [Loopback]"),
            loopback(12, "Bluetooth Headphones [Loopback]", rate=44100),
            {**render(13, "Microphone"), "maxOutputChannels": 0, "maxInputChannels": 1},
            loopback(14, "Unmatched device [Loopback]"),
        ]
        self.catalog = enumerate_catalog(FakeSession(self.devices))

    def test_enumerates_only_wasapi_render_and_loopback_devices(self):
        self.assertEqual(self.catalog.wasapi_index, 3)
        self.assertEqual({item.index for item in self.catalog.outputs}, {0, 1, 2})
        self.assertEqual(self.catalog.outputs[0].index, 0)  # default output first
        self.assertEqual(len(self.catalog.sources), 4)
        cable = next(item for item in self.catalog.sources if item.loopback_index == 11)
        self.assertEqual(cable.render_index, 1)
        self.assertTrue(cable.is_virtual)
        unmatched = next(item for item in self.catalog.sources if item.loopback_index == 14)
        self.assertIsNone(unmatched.render_index)

    def test_default_route_prefers_cable_and_excludes_its_render_output(self):
        source = default_source(self.catalog)
        self.assertIsNotNone(source)
        self.assertEqual(source.loopback_index, 11)
        first, second = default_outputs(self.catalog, source)
        self.assertEqual({first.index, second.index}, {0, 2})

    def test_route_rejects_feedback_and_duplicate_outputs(self):
        source = next(item for item in self.catalog.sources if item.loopback_index == 11)
        cable_output = next(item for item in self.catalog.outputs if item.index == 1)
        other = next(item for item in self.catalog.outputs if item.index == 0)
        with self.assertRaises(ValueError):
            RouteConfig(source, (cable_output, other)).validate()
        with self.assertRaises(ValueError):
            RouteConfig(source, (other, other)).validate()
        valid = RouteConfig(source, (other, next(item for item in self.catalog.outputs if item.index == 2)))
        valid.validate()
        self.assertEqual(route_signature(valid)[0], source.key)

    def test_unmatched_loopback_cannot_be_used_as_a_safe_route(self):
        source = next(item for item in self.catalog.sources if item.loopback_index == 14)
        outputs = tuple(item for item in self.catalog.outputs if item.index in (0, 2))
        with self.assertRaises(ValueError):
            RouteConfig(source, outputs).validate()
        only_unmatched = DeviceCatalog(sources=(source,), outputs=self.catalog.outputs)
        self.assertIsNone(default_source(only_unmatched))

    def test_duplicate_names_have_distinct_safe_selection_keys(self):
        first = OutputDevice(20, "Same name", 2, 48000)
        second = OutputDevice(21, "Same name", 2, 48000)
        catalog = DeviceCatalog(outputs=(first, second))
        self.assertNotEqual(first.key, second.key)
        self.assertIsNone(output_by_key(catalog, "render:Same name"))
        self.assertIs(output_by_key(catalog, first.key), first)
        self.assertIs(output_by_key(catalog, second.key), second)

    def test_ambiguous_duplicate_analogue_matches_are_unavailable(self):
        devices = [
            render(20, "Same name"),
            render(21, "Same name"),
            loopback(30, "Same name [Loopback]"),
            loopback(31, "Same name [Loopback]"),
        ]
        catalog = enumerate_catalog(FakeSession(devices))
        self.assertEqual(len(catalog.sources), 2)
        self.assertTrue(all(source.render_index is None for source in catalog.sources))

    def test_missing_selection_is_an_error(self):
        with self.assertRaises(ValueError):
            make_route(self.catalog, "loopback:not present", ["render:Speakers (Realtek)", "render:Bluetooth Headphones"])


if __name__ == "__main__":
    unittest.main()
