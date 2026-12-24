#!/usr/bin/env python3
"""Render "The Wisp Open" golf card entry (1024x1024 RGB PNG).

Pure Python 3 standard library only: custom 2x-supersampled vector rasterizer,
built-in smooth stroke font, and zlib/struct PNG encoder.
"""

from __future__ import annotations

import math
import os
import struct
import zlib
from typing import Callable, Iterable, Sequence

# ---------------------------------------------------------------------------
# Output configuration & verified round data
# ---------------------------------------------------------------------------

OUT_W = 1024
OUT_H = 1024
SCALE = 2
W = OUT_W * SCALE
H = OUT_H * SCALE

GOLFER_NAME = "seviragrup45"
HOLES: list[tuple[int, str, int]] = [
    (1, "Sum", 95),
    (2, "Fizz", 187),
    (3, "Letters", 177),
    (4, "Look and Say", 183),
    (5, "Roman", 341),
    (6, "Spiral", 380),
    (7, "Life", 369),
    (8, "Factors", 239),
    (9, "Maze", 501),
    (10, "Calc", 413),
]
TOTAL_BYTES = sum(b for _, _, b in HOLES)
PAR_BYTES = 3540
UNDER_PAR = PAR_BYTES - TOTAL_BYTES
HOLES_SOLVED = len(HOLES)

assert TOTAL_BYTES == 2885, f"Expected 2885 total bytes, got {TOTAL_BYTES}"
assert UNDER_PAR == 655, f"Expected 655 under par, got {UNDER_PAR}"

# ---------------------------------------------------------------------------
# Palette: deep green, cream, gold, coral-red accent only
# ---------------------------------------------------------------------------

GREEN_DARK = (11, 41, 29)
GREEN_BASE = (15, 56, 40)
GREEN_STRIPE = (21, 70, 51)
GREEN_MID = (18, 64, 46)
GREEN_CARD = (16, 58, 41)
GREEN_INK = (15, 54, 38)
GREEN_INK_SOFT = (46, 92, 72)
GREEN_HILL_FAR = (11, 44, 31)
GREEN_HILL_NEAR = (20, 72, 52)
GREEN_PUTTING = (27, 88, 64)
GREEN_CUP_RIM = (12, 38, 28)
GREEN_CUP_DARK = (5, 19, 14)

CREAM = (251, 245, 230)
CREAM_SOFT = (241, 232, 211)
CREAM_SHADOW = (224, 212, 184)
CREAM_WHITE = (253, 250, 242)
BALL_SHADE = (209, 200, 181)

GOLD = (200, 156, 58)
GOLD_BRIGHT = (226, 188, 92)
GOLD_MUTED = (188, 169, 128)
GOLD_HAIRLINE = (212, 198, 164)

CORAL = (218, 78, 56)
CORAL_DARK = (170, 52, 36)
CORAL_PILL = (206, 68, 49)
CORAL_BRIGHT = (238, 116, 94)

SHADOW_COLOR = (5, 20, 14)

# ---------------------------------------------------------------------------
# Fast 2x-supersampled rasterizer
# ---------------------------------------------------------------------------

Color = tuple[int, int, int]
Point = tuple[float, float]


class Canvas:
    """RGB bytearray canvas with span-based antialiased primitives."""

    def __init__(self, width: int, height: int, bg: Color) -> None:
        self.w = width
        self.h = height
        self.buf = bytearray(bytes(bg) * (width * height))

    def _span(self, y: int, x0: float, x1: float, color: Color, alpha: float = 1.0) -> None:
        if y < 0 or y >= self.h or alpha <= 0.0:
            return
        if x1 <= x0:
            return
        if x0 < 0.0:
            x0 = 0.0
        if x1 > self.w:
            x1 = float(self.w)
        if x1 <= x0:
            return

        buf = self.buf
        row_off = y * self.w * 3
        cr, cg, cb = color

        ix0 = int(x0)
        ix1 = int(math.ceil(x1))
        if ix1 > self.w:
            ix1 = self.w

        # Fractional coverage on leftmost / rightmost pixels
        left_cov = (min(ix0 + 1, x1) - x0) * alpha
        if left_cov > 0.0 and ix0 < self.w:
            idx = row_off + ix0 * 3
            inv = 1.0 - left_cov
            buf[idx] = int(buf[idx] * inv + cr * left_cov + 0.5)
            buf[idx + 1] = int(buf[idx + 1] * inv + cg * left_cov + 0.5)
            buf[idx + 2] = int(buf[idx + 2] * inv + cb * left_cov + 0.5)

        mid_start = ix0 + 1
        mid_end = ix1 - 1
        if mid_end > mid_start:
            if alpha >= 0.999:
                count = mid_end - mid_start
                buf[row_off + mid_start * 3 : row_off + mid_end * 3] = bytes((cr, cg, cb)) * count
            else:
                inv = 1.0 - alpha
                r_add = cr * alpha + 0.5
                g_add = cg * alpha + 0.5
                b_add = cb * alpha + 0.5
                start = row_off + mid_start * 3
                end = row_off + mid_end * 3
                for i in range(start, end, 3):
                    buf[i] = int(buf[i] * inv + r_add)
                    buf[i + 1] = int(buf[i + 1] * inv + g_add)
                    buf[i + 2] = int(buf[i + 2] * inv + b_add)

        if ix1 - 1 > ix0:
            rx = ix1 - 1
            right_cov = (x1 - rx) * alpha
            if right_cov > 0.0 and rx < self.w:
                idx = row_off + rx * 3
                inv = 1.0 - right_cov
                buf[idx] = int(buf[idx] * inv + cr * right_cov + 0.5)
                buf[idx + 1] = int(buf[idx + 1] * inv + cg * right_cov + 0.5)
                buf[idx + 2] = int(buf[idx + 2] * inv + cb * right_cov + 0.5)

    def fill_rect(self, x: float, y: float, w: float, h: float, color: Color, alpha: float = 1.0) -> None:
        x0, x1 = x * SCALE, (x + w) * SCALE
        y0 = max(0, int(y * SCALE))
        y1 = min(self.h, int(math.ceil((y + h) * SCALE)))
        for py in range(y0, y1):
            # Vertical fractional coverage on top/bottom edges
            top_c = min(1.0, py + 1 - y * SCALE)
            bot_c = min(1.0, (y + h) * SCALE - py)
            cov = min(top_c, bot_c)
            if cov > 0.0:
                self._span(py, x0, x1, color, alpha * cov)

    def fill_rounded_rect(
        self, x: float, y: float, w: float, h: float, r: float, color: Color, alpha: float = 1.0
    ) -> None:
        sx, sy = x * SCALE, y * SCALE
        sw, sh = w * SCALE, h * SCALE
        sr = min(r * SCALE, sw * 0.5, sh * 0.5)
        y0 = max(0, int(math.floor(sy)))
        y1 = min(self.h, int(math.ceil(sy + sh)))
        r2 = sr * sr
        for py in range(y0, y1):
            yc = py + 0.5
            if yc < sy or yc > sy + sh:
                # Edge partial coverage
                if yc < sy and sy - yc < 0.5:
                    yc = sy
                elif yc > sy + sh and yc - (sy + sh) < 0.5:
                    yc = sy + sh
                else:
                    continue
            if yc < sy + sr:
                dy = (sy + sr) - yc
                dx = math.sqrt(max(0.0, r2 - dy * dy))
                lx = sx + sr - dx
                rx = sx + sw - sr + dx
            elif yc > sy + sh - sr:
                dy = yc - (sy + sh - sr)
                dx = math.sqrt(max(0.0, r2 - dy * dy))
                lx = sx + sr - dx
                rx = sx + sw - sr + dx
            else:
                lx = sx
                rx = sx + sw
            self._span(py, lx, rx, color, alpha)

    def stroke_rounded_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        r: float,
        thickness: float,
        color: Color,
        alpha: float = 1.0,
    ) -> None:
        sx, sy = x * SCALE, y * SCALE
        sw, sh = w * SCALE, h * SCALE
        st = thickness * SCALE
        sr = min(r * SCALE, sw * 0.5, sh * 0.5)
        isx, isy = sx + st, sy + st
        isw, ish = sw - 2.0 * st, sh - 2.0 * st
        isr = max(0.0, sr - st)
        y0 = max(0, int(math.floor(sy)))
        y1 = min(self.h, int(math.ceil(sy + sh)))
        r2 = sr * sr
        ir2 = isr * isr

        for py in range(y0, y1):
            yc = py + 0.5
            if yc < sy or yc > sy + sh:
                continue
            if yc < sy + sr:
                dy = (sy + sr) - yc
                dx = math.sqrt(max(0.0, r2 - dy * dy))
                olx, orx = sx + sr - dx, sx + sw - sr + dx
            elif yc > sy + sh - sr:
                dy = yc - (sy + sh - sr)
                dx = math.sqrt(max(0.0, r2 - dy * dy))
                olx, orx = sx + sr - dx, sx + sw - sr + dx
            else:
                olx, orx = sx, sx + sw

            if yc <= isy or yc >= isy + ish or isw <= 0.0:
                self._span(py, olx, orx, color, alpha)
            else:
                if yc < isy + isr:
                    dy = (isy + isr) - yc
                    dx = math.sqrt(max(0.0, ir2 - dy * dy))
                    ilx, irx = isx + isr - dx, isx + isw - isr + dx
                elif yc > isy + ish - isr:
                    dy = yc - (isy + ish - isr)
                    dx = math.sqrt(max(0.0, ir2 - dy * dy))
                    ilx, irx = isx + isr - dx, isx + isw - isr + dx
                else:
                    ilx, irx = isx, isx + isw
                self._span(py, olx, ilx, color, alpha)
                self._span(py, irx, orx, color, alpha)

    def fill_circle(self, cx: float, cy: float, r: float, color: Color, alpha: float = 1.0) -> None:
        self.fill_ellipse(cx, cy, r, r, color, alpha)

    def fill_ellipse(
        self, cx: float, cy: float, rx: float, ry: float, color: Color, alpha: float = 1.0
    ) -> None:
        scx, scy = cx * SCALE, cy * SCALE
        srx, sry = rx * SCALE, ry * SCALE
        if srx <= 0.0 or sry <= 0.0:
            return
        y0 = max(0, int(math.floor(scy - sry)))
        y1 = min(self.h, int(math.ceil(scy + sry)))
        inv_ry2 = 1.0 / (sry * sry)
        for py in range(y0, y1):
            dy = (py + 0.5) - scy
            t = 1.0 - dy * dy * inv_ry2
            if t <= 0.0:
                continue
            dx = srx * math.sqrt(t)
            self._span(py, scx - dx, scx + dx, color, alpha)

    def fill_polygon(self, points: Sequence[Point], color: Color, alpha: float = 1.0) -> None:
        if len(points) < 3:
            return
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h, int(math.ceil(max(ys))))
        n = len(pts)
        edges: list[tuple[float, float, float, float]] = []
        for i in range(n):
            x1, y1e = pts[i]
            x2, y2e = pts[(i + 1) % n]
            if y1e == y2e:
                continue
            if y1e > y2e:
                x1, y1e, x2, y2e = x2, y2e, x1, y1e
            edges.append((y1e, y2e, x1, (x2 - x1) / (y2e - y1e)))

        for py in range(y0, y1):
            yc = py + 0.5
            xs: list[float] = []
            for ey0, ey1, ex0, inv_m in edges:
                if ey0 <= yc < ey1:
                    xs.append(ex0 + (yc - ey0) * inv_m)
            if len(xs) >= 2:
                xs.sort()
                for k in range(0, len(xs) - 1, 2):
                    self._span(py, xs[k], xs[k + 1], color, alpha)

    def stroke_line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        width: float,
        color: Color,
        alpha: float = 1.0,
    ) -> None:
        """Draw a thick line segment with exact round caps using scanline capsule spans."""
        ax, ay = x0 * SCALE, y0 * SCALE
        bx, by = x1 * SCALE, y1 * SCALE
        r = width * 0.5 * SCALE
        if r <= 0.0:
            return

        dx = bx - ax
        dy = by - ay
        length = math.hypot(dx, dy)
        if length < 1e-6:
            self.fill_circle(x0, y0, width * 0.5, color, alpha)
            return

        # Rotated rectangle corners for capsule body
        nx = -dy / length * r
        ny = dx / length * r
        rect_pts = (
            (ax + nx, ay + ny),
            (bx + nx, by + ny),
            (bx - nx, by - ny),
            (ax - nx, ay - ny),
        )
        edges: list[tuple[float, float, float, float]] = []
        for i in range(4):
            ex0, ey0 = rect_pts[i]
            ex1, ey1 = rect_pts[(i + 1) & 3]
            if ey0 == ey1:
                continue
            if ey0 > ey1:
                ex0, ey0, ex1, ey1 = ex1, ey1, ex0, ey0
            edges.append((ey0, ey1, ex0, (ex1 - ex0) / (ey1 - ey0)))

        py0 = max(0, int(math.floor(min(ay, by) - r)))
        py1 = min(self.h, int(math.ceil(max(ay, by) + r)))
        r2 = r * r

        for py in range(py0, py1):
            yc = py + 0.5
            lx = 1e9
            rx = -1e9

            da = yc - ay
            if -r <= da <= r:
                ox = math.sqrt(max(0.0, r2 - da * da))
                if ax - ox < lx:
                    lx = ax - ox
                if ax + ox > rx:
                    rx = ax + ox

            db = yc - by
            if -r <= db <= r:
                ox = math.sqrt(max(0.0, r2 - db * db))
                if bx - ox < lx:
                    lx = bx - ox
                if bx + ox > rx:
                    rx = bx + ox

            for ey0, ey1, ex0, inv_m in edges:
                if ey0 <= yc <= ey1:
                    ix = ex0 + (yc - ey0) * inv_m
                    if ix < lx:
                        lx = ix
                    if ix > rx:
                        rx = ix

            if rx > lx:
                self._span(py, lx, rx, color, alpha)

    def stroke_polyline(
        self, points: Sequence[Point], width: float, color: Color, alpha: float = 1.0
    ) -> None:
        if len(points) == 1:
            self.fill_circle(points[0][0], points[0][1], width * 0.5, color, alpha)
            return
        for i in range(len(points) - 1):
            x0, y0 = points[i]
            x1, y1 = points[i + 1]
            self.stroke_line(x0, y0, x1, y1, width, color, alpha)

    def stroke_arc(
        self,
        cx: float,
        cy: float,
        r: float,
        start_deg: float,
        end_deg: float,
        width: float,
        color: Color,
        alpha: float = 1.0,
        steps: int = 32,
    ) -> None:
        pts: list[Point] = []
        for i in range(steps + 1):
            ang = math.radians(start_deg + (end_deg - start_deg) * (i / steps))
            pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
        self.stroke_polyline(pts, width, color, alpha)

    def downsample_rgb(self) -> bytes:
        """2x2 box-filter downsample from (2*OUT_W, 2*OUT_H) to (OUT_W, OUT_H)."""
        buf = self.buf
        row_bytes = self.w * 3
        out = bytearray(OUT_W * OUT_H * 3)
        oi = 0
        for y in range(OUT_H):
            r0 = (y * 2) * row_bytes
            r1 = r0 + row_bytes
            for x in range(OUT_W):
                c0 = r0 + x * 6
                c1 = r1 + x * 6
                out[oi] = (buf[c0] + buf[c0 + 3] + buf[c1] + buf[c1 + 3] + 2) >> 2
                out[oi + 1] = (buf[c0 + 1] + buf[c0 + 4] + buf[c1 + 1] + buf[c1 + 4] + 2) >> 2
                out[oi + 2] = (buf[c0 + 2] + buf[c0 + 5] + buf[c1 + 2] + buf[c1 + 5] + 2) >> 2
                oi += 3
        return bytes(out)


# ---------------------------------------------------------------------------
# PNG encoder (standard library struct + zlib only)
# ---------------------------------------------------------------------------


def encode_png_rgb(width: int, height: int, rgb: bytes) -> bytes:
    """Encode packed 8-bit RGB bytes into a valid PNG file."""
    stride = width * 3
    raw = bytearray((stride + 1) * height)
    pos = 0
    for y in range(height):
        raw[pos] = 0  # Filter type 0 (None)
        raw[pos + 1 : pos + 1 + stride] = rgb[y * stride : (y + 1) * stride]
        pos += stride + 1

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# Built-in smooth vector stroke font
# Coordinate system per glyph:
#   y = 0.0 is CAP top, y = 1.0 is BASELINE, y = 0.28 is lowercase x-height top,
#   descenders extend to y = 1.30.
# ---------------------------------------------------------------------------


def _arc(
    cx: float, cy: float, rx: float, ry: float, a0: float, a1: float, n: int = 12
) -> list[Point]:
    return [
        (
            cx + math.cos(math.radians(a0 + (a1 - a0) * i / n)) * rx,
            cy + math.sin(math.radians(a0 + (a1 - a0) * i / n)) * ry,
        )
        for i in range(n + 1)
    ]


Glyph = tuple[float, list[list[Point]]]  # (advance_width, list_of_polylines)


def _cubic_pts(p0: Point, p1: Point, p2: Point, p3: Point, n: int = 16) -> list[Point]:
    pts: list[Point] = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _build_font() -> dict[str, Glyph]:
    g: dict[str, Glyph] = {}

    # Uppercase A-Z
    g["A"] = (0.72, [[(0.06, 1.0), (0.36, 0.0), (0.66, 1.0)], [(0.17, 0.67), (0.55, 0.67)]])
    g["B"] = (
        0.68,
        [
            [(0.10, 1.0), (0.10, 0.0), (0.38, 0.0)]
            + _arc(0.38, 0.24, 0.21, 0.24, -90, 90, 10)
            + [(0.10, 0.48)],
            [(0.38, 0.48)] + _arc(0.40, 0.74, 0.23, 0.26, -90, 90, 10) + [(0.10, 1.0)],
        ],
    )
    g["C"] = (0.68, [_arc(0.37, 0.50, 0.28, 0.50, -40, -320, 18)])
    g["D"] = (
        0.70,
        [[(0.10, 1.0), (0.10, 0.0), (0.30, 0.0)] + _arc(0.30, 0.50, 0.33, 0.50, -90, 90, 14) + [(0.10, 1.0)]],
    )
    g["E"] = (0.60, [[(0.53, 0.0), (0.10, 0.0), (0.10, 1.0), (0.54, 1.0)], [(0.10, 0.48), (0.46, 0.48)]])
    g["F"] = (0.57, [[(0.51, 0.0), (0.10, 0.0), (0.10, 1.0)], [(0.10, 0.48), (0.44, 0.48)]])
    g["G"] = (
        0.72,
        [
            _arc(0.38, 0.50, 0.29, 0.50, -35, -360, 20) + [(0.67, 0.53), (0.40, 0.53)],
        ],
    )
    g["H"] = (0.68, [[(0.10, 0.0), (0.10, 1.0)], [(0.58, 0.0), (0.58, 1.0)], [(0.10, 0.48), (0.58, 0.48)]])
    g["I"] = (0.34, [[(0.17, 0.0), (0.17, 1.0)], [(0.07, 0.0), (0.27, 0.0)], [(0.07, 1.0), (0.27, 1.0)]])
    g["J"] = (0.52, [[(0.42, 0.0), (0.42, 0.72)] + _arc(0.24, 0.72, 0.18, 0.28, 0, 165, 10)])
    g["K"] = (0.66, [[(0.10, 0.0), (0.10, 1.0)], [(0.58, 0.0), (0.10, 0.56)], [(0.24, 0.41), (0.59, 1.0)]])
    g["L"] = (0.56, [[(0.10, 0.0), (0.10, 1.0), (0.52, 1.0)]])
    g["M"] = (0.82, [[(0.09, 1.0), (0.09, 0.0), (0.41, 0.68), (0.73, 0.0), (0.73, 1.0)]])
    g["N"] = (0.68, [[(0.10, 1.0), (0.10, 0.0), (0.58, 1.0), (0.58, 0.0)]])
    g["O"] = (0.74, [_arc(0.37, 0.50, 0.29, 0.50, -90, 270, 22)])
    g["P"] = (
        0.64,
        [[(0.10, 1.0), (0.10, 0.0), (0.36, 0.0)] + _arc(0.36, 0.26, 0.22, 0.26, -90, 90, 10) + [(0.10, 0.52)]],
    )
    g["Q"] = (0.74, [_arc(0.37, 0.50, 0.29, 0.50, -90, 270, 22), [(0.42, 0.73), (0.66, 1.02)]])
    g["R"] = (
        0.66,
        [
            [(0.10, 1.0), (0.10, 0.0), (0.36, 0.0)]
            + _arc(0.36, 0.25, 0.22, 0.25, -90, 90, 10)
            + [(0.10, 0.50)],
            [(0.34, 0.50), (0.60, 1.0)],
        ],
    )
    g["S"] = (
        0.64,
        [
            _cubic_pts((0.53, 0.14), (0.48, -0.04), (0.14, -0.04), (0.12, 0.21), 14)
            + _cubic_pts((0.12, 0.21), (0.10, 0.44), (0.56, 0.46), (0.55, 0.74), 14)[1:]
            + _cubic_pts((0.55, 0.74), (0.54, 1.04), (0.14, 1.06), (0.09, 0.83), 14)[1:],
        ],
    )
    g["T"] = (0.62, [[(0.05, 0.0), (0.57, 0.0)], [(0.31, 0.0), (0.31, 1.0)]])
    g["U"] = (
        0.68,
        [[(0.10, 0.0), (0.10, 0.68)] + _arc(0.34, 0.68, 0.24, 0.32, 180, 0, -14) + [(0.58, 0.0)]],
    )
    # Note: wait, arc(180, 0) goes counter-clockwise through 90 (downwards) in screen y-down coords!
    # Wait: in screen coords (y increases down), sin(90)=+1 (bottom), sin(-90)=-1 (top).
    # So 180 -> 90 -> 0 goes LEFT -> BOTTOM -> RIGHT! Fix U immediately with n positive:
    g["U"] = (
        0.68,
        [[(0.10, 0.0), (0.10, 0.68)] + _arc(0.34, 0.68, 0.24, 0.32, 180, 0, 14) + [(0.58, 0.0)]],
    )
    g["V"] = (0.68, [[(0.06, 0.0), (0.34, 1.0), (0.62, 0.0)]])
    g["W"] = (0.90, [[(0.06, 0.0), (0.24, 1.0), (0.45, 0.30), (0.66, 1.0), (0.84, 0.0)]])
    g["X"] = (0.66, [[(0.08, 0.0), (0.58, 1.0)], [(0.58, 0.0), (0.08, 1.0)]])
    g["Y"] = (0.64, [[(0.07, 0.0), (0.32, 0.50), (0.57, 0.0)], [(0.32, 0.50), (0.32, 1.0)]])
    g["Z"] = (0.62, [[(0.08, 0.0), (0.54, 0.0), (0.08, 1.0), (0.55, 1.0)]])

    # Lowercase a-z (x-height 0.28..1.00, ascender 0.0, descender 1.28)
    g["a"] = (
        0.58,
        [
            _arc(0.27, 0.64, 0.20, 0.36, -15, -345, 16),
            [(0.48, 0.30), (0.48, 1.0)],
        ],
    )
    g["b"] = (
        0.58,
        [
            [(0.10, 0.0), (0.10, 1.0)],
            _arc(0.31, 0.64, 0.20, 0.36, -155, 155, 14),
        ],
    )
    g["c"] = (0.52, [_arc(0.30, 0.64, 0.21, 0.36, -38, -322, 14)])
    g["d"] = (
        0.58,
        [
            [(0.48, 0.0), (0.48, 1.0)],
            _arc(0.27, 0.64, 0.20, 0.36, -25, -335, 14),
        ],
    )
    g["e"] = (
        0.56,
        [
            [(0.09, 0.61), (0.49, 0.61)] + _arc(0.29, 0.64, 0.20, 0.36, -10, -310, 18),
        ],
    )
    g["f"] = (
        0.38,
        [
            _arc(0.28, 0.16, 0.11, 0.16, -20, -180, 8) + [(0.17, 1.0)],
            [(0.06, 0.32), (0.31, 0.32)],
        ],
    )
    g["g"] = (
        0.58,
        [
            _arc(0.27, 0.64, 0.20, 0.35, -15, -345, 16),
            [(0.48, 0.30), (0.48, 1.02)] + _arc(0.27, 1.02, 0.21, 0.28, 0, 155, 10),
        ],
    )
    g["h"] = (
        0.56,
        [
            [(0.10, 0.0), (0.10, 1.0)],
            [(0.10, 0.50)] + _arc(0.29, 0.50, 0.18, 0.22, 180, 360, 10) + [(0.47, 1.0)],
        ],
    )
    g["i"] = (0.28, [[(0.14, 0.30), (0.14, 1.0)], [(0.14, 0.07), (0.14, 0.075)]])
    g["j"] = (
        0.30,
        [
            [(0.20, 0.30), (0.20, 1.06)] + _arc(0.08, 1.06, 0.12, 0.22, 0, 130, 8),
            [(0.20, 0.07), (0.20, 0.075)],
        ],
    )
    g["k"] = (
        0.52,
        [[(0.10, 0.0), (0.10, 1.0)], [(0.45, 0.30), (0.10, 0.68)], [(0.23, 0.54), (0.46, 1.0)]],
    )
    g["l"] = (0.28, [[(0.14, 0.0), (0.14, 1.0)]])
    g["m"] = (
        0.82,
        [
            [(0.09, 0.30), (0.09, 1.0)],
            [(0.09, 0.48)] + _arc(0.25, 0.48, 0.16, 0.20, 180, 360, 8) + [(0.41, 1.0)],
            [(0.41, 0.48)] + _arc(0.57, 0.48, 0.16, 0.20, 180, 360, 8) + [(0.73, 1.0)],
        ],
    )
    g["n"] = (
        0.56,
        [
            [(0.10, 0.30), (0.10, 1.0)],
            [(0.10, 0.50)] + _arc(0.29, 0.50, 0.18, 0.22, 180, 360, 10) + [(0.47, 1.0)],
        ],
    )
    g["o"] = (0.58, [_arc(0.29, 0.64, 0.21, 0.36, -90, 270, 18)])
    g["p"] = (
        0.58,
        [
            [(0.10, 0.30), (0.10, 1.30)],
            _arc(0.31, 0.64, 0.20, 0.35, -155, 155, 14),
        ],
    )
    g["q"] = (
        0.58,
        [
            [(0.48, 0.30), (0.48, 1.30)],
            _arc(0.27, 0.64, 0.20, 0.35, -25, -335, 14),
        ],
    )
    g["r"] = (
        0.40,
        [
            [(0.11, 0.30), (0.11, 1.0)],
            [(0.11, 0.50)] + _arc(0.27, 0.48, 0.16, 0.20, 180, 315, 8),
        ],
    )
    g["s"] = (
        0.52,
        [
            _cubic_pts((0.43, 0.40), (0.39, 0.26), (0.12, 0.26), (0.11, 0.44), 12)
            + _cubic_pts((0.11, 0.44), (0.10, 0.61), (0.45, 0.62), (0.44, 0.82), 12)[1:]
            + _cubic_pts((0.44, 0.82), (0.43, 1.03), (0.12, 1.04), (0.09, 0.88), 12)[1:],
        ],
    )
    g["t"] = (
        0.38,
        [
            [(0.17, 0.08), (0.17, 0.84)] + _arc(0.28, 0.84, 0.11, 0.16, 180, 50, 8),
            [(0.05, 0.31), (0.33, 0.31)],
        ],
    )
    g["u"] = (
        0.56,
        [
            [(0.10, 0.30), (0.10, 0.76)] + _arc(0.28, 0.76, 0.18, 0.24, 180, 0, 10) + [(0.46, 0.30), (0.46, 1.0)],
        ],
    )
    g["v"] = (0.54, [[(0.06, 0.30), (0.27, 1.0), (0.48, 0.30)]])
    g["w"] = (0.76, [[(0.06, 0.30), (0.21, 1.0), (0.38, 0.46), (0.55, 1.0), (0.70, 0.30)]])
    g["x"] = (0.52, [[(0.07, 0.30), (0.45, 1.0)], [(0.45, 0.30), (0.07, 1.0)]])
    g["y"] = (
        0.54,
        [
            [(0.06, 0.30), (0.27, 0.96)],
            [(0.48, 0.30), (0.18, 1.24), (0.11, 1.30)],
        ],
    )
    g["z"] = (0.50, [[(0.07, 0.30), (0.43, 0.30), (0.07, 1.0), (0.44, 1.0)]])

    # Digits 0-9 (clean athletic clubhouse numerals)
    g["0"] = (0.64, [_arc(0.32, 0.50, 0.24, 0.50, -90, 270, 20)])
    g["1"] = (0.46, [[(0.11, 0.20), (0.26, 0.0), (0.26, 1.0)], [(0.11, 1.0), (0.41, 1.0)]])
    g["2"] = (
        0.62,
        [
            _cubic_pts((0.11, 0.22), (0.13, -0.04), (0.54, -0.04), (0.53, 0.26), 14)
            + _cubic_pts((0.53, 0.26), (0.52, 0.49), (0.24, 0.72), (0.09, 1.0), 14)[1:]
            + [(0.55, 1.0)],
        ],
    )
    g["3"] = (
        0.62,
        [
            _cubic_pts((0.11, 0.16), (0.17, -0.04), (0.52, -0.03), (0.51, 0.24), 12)
            + _cubic_pts((0.51, 0.24), (0.50, 0.42), (0.37, 0.47), (0.24, 0.47), 10)[1:],
            _cubic_pts((0.24, 0.47), (0.42, 0.47), (0.55, 0.56), (0.54, 0.76), 12)
            + _cubic_pts((0.54, 0.76), (0.53, 1.03), (0.15, 1.05), (0.09, 0.84), 12)[1:],
        ],
    )
    g["4"] = (
        0.64,
        [[(0.45, 1.0), (0.45, 0.0), (0.07, 0.68), (0.58, 0.68)]],
    )
    g["5"] = (
        0.62,
        [
            [(0.52, 0.0), (0.14, 0.0), (0.11, 0.45)]
            + _arc(0.31, 0.70, 0.23, 0.30, -138, 158, 14),
        ],
    )
    g["6"] = (
        0.62,
        [
            _arc(0.33, 0.50, 0.24, 0.50, -52, -180, 10)
            + _arc(0.32, 0.68, 0.23, 0.32, 180, -180, 16),
        ],
    )
    g["7"] = (0.60, [[(0.08, 0.0), (0.54, 0.0), (0.21, 1.0)]])
    g["8"] = (
        0.64,
        [
            _arc(0.32, 0.24, 0.20, 0.24, -90, 270, 16),
            _arc(0.32, 0.74, 0.23, 0.26, -90, 270, 18),
        ],
    )
    g["9"] = (
        0.62,
        [
            _arc(0.31, 0.32, 0.22, 0.32, 0, -360, 16)
            + _arc(0.29, 0.50, 0.24, 0.50, 0, 132, 10),
        ],
    )

    # Punctuation: . , - / + : ' & space
    g["."] = (0.24, [[(0.12, 0.96), (0.12, 0.99)]])
    g[","] = (0.24, [[(0.13, 0.92), (0.13, 0.97), (0.08, 1.16)]])
    g["-"] = (0.44, [[(0.09, 0.55), (0.35, 0.55)]])
    g["/"] = (0.42, [[(0.08, 1.02), (0.34, -0.02)]])
    g["+"] = (0.56, [[(0.08, 0.52), (0.48, 0.52)], [(0.28, 0.30), (0.28, 0.74)]])
    g[":"] = (0.24, [[(0.12, 0.38), (0.12, 0.41)], [(0.12, 0.92), (0.12, 0.95)]])
    g["'"] = (0.22, [[(0.11, 0.02), (0.11, 0.24)]])
    g["&"] = (
        0.70,
        [
            [(0.61, 0.98), (0.19, 0.40)]
            + _arc(0.31, 0.20, 0.16, 0.20, 145, 420, 12)
            + _arc(0.28, 0.72, 0.21, 0.28, -95, 225, 14)
            + [(0.59, 0.62)],
        ],
    )
    g[" "] = (0.30, [])
    return g


FONT = _build_font()


def measure_text(
    text: str,
    size: float,
    tracking: float = 0.05,
    width_scale: float = 1.0,
) -> float:
    """Measure horizontal width of text in logical (1024px) coordinates."""
    if not text:
        return 0.0
    total = 0.0
    for i, ch in enumerate(text):
        adv, _ = FONT.get(ch, FONT[" "])
        total += adv * size * width_scale
        if i < len(text) - 1:
            total += tracking * size
    return total


def draw_text(
    canvas: Canvas,
    text: str,
    x: float,
    y_top: float,
    size: float,
    stroke: float,
    color: Color,
    align: str = "left",
    tracking: float = 0.05,
    width_scale: float = 1.0,
    alpha: float = 1.0,
) -> float:
    """Draw vector stroke text anchored at y_top (cap top). Returns total width."""
    w = measure_text(text, size, tracking=tracking, width_scale=width_scale)
    if align == "center":
        cx = x - w * 0.5
    elif align == "right":
        cx = x - w
    else:
        cx = x

    for i, ch in enumerate(text):
        adv, strokes = FONT.get(ch, FONT[" "])
        for poly in strokes:
            pts = [(cx + px * size * width_scale, y_top + py * size) for px, py in poly]
            canvas.stroke_polyline(pts, stroke, color, alpha=alpha)
        cx += (adv * width_scale + tracking) * size
    return w


def draw_mixed_total(
    canvas: Canvas,
    cx: float,
    y_baseline: float,
    num_str: str,
    label_left: str,
    label_right: str,
    label_size: float,
    label_stroke: float,
    num_size: float,
    num_stroke: float,
    label_color: Color,
    num_color: Color,
) -> None:
    """Draw 'TOTAL 2,885 BYTES' centered with baseline alignment and enlarged numerals."""
    gap = 18.0
    w_l = measure_text(label_left, label_size, tracking=0.07)
    w_n = measure_text(num_str, num_size, tracking=0.05)
    w_r = measure_text(label_right, label_size, tracking=0.07)
    total_w = w_l + gap + w_n + gap + w_r
    sx = cx - total_w * 0.5

    draw_text(
        canvas,
        label_left,
        sx,
        y_baseline - label_size,
        label_size,
        label_stroke,
        label_color,
        align="left",
        tracking=0.07,
    )
    draw_text(
        canvas,
        num_str,
        sx + w_l + gap,
        y_baseline - num_size,
        num_size,
        num_stroke,
        num_color,
        align="left",
        tracking=0.05,
    )
    draw_text(
        canvas,
        label_right,
        sx + w_l + gap + w_n + gap,
        y_baseline - label_size,
        label_size,
        label_stroke,
        label_color,
        align="left",
        tracking=0.07,
    )


# ---------------------------------------------------------------------------
# Background & golf scenery helpers
# ---------------------------------------------------------------------------


def draw_background_fairway(canvas: Canvas) -> None:
    # Subtle diagonal mowing stripes across the whole frame
    stripe_w = 68.0
    pitch = stripe_w * 2.0
    for i in range(-6, 18):
        x0 = i * pitch - 300.0
        poly = [
            (x0, 0.0),
            (x0 + stripe_w, 0.0),
            (x0 + stripe_w + 540.0, 1024.0),
            (x0 + 540.0, 1024.0),
        ]
        canvas.fill_polygon(poly, GREEN_STRIPE, alpha=0.72)

    # Subtle top vignette depth
    for k in range(18):
        a = 0.025 * (1.0 - k / 18.0)
        canvas.fill_rect(0, k * 14, 1024, 15, GREEN_DARK, alpha=a)


def _hill_poly(fn: Callable[[float], float], y_bottom: float = 1024.0, steps: int = 80) -> list[Point]:
    pts = [(i * 1024.0 / steps, fn(i * 1024.0 / steps)) for i in range(steps + 1)]
    pts.append((1024.0, y_bottom))
    pts.append((0.0, y_bottom))
    return pts


def draw_rolling_hills_and_green(canvas: Canvas) -> None:
    # Distant dark links hill silhouette with gentle ridge highlight
    far_fn = lambda x: 904.0 + 18.0 * math.sin(x / 195.0 + 0.35) + 7.0 * math.cos(x / 96.0)
    far_hill = _hill_poly(far_fn)
    canvas.fill_polygon(far_hill, GREEN_HILL_FAR, alpha=0.95)
    far_rim = [(i * 1024.0 / 80.0, far_fn(i * 1024.0 / 80.0)) for i in range(81)]
    canvas.stroke_polyline(far_rim, 1.8, (30, 86, 62), alpha=0.35)

    # Mid rolling hill
    mid_fn = lambda x: 932.0 + 15.0 * math.sin(x / 160.0 + 2.2) - 5.0 * math.sin(x / 78.0)
    mid_hill = _hill_poly(mid_fn)
    canvas.fill_polygon(mid_hill, GREEN_HILL_NEAR, alpha=0.99)
    mid_rim = [(i * 1024.0 / 80.0, mid_fn(i * 1024.0 / 80.0)) for i in range(81)]
    canvas.stroke_polyline(mid_rim, 1.6, (44, 112, 82), alpha=0.32)

    # Foreground putting green contour around bottom-right with subtle collar ring
    canvas.fill_ellipse(836.0, 998.0, 322.0, 74.0, (17, 62, 44), alpha=0.95)
    canvas.fill_ellipse(836.0, 998.0, 300.0, 66.0, GREEN_PUTTING, alpha=0.98)
    canvas.fill_ellipse(836.0, 998.0, 232.0, 48.0, (35, 108, 79), alpha=0.42)

    # Subtle dotted ball-flight arc sweeping from left tee right up to the resting ball
    p0 = (134.0, 975.0)
    p1 = (475.0, 886.0)
    p2 = (798.0, 964.0)
    n_dots = 30
    for i in range(1, n_dots):
        t = i / n_dots
        u = 1.0 - t
        bx = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        by = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        dot_r = 1.9 + 1.5 * math.sin(math.pi * t)
        dot_alpha = 0.34 + 0.56 * math.sin(math.pi * min(1.0, 0.15 + 0.85 * t))
        canvas.fill_circle(bx, by, dot_r, CREAM_WHITE, alpha=dot_alpha)

    # Golf hole (cup) on the green with crisp cream-edged lip
    cup_x, cup_y = 868.0, 974.0
    canvas.fill_ellipse(cup_x, cup_y + 0.8, 22.0, 8.0, (66, 134, 104), alpha=0.55)
    canvas.fill_ellipse(cup_x, cup_y + 1.8, 20.0, 7.2, GREEN_CUP_RIM, alpha=0.98)
    canvas.fill_ellipse(cup_x, cup_y + 2.8, 16.5, 5.2, GREEN_CUP_DARK, alpha=1.0)

    # Flagstick rising cleanly in the bottom-right corner below the card edge
    pole_bx, pole_by = cup_x, cup_y + 1.5
    pole_tx, pole_ty = cup_x + 4.0, 892.0
    canvas.stroke_line(pole_bx + 3.2, pole_by, pole_tx + 3.2, pole_ty + 4.0, 3.0, GREEN_DARK, alpha=0.35)
    canvas.stroke_line(pole_bx, pole_by, pole_tx, pole_ty, 4.4, CREAM_WHITE, alpha=1.0)
    canvas.fill_circle(pole_tx, pole_ty - 1.5, 4.0, GOLD_BRIGHT, alpha=1.0)
    canvas.fill_circle(pole_tx - 1.0, pole_ty - 2.6, 1.4, CREAM_WHITE, alpha=0.85)

    # Curved fluttering coral-red pennant flag catching a links breeze
    top_edge = _cubic_pts(
        (pole_tx + 1.0, pole_ty + 3.0),
        (pole_tx + 25.0, pole_ty + 1.0),
        (pole_tx + 44.0, pole_ty + 17.0),
        (pole_tx + 68.0, pole_ty + 13.0),
        12,
    )
    bot_edge = _cubic_pts(
        (pole_tx + 65.0, pole_ty + 31.0),
        (pole_tx + 44.0, pole_ty + 36.0),
        (pole_tx + 24.0, pole_ty + 27.0),
        (pole_tx + 1.0, pole_ty + 36.0),
        12,
    )
    notch = [(pole_tx + 54.0, pole_ty + 22.5)]
    flag_poly = top_edge + notch + bot_edge
    canvas.fill_polygon(flag_poly, CORAL, alpha=1.0)
    # Soft breeze shadow fold on lower half of pennant
    fold_mid = _cubic_pts(
        (pole_tx + 1.0, pole_ty + 19.5),
        (pole_tx + 25.0, pole_ty + 17.0),
        (pole_tx + 40.0, pole_ty + 26.0),
        (pole_tx + 54.0, pole_ty + 22.5),
        10,
    )
    canvas.fill_polygon(fold_mid + bot_edge, CORAL_DARK, alpha=0.42)
    # Crisp highlight along top seam
    canvas.stroke_polyline(top_edge[:9], 1.4, CORAL_BRIGHT, alpha=0.65)

    # Golf ball resting beside the cup with soft shadow & dimples
    ball_x, ball_y, ball_r = 816.0, 969.0, 12.8
    canvas.fill_ellipse(ball_x + 3.0, ball_y + 11.0, 13.5, 4.8, GREEN_DARK, alpha=0.45)
    canvas.fill_circle(ball_x, ball_y, ball_r, CREAM_WHITE, alpha=1.0)
    canvas.fill_circle(ball_x - 3.6, ball_y - 3.6, 6.4, (255, 255, 252), alpha=0.72)
    canvas.fill_ellipse(ball_x + 3.8, ball_y + 4.8, 7.2, 5.2, BALL_SHADE, alpha=0.38)
    for dx, dy in [(-4.2, 2.0), (1.0, 5.2), (5.0, 1.0), (-1.2, -1.2), (3.2, -4.2), (-5.5, -2.5)]:
        canvas.fill_circle(ball_x + dx, ball_y + dy, 1.35, BALL_SHADE, alpha=0.78)

    # Classic tapered gold golf tee + ball on bottom-left foreground
    tx, ty = 122.0, 986.0
    canvas.fill_ellipse(tx + 1.5, ty + 15.0, 10.0, 3.6, GREEN_DARK, alpha=0.38)
    canvas.fill_polygon(
        [(tx - 4.2, ty + 4.0), (tx + 4.2, ty + 4.0), (tx + 1.6, ty + 15.0), (tx - 1.6, ty + 15.0)],
        GOLD_BRIGHT,
    )
    canvas.fill_circle(tx, ty - 1.5, 7.6, CREAM_WHITE, alpha=0.98)
    canvas.fill_circle(tx - 2.2, ty - 3.6, 3.0, (255, 255, 252), alpha=0.78)
    canvas.fill_circle(tx + 2.4, ty + 1.2, 1.2, BALL_SHADE, alpha=0.65)


# ---------------------------------------------------------------------------
# Clubhouse Scorecard
# ---------------------------------------------------------------------------


def draw_gold_diamond(canvas: Canvas, cx: float, cy: float, rx: float, ry: float, color: Color) -> None:
    canvas.fill_polygon([(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)], color)


def draw_brass_pin(canvas: Canvas, cx: float, cy: float) -> None:
    canvas.fill_circle(cx + 2.5, cy + 3.5, 10.5, SHADOW_COLOR, alpha=0.28)
    canvas.fill_circle(cx, cy, 9.8, GOLD, alpha=1.0)
    canvas.fill_circle(cx, cy, 7.6, GOLD_BRIGHT, alpha=1.0)
    canvas.fill_circle(cx - 2.4, cy - 2.4, 2.8, CREAM_WHITE, alpha=0.8)


def draw_scorecard(canvas: Canvas) -> None:
    card_x = 30.0
    card_y = 24.0
    card_w = 964.0
    card_h = 850.0  # card bottom = 874, leaving clean 150px links scene below
    card_r = 24.0

    # Soft layered drop shadow
    for i in range(6, 0, -1):
        pad = i * 2.8
        canvas.fill_rounded_rect(
            card_x + i * 1.2 - pad * 0.25,
            card_y + 8.0 + i * 1.9 - pad * 0.15,
            card_w + pad * 0.5,
            card_h + pad * 0.36,
            card_r + i * 1.4,
            SHADOW_COLOR,
            alpha=0.08,
        )

    # Cream card base
    canvas.fill_rounded_rect(card_x, card_y, card_w, card_h, card_r, CREAM, alpha=1.0)
    canvas.stroke_rounded_rect(card_x, card_y, card_w, card_h, card_r, 3.0, CREAM_SHADOW, alpha=0.92)

    # Deep green header band (top rounded corners, flat bottom)
    hdr_h = 120.0
    hdr_inset = 10.0
    hx = card_x + hdr_inset
    hy = card_y + hdr_inset  # 34
    hw = card_w - hdr_inset * 2  # 944
    canvas.fill_rounded_rect(hx, hy, hw, hdr_h, 16.0, GREEN_CARD, alpha=1.0)
    canvas.fill_rect(hx, hy + hdr_h - 22.0, hw, 22.0, GREEN_CARD, alpha=1.0)
    # Top gold accent rule cleanly above the header title and inset between brass pins
    pin_lx = card_x + 38.0
    pin_rx = card_x + card_w - 38.0
    pin_y = hy + 24.0
    top_rule_y = hy + 10.5
    canvas.stroke_line(pin_lx + 26.0, top_rule_y, pin_rx - 26.0, top_rule_y, 1.6, GOLD_BRIGHT, alpha=0.65)
    canvas.fill_circle(pin_lx + 26.0, top_rule_y, 2.2, GOLD_BRIGHT, alpha=0.75)
    canvas.fill_circle(pin_rx - 26.0, top_rule_y, 2.2, GOLD_BRIGHT, alpha=0.75)
    # Bottom gold rule of header
    canvas.fill_rect(hx, hy + hdr_h - 4.0, hw, 3.5, GOLD, alpha=1.0)

    # Brass pushpins pinning the clubhouse card to the links
    draw_brass_pin(canvas, pin_lx, pin_y)
    draw_brass_pin(canvas, pin_rx, pin_y)

    # Header lettering
    draw_text(
        canvas,
        "THE WISP OPEN",
        512.0,
        hy + 22.0,
        size=52.0,
        stroke=7.6,
        color=CREAM,
        align="center",
        tracking=0.095,
    )
    draw_text(
        canvas,
        "GOLF CARD - CODE GOLF SCORECARD",
        512.0,
        hy + 86.0,
        size=18.0,
        stroke=2.7,
        color=GOLD_BRIGHT,
        align="center",
        tracking=0.095,
    )

    # Inner gold rule frame inside cream body (encloses golfer, table, total, AND footer!)
    frame_y = hy + hdr_h + 10.0  # 164
    frame_bottom = card_y + card_h - 12.0  # 862
    frame_h = frame_bottom - frame_y  # 698
    canvas.stroke_rounded_rect(hx + 2.0, frame_y, hw - 4.0, frame_h, 12.0, 1.8, GOLD, alpha=0.80)

    # Golfer block with generous clearance beneath g/p descenders
    golfer_top = frame_y + 11.0  # 175
    draw_text(
        canvas,
        "GOLFER",
        512.0,
        golfer_top,
        size=15.0,
        stroke=2.4,
        color=GOLD,
        align="center",
        tracking=0.24,
    )
    canvas.stroke_line(396.0, golfer_top + 7.5, 452.0, golfer_top + 7.5, 1.6, GOLD, alpha=0.78)
    canvas.stroke_line(572.0, golfer_top + 7.5, 628.0, golfer_top + 7.5, 1.6, GOLD, alpha=0.78)

    # Golfer name: >= 64px tall in final image (cap/em 70px, bbox incl. descenders ~98px!)
    draw_text(
        canvas,
        GOLFER_NAME,
        512.0,
        golfer_top + 22.0,  # 197 -> descenders end ~292.8
        size=70.0,
        stroke=9.6,
        color=GREEN_INK,
        align="center",
        tracking=0.048,
        width_scale=1.02,
    )

    # Gold underline flourish well clear below g/p descenders (y = 304 -> >11px clear gap)
    fl_y = 304.0
    canvas.stroke_line(208.0, fl_y, 490.0, fl_y, 2.5, GOLD, alpha=0.95)
    canvas.stroke_line(534.0, fl_y, 816.0, fl_y, 2.5, GOLD, alpha=0.95)
    draw_gold_diamond(canvas, 512.0, fl_y, 9.5, 5.5, CORAL)
    canvas.fill_circle(204.0, fl_y, 2.8, GOLD_BRIGHT)
    canvas.fill_circle(820.0, fl_y, 2.8, GOLD_BRIGHT)

    # Score table geometry: two columns of five rows
    table_top = 313.0
    tbl_left = hx + 18.0
    tbl_right = hx + hw - 18.0
    gutter = 34.0
    col_w = (tbl_right - tbl_left - gutter) * 0.5
    col_x = [tbl_left, tbl_left + col_w + gutter]

    # Column header strip
    hdr_lbl_y = table_top + 2.0
    for cx0 in col_x:
        draw_text(
            canvas,
            "HOLE",
            cx0 + 4.0,
            hdr_lbl_y,
            size=15.5,
            stroke=2.5,
            color=GREEN_INK_SOFT,
            align="left",
            tracking=0.14,
        )
        draw_text(
            canvas,
            "BYTES",
            cx0 + col_w - 4.0,
            hdr_lbl_y,
            size=15.5,
            stroke=2.5,
            color=GREEN_INK_SOFT,
            align="right",
            tracking=0.14,
        )
    canvas.stroke_line(tbl_left, table_top + 25.0, tbl_right, table_top + 25.0, 2.0, GOLD, alpha=0.88)

    # Vertical gold hairline separating the two columns
    mid_x = 512.0
    row_h = 72.0
    rows_top = table_top + 28.0  # 341
    rows_bottom = rows_top + 5 * row_h  # 701
    canvas.stroke_line(mid_x, table_top + 2.0, mid_x, rows_bottom - 4.0, 1.5, GOLD_HAIRLINE, alpha=0.95)

    # Draw all 10 holes (left col: 1-5, right col: 6-10)
    for idx, (hole_num, name, byte_count) in enumerate(HOLES):
        col = 0 if idx < 5 else 1
        row = idx % 5
        cx0 = col_x[col]
        ry = rows_top + row * row_h
        mid_y = ry + row_h * 0.5

        # Subtle alternating cream tint bar for scannability
        if row % 2 == 1:
            canvas.fill_rounded_rect(cx0 - 4.0, ry + 3.0, col_w + 8.0, row_h - 6.0, 6.0, CREAM_SOFT, alpha=0.68)

        # Hole number in deep-green circle (slightly roomier so '10' sits comfortably)
        circ_x = cx0 + 22.0
        circ_y = mid_y
        canvas.fill_circle(circ_x, circ_y, 21.0, GREEN_CARD, alpha=1.0)
        canvas.stroke_arc(circ_x, circ_y, 21.0, 0, 360, 1.4, GOLD_BRIGHT, alpha=0.60, steps=30)
        if hole_num >= 10:
            draw_text(
                canvas,
                str(hole_num),
                circ_x,
                circ_y - 9.5,
                size=19.0,
                stroke=3.0,
                color=CREAM,
                align="center",
                tracking=0.0,
                width_scale=0.84,
            )
        else:
            draw_text(
                canvas,
                str(hole_num),
                circ_x,
                circ_y - 10.5,
                size=21.0,
                stroke=3.2,
                color=CREAM,
                align="center",
                tracking=0.02,
                width_scale=0.92,
            )

        # Hole name (>= 34px tall in final image!)
        name_x = cx0 + 52.0
        name_size = 34.0
        name_w = draw_text(
            canvas,
            name,
            name_x,
            mid_y - name_size * 0.5 - 2.0,
            size=name_size,
            stroke=4.7,
            color=GREEN_INK,
            align="left",
            tracking=0.022,
            width_scale=0.81,
        )

        # Byte count right-aligned (>= 44px tall in final image!) + tiny "bytes" label cleanly separated below
        num_x = cx0 + col_w - 4.0
        num_size = 44.5
        num_str = str(byte_count)
        num_w = draw_text(
            canvas,
            num_str,
            num_x,
            ry + 4.5,
            size=num_size,
            stroke=6.6,
            color=GREEN_INK,
            align="right",
            tracking=0.026,
            width_scale=0.87,
        )
        draw_text(
            canvas,
            "bytes",
            num_x,
            ry + 57.0,
            size=11.0,
            stroke=1.8,
            color=GREEN_INK_SOFT,
            align="right",
            tracking=0.09,
        )

        # Dotted leader connecting hole name to byte numeral
        lead_start = name_x + name_w + 11.0
        lead_end = num_x - num_w - 11.0
        lead_y = mid_y + 8.0
        dx = lead_start
        while dx < lead_end - 2.0:
            canvas.fill_circle(dx, lead_y, 1.75, GOLD_MUTED, alpha=0.95)
            dx += 9.0

        # Hairline separator between rows
        if row < 4:
            canvas.stroke_line(cx0, ry + row_h, cx0 + col_w, ry + row_h, 1.3, GOLD_HAIRLINE, alpha=0.95)

    # Total band at bottom of card (deep green, cream/gold/coral accent)
    tot_y = rows_bottom + 7.0  # 708
    tot_h = 114.0  # ends at 822
    canvas.fill_rect(hx + 2.0, tot_y, hw - 4.0, tot_h, GREEN_CARD, alpha=1.0)
    canvas.fill_rect(hx + 2.0, tot_y, hw - 4.0, 3.5, GOLD, alpha=1.0)
    canvas.fill_rect(hx + 2.0, tot_y + tot_h - 3.0, hw - 4.0, 3.0, GOLD, alpha=0.92)

    draw_mixed_total(
        canvas,
        cx=512.0,
        y_baseline=tot_y + 66.0,
        num_str=f"{TOTAL_BYTES:,}",
        label_left="TOTAL",
        label_right="BYTES",
        label_size=28.0,
        label_stroke=4.4,
        num_size=58.0,
        num_stroke=8.8,
        label_color=CREAM,
        num_color=GOLD_BRIGHT,
    )

    # Sub-metrics line: 10/10 HOLES SOLVED  ◆  [655 UNDER PAR]
    pill_y = tot_y + 77.0
    pill_h = 28.0
    sub_text_y = pill_y + 5.0
    under_str = f"{UNDER_PAR} UNDER PAR"
    under_w = measure_text(under_str, 18.0, tracking=0.07)
    pill_w = under_w + 26.0
    pill_x = 532.0

    draw_text(
        canvas,
        f"{HOLES_SOLVED}/10 HOLES SOLVED",
        488.0,
        sub_text_y,
        size=18.0,
        stroke=2.9,
        color=CREAM,
        align="right",
        tracking=0.07,
    )
    draw_gold_diamond(canvas, 510.0, pill_y + pill_h * 0.5, 5.5, 5.5, GOLD_BRIGHT)
    canvas.fill_rounded_rect(pill_x, pill_y, pill_w, pill_h, 14.0, CORAL_PILL, alpha=1.0)
    draw_text(
        canvas,
        under_str,
        pill_x + pill_w * 0.5,
        sub_text_y,
        size=18.0,
        stroke=2.9,
        color=CREAM,
        align="center",
        tracking=0.07,
    )

    # Footer on card COMPLETELY INSIDE the cream strip below total band (822..862)
    foot_y = tot_y + tot_h + 11.0  # 833 -> baseline 851, centered inside 822..862!
    draw_text(
        canvas,
        f"par {PAR_BYTES:,} - bytes are strokes",
        512.0,
        foot_y,
        size=18.0,
        stroke=2.5,
        color=GREEN_INK_SOFT,
        align="center",
        tracking=0.06,
    )


def render() -> bytes:
    canvas = Canvas(W, H, GREEN_BASE)
    draw_background_fairway(canvas)
    draw_scorecard(canvas)
    draw_rolling_hills_and_green(canvas)
    rgb = canvas.downsample_rgb()
    return encode_png_rgb(OUT_W, OUT_H, rgb)


def main() -> None:
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    png_bytes = render()
    with open(out_path, "wb") as f:
        f.write(png_bytes)
    print(f"Wrote {out_path} ({len(png_bytes)} bytes, {OUT_W}x{OUT_H} RGB PNG)")


if __name__ == "__main__":
    main()
