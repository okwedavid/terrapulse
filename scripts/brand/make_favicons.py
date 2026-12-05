"""Rasterise the TerraPulse mark into favicon.ico / PNG / apple-touch assets.

Drawn programmatically rather than converted from SVG so detail is *removed* as the canvas
shrinks. A downscaled detailed mark turns to mush at 16px, so:
    16px  -> the pulse trace alone, thickened
    32px  -> pulse + horizon ridge
    >=48  -> adds topographic contours
Everything is composed inside a safe area (>=12% inset) so nothing is clipped by the plate.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

FOREST = (23, 63, 58)
FOREST_DARK = (9, 26, 24)
JADE = (32, 184, 154)
JADE_LIGHT = (86, 219, 193)
AMBER = (235, 190, 80)

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "frontend" / "public"

# Fraction of the canvas kept clear on every side.
SAFE = 0.14


def _plate(size: int, ss: int) -> Image.Image:
    """Rounded plate with a smooth diagonal gradient, built with numpy and masked once."""
    s = size * ss
    yy, xx = np.mgrid[0:s, 0:s]
    t = (xx / max(1, s - 1) * 0.45 + yy / max(1, s - 1) * 0.55)[..., None]
    rgb = np.array(FOREST, float) * (1 - t) + np.array(FOREST_DARK, float) * t
    img = Image.fromarray(np.uint8(np.clip(rgb, 0, 255)), "RGB").convert("RGBA")
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.225), fill=255)
    img.putalpha(mask)
    return img


def _curve(draw, pts, s, colour, width_frac, min_w=2):
    draw.line(pts, fill=colour, width=max(min_w, int(s * width_frac)), joint="curve")


def _rot_ellipse(draw, cx, cy, rx, ry, deg, colour, width, steps=200):
    a = math.radians(deg)
    pts = []
    for i in range(steps + 1):
        t = 2 * math.pi * i / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)))
    draw.line(pts, fill=colour, width=width, joint="curve")


def draw_mark(size: int) -> Image.Image:
    ss = 8 if size <= 64 else 4
    s = size * ss
    img = _plate(size, ss)
    d = ImageDraw.Draw(img)

    lo, hi = SAFE, 1 - SAFE          # safe-area band

    # Layout is banded so the two strokes never collide:
    #   contours  y ~0.45 (background)
    #   ridge     y ~0.33-0.43 (upper)
    #   pulse     baseline y 0.70, spike to 0.54, dip to 0.82 (lower)
    if size >= 48:
        for rx, ry, alpha in ((0.285, 0.225, 62), (0.185, 0.142, 92)):
            _rot_ellipse(d, s * 0.5, s * 0.44, s * rx, s * ry, -20, JADE + (alpha,),
                         max(2, int(s * 0.010)))

    if size >= 32:
        ridge = [(lo, 0.395), (0.30, 0.318), (0.42, 0.360), (0.56, 0.300), (0.70, 0.352), (hi, 0.312)]
        _curve(d, [(x * s, y * s) for x, y in ridge], s, JADE_LIGHT + (255,), 0.038, 2)

    if size <= 16:
        # Pulse only. At 16px anything else turns into noise, so the trace is enlarged and
        # centred to read as a heartbeat rather than a scribble.
        pulse = [(lo, 0.60), (0.285, 0.60), (0.395, 0.455), (0.505, 0.775),
                 (0.605, 0.555), (0.675, 0.60), (hi, 0.60)]
        _curve(d, [(x * s, y * s) for x, y in pulse], s, AMBER + (255,), 0.105, 3)
    else:
        pulse = [(lo, 0.700), (0.315, 0.700), (0.400, 0.560), (0.480, 0.810),
                 (0.560, 0.640), (0.612, 0.700), (hi, 0.700)]
        _curve(d, [(x * s, y * s) for x, y in pulse], s, AMBER + (255,), 0.052, 2)

    return img.resize((size, size), Image.LANCZOS)


def main() -> int:
    WEB.mkdir(parents=True, exist_ok=True)
    # Multi-resolution .ico: each size drawn at its own detail tier, not downscaled from one.
    ico_sizes = [16, 32, 48, 64]
    frames = [draw_mark(n) for n in ico_sizes]
    frames[-1].save(WEB / "favicon.ico", format="ICO",
                    sizes=[(n, n) for n in ico_sizes], append_images=frames[:-1])
    for n in (16, 32, 48, 64, 192, 512):
        draw_mark(n).save(WEB / f"icon-{n}.png", format="PNG")
    draw_mark(180).convert("RGB").save(WEB / "apple-touch-icon.png", format="PNG")
    print("wrote favicons and PNG icons")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
