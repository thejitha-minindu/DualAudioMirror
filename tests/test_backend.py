from __future__ import annotations

import threading
import time
import unittest

from dual_audio_mirror.backend import BackendSession


class FakeStream:
    def __init__(self):
        self.active = False
        self.closed = False

    def start_stream(self):
        self.active = True

    def stop_stream(self):
        self.active = False

    def close(self):
        self.closed = True

    def is_active(self):
        return self.active


class FakeManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.active_calls = 0
        self.max_active_calls = 0
        self.streams = []

    def open(self, **_kwargs):
        with self.lock:
            self.active_calls += 1
            self.max_active_calls = max(self.max_active_calls, self.active_calls)
        time.sleep(0.02)
        stream = FakeStream()
        with self.lock:
            self.active_calls -= 1
            self.streams.append(stream)
        return stream

    def terminate(self):
        pass


class BackendTests(unittest.TestCase):
    def test_native_calls_are_serialized_across_sessions(self):
        manager = FakeManager()
        sessions = [BackendSession() for _ in range(6)]
        for session in sessions:
            session.pa = manager
        errors = []

        def open_stream(session):
            try:
                session.open(rate=48000, channels=2, input=True)
            except Exception as exc:  # pragma: no cover - diagnostic only
                errors.append(exc)

        threads = [threading.Thread(target=open_stream, args=(session,)) for session in sessions]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)
        self.assertFalse(errors)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(manager.max_active_calls, 1)
        self.assertEqual(len(manager.streams), len(sessions))

    def test_stream_operations_use_the_same_adapter(self):
        manager = FakeManager()
        session = BackendSession()
        session.pa = manager
        stream = session.open(rate=48000, channels=2, output=True)
        session.start_stream(stream)
        self.assertTrue(session.is_stream_active(stream))
        session.stop_stream(stream)
        session.close_stream(stream)
        self.assertTrue(stream.closed)


if __name__ == "__main__":
    unittest.main()
