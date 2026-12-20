from __future__ import annotations

import struct
import threading
import time
import unittest
from array import array

from dual_audio_mirror.dsp import canonicalize_s16le
from dual_audio_mirror.engine import AudioEngine, CaptureWorker, OutputChannel, OutputControl
from dual_audio_mirror.models import OutputDevice, RouteConfig, SourceDevice


def pcm(frames):
    values = [value for frame in frames for value in frame]
    return struct.pack("<" + "h" * len(values), *values)


def samples(data):
    result = array("h")
    result.frombytes(data)
    return list(result)


class FakeModule:
    paInt16 = 8
    paContinue = 0
    paAbort = 2
    paInputOverflowed = 2
    paInputOverflow = 4


class FakeStream:
    def __init__(self, owner, fail_after_start=False):
        self.owner = owner
        self.active = False
        self.closed = False
        self.fail_after_start = fail_after_start

    def start_stream(self):
        self.active = not self.fail_after_start

    def stop_stream(self):
        self.active = False

    def close(self):
        self.closed = True

    def is_active(self):
        return self.active


class FakeSession:
    def __init__(self, registry, fail_after_start=False):
        self.module = FakeModule()
        self.registry = registry
        self.created_thread = threading.get_ident()
        self.terminated = False
        self.streams = []
        self.fail_after_start = fail_after_start
        with registry["lock"]:
            registry["sessions"].append(self)

    def open(self, **kwargs):
        self.open_thread = threading.get_ident()
        self.kwargs = kwargs
        stream = FakeStream(self, self.fail_after_start)
        self.streams.append(stream)
        return stream

    def start_stream(self, stream):
        return stream.start_stream()

    def stop_stream(self, stream):
        return stream.stop_stream()

    def close_stream(self, stream):
        return stream.close()

    def is_stream_active(self, stream):
        return stream.is_active()

    def terminate(self):
        self.terminated = True
        self.terminate_thread = threading.get_ident()


class EngineTests(unittest.TestCase):
    def make_route(self):
        source = SourceDevice(10, 1, "CABLE Input [Loopback]", "CABLE Input", 2, 48000, is_virtual=True)
        outputs = (
            OutputDevice(2, "Wired headphones", 2, 48000),
            OutputDevice(3, "Bluetooth headphones", 2, 44100),
        )
        return RouteConfig(source, outputs)

    def wait_for_state(self, engine, wanted, timeout=6.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            engine.poll_events()
            if engine.state == wanted:
                return True
            time.sleep(0.02)
        return False

    def test_output_channel_mute_tone_and_overflow_handling(self):
        stop = threading.Event()
        control = OutputControl(volume=1.0)
        channel = OutputChannel(
            OutputDevice(2, "Test output", 2, 48000),
            48000,
            control,
            0,
            stop,
            max_buffer_seconds=0.0001,
        )
        channel.bind_backend(FakeModule())
        channel.push_canonical(pcm([(1000, 2000)] * 20))
        self.assertGreater(channel.overflow_events, 0)
        self.assertLessEqual(len(channel._pcm), 16)
        channel.start_tone(0.2)
        audible = channel.render(64)
        self.assertTrue(any(samples(audible)))
        control.set(1.0, muted=True)
        muted = channel.render(64)
        self.assertFalse(any(samples(muted)))
        # Sustained lack of input must not raise or grow without bound.
        for _ in range(100):
            channel.render(512)
        self.assertGreater(channel.underflow_events, 0)

    def test_capture_uses_callback_overflow_flag_not_stream_error_code(self):
        worker = CaptureWorker(
            self.make_route().source,
            [OutputChannel(OutputDevice(2, "Test", 2, 48000), 48000, OutputControl(), 0, threading.Event())],
            FakeSession,
            threading.Event(),
            threading.Event(),
        )
        worker.module = FakeModule()
        worker._overflow_flag = FakeModule.paInputOverflow
        status = FakeModule.paInputOverflowed
        result = worker._capture_callback(b"\\x00" * 8, 2, {}, status)
        self.assertEqual(result[1], FakeModule.paContinue)
        self.assertEqual(worker.overflow_events, 0)
        worker._capture_callback(b"\\x00" * 8, 2, {}, FakeModule.paInputOverflow)
        self.assertEqual(worker.overflow_events, 1)

    def test_fake_backend_start_stop_and_restart_cleanup(self):
        registry = {"lock": threading.Lock(), "sessions": []}

        def factory():
            return FakeSession(registry)

        engine = AudioEngine(backend_factory=factory)
        try:
            config = self.make_route()
            engine.start(config)
            self.assertTrue(self.wait_for_state(engine, "running"), engine.state)
            first_sessions = list(registry["sessions"])
            self.assertEqual(len(first_sessions), 3)
            for session in first_sessions:
                self.assertEqual(session.created_thread, session.open_thread)

            engine.restart(config)
            self.assertTrue(self.wait_for_state(engine, "running"), engine.state)
            # The supervisor may not have started the second route yet when the
            # state was first observed; wait for all old sessions to terminate.
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not all(s.terminated for s in first_sessions):
                time.sleep(0.02)
            self.assertTrue(all(session.terminated for session in first_sessions))
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and len(registry["sessions"]) < 6:
                time.sleep(0.02)
            self.assertEqual(len(registry["sessions"]), 6)
            for session in registry["sessions"]:
                self.assertEqual(session.created_thread, session.open_thread)
            for session in first_sessions:
                self.assertEqual(session.created_thread, session.terminate_thread)
        finally:
            engine.stop()
            self.wait_for_state(engine, "stopped")
            engine.close()
            for session in registry["sessions"]:
                if session.terminated:
                    self.assertEqual(session.created_thread, session.terminate_thread)
                for stream in session.streams:
                    self.assertTrue(stream.closed)

    def test_stop_during_open_releases_workers_without_start_error(self):
        registry = {
            "lock": threading.Lock(),
            "sessions": [],
            "open_started": threading.Event(),
            "release": threading.Event(),
        }

        class BlockingSession(FakeSession):
            def open(self, **kwargs):
                registry["open_started"].set()
                if not registry["release"].wait(timeout=5):
                    raise TimeoutError("test did not release the fake open")
                return super().open(**kwargs)

        engine = AudioEngine(backend_factory=lambda: BlockingSession(registry))
        try:
            engine.start(self.make_route())
            self.assertTrue(registry["open_started"].wait(timeout=3))
            engine.stop()
            registry["release"].set()
            self.assertTrue(self.wait_for_state(engine, "stopped"), engine.state)
            errors = [payload for kind, payload in engine.poll_events() if kind == "error"]
            self.assertFalse(errors, errors)
        finally:
            registry["release"].set()
            self.assertTrue(engine.close())

    def test_fake_stream_failure_is_reported_and_cleaned_up(self):
        registry = {"lock": threading.Lock(), "sessions": []}

        def factory():
            return FakeSession(registry, fail_after_start=True)

        engine = AudioEngine(backend_factory=factory)
        try:
            engine.start(self.make_route())
            deadline = time.monotonic() + 6
            errors = []
            while time.monotonic() < deadline:
                errors.extend(event for event in engine.poll_events() if event[0] == "error")
                if errors and engine.state == "stopped":
                    break
                time.sleep(0.02)
            self.assertTrue(errors, "expected a stream error event")
            self.assertEqual(engine.state, "stopped")
            for session in registry["sessions"]:
                self.assertTrue(session.terminated)
                for stream in session.streams:
                    self.assertTrue(stream.closed)
        finally:
            engine.close()

    def test_startup_backlog_is_capped_to_target(self):
        channel = OutputChannel(
            OutputDevice(2, "Bluetooth", 2, 48000),
            48000,
            OutputControl(volume=1.0),
            1,
            threading.Event(),
        )
        block = pcm([(1000, -1000)] * 1024)
        # Push ~300 ms before the first render callback fires.
        for _ in range(15):
            channel.push_canonical(block)
        stats = channel.stats()
        self.assertLessEqual(stats["queued_frames"], 2400)
        self.assertEqual(stats["overflow_events"], 0)
        self.assertGreater(stats["queued_frames"], 0)

    def test_live_delay_adjustment_grows_and_trims_buffer(self):
        control = OutputControl(volume=1.0)
        channel = OutputChannel(
            OutputDevice(2, "Wired", 2, 48000),
            48000,
            control,
            0,
            threading.Event(),
        )
        block = pcm([(1500, 1500)] * 1024)
        # Prime and start playing at 0 ms delay (~50 ms target).
        for _ in range(3):
            channel.push_canonical(block)
        channel.render(1024)
        self.assertFalse(channel.stats()["buffering"])

        # Raise delay live to 150 ms (~200 ms target): channel re-buffers up to ~200 ms.
        control.set_delay_ms(150.0)
        out = channel.render(1024)
        self.assertTrue(channel.stats()["buffering"])
        self.assertFalse(any(samples(out)))
        for _ in range(10):
            channel.push_canonical(block)
        out = channel.render(1024)
        self.assertFalse(channel.stats()["buffering"])
        self.assertTrue(any(samples(out)))
        buffered_after_increase = channel.stats()["queued_frames"]
        self.assertGreaterEqual(buffered_after_increase, 7000)

        # Lower delay live back to 0 ms: excess queued audio is trimmed near ~50 ms.
        control.set_delay_ms(0.0)
        channel.render(1024)
        buffered_after_decrease = channel.stats()["queued_frames"]
        self.assertLessEqual(buffered_after_decrease, 3000)

    def test_underflow_re_primes_instead_of_oscillating(self):
        channel = OutputChannel(
            OutputDevice(2, "Wired", 2, 48000),
            48000,
            OutputControl(volume=1.0),
            0,
            threading.Event(),
        )
        block = pcm([(2000, -2000)] * 1024)
        for _ in range(3):
            channel.push_canonical(block)
        # First render plays, then drain empty to trigger underflow.
        self.assertTrue(any(samples(channel.render(1024))))
        for _ in range(5):
            channel.render(1024)
        self.assertTrue(channel.stats()["buffering"])

        # One partial block (~21 ms < 50 ms target) must stay buffering (silence).
        channel.push_canonical(block)
        self.assertFalse(any(samples(channel.render(1024))))
        self.assertTrue(channel.stats()["buffering"])

        # Reaching target depth (~50 ms) resumes playback cleanly.
        channel.push_canonical(block)
        channel.push_canonical(block)
        self.assertTrue(any(samples(channel.render(1024))))
        self.assertFalse(channel.stats()["buffering"])

    def test_adaptive_drift_keeps_buffer_bounded_under_clock_skew(self):
        for drift_ratio, label in ((0.9995, "slow_consumer"), (1.0005, "fast_consumer")):
            with self.subTest(label):
                channel = OutputChannel(
                    OutputDevice(2, label, 2, 48000),
                    48000,
                    OutputControl(volume=1.0),
                    0,
                    threading.Event(),
                )
                block_frames = 1024
                block = pcm([(500, -500)] * block_frames)
                # Prime channel cleanly.
                for _ in range(3):
                    channel.push_canonical(block)
                channel.render(block_frames)

                # Simulate ~3 minutes of streaming (8500 blocks * ~21.3 ms = ~181 s).
                consumer_acc = 0.0
                for _ in range(8500):
                    channel.push_canonical(block)
                    consumer_acc += drift_ratio
                    while consumer_acc >= 1.0:
                        channel.render(block_frames)
                        consumer_acc -= 1.0

                stats = channel.stats()
                self.assertEqual(stats["overflow_events"], 0, f"{label}: {stats}")
                self.assertEqual(stats["underflow_events"], 0, f"{label}: {stats}")
                self.assertGreater(stats["queued_frames"], 500, f"{label}: {stats}")
                self.assertLess(stats["queued_frames"], 4800, f"{label}: {stats}")

    def test_dual_output_throughput_is_well_under_realtime(self):
        stop = threading.Event()
        control0 = OutputControl(volume=0.8)
        control1 = OutputControl(volume=0.8)
        ch0 = OutputChannel(OutputDevice(2, "Out1", 2, 48000), 48000, control0, 0, stop)
        ch1 = OutputChannel(OutputDevice(3, "Out2", 2, 48000), 48000, control1, 1, stop)
        block = pcm([(i % 2000 - 1000, -(i % 2000 - 1000)) for i in range(1024)])
        # Pre-prime both channels so render runs the full active path.
        for _ in range(3):
            ch0.push_canonical(block)
            ch1.push_canonical(block)

        start = time.perf_counter()
        # Process ~1 second (47 * 1024 = 48128 frames) across capture canonicalize + 2 outputs.
        for _ in range(47):
            canonical = canonicalize_s16le(block, 1024, 2)
            ch0.push_canonical(canonical)
            ch1.push_canonical(canonical)
            ch0.render(1024)
            ch1.render(1024)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        self.assertLess(elapsed_ms, 50.0, f"1s dual-output processing took {elapsed_ms:.2f} ms")

    def test_start_stream_host_error_retries_with_native_buffer_size(self):
        attempts = []

        class HostErrorStream(FakeStream):
            def __init__(self, owner, frames_per_buffer):
                super().__init__(owner)
                self.frames_per_buffer = frames_per_buffer

            def start_stream(self):
                attempts.append(self.frames_per_buffer)
                if self.frames_per_buffer != 0:
                    raise OSError(-9999, "Unanticipated host error")
                self.active = True

        class FallbackSession(FakeSession):
            def open(self, **kwargs):
                stream = HostErrorStream(self, kwargs.get("frames_per_buffer"))
                self.streams.append(stream)
                return stream

        registry = {"lock": threading.Lock(), "sessions": []}
        engine = AudioEngine(backend_factory=lambda: FallbackSession(registry))
        try:
            engine.start(self.make_route())
            self.assertTrue(self.wait_for_state(engine, "running"), engine.state)
            self.assertIn(1024, attempts)
            self.assertIn(0, attempts)
        finally:
            engine.stop()
            self.wait_for_state(engine, "stopped")
            engine.close()


if __name__ == "__main__":
    unittest.main()
