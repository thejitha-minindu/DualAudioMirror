#!/usr/bin/env python3
"""Generate assets/icon.png and assets/icon.ico using only the Python stdlib.

Design: rounded deep slate-teal square (#0F2937) with a crisp white speaker
and split dual-wave motif in cyan (#38BDF8) and emerald (#34D399).
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"

BG_COLOR = (0x0F, 0x29, 0x37)       # deep slate-teal
BG_HIGHLIGHT = (0x17, 0x3B, 0x4E)   # subtle top gradient sheen
BORDER_COLOR = (0x26, 0x54, 0x6B)   # subtle rim
SPEAKER_COLOR = (0xF8, 0xFA, 0xFC)  # crisp off-white
WAVE_TOP = (0x38, 0xBD, 0xF8)       # cyan (Output 1)
WAVE_BOTTOM = (0x34, 0xD3, 0x99)    # emerald (Output 2)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 1.0 if x >= edge1 else 0.0
    t = _clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def _blend(
    dst: tuple[float, float, float, float],
    src: tuple[int, int, int],
    alpha: float,
) -> tuple[float, float, float, float]:
    a = _clamp01(alpha)
    if a <= 0.0:
        return dst
    dr, dg, db, da = dst
    sr, sg, sb = src
    out_a = a + da * (1.0 - a)
    if out_a <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    out_r = (sr * a + dr * da * (1.0 - a)) / out_a
    out_g = (sg * a + dg * da * (1.0 - a)) / out_a
    out_b = (sb * a + db * da * (1.0 - a)) / out_a
    return (out_r, out_g, out_b, out_a)


def _rounded_rect_sdf(x: float, y: float, half_w: float, half_h: float, r: float) -> float:
    qx = abs(x) - (half_w - r)
    qy = abs(y) - (half_h - r)
    ox = max(qx, 0.0)
    oy = max(qy, 0.0)
    return math.hypot(ox, oy) + min(max(qx, qy), 0.0) - r


def _segment_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    abx = bx - ax
    aby = by - ay
    denom = abx * abx + aby * aby
    if denom <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = _clamp01(((px - ax) * abx + (py - ay) * aby) / denom)
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby))


def _arc_coverage(
    px: float,
    py: float,
    cx: float,
    cy: float,
    radius: float,
    half_thick: float,
    angle_min_deg: float,
    angle_max_deg: float,
    aa: float,
) -> float:
    dx = px - cx
    dy = py - cy
    dist = math.hypot(dx, dy)
    ang = math.degrees(math.atan2(dy, dx))
    if ang < angle_min_deg or ang > angle_max_deg:
        # Distance to arc endpoints for rounded caps.
        a1 = math.radians(angle_min_deg)
        a2 = math.radians(angle_max_deg)
        d1 = math.hypot(px - (cx + radius * math.cos(a1)), py - (cy + radius * math.sin(a1)))
        d2 = math.hypot(px - (cx + radius * math.cos(a2)), py - (cy + radius * math.sin(a2)))
        sdf = min(d1, d2) - half_thick
    else:
        sdf = abs(dist - radius) - half_thick
    return 1.0 - _smoothstep(-aa, aa, sdf)


def _sample_pixel(u: float, v: float, aa: float) -> tuple[int, int, int, int]:
    """Render normalized coordinate (u, v) in [0, 1]^2 to RGBA."""
    # Center coordinates in [-1, 1]
    x = u * 2.0 - 1.0
    y = v * 2.0 - 1.0

    # Background rounded square
    bg_sdf = _rounded_rect_sdf(x, y, 0.92, 0.92, 0.34)
    bg_alpha = 1.0 - _smoothstep(-aa, aa, bg_sdf)
    if bg_alpha <= 0.0:
        return (0, 0, 0, 0)

    grad = _clamp01(1.0 - v)
    br = BG_COLOR[0] * (1.0 - grad * 0.6) + BG_HIGHLIGHT[0] * (grad * 0.6)
    bg = BG_COLOR[1] * (1.0 - grad * 0.6) + BG_HIGHLIGHT[1] * (grad * 0.6)
    bb = BG_COLOR[2] * (1.0 - grad * 0.6) + BG_HIGHLIGHT[2] * (grad * 0.6)
    col: tuple[float, float, float, float] = (br, bg, bb, bg_alpha)

    # Subtle inner border highlight
    rim = 1.0 - _smoothstep(-aa, aa, abs(bg_sdf + 0.028) - 0.018)
    col = _blend(col, BORDER_COLOR, rim * 0.75 * bg_alpha)

    # Crisp speaker body: rectangular box + flaring cone on left-center
    box_sdf = _rounded_rect_sdf(x + 0.50, y, 0.14, 0.21, 0.04)
    box_cov = 1.0 - _smoothstep(-aa, aa, box_sdf)

    # Cone trapezoid from x=-0.42..x=-0.13, widening from |y|<=0.20 to |y|<=0.44
    cone_cov = 0.0
    if -0.46 <= x <= -0.10:
        t = _clamp01((x + 0.42) / 0.29)
        half_h = 0.20 + 0.24 * t
        d_left = -0.42 - x
        d_right = x - (-0.13)
        d_vert = abs(y) - half_h
        cone_sdf = max(d_left, d_right, d_vert)
        # Slightly round outer edge of cone
        cone_cov = 1.0 - _smoothstep(-aa, aa, cone_sdf - 0.02)

    speaker_cov = max(box_cov, cone_cov)
    col = _blend(col, SPEAKER_COLOR, speaker_cov)

    # Split dual audio waves radiating from (-0.10, 0)
    # Upper channel: cyan (#38BDF8), angled upward (+12°..+55°? Remember +y is down!)
    # In image coords (+y down), upper waves have negative angles (-60°..-10°),
    # lower waves have positive angles (+10°..+60°).
    cx, cy = -0.08, 0.0
    wave_top_inner = _arc_coverage(x, y, cx, cy, 0.30, 0.055, -56.0, -14.0, aa)
    wave_top_outer = _arc_coverage(x, y, cx, cy, 0.54, 0.055, -58.0, -12.0, aa)
    wave_bot_inner = _arc_coverage(x, y, cx, cy, 0.30, 0.055, 14.0, 56.0, aa)
    wave_bot_outer = _arc_coverage(x, y, cx, cy, 0.54, 0.055, 12.0, 58.0, aa)

    col = _blend(col, WAVE_TOP, max(wave_top_inner, wave_top_outer))
    col = _blend(col, WAVE_BOTTOM, max(wave_bot_inner, wave_bot_outer))

    # Small center divider dot connecting the split visually
    dot_d = math.hypot(x - 0.16, y) - 0.068
    dot_cov = 1.0 - _smoothstep(-aa, aa, dot_d)
    col = _blend(col, SPEAKER_COLOR, dot_cov * 0.92)

    # Subtle outer wave end dots for visual crispness at small sizes (16x16 / 32x32)
    r, g, b, a = col
    return (
        max(0, min(255, int(round(r)))),
        max(0, min(255, int(round(g)))),
        max(0, min(255, int(round(b)))),
        max(0, min(255, int(round(a * 255.0)))),
    )


def render_rgba(size: int) -> bytes:
    """Render a square RGBA image at the given pixel size."""
    aa = max(0.015, 1.5 / size)
    sub_samples = 2 if size <= 64 else 1
    rows = bytearray()
    for py in range(size):
        rows.append(0)  # PNG filter type 0 (None)
        for px in range(size):
            if sub_samples == 1:
                r, g, b, a = _sample_pixel((px + 0.5) / size, (py + 0.5) / size, aa)
            else:
                acc_r = acc_g = acc_b = acc_a = 0.0
                count = sub_samples * sub_samples
                for sy in range(sub_samples):
                    for sx in range(sub_samples):
                        u = (px + (sx + 0.5) / sub_samples) / size
                        v = (py + (sy + 0.5) / sub_samples) / size
                        sr, sg, sb, sa = _sample_pixel(u, v, aa)
                        acc_r += sr * sa
                        acc_g += sg * sa
                        acc_b += sb * sa
                        acc_a += sa
                if acc_a > 0.0:
                    r = int(round(acc_r / acc_a))
                    g = int(round(acc_g / acc_a))
                    b = int(round(acc_b / acc_a))
                    a = int(round(acc_a / count))
                else:
                    r = g = b = a = 0
            rows.extend((r, g, b, a))
    return bytes(rows)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def encode_png(size: int, scanlines: bytes) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    idat = zlib.compress(scanlines, level=9)
    return sig + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def encode_ico(png_by_size: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(png_by_size))
    offset = 6 + 16 * len(png_by_size)
    entries = bytearray()
    payload = bytearray()
    for size, data in png_by_size:
        dim = 0 if size >= 256 else size
        entries.extend(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        )
        payload.extend(data)
        offset += len(data)
    return header + bytes(entries) + bytes(payload)


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    sizes = [16, 32, 48, 256]
    png_frames: list[tuple[int, bytes]] = []
    for size in sizes:
        png_bytes = encode_png(size, render_rgba(size))
        png_frames.append((size, png_bytes))
        if size == 256:
            png_path = ASSETS_DIR / "icon.png"
            png_path.write_bytes(png_bytes)
            print(f"Wrote {png_path} ({len(png_bytes)} bytes)")
    ico_bytes = encode_ico(png_frames)
    ico_path = ASSETS_DIR / "icon.ico"
    ico_path.write_bytes(ico_bytes)
    print(f"Wrote {ico_path} ({len(ico_bytes)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
