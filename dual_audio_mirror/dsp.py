from __future__ import annotations

import math
import sys
import warnings
from array import array
from collections import deque
from typing import Any, Deque, Iterable, List, Optional, Sequence, Tuple

if sys.byteorder == "little":
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            import audioop as _audioop
        except ImportError:
            _audioop = None  # type: ignore[assignment]
else:
    _audioop = None  # type: ignore[assignment]


Int16Frame = Tuple[int, int]


def _decode_s16le(data: bytes) -> array:
    samples = array("h")
    samples.frombytes(data)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def _encode_s16le(samples: Iterable[int]) -> bytes:
    result = array("h", samples)
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


def _clamp_s16(value: float) -> int:
    return max(-32768, min(32767, int(round(value))))


def canonicalize_s16le(data: bytes, frame_count: int, source_channels: int) -> bytes:
    """Convert interleaved PCM to a stereo signed-16-bit little-endian block.

    Mono is duplicated to left/right.  For a multichannel endpoint the first
    two channels are used; this application deliberately does not pretend to
    be a surround-aware downmixer.
    """

    if frame_count < 0 or source_channels < 1:
        raise ValueError("Invalid PCM frame count or channel count")
    expected = frame_count * source_channels * 2
    if len(data) != expected:
        raise ValueError(f"PCM block has {len(data)} bytes; expected {expected}")
    if frame_count == 0:
        return b""
    if source_channels == 2:
        return data if isinstance(data, bytes) else bytes(data)
    if source_channels == 1 and _audioop is not None:
        return _audioop.tostereo(data, 2, 1.0, 1.0)

    samples = _decode_s16le(data)
    output = array("h")
    for frame in range(frame_count):
        base = frame * source_channels
        if source_channels == 1:
            left = right = samples[base]
        else:
            left, right = samples[base], samples[base + 1]
        output.extend((left, right))
    return _encode_s16le(output)


def stereo_to_s16le(
    frames: Sequence[Int16Frame], target_channels: int, gain: float = 1.0
) -> bytes:
    """Channel-convert stereo frames and apply independent output gain.

    Mono outputs receive the average of left and right.  Stereo and wider
    outputs receive left/right on channels 0/1; additional channels are left
    silent because no channel mask is available from PyAudioWPatch.
    """

    if target_channels < 1:
        raise ValueError("target_channels must be positive")
    gain = max(0.0, min(1.0, float(gain)))
    output = array("h")
    for left, right in frames:
        if target_channels == 1:
            values = ((left + right) / 2.0,)
        else:
            values = (left, right) + (0,) * (target_channels - 2)
        output.extend(_clamp_s16(value * gain) for value in values)
    return _encode_s16le(output)


class StreamingStereoResampler:
    """A small streaming linear resampler for interleaved stereo PCM.

    The input and output rates are nominal rates.  It does not claim to lock
    two independent device clocks; OutputChannel bounds its jitter buffer and
    inserts/drops audio when the clocks or scheduler cannot keep up.
    """

    def __init__(self, input_rate: int, output_rate: int) -> None:
        if input_rate < 1 or output_rate < 1:
            raise ValueError("Sample rates must be positive")
        self.input_rate = int(input_rate)
        self.output_rate = int(output_rate)
        self.ratio = self.input_rate / self.output_rate
        self._buffer: Deque[Int16Frame] = deque()
        self._position = 0.0

    def reset(self) -> None:
        self._buffer.clear()
        self._position = 0.0

    @property
    def buffered_frames(self) -> int:
        return len(self._buffer)

    def push(self, stereo_pcm: bytes) -> bytes:
        if len(stereo_pcm) % 4:
            raise ValueError("Stereo PCM must contain complete 16-bit frames")
        samples = _decode_s16le(stereo_pcm)
        self._buffer.extend(
            (samples[index], samples[index + 1])
            for index in range(0, len(samples), 2)
        )

        output = array("h")
        # Keep one sample for the next interpolation step.  position is
        # relative to buffer[0], and is normalized before each output frame.
        while len(self._buffer) >= 2:
            while self._position >= 1.0 and len(self._buffer) > 1:
                self._buffer.popleft()
                self._position -= 1.0
            if len(self._buffer) < 2:
                break
            if self._position < 0.0:  # only possible after floating-point drift
                self._position = 0.0
            fraction = self._position
            first, second = self._buffer[0], self._buffer[1]
            left = _clamp_s16(first[0] + (second[0] - first[0]) * fraction)
            right = _clamp_s16(first[1] + (second[1] - first[1]) * fraction)
            output.extend((left, right))
            self._position += self.ratio

        return _encode_s16le(output)


def sine_sample(phase: float, amplitude: float = 0.18) -> int:
    return _clamp_s16(math.sin(phase) * 32767.0 * amplitude)


def apply_stereo_fade(
    pcm_bytes: bytes, fade_in: bool, fade_frames: int = 96
) -> bytes:
    """Apply a short linear fade-in or fade-out ramp to interleaved stereo PCM."""

    total_frames = len(pcm_bytes) // 4
    if total_frames <= 0 or fade_frames <= 0:
        return pcm_bytes
    count = min(fade_frames, total_frames)
    if count <= 1:
        return pcm_bytes

    if fade_in:
        prefix = _decode_s16le(pcm_bytes[: count * 4])
        denom = float(count)
        for index in range(count):
            scale = index / denom
            prefix[index * 2] = _clamp_s16(prefix[index * 2] * scale)
            prefix[index * 2 + 1] = _clamp_s16(prefix[index * 2 + 1] * scale)
        return _encode_s16le(prefix) + pcm_bytes[count * 4 :]

    start_byte = (total_frames - count) * 4
    suffix = _decode_s16le(pcm_bytes[start_byte:])
    denom = float(count)
    for index in range(count):
        scale = (count - 1 - index) / denom
        suffix[index * 2] = _clamp_s16(suffix[index * 2] * scale)
        suffix[index * 2 + 1] = _clamp_s16(suffix[index * 2 + 1] * scale)
    return pcm_bytes[:start_byte] + _encode_s16le(suffix)


def apply_stereo_pcm(
    raw: bytes,
    frame_count: int,
    target_channels: int,
    gain: float = 1.0,
    tone_pcm: Optional[bytes] = None,
) -> bytes:
    """Pad, mix optional tone, apply gain, and convert stereo PCM to target_channels."""

    if target_channels < 1:
        raise ValueError("target_channels must be positive")
    if frame_count < 0:
        raise ValueError("frame_count must be non-negative")
    if frame_count == 0:
        return b""

    clamped_gain = max(0.0, min(1.0, float(gain)))
    if clamped_gain <= 0.0 or (not raw and not tone_pcm):
        return b"\x00" * (frame_count * target_channels * 2)

    expected_stereo_bytes = frame_count * 4
    if len(raw) == expected_stereo_bytes:
        stereo = raw if isinstance(raw, bytes) else bytes(raw)
    elif len(raw) > expected_stereo_bytes:
        stereo = raw[:expected_stereo_bytes]
    elif raw:
        stereo = raw + b"\x00" * (expected_stereo_bytes - len(raw))
    else:
        stereo = b"\x00" * expected_stereo_bytes

    if tone_pcm is not None:
        if len(tone_pcm) != expected_stereo_bytes:
            raise ValueError(
                f"tone_pcm has {len(tone_pcm)} bytes; expected {expected_stereo_bytes}"
            )
        if _audioop is not None:
            stereo = _audioop.add(stereo, tone_pcm, 2)
        else:
            a = _decode_s16le(stereo)
            b = _decode_s16le(tone_pcm)
            mixed = array("h", (_clamp_s16(x + y) for x, y in zip(a, b)))
            stereo = _encode_s16le(mixed)

    if clamped_gain < 0.9999:
        if _audioop is not None:
            stereo = _audioop.mul(stereo, 2, clamped_gain)
        else:
            samples = _decode_s16le(stereo)
            scaled = array("h", (_clamp_s16(s * clamped_gain) for s in samples))
            stereo = _encode_s16le(scaled)

    if target_channels == 2:
        return stereo
    if target_channels == 1:
        if _audioop is not None:
            return _audioop.tomono(stereo, 2, 0.5, 0.5)
        samples = _decode_s16le(stereo)
        mono = array(
            "h",
            (
                _clamp_s16((samples[i] + samples[i + 1]) / 2.0)
                for i in range(0, len(samples), 2)
            ),
        )
        return _encode_s16le(mono)

    samples = _decode_s16le(stereo)
    extra = (0,) * (target_channels - 2)
    output = array("h")
    for i in range(0, len(samples), 2):
        output.extend((samples[i], samples[i + 1]))
        output.extend(extra)
    return _encode_s16le(output)


class AdaptiveStereoResampler:
    """Stereo s16le resampler with zero-copy 1:1 passthrough and live rate scaling.

    Uses CPython's C-backed ``audioop.ratecv`` when available on little-endian
    hosts, falling back to ``StreamingStereoResampler`` otherwise.
    """

    def __init__(self, input_rate: int, output_rate: int) -> None:
        if input_rate < 1 or output_rate < 1:
            raise ValueError("Sample rates must be positive")
        self.input_rate = int(input_rate)
        self.output_rate = int(output_rate)
        self._scale = 1.0
        self._ratecv_state: Any = None
        self._prev_out_rate: Optional[int] = None
        self._last_frame: Optional[bytes] = None
        self._fallback: Optional[StreamingStereoResampler] = None

    def set_rate_scale(self, scale: float) -> None:
        clamped = max(0.995, min(1.005, float(scale)))
        self._scale = clamped

    def reset(self) -> None:
        self._ratecv_state = None
        self._prev_out_rate = None
        self._last_frame = None
        if self._fallback is not None:
            self._fallback.reset()

    def _effective_output_rate(self) -> int:
        return max(1, int(round(self.output_rate * self._scale)))

    def push(self, stereo_pcm: bytes) -> bytes:
        if len(stereo_pcm) % 4:
            raise ValueError("Stereo PCM must contain complete 16-bit frames")
        if not stereo_pcm:
            return b""

        effective_out_rate = self._effective_output_rate()
        last_frame = stereo_pcm[-4:]

        if effective_out_rate == self.input_rate:
            self._ratecv_state = None
            self._prev_out_rate = effective_out_rate
            if self._fallback is not None:
                self._fallback.reset()
            self._last_frame = last_frame
            return stereo_pcm if isinstance(stereo_pcm, bytes) else bytes(stereo_pcm)

        if _audioop is not None:
            state = self._ratecv_state
            if (
                state is not None
                and self._prev_out_rate is not None
                and self._prev_out_rate != effective_out_rate
            ):
                d, prevsamples = state
                d_new = max(
                    -self.input_rate,
                    min(
                        effective_out_rate - 1,
                        int(round(d * effective_out_rate / self._prev_out_rate)),
                    ),
                )
                state = (d_new, prevsamples)
            try:
                converted, self._ratecv_state = _audioop.ratecv(
                    stereo_pcm, 2, 2, self.input_rate, effective_out_rate, state
                )
            except _audioop.error:
                converted, self._ratecv_state = _audioop.ratecv(
                    stereo_pcm, 2, 2, self.input_rate, effective_out_rate, None
                )
            self._prev_out_rate = effective_out_rate
            self._last_frame = last_frame
            return converted

        if self._fallback is None:
            self._fallback = StreamingStereoResampler(self.input_rate, effective_out_rate)
        self._fallback.output_rate = effective_out_rate
        self._fallback.ratio = self.input_rate / effective_out_rate
        self._prev_out_rate = effective_out_rate
        self._last_frame = last_frame
        return self._fallback.push(stereo_pcm)
