from __future__ import annotations

import math
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .backend import BackendSession, PyAudioWPatchSession
from .dsp import (
    AdaptiveStereoResampler,
    _encode_s16le,
    apply_stereo_fade,
    apply_stereo_pcm,
    canonicalize_s16le,
    sine_sample,
)
from .models import OutputDevice, RouteConfig, SourceDevice


BackendFactory = Callable[[], BackendSession]


class _RouteStopped(Exception):
    """Internal control-flow exception for an intentional stop during startup."""


class OutputControl:
    """Thread-safe gain/mute/delay state shared by the UI and an output callback."""

    def __init__(self, volume: float = 0.8, delay_ms: float = 0.0) -> None:
        self._lock = threading.Lock()
        self._volume = max(0.0, min(1.0, float(volume)))
        self._muted = False
        self._delay_ms = max(0.0, min(500.0, float(delay_ms)))

    def set(
        self,
        volume: float,
        muted: Optional[bool] = None,
        delay_ms: Optional[float] = None,
    ) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))
            if muted is not None:
                self._muted = bool(muted)
            if delay_ms is not None:
                self._delay_ms = max(0.0, min(500.0, float(delay_ms)))

    def set_delay_ms(self, delay_ms: float) -> None:
        with self._lock:
            self._delay_ms = max(0.0, min(500.0, float(delay_ms)))

    def delay_ms(self) -> float:
        with self._lock:
            return self._delay_ms

    def snapshot(self) -> Tuple[float, bool]:
        with self._lock:
            return self._volume, self._muted

    def snapshot_full(self) -> Tuple[float, bool, float]:
        with self._lock:
            return self._volume, self._muted, self._delay_ms


@dataclass(frozen=True)
class CapturedBlock:
    data: bytes
    frame_count: int


class OutputChannel:
    """PCM jitter buffer, adaptive resampler, tone generator, and output callback."""

    def __init__(
        self,
        output: OutputDevice,
        source_rate: int,
        control: OutputControl,
        slot: int,
        stop_event: threading.Event,
        max_buffer_seconds: float = 0.20,
        base_buffer_seconds: float = 0.05,
    ) -> None:
        self.output = output
        self.control = control
        self.slot = slot
        self.stop_event = stop_event
        self.max_buffer_seconds = max_buffer_seconds
        self.base_buffer_seconds = base_buffer_seconds
        self._resampler = AdaptiveStereoResampler(source_rate, output.sample_rate)
        self._pcm = bytearray()
        self._lock = threading.Lock()
        self._tone_lock = threading.Lock()
        self._tone_until = 0.0
        self._tone_phase = 0.0
        self._tone_frequency = 440.0 if slot == 0 else 660.0
        self._underflow_frames = 0
        self._render_started = False
        self._buffering = True
        self._needs_fade_in = False
        self._resampler_reset_pending = False
        self._last_delay_frames: Optional[int] = None
        self._ema_frames: Optional[float] = None
        self._zero_buf = b"\x00" * 16384
        self._continue_flag = 0
        self._abort_flag = 2
        self.callback_error: Optional[str] = None
        self.underflow_events = 0
        self.overflow_events = 0
        self.dropped_frames = 0
        self.reported_latency_ms = 0.0
        self.drift_ppm = 0
        self.buffering = True

    def bind_backend(self, module: Any) -> None:
        self._continue_flag = module.paContinue
        self._abort_flag = module.paAbort

    def _silence(self, byte_count: int) -> bytes:
        if byte_count <= 0:
            return b""
        if byte_count <= len(self._zero_buf):
            return self._zero_buf[:byte_count]
        return b"\x00" * byte_count

    def _buffer_targets(self, delay_ms: float) -> Tuple[int, int, int, int]:
        clamped_delay = max(0.0, min(500.0, delay_ms))
        delay_frames = int(round(clamped_delay * self.output.sample_rate / 1000.0))
        max_base_frames = max(1, int(self.output.sample_rate * self.max_buffer_seconds))
        base_frames = min(
            max(1, int(round(self.output.sample_rate * self.base_buffer_seconds))),
            max_base_frames,
        )
        target_frames = base_frames + delay_frames
        max_frames = max_base_frames + delay_frames
        return delay_frames, target_frames, max_frames, max_base_frames

    def start_tone(self, duration: float = 2.0) -> None:
        # The tone is mixed before gain/mute, so the output controls also apply
        # to the tone.  This makes mute behavior predictable and testable.
        with self._tone_lock:
            self._tone_phase = 0.0
            self._tone_until = time.monotonic() + max(0.1, min(10.0, duration))

    def push_canonical(self, stereo_pcm: bytes) -> None:
        delay_ms = self.control.delay_ms()
        _, target_frames, max_frames, max_base_frames = self._buffer_targets(delay_ms)

        with self._lock:
            reset_pending = self._resampler_reset_pending
            self._resampler_reset_pending = False
            queued_frames = len(self._pcm) // 4
            render_started = self._render_started
            is_buffering = self._buffering

        if reset_pending:
            self._resampler.reset()
            self._ema_frames = None

        scale = 1.0
        if (
            render_started
            and not is_buffering
            and max_base_frames > int(0.03 * self.output.sample_rate)
        ):
            self._ema_frames = (
                float(queued_frames)
                if self._ema_frames is None
                else (0.9 * self._ema_frames + 0.1 * queued_frames)
            )
            error_frames = self._ema_frames - target_frames
            deadband = int(0.015 * self.output.sample_rate)
            if abs(error_frames) > deadband:
                # Positive error means the buffer is overfilled (consumer slower),
                # so lower the output scale (< 1.0) to emit fewer samples.
                span = max(1.0, 0.04 * self.output.sample_rate)
                raw_delta = (-error_frames / span) * 0.0025
                step = 0.0005
                quantized = round(raw_delta / step) * step
                scale = 1.0 + max(-0.0025, min(0.0025, quantized))
        elif not render_started or is_buffering:
            self._ema_frames = None

        self._resampler.set_rate_scale(scale)
        self.drift_ppm = int(round((scale - 1.0) * 1_000_000))

        # Resample outside the buffer lock so capture never blocks PortAudio callbacks.
        converted = self._resampler.push(stereo_pcm)

        with self._lock:
            if converted:
                self._pcm.extend(converted)
            self._trim_buffer_locked(target_frames, max_frames)

    def _trim_buffer_locked(self, target_frames: int, max_frames: int) -> None:
        target_bytes = max(4, target_frames * 4)
        max_bytes = max(4, max_frames * 4)
        if not self._render_started:
            if len(self._pcm) > max_bytes:
                drop = len(self._pcm) - target_bytes
                drop -= drop % 4
                if drop > 0:
                    del self._pcm[:drop]
                    self.overflow_events += 1
                    self.dropped_frames += drop // 4
            elif len(self._pcm) > target_bytes:
                # Silently discard startup backlog so slower devices (Bluetooth)
                # do not begin with hundreds of milliseconds of stale audio.
                drop = len(self._pcm) - target_bytes
                drop -= drop % 4
                if drop > 0:
                    del self._pcm[:drop]
            return

        if len(self._pcm) <= max_bytes:
            return
        # Drop whole stereo frames, never a partial sample frame.
        drop = len(self._pcm) - target_bytes
        drop -= drop % 4
        if drop <= 0:
            return
        del self._pcm[:drop]
        self._needs_fade_in = True
        self._ema_frames = None
        self.overflow_events += 1
        self.dropped_frames += drop // 4

    def _take_pcm(self, frame_count: int, delay_ms: float) -> Tuple[bytes, int, bool, bool]:
        delay_frames, target_frames, max_frames, _ = self._buffer_targets(delay_ms)
        reset_after = max(1, int(self.output.sample_rate * 0.25))
        with self._lock:
            self._render_started = True
            if (
                self._last_delay_frames is not None
                and delay_frames != self._last_delay_frames
            ):
                available = len(self._pcm) // 4
                if delay_frames > self._last_delay_frames and available < target_frames:
                    self._buffering = True
                    self.buffering = True
                elif (
                    delay_frames < self._last_delay_frames
                    and available > target_frames + int(0.04 * self.output.sample_rate)
                ):
                    drop = (available - target_frames) * 4
                    drop -= drop % 4
                    if drop > 0:
                        del self._pcm[:drop]
                        self._needs_fade_in = True
                        self._ema_frames = None
            self._last_delay_frames = delay_frames

            available = len(self._pcm) // 4
            if self._buffering:
                ready_frames = max(
                    min(frame_count, max_frames), min(target_frames, max_frames)
                )
                if available >= ready_frames and available > 0:
                    self._buffering = False
                    self.buffering = False
                    self._needs_fade_in = True
                    self._underflow_frames = 0
                else:
                    self.buffering = True
                    if available == 0:
                        self._underflow_frames += frame_count
                        if self._underflow_frames >= reset_after:
                            self._pcm.clear()
                            self._resampler_reset_pending = True
                            self._underflow_frames = 0
                            self.underflow_events += 1
                    return b"", 0, False, False

            take = min(frame_count, available)
            raw = bytes(self._pcm[: take * 4])
            if take:
                del self._pcm[: take * 4]
            fade_in = self._needs_fade_in
            self._needs_fade_in = False
            fade_out = False
            missing = frame_count - take
            if missing:
                self._buffering = True
                self.buffering = True
                fade_out = take > 0
                self._underflow_frames += missing
                # A short startup/scheduler gap re-primes cleanly.  After a
                # sustained gap, discard stale interpolation state instead of
                # playing an old block after a long period of silence.
                if self._underflow_frames >= reset_after:
                    self._pcm.clear()
                    self._resampler_reset_pending = True
                    self._underflow_frames = 0
                    self.underflow_events += 1
            else:
                self._underflow_frames = 0
            return raw, take, fade_in, fade_out

    def _tone_pcm(self, frame_count: int) -> Optional[bytes]:
        with self._tone_lock:
            if time.monotonic() >= self._tone_until:
                return None
            step = math.tau * self._tone_frequency / self.output.sample_rate
            values: List[int] = []
            for _ in range(frame_count):
                sample = sine_sample(self._tone_phase)
                values.append(sample)
                values.append(sample)
                self._tone_phase = (self._tone_phase + step) % math.tau
            return _encode_s16le(values)

    def render(self, frame_count: int) -> bytes:
        if frame_count <= 0:
            return b""
        if self.stop_event.is_set():
            return self._silence(frame_count * self.output.channels * 2)

        volume, muted, delay_ms = self.control.snapshot_full()
        raw, actual_frames, fade_in, fade_out = self._take_pcm(frame_count, delay_ms)
        if muted or volume <= 0.0:
            return self._silence(frame_count * self.output.channels * 2)
        if fade_in and actual_frames > 0:
            raw = apply_stereo_fade(raw, fade_in=True)
        if fade_out and actual_frames > 0:
            raw = apply_stereo_fade(raw, fade_in=False)
        tone_pcm = self._tone_pcm(frame_count)
        return apply_stereo_pcm(
            raw, frame_count, self.output.channels, volume, tone_pcm
        )

    def callback(self, in_data: Any, frame_count: int, time_info: Any, status: Any) -> Tuple[bytes, int]:
        try:
            return self.render(frame_count), self._continue_flag
        except Exception as exc:  # PortAudio callbacks must not leak exceptions.
            self.callback_error = f"{self.output.name}: {exc}"
            silent = self._silence(max(0, frame_count * self.output.channels * 2))
            return silent, self._abort_flag

    def stats(self) -> Dict[str, Any]:
        delay_ms = self.control.delay_ms()
        _, target_frames, _, _ = self._buffer_targets(delay_ms)
        with self._lock:
            queued = len(self._pcm) // 4
            buffering = self._buffering
        rate = max(1, self.output.sample_rate)
        return {
            "queued_frames": queued,
            "buffered_ms": int(round(queued * 1000.0 / rate)),
            "target_ms": int(round(target_frames * 1000.0 / rate)),
            "underflow_events": self.underflow_events,
            "overflow_events": self.overflow_events,
            "dropped_frames": self.dropped_frames,
            "drift_ppm": self.drift_ppm,
            "buffering": buffering,
            "reported_latency_ms": self.reported_latency_ms,
        }


class StreamWorker:
    """Own one PortAudio session and one stream on one thread."""

    def __init__(
        self,
        name: str,
        backend_factory: BackendFactory,
        stop_event: threading.Event,
        start_gate: threading.Event,
        poll_interval: float = 0.1,
    ) -> None:
        self.name = name
        self.backend_factory = backend_factory
        self.stop_event = stop_event
        self.start_gate = start_gate
        self.poll_interval = poll_interval
        self.session: Optional[BackendSession] = None
        self.stream: Any = None
        self.started = False
        self.opened = threading.Event()
        self.ready = threading.Event()
        self.failed = threading.Event()
        self.closed = threading.Event()
        self.callback_error: Optional[str] = None
        self.error: Optional[str] = None
        self._inactive_checks = 0
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def _open_stream(self, session: BackendSession, frames_per_buffer: int = 1024) -> Any:
        raise NotImplementedError

    def _run(self) -> None:
        try:
            self.session = self.backend_factory()
            active_buffer = 1024
            try:
                self.stream = self._open_stream(self.session, frames_per_buffer=active_buffer)
            except OSError:
                active_buffer = 0
                self.stream = self._open_stream(self.session, frames_per_buffer=active_buffer)
            self.opened.set()
            if not self.start_gate.wait(timeout=10.0):
                raise TimeoutError("Timed out waiting for the other audio streams to open")
            if self.stop_event.is_set():
                return
            try:
                self.session.start_stream(self.stream)
            except OSError:
                if active_buffer == 0 or self.stop_event.is_set():
                    raise
                try:
                    self.session.close_stream(self.stream)
                except Exception:
                    pass
                self.stream = None
                active_buffer = 0
                self.stream = self._open_stream(self.session, frames_per_buffer=active_buffer)
                self.session.start_stream(self.stream)
            self.started = True
            self.ready.set()
            self._run_loop()
        except Exception as exc:
            if not self.stop_event.is_set():
                self.error = f"{self.name}: {exc}"
                self.failed.set()
        finally:
            self._cleanup()

    def _run_loop(self) -> None:
        while not self.stop_event.wait(self.poll_interval):
            self._check_stream()

    def _check_stream(self) -> None:
        if self.callback_error:
            raise RuntimeError(self.callback_error)
        if not self.session.is_stream_active(self.stream):
            self._inactive_checks += 1
            if self._inactive_checks >= 5:
                raise RuntimeError("The audio stream stopped or the device was removed")
        else:
            self._inactive_checks = 0

    def _cleanup(self) -> None:
        try:
            if self.stream is not None:
                if self.started:
                    try:
                        self.session.stop_stream(self.stream)
                    except Exception:
                        pass
                try:
                    self.session.close_stream(self.stream)
                except Exception:
                    pass
        finally:
            try:
                if self.session is not None:
                    self.session.terminate()
            except Exception:
                pass
            self.closed.set()


class CaptureWorker(StreamWorker):
    def __init__(
        self,
        source: SourceDevice,
        channels: Sequence[OutputChannel],
        backend_factory: BackendFactory,
        stop_event: threading.Event,
        start_gate: threading.Event,
    ) -> None:
        super().__init__(
            f"WASAPI loopback capture ({source.name})",
            backend_factory,
            stop_event,
            start_gate,
            poll_interval=0.02,
        )
        self.source = source
        self.channels = list(channels)
        self.module: Any = None
        self._overflow_flag: int = 0
        self._blocks: queue.Queue[CapturedBlock] = queue.Queue(maxsize=32)
        self._stats_lock = threading.Lock()
        self.dropped_blocks = 0
        self.overflow_events = 0
        self.processing_errors = 0

    def _open_stream(self, session: BackendSession, frames_per_buffer: int = 1024) -> Any:
        self.module = session.module
        # Callback status flags and stream error codes are different APIs.
        # PyAudioWPatch exports paInputOverflow for the former.
        self._overflow_flag = getattr(
            self.module, "paInputOverflow", getattr(self.module, "paInputOverflowed", 0)
        )
        # PyAudioWPatch's verified loopback form is an ordinary PyAudio input
        # stream pointed at the synthetic [Loopback] device index.  The
        # unsupported sounddevice input-loopback keyword is not used here.
        return session.open(
            format=self.module.paInt16,
            channels=self.source.channels,
            rate=self.source.sample_rate,
            frames_per_buffer=frames_per_buffer,
            input=True,
            input_device_index=self.source.loopback_index,
            stream_callback=self._capture_callback,
            start=False,
        )

    def _capture_callback(
        self, in_data: Any, frame_count: int, time_info: Any, status: Any
    ) -> Tuple[Any, int]:
        if self.stop_event.is_set():
            return None, self.module.paAbort
        try:
            if status and (self._overflow_flag & status):
                with self._stats_lock:
                    self.overflow_events += 1
            if in_data is None:
                return None, self.module.paContinue
            block = CapturedBlock(bytes(in_data), int(frame_count))
            try:
                self._blocks.put_nowait(block)
            except queue.Full:
                # Bound latency and memory use.  Drop the oldest block rather
                # than allowing an unbounded queue during a device stall.
                try:
                    self._blocks.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._blocks.put_nowait(block)
                except queue.Full:
                    pass
                with self._stats_lock:
                    self.dropped_blocks += 1
            return None, self.module.paContinue
        except Exception as exc:
            self.callback_error = f"Loopback callback: {exc}"
            return None, self.module.paAbort

    def _process_one_block(self, block: CapturedBlock) -> None:
        try:
            canonical = canonicalize_s16le(
                block.data, block.frame_count, self.source.channels
            )
            for channel in self.channels:
                channel.push_canonical(canonical)
        except Exception:
            # A malformed block should not crash the audio thread.  Repeated
            # malformed blocks indicate a backend/format problem and are
            # surfaced by _check_stream / _run_loop.
            with self._stats_lock:
                self.processing_errors += 1

    def _process_blocks(self, limit: int = 64) -> None:
        for _ in range(limit):
            try:
                block = self._blocks.get_nowait()
            except queue.Empty:
                return
            self._process_one_block(block)

    def _run_loop(self) -> None:
        next_health_check = time.monotonic() + 0.25
        while not self.stop_event.is_set():
            try:
                block = self._blocks.get(timeout=0.05)
            except queue.Empty:
                block = None
            if self.stop_event.is_set():
                break
            if block is not None:
                self._process_one_block(block)
                self._process_blocks(limit=31)
            if self.callback_error:
                raise RuntimeError(self.callback_error)
            with self._stats_lock:
                if self.processing_errors >= 10:
                    raise RuntimeError("Repeated PCM format errors in the loopback stream")
            now = time.monotonic()
            if now >= next_health_check:
                super()._check_stream()
                next_health_check = now + 0.25

    def _check_stream(self) -> None:
        self._process_blocks()
        with self._stats_lock:
            if self.processing_errors >= 10:
                raise RuntimeError("Repeated PCM format errors in the loopback stream")
        super()._check_stream()


class OutputWorker(StreamWorker):
    def __init__(
        self,
        channel: OutputChannel,
        backend_factory: BackendFactory,
        stop_event: threading.Event,
        start_gate: threading.Event,
    ) -> None:
        # Set this before StreamWorker.__init__, which initializes the
        # callback_error property forwarded to the channel.
        self.channel = channel
        super().__init__(
            f"WASAPI output ({channel.output.name})",
            backend_factory,
            stop_event,
            start_gate,
            poll_interval=0.2,
        )

    def _open_stream(self, session: BackendSession, frames_per_buffer: int = 1024) -> Any:
        self.channel.bind_backend(session.module)
        output = self.channel.output
        stream = session.open(
            format=session.module.paInt16,
            channels=output.channels,
            rate=output.sample_rate,
            frames_per_buffer=frames_per_buffer,
            output=True,
            output_device_index=output.index,
            stream_callback=self.channel.callback,
            start=False,
        )
        get_latency = getattr(stream, "get_output_latency", None)
        if callable(get_latency):
            try:
                latency = float(get_latency())
                if latency >= 0.0:
                    self.channel.reported_latency_ms = latency * 1000.0
            except Exception:
                pass
        return stream

    @property
    def callback_error(self) -> Optional[str]:  # type: ignore[override]
        return self.channel.callback_error

    @callback_error.setter
    def callback_error(self, value: Optional[str]) -> None:
        self.channel.callback_error = value


class AudioEngine:
    """Thread-safe facade for starting, stopping, and restarting the route."""

    def __init__(self, backend_factory: BackendFactory = PyAudioWPatchSession) -> None:
        self.backend_factory = backend_factory
        self._commands: queue.Queue[Tuple[str, Any]] = queue.Queue()
        self._events: queue.Queue[Tuple[str, Any]] = queue.Queue()
        self._controls = [OutputControl(), OutputControl()]
        self._state_lock = threading.Lock()
        self._state = "stopped"
        self._workers: List[StreamWorker] = []
        self._channels: List[OutputChannel] = []
        self._route_stop_event: Optional[threading.Event] = None
        self._close_requested = threading.Event()
        self._supervisor = threading.Thread(
            target=self._supervisor_main, name="DualAudioMirror supervisor", daemon=True
        )
        self._supervisor.start()

    @property
    def state(self) -> str:
        with self._state_lock:
            return self._state

    def is_active(self) -> bool:
        return self.state in {"starting", "running", "stopping"}

    def _signal_route_stop(self) -> None:
        """Interrupt the current route without waiting for the supervisor."""

        with self._state_lock:
            stop_event = self._route_stop_event
            workers = list(self._workers)
        if stop_event is not None:
            stop_event.set()
        for worker in workers:
            worker.start_gate.set()

    def _command_rejected_if_closed(self) -> bool:
        if not self._close_requested.is_set():
            return False
        self._events.put(("error", "The audio engine is closed."))
        return True

    def start(self, config: RouteConfig) -> None:
        try:
            config.validate()
        except ValueError as exc:
            self._events.put(("error", str(exc)))
            return
        if self._command_rejected_if_closed():
            return
        # Restarting an active route stops its old streams immediately; the
        # supervisor will perform the actual clean teardown before reopening.
        if self.is_active():
            self._signal_route_stop()
        self._commands.put(("start", config))

    def restart(self, config: RouteConfig) -> None:
        self.start(config)

    def stop(self) -> None:
        if self._close_requested.is_set():
            return
        self._signal_route_stop()
        self._commands.put(("stop", None))

    def test_tone(self, slot: int) -> None:
        if slot not in (0, 1) or self._command_rejected_if_closed():
            return
        self._commands.put(("tone", slot))

    def set_control(
        self,
        slot: int,
        volume: float,
        muted: Optional[bool] = None,
        delay_ms: Optional[float] = None,
    ) -> None:
        if slot not in (0, 1):
            return
        self._controls[slot].set(volume, muted, delay_ms)

    def set_delay_ms(self, slot: int, delay_ms: float) -> None:
        if slot not in (0, 1):
            return
        self._controls[slot].set_delay_ms(delay_ms)

    def channel_stats(self) -> List[Dict[str, Any]]:
        with self._state_lock:
            channels = list(self._channels)
        return [channel.stats() for channel in channels]

    def poll_events(self) -> List[Tuple[str, Any]]:
        events: List[Tuple[str, Any]] = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                return events

    def close(self) -> bool:
        """Stop the route and report whether every worker was joined."""

        if not self._close_requested.is_set():
            self._close_requested.set()
            self._signal_route_stop()
            self._commands.put(("close", None))
        self._supervisor.join(timeout=15.0)
        with self._state_lock:
            workers = list(self._workers)
        alive = self._supervisor.is_alive() or any(
            worker.thread.is_alive() for worker in workers
        )
        if alive:
            self._events.put(
                ("error", "Audio cleanup is still in progress. Close the window again to retry.")
            )
        return not alive

    def _set_state(self, state: str, message: str = "") -> None:
        with self._state_lock:
            self._state = state
        self._events.put(("state", (state, message)))

    def _supervisor_main(self) -> None:
        while True:
            try:
                action, payload = self._commands.get(timeout=0.2)
            except queue.Empty:
                action, payload = None, None

            if action == "close":
                while not self._stop_workers():
                    time.sleep(0.2)
                self._set_state("stopped")
                return
            if action == "stop":
                self._set_state("stopping")
                while not self._stop_workers():
                    time.sleep(0.2)
                self._set_state("stopped")
                continue
            if action == "start":
                self._start_route(payload)
                continue
            if action == "tone":
                self._request_tone(payload)
                continue
            self._check_workers()

    def _start_route(self, config: RouteConfig) -> None:
        # Do not open a replacement route while an older native stream is
        # still alive.  If cleanup is stuck, keep retrying so close() can
        # report the incomplete cleanup instead of falsely reporting success.
        while not self._stop_workers():
            time.sleep(0.2)

        self._set_state("starting", "Opening WASAPI streams...")
        stop_event = threading.Event()
        start_gate = threading.Event()
        with self._state_lock:
            self._route_stop_event = stop_event
        channels = [
            OutputChannel(
                output=config.outputs[index],
                source_rate=config.source.sample_rate,
                control=self._controls[index],
                slot=index,
                stop_event=stop_event,
            )
            for index in range(2)
        ]
        workers: List[StreamWorker] = [
            OutputWorker(channels[0], self.backend_factory, stop_event, start_gate),
            OutputWorker(channels[1], self.backend_factory, stop_event, start_gate),
            CaptureWorker(
                config.source, channels, self.backend_factory, stop_event, start_gate
            ),
        ]
        with self._state_lock:
            self._channels = channels
            self._workers = workers
        try:
            for worker in workers:
                worker.start()
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                if stop_event.is_set() or self._close_requested.is_set():
                    raise _RouteStopped()
                failed = next((worker for worker in workers if worker.failed.is_set()), None)
                if failed is not None:
                    raise RuntimeError(failed.error or f"{failed.name} failed to open")
                if all(worker.opened.is_set() for worker in workers):
                    break
                time.sleep(0.02)
            else:
                raise TimeoutError("Timed out while opening WASAPI devices")
            if stop_event.is_set() or self._close_requested.is_set():
                raise _RouteStopped()
            start_gate.set()
            self._check_workers()
        except _RouteStopped:
            start_gate.set()
            while not self._stop_workers():
                time.sleep(0.2)
            self._set_state("stopped")
        except Exception as exc:
            start_gate.set()
            self._events.put(("error", f"Could not start audio: {exc}"))
            while not self._stop_workers():
                time.sleep(0.2)
            self._set_state("stopped")

    def _request_tone(self, slot: int) -> None:
        if self.state not in {"starting", "running"} or slot >= len(self._channels):
            self._events.put(("error", "Start routing before using a test tone."))
            return
        try:
            self._channels[slot].start_tone()
        except Exception as exc:
            self._events.put(("error", f"Could not start test tone: {exc}"))

    def _check_workers(self) -> None:
        if self.state not in {"starting", "running"} or not self._workers:
            return
        failed = next((worker for worker in self._workers if worker.failed.is_set()), None)
        if failed is not None:
            self._handle_worker_failure(failed.error or f"{failed.name} failed")
            return
        if self.state == "starting" and all(worker.ready.is_set() for worker in self._workers):
            self._set_state(
                "running",
                "Routing to two outputs; independent clocks are not sample-synchronized.",
            )
            return
        exited = next(
            (
                worker
                for worker in self._workers
                if not worker.thread.is_alive()
                and not worker.stop_event.is_set()
                and not worker.ready.is_set()
            ),
            None,
        )
        if exited is not None:
            self._handle_worker_failure(f"{exited.name} exited unexpectedly")

    def _handle_worker_failure(self, message: str) -> None:
        self._set_state("stopping")
        self._events.put(("error", message))
        while not self._stop_workers():
            time.sleep(0.2)
        self._set_state("stopped")

    def _stop_workers(self) -> bool:
        with self._state_lock:
            workers = list(self._workers)
            stop_event = self._route_stop_event
        if stop_event is not None:
            stop_event.set()
        for worker in workers:
            worker.start_gate.set()
        # Use one deadline for the whole route rather than a separate multi-
        # second wait for every stream.  A stuck native call is reported by
        # close() instead of being hidden by a long sequence of joins.
        deadline = time.monotonic() + 5.0
        for worker in workers:
            if worker.thread.is_alive():
                worker.thread.join(timeout=max(0.0, deadline - time.monotonic()))
        alive = [worker for worker in workers if worker.thread.is_alive()]
        with self._state_lock:
            if alive:
                self._workers = alive
                self._channels = []
                return False
            self._workers = []
            self._channels = []
            self._route_stop_event = None
        return True
