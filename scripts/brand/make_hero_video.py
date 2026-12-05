"""Generate the TerraPulse hero background: a top-down topographic terrain with a slow flood
pulse spreading through the drainage network.

Everything is procedural and periodic in `t`, so the clip loops seamlessly (frame N == frame 0
by construction, not by cross-fading). The look is deliberately dark and low-contrast: it sits
behind headline text, so it must breathe without competing.

Usage:
    python scripts/brand/make_hero_video.py --size 1920x1080 --frames 240 --out frontend/public/hero
"""
from __future__ import annotations

import argparse
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

# Brand palette (linear-ish sRGB 0..1)
BG_DEEP = np.array([0.030, 0.062, 0.058])
LAND_LOW = np.array([0.055, 0.120, 0.112])
LAND_HIGH = np.array([0.150, 0.268, 0.232])
JADE = np.array([0.125, 0.722, 0.604])
JADE_LIGHT = np.array([0.337, 0.827, 0.706])
AMBER = np.array([0.902, 0.722, 0.294])
WATER = np.array([0.038, 0.145, 0.170])
WATER_DEEP = np.array([0.014, 0.055, 0.075])


def fbm(shape, octaves=6, persistence=0.52, seed=7):
    """Fractal value noise via progressively finer random grids."""
    rng = np.random.default_rng(seed)
    h, w = shape
    out = np.zeros(shape, np.float32)
    amp, total = 1.0, 0.0
    res = 4
    for _ in range(octaves):
        g = rng.random((res + 1, res + 1)).astype(np.float32)
        # bilinear upsample without scipy: index interpolation
        ys = np.linspace(0, res, h, endpoint=False)
        xs = np.linspace(0, res, w, endpoint=False)
        y0, x0 = ys.astype(int), xs.astype(int)
        fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
        fy, fx = fy.astype(np.float32), fx.astype(np.float32)
        # smoothstep the interpolation weights, otherwise the lattice seams are visible as
        # faint axis-aligned grid lines across the terrain.
        fx = fx * fx * (3 - 2 * fx)
        fy = fy * fy * (3 - 2 * fy)
        a = g[np.ix_(y0, x0)]
        b = g[np.ix_(y0, x0 + 1)]
        c = g[np.ix_(y0 + 1, x0)]
        d = g[np.ix_(y0 + 1, x0 + 1)]
        top = a + (b - a) * fx
        bot = c + (d - c) * fx
        out += (top + (bot - top) * fy) * amp
        total += amp
        amp *= persistence
        res *= 2
    return out / total


def build_terrain(size, seed=7):
    """Height field plus a drainage network mask, both static for the whole clip."""
    w, h = size
    # Aspect: terrain features should not look stretched on a wide canvas.
    base = fbm((h, w), octaves=4, persistence=0.55, seed=seed)      # broad landform
    detail = fbm((h, w), octaves=5, persistence=0.40, seed=seed + 31)
    grain = fbm((h, w), octaves=6, persistence=0.50, seed=seed + 57)

    height = 0.74 * base + 0.20 * detail + 0.06 * grain
    # Flatten the delta toward the bottom-right: low, waterlogged ground.
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    yn, xn = yy / h, xx / w
    delta = np.clip((xn * 0.62 + yn * 0.55), 0, 1) ** 1.5
    height = height * (1 - 0.34 * delta) + 0.06 * delta

    # Ridged noise gives connected valley lines rather than blobs.
    ridged = 1.0 - np.abs(2.0 * fbm((h, w), octaves=5, persistence=0.5, seed=seed + 91) - 1.0)
    channels = np.clip((ridged - 0.80) / 0.20, 0, 1) ** 1.6

    # Carve the channels so water visibly follows them.
    height = height * (1 - 0.55 * channels)
    height = (height - height.min()) / (height.max() - height.min() + 1e-6)
    return height.astype(np.float32), channels.astype(np.float32)


def delta_mask(size, softness=0.55):
    """Blend from 0 on high ground to 1 in the lower-right delta."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = xx / w * 0.58 + yy / h * 0.46
    return smoothstep(0.45, 0.45 + softness, d).astype(np.float32)


def shade(height, light_dir=(-0.62, -0.78)):
    """Hillshade from a fixed light, so the terrain reads as relief rather than noise."""
    gy, gx = np.gradient(height)
    # scale gradients to a believable slope
    nx, ny = -gx * 16.0, -gy * 16.0
    nz = np.ones_like(height)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = light_dir[0], light_dir[1], 0.72
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    lam = (nx * lx + ny * ly + nz * lz) / (norm * ln)
    return np.clip(lam, 0, 1).astype(np.float32)


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def render_frame(i, n, height, channels, shad, size, dn):
    """One frame. `t` runs 0..1 and every term is periodic in it, so frame n == frame 0."""
    w, h = size
    t = i / n
    ang = 2 * math.pi * t

    # --- periodic camera drift (two cycles per loop, tiny amplitude) ---
    pan_x = int(round(0.012 * w * math.sin(ang)))
    pan_y = int(round(0.010 * h * math.cos(ang)))
    zoom = 1.0 + 0.018 * math.sin(ang)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2
    sx = ((xx - cx - pan_x) / zoom + cx).astype(np.int32).clip(0, w - 1)
    sy = ((yy - cy - pan_y) / zoom + cy).astype(np.int32).clip(0, h - 1)

    hp = height[sy, sx]
    cp = channels[sy, sx]
    sp = shad[sy, sx]

    # --- elevation colour ramp ---
    col = (LAND_LOW[None, None, :] * (1 - hp[..., None]) + LAND_HIGH[None, None, :] * hp[..., None])
    col = col * (0.42 + 0.95 * sp[..., None])          # relief modulation

    # --- contour lines: thin, jade, following the terrain ---
    interval = 0.035
    phase = (hp / interval) % 1.0
    line = 1.0 - smoothstep(0.0, 0.055, np.minimum(phase, 1 - phase))
    col = col + (JADE[None, None, :] - col) * (0.16 * line[..., None])

    # --- the flood pulse: a water level that rises then recedes ---
    # Starts and ends at the same level so the loop is seamless.
    level = 0.175 + 0.150 * (0.5 - 0.5 * math.cos(ang))
    # Water only pools in low-lying ground: the delta mask keeps the flood legible instead of
    # speckling the whole frame with puddles.
    lowland = smoothstep(0.50, 0.14, hp) * dn[..., ]
    depth = np.clip((level - hp) * lowland, 0, 1)
    wet = smoothstep(0.0, 0.020, depth)                 # soft shoreline

    # water body: deep in the middle, lighter at the margins
    wcol = (WATER_DEEP[None, None, :] * (1 - np.clip(depth * 1.7, 0, 1)[..., None])
            + WATER[None, None, :] * np.clip(depth * 1.7, 0, 1)[..., None])
    # gentle moving sheen so the surface feels liquid, not painted
    sheen = 0.5 + 0.5 * np.sin(6 * ang + hp * 34.0 + sx * 0.004)
    wcol = wcol * (0.80 + 0.34 * sheen[..., None] * np.clip(depth * 2.4, 0, 1)[..., None])
    col = col * (1 - wet[..., None]) + wcol * wet[..., None]

    # shoreline glow: amber flood front, the brand's signal colour
    edge = (smoothstep(0.0, 0.014, depth) - smoothstep(0.014, 0.040, depth))
    col = col + (AMBER[None, None, :] - col) * (0.30 * edge[..., None])

    # channel highlight: water always visible in the drainage network
    col = col + (JADE[None, None, :] - col) * (0.22 * cp[..., None])

    # --- periodic expanding rings, echoing the logo's pulse ---
    for k in range(2):
        rt = ((t + k * 0.5) % 1.0)
        radius = 0.05 + 0.48 * rt
        # Distance measured in units of canvas *height* so the rings stay circular on a wide
        # canvas (computing them in normalised coordinates produced ellipses).
        dxc = (xx / h - 0.60 * w / h)
        dyc = (yy / h - 0.46)
        ring = np.abs(np.sqrt(dxc * dxc + dyc * dyc) - radius)
        band = 1.0 - smoothstep(0.0, 0.0025 + 0.0035 * rt, ring)
        fade = math.sin(math.pi * rt) ** 2            # 0 at the seam, so it never pops
        col = col + (JADE_LIGHT[None, None, :] - col) * (0.16 * fade * band[..., None])

    # --- finishing: vignette, grain, lift toward the brand background ---
    r2 = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2)
    vignette = np.clip(1.0 - 1.0 * r2, 0, 1)[..., None]
    # Horizontal falloff: the hero headline occupies the left third, so keep that area calm.
    wash = (0.46 + 0.54 * smoothstep(0.02, 0.72, xx / w))[..., None]
    col = col * (0.38 + 0.52 * vignette) * wash + BG_DEEP[None, None, :] * 0.20

    rng = np.random.default_rng(i)                    # per-frame grain; invisible alone
    col = col + (rng.random((h, w, 1), dtype=np.float32) - 0.5) * 0.010

    return (np.clip(col, 0, 1) * 255).astype(np.uint8)


def xn_s(xx, w):
    return xx / w


def yy_n(yy, h):
    return yy / h


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--frames", type=int, default=240)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out", default="frontend/public/hero")
    ap.add_argument("--crf", type=int, default=25)
    ap.add_argument("--preview", type=int, default=0, help="render only N sample frames as PNGs")
    args = ap.parse_args()

    w, h = (int(x) for x in args.size.lower().split("x"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print(f"building terrain {w}x{h}...")
    height, channels = build_terrain((w, h))
    shad = shade(height)
    dn = delta_mask((w, h))

    if args.preview:
        from PIL import Image

        for k in range(args.preview):
            idx = int(k * args.frames / args.preview)
            img = render_frame(idx, args.frames, height, channels, shad, (w, h), dn)
            Image.fromarray(img).save(f"/tmp/hero_preview_{k}.png")
            print("wrote", f"/tmp/hero_preview_{k}.png")
        return 0

    ff = None
    try:
        import imageio_ffmpeg

        ff = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        print("ffmpeg not found:", exc)
        return 1

    mp4 = out / "terrapulse-hero.mp4"
    webm = out / "terrapulse-hero.webm"

    def encoder(target, codec_args):
        return subprocess.Popen(
            [ff, "-y", "-loglevel", "error",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(args.fps), "-i", "-",
             *codec_args, str(target)],
            stdin=subprocess.PIPE,
            # stderr must NOT be inherited: the encoder writes progress to it, and with
            # loglevel=error plus a full pipe the process can block mid-stream (which silently
            # truncated the first render to a single frame). Capturing it also makes failures
            # visible instead of empty.
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    base = ["-c:v", "libx264", "-preset", "slow", "-crf", str(args.crf),
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart"]
    p_mp4 = encoder(mp4, base)
    p_webm = None
    try:
        p_webm = encoder(webm, ["-c:v", "libvpx-vp9", "-crf", "38", "-b:v", "0",
                                "-row-mt", "1", "-pix_fmt", "yuv420p", "-deadline", "good", "-cpu-used", "4"])
    except Exception:
        p_webm = None

    poster_done = False
    for i in range(args.frames):
        frame = render_frame(i, args.frames, height, channels, shad, (w, h), dn)
        p_mp4.stdin.write(frame.tobytes())
        if p_webm:
            p_webm.stdin.write(frame.tobytes())
        if not poster_done:
            from PIL import Image

            Image.fromarray(frame).save(out / "terrapulse-hero-poster.jpg", quality=82, optimize=True)
            poster_done = True
        if i % 24 == 0:
            print(f"  frame {i}/{args.frames}", flush=True)

    failures = []
    for name, proc in (("mp4", p_mp4), ("webm", p_webm)):
        if proc is None:
            continue
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        err = proc.stderr.read().decode()[-800:]
        proc.stderr.close()
        rc = proc.wait()
        if rc != 0:
            failures.append(f"{name} exited {rc}: {err.strip()[:400]}")
    if failures:
        for f in failures:
            print("ENCODER FAILURE:", f)
        return 1
    for f in (mp4, webm):
        if f.exists():
            print(f"wrote {f} ({f.stat().st_size/1e6:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
