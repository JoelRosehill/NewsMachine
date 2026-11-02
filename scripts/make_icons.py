"""Render the app icons (PNG) from the same geometry as web/favicon.svg, without extra dependencies.

    .venv\\Scripts\\python scripts\\make_icons.py

Icons are full-bleed squares: iOS rounds the corners itself, and the globe sits inside the
maskable safe zone (the central 80% circle) for Android.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend" / "newsmachine" / "web" / "icons"

BG = (0x16, 0x18, 0x1D)
INK = (0xF2, 0xEF, 0xE8)
DOT = (0xE4, 0x57, 0x2E)

# favicon.svg geometry on a 32-unit grid
CX = CY = 16.0
R = 8.5
RING_W = 2.0
LINE_W = 1.5
MERIDIAN_A = 2.25  # max horizontal bulge of the meridian curves
DOT_C = (23.0, 10.0)
DOT_R = 3.0


def coverage(distance_px: float) -> float:
    return max(0.0, min(1.0, 0.5 - distance_px))


def ellipse_distance(x: float, y: float, a: float, b: float) -> float:
    f = math.hypot(x / a, y / b) - 1
    gx, gy = x / (a * a), y / (b * b)
    g = math.hypot(gx, gy) / max(math.hypot(x / a, y / b), 1e-9)
    return abs(f) / max(g, 1e-9)


def render(size: int) -> bytes:
    k = size / 32.0  # pixels per unit
    rows = []
    for py in range(size):
        row = bytearray([0])  # filter type: none
        for px in range(size):
            x, y = (px + 0.5) / k, (py + 0.5) / k
            dx, dy = x - CX, y - CY
            ring = abs(math.hypot(dx, dy) - R) - RING_W / 2
            equator = (abs(dy) if abs(dx) <= R else math.hypot(abs(dx) - R, dy)) - LINE_W / 2
            meridian = ellipse_distance(dx, dy, MERIDIAN_A, R) - LINE_W / 2 if abs(dy) <= R else 99
            ink = max(coverage(ring * k), coverage(equator * k), coverage(meridian * k))
            dot = coverage((math.hypot(x - DOT_C[0], y - DOT_C[1]) - DOT_R) * k)
            color = [BG[i] + (INK[i] - BG[i]) * ink for i in range(3)]
            color = [color[i] + (DOT[i] - color[i]) * dot for i in range(3)]
            row += bytes(round(c) for c in color)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, size in (("apple-touch-icon.png", 180), ("icon-192.png", 192), ("icon-512.png", 512)):
        (OUT / name).write_bytes(render(size))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
