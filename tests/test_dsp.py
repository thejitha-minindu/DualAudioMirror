from __future__ import annotations

import math
import struct
import unittest
from array import array

from dual_audio_mirror.dsp import (
    AdaptiveStereoResampler,
    StreamingStereoResampler,
    apply_stereo_fade,
    apply_stereo_pcm,
    canonicalize_s16le,
    stereo_to_s16le,
)


def pcm(frames):
    values = []
    for frame in frames:
        values.extend(frame)
    return struct.pack("<" + "h" * len(values), *values)


def samples(data):
    result = array("h")
    result.frombytes(data)
    return list(result)


class DspTests(unittest.TestCase):
    def test_canonicalize_mono_stereo_and_multichannel(self):
        self.assertEqual(samples(canonicalize_s16le(pcm([(100,), (-100,)]), 2, 1)), [100, 100, -100, -100])
        self.assertEqual(samples(canonicalize_s16le(pcm([(1, 2), (3, 4)]), 2, 2)), [1, 2, 3, 4])
        self.assertEqual(
            samples(canonicalize_s16le(pcm([(1, 2, 99), (3, 4, 99)]), 2, 3)),
            [1, 2, 3, 4],
        )
        with self.assertRaises(ValueError):
            canonicalize_s16le(b"\x00", 1, 2)

    def test_same_rate_resampler_preserves_sequence_with_one_frame_lookahead(self):
        source = [(index, index * 10) for index in range(12)]
        resampler = StreamingStereoResampler(48000, 48000)
        output = bytearray()
        for start in range(0, len(source), 3):
            output.extend(resampler.push(pcm(source[start : start + 3])))
        self.assertEqual(samples(bytes(output)), [value for frame in source[:-1] for value in frame])

    def test_downsample_uses_nominal_rate_ratio(self):
        source = [(index, -index) for index in range(10)]
        resampler = StreamingStereoResampler(48000, 24000)
        output = bytearray()
        for start in range(0, len(source), 2):
            output.extend(resampler.push(pcm(source[start : start + 2])))
        # The final input sample is retained for the next interpolation step.
        self.assertEqual(samples(bytes(output)), [value for index in (0, 2, 4, 6, 8) for value in source[index]])

    def test_upsample_interpolates_across_blocks(self):
        resampler = StreamingStereoResampler(24000, 48000)
        output = bytearray()
        output.extend(resampler.push(pcm([(0, 0), (100, 100)])))
        output.extend(resampler.push(pcm([(200, 200), (300, 300)])))
        values = samples(bytes(output))
        self.assertEqual(values[:12], [0, 0, 50, 50, 100, 100, 150, 150, 200, 200, 250, 250])

    def test_channel_conversion_gain_and_extra_channels(self):
        frames = [(1000, 3000), (-1000, 1000)]
        mono = samples(stereo_to_s16le(frames, 1, 0.5))
        self.assertEqual(mono, [1000, 0])
        wide = samples(stereo_to_s16le(frames, 4, 1.0))
        self.assertEqual(wide, [1000, 3000, 0, 0, -1000, 1000, 0, 0])
        muted = samples(stereo_to_s16le(frames, 2, 0.0))
        self.assertEqual(muted, [0, 0, 0, 0])

    def test_canonicalize_stereo_passthrough_and_mono_fast_path(self):
        stereo_in = pcm([(123, -456), (789, -1011)])
        stereo_out = canonicalize_s16le(stereo_in, 2, 2)
        self.assertIs(stereo_out, stereo_in)
        mono_in = pcm([(500,), (-1200,), (0,)])
        self.assertEqual(
            samples(canonicalize_s16le(mono_in, 3, 1)),
            [500, 500, -1200, -1200, 0, 0],
        )

    def test_apply_stereo_pcm_gain_mute_channels_and_tone_saturation(self):
        raw = pcm([(1000, 3000), (30000, -30000)])
        self.assertEqual(samples(apply_stereo_pcm(raw, 2, 2, 1.0)), [1000, 3000, 30000, -30000])
        self.assertEqual(samples(apply_stereo_pcm(raw, 2, 2, 0.0)), [0, 0, 0, 0])
        mono = samples(apply_stereo_pcm(raw, 2, 1, 0.5))
        self.assertEqual(mono, [1000, 0])
        wide = samples(apply_stereo_pcm(raw, 2, 4, 1.0))
        self.assertEqual(wide, [1000, 3000, 0, 0, 30000, -30000, 0, 0])
        tone = pcm([(10000, 10000), (10000, -10000)])
        mixed = samples(apply_stereo_pcm(raw, 2, 2, 1.0, tone_pcm=tone))
        self.assertEqual(mixed, [11000, 13000, 32767, -32768])

    def test_apply_stereo_fade_ramps_edges_without_touching_middle(self):
        block = pcm([(10000, -10000)] * 20)
        faded_in = samples(apply_stereo_fade(block, fade_in=True, fade_frames=5))
        self.assertEqual(faded_in[:2], [0, 0])
        self.assertLess(abs(faded_in[2]), abs(faded_in[4]))
        self.assertEqual(faded_in[10:], [10000, -10000] * 15)
        faded_out = samples(apply_stereo_fade(block, fade_in=False, fade_frames=5))
        self.assertEqual(faded_out[:30], [10000, -10000] * 15)
        self.assertEqual(faded_out[-2:], [0, 0])

    def test_adaptive_resampler_passthrough_scaling_and_continuity(self):
        block = pcm([(i * 10, -i * 10) for i in range(1024)])
        resampler = AdaptiveStereoResampler(48000, 48000)
        self.assertIs(resampler.push(block), block)

        # Scaling down produces fewer frames; scaling up produces more frames.
        resampler.reset()
        resampler.set_rate_scale(0.9975)
        down_total = sum(len(resampler.push(block)) // 4 for _ in range(20))
        self.assertLess(down_total, 20 * 1024)

        resampler.reset()
        resampler.set_rate_scale(1.0025)
        up_total = sum(len(resampler.push(block)) // 4 for _ in range(20))
        self.assertGreater(up_total, 20 * 1024)

        # Smooth sine-wave continuity across live scale transitions (1.0 -> 0.998 -> 1.002 -> 1.0).
        resampler = AdaptiveStereoResampler(48000, 48000)
        freq = 440.0
        phase = 0.0
        step = math.tau * freq / 48000.0
        max_step = math.tau * freq / 48000.0 * 12000.0
        out_samples = []
        scales = [1.0, 1.0, 0.998, 0.998, 0.999, 1.001, 1.002, 1.0]
        for scale in scales:
            frames = []
            for _ in range(1024):
                v = int(round(math.sin(phase) * 12000.0))
                frames.append((v, v))
                phase += step
            resampler.set_rate_scale(scale)
            chunk = samples(resampler.push(pcm(frames)))
            out_samples.extend(chunk[::2])
        # Verify no sharp click/discontinuity between adjacent output samples.
        max_diff = max(abs(out_samples[i] - out_samples[i - 1]) for i in range(1, len(out_samples)))
        self.assertLess(max_diff, max_step * 2.5, f"unexpected discontinuity: {max_diff}")


if __name__ == "__main__":
    unittest.main()
