"""Generate the TerraPulse hero background: a topographic terrain with a slow flood pulse
spreading through the low ground.

Everything is procedural and periodic in `t`, so the clip loops seamlessly: frame N equals
frame 0 by construction, not by cross-fading. The look is deliberately dark and low-contrast
because it sits behind headline text.

    python scripts/brand/make_hero_video.py --preview 4          # sample frames -> /tmp
    python scripts/brand/make_hero_video.py --out frontend/public/hero
"""
from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

import numpy as np

BG_DEEP = np.array([0.030, 0.062, 0.058])
LAND_LOW = np.array([0.055, 0.120, 0.112])
LAND_HIGH = np.array([0.150, 0.268, 0.232])
JADE = np.array([0.125, 0.722, 0.604])
JADE_LIGHT = np.array([0.337, 0.827, 0.706])
AMBER = np.array([0.902, 0.722, 0.294])
WATER = np.array([0.038, 0.145, 0.170])
WATER_DEEP = np.array([0.014, 0.055, 0.075])


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def fbm(shape, octaves=5, persistence=0.5, seed=7):
    """Fractal value noise from progressively finer random lattices."""
    rng = np.random.default_rng(seed)
    h, w = shape
    out = np.zeros(shape, np.float32)
    amp, total = 1.0, 0.0
    res = 4
    for _ in range(octaves):
        g = rng.random((res + 1, res + 1)).astype(np.float32)
        ys, xs = np.linspace(0, res, h, endpoint=False), np.linspace(0, res, w, endpoint=False)
        y0, x0 = ys.astype(int), xs.astype(int)
        fy = np.asarray(ys - y0, np.float32)[:, None]
        fx = np.asarray(xs - x0, np.float32)[None, :]
        # smoothstep the weights: plain bilinear leaves visible lattice seams across the frame
        fx = fx * fx * (3 - 2 * fx)
        fy = fy * fy * (3 - 2 * fy)
        a, b = g[np.ix_(y0, x0)], g[np.ix_(y0, x0 + 1)]
        c, d = g[np.ix_(y0 + 1, x0)], g[np.ix_(y0 + 1, x0 + 1)]
        top = a + (b - a) * fx
        bot = c + (d - c) * fx
        out += (top + (bot - top) * fy) * amp
        total += amp
        amp *= persistence
        res *= 2
    return out / total


def build_terrain(size, seed=7):
    w, h = size
    base = fbm((h, w), octaves=4, persistence=0.55, seed=seed)
    detail = fbm((h, w), octaves=5, persistence=0.40, seed=seed + 31)
    grain = fbm((h, w), octaves=6, persistence=0.50, seed=seed + 57)
    height = 0.74 * base + 0.20 * detail + 0.06 * grain

    # Flatten toward the lower-right so that corner reads as delta / waterlogged ground.
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    delta = np.clip(xx / w * 0.62 + yy / h * 0.55, 0, 1) ** 1.5
    height = height * (1 - 0.34 * delta) + 0.06 * delta

    # Ridged noise produces connected valley lines rather than blobs.
    ridged = 1.0 - np.abs(2.0 * fbm((h, w), octaves=5, seed=seed + 91) - 1.0)
    channels = np.clip((ridged - 0.80) / 0.20, 0, 1) ** 1.6
    height = height * (1 - 0.55 * channels)
    height = (height - height.min()) / (height.max() - height.min() + 1e-6)
    return height.astype(np.float32), channels.astype(np.float32)


def delta_mask(size, softness=0.55):
    """0 on high ground rising to 1 in the lower-right delta."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = xx / w * 0.58 + yy / h * 0.46
    return smoothstep(0.45, 0.45 + softness, d).astype(np.float32)


def shade(height, light_dir=(-0.62, -0.78)):
    gy, gx = np.gradient(height)
    nx, ny, nz = -gx * 16.0, -gy * 16.0, np.ones_like(height)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = light_dir[0], light_dir[1], 0.72
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    return np.clip((nx * lx + ny * ly + nz * lz) / (norm * ln), 0, 1).astype(np.float32)


def render_frame(i, n, height, channels, shad, size, dn):
    w, h = size
    t = i / n
    ang = 2 * math.pi * t

    # periodic camera drift + zoom
    pan_x = int(round(0.012 * w * math.sin(ang)))
    pan_y = int(round(0.010 * h * math.cos(ang)))
    zoom = 1.0 + 0.018 * math.sin(ang)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2
    sx = ((xx - cx - pan_x) / zoom + cx).astype(np.int32).clip(0, w - 1)
    sy = ((yy - cy - pan_y) / zoom + cy).astype(np.int32).clip(0, h - 1)
    hp, cp, sp = height[sy, sx], channels[sy, sx], shad[sy, sx]

    # elevation ramp, modulated by relief
    col = LAND_LOW[None, None, :] * (1 - hp[..., None]) + LAND_HIGH[None, None, :] * hp[..., None]
    col = col * (0.42 + 0.95 * sp[..., None])

    # contour lines following the terrain
    phase = (hp / 0.035) % 1.0
    line = 1.0 - smoothstep(0.0, 0.055, np.minimum(phase, 1 - phase))
    col = col + (JADE[None, None, :] - col) * (0.16 * line[..., None])

    # flood pulse: water level rises then recedes, returning to its start value
    level = 0.175 + 0.150 * (0.5 - 0.5 * math.cos(ang))
    lowland = smoothstep(0.50, 0.14, hp) * dn
    depth = np.clip((level - hp) * lowland, 0, 1)
    wet = smoothstep(0.0, 0.020, depth)
    wcol = (WATER_DEEP[None, None, :] * (1 - np.clip(depth * 1.7, 0, 1)[..., None])
            + WATER[None, None, :] * np.clip(depth * 1.7, 0, 1)[..., None])
    sheen = 0.5 + 0.5 * np.sin(6 * ang + hp * 34.0 + sx * 0.004)
    wcol = wcol * (0.80 + 0.34 * sheen[..., None] * np.clip(depth * 2.4, 0, 1)[..., None])
    col = col * (1 - wet[..., None]) + wcol * wet[..., None]

    # amber flood front
    edge = smoothstep(0.0, 0.014, depth) - smoothstep(0.014, 0.040, depth)
    col = col + (AMBER[None, None, :] - col) * (0.30 * edge[..., None])
    col = col + (JADE[None, None, :] - col) * (0.22 * cp[..., None])

    # expanding rings, echoing the logo's pulse; distance in canvas-height units so they stay
    # circular on a 16:9 canvas
    for k in range(2):
        rt = (t + k * 0.5) % 1.0
        radius = 0.05 + 0.48 * rt
        dxc, dyc = xx / h - 0.60 * w / h, yy / h - 0.46
        ring = np.abs(np.sqrt(dxc * dxc + dyc * dyc) - radius)
        band = 1.0 - smoothstep(0.0, 0.0025 + 0.0035 * rt, ring)
        fade = math.sin(math.pi * rt) ** 2      # zero at the seam, so it never pops
        col = col + (JADE_LIGHT[None, None, :] - col) * (0.16 * fade * band[..., None])

    # finishing: vignette, left-side wash for the headline, grain
    r2 = (xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2
    vignette = np.clip(1.0 - 1.0 * r2, 0, 1)[..., None]
    wash = (0.46 + 0.54 * smoothstep(0.02, 0.72, xx / w))[..., None]
    col = col * (0.38 + 0.52 * vignette) * wash + BG_DEEP[None, None, :] * 0.20
    rng = np.random.default_rng(i)
    col = col + (rng.random((h, w, 1), dtype=np.float32) - 0.5) * 0.010
    return (np.clip(col, 0, 1) * 255).astype(np.uint8)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--frames", type=int, default=288)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out", default="frontend/public/hero")
    ap.add_argument("--crf", type=int, default=27)
    ap.add_argument("--preview", type=int, default=0, help="write N sample PNGs to /tmp instead")
    args = ap.parse_args()

    w, h = (int(x) for x in args.size.lower().split("x"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print(f"building terrain {w}x{h}...", flush=True)
    height, channels = build_terrain((w, h))
    shad = shade(height)
    dn = delta_mask((w, h))

    if args.preview:
        from PIL import Image

        for k in range(args.preview):
            idx = int(k * args.frames / args.preview)
            Image.fromarray(render_frame(idx, args.frames, height, channels, shad, (w, h), dn)) \
                .save(f"/tmp/hero_preview_{k}.png")
        print(f"wrote {args.preview} previews to /tmp")
        return 0

    import imageio_ffmpeg

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    mp4, webm = out / "terrapulse-hero.mp4", out / "terrapulse-hero.webm"

    def spawn(target, codec_args):
        # stdout/stderr MUST NOT be inherited: with a full stderr pipe the encoder blocks
        # mid-stream and the file silently ends up containing a single frame.
        return subprocess.Popen(
            [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{w}x{h}", "-r", str(args.fps), "-i", "-", *codec_args, str(target)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Encode one target at a time. Writing the same frames to two encoders concurrently starved
    # the pipe and both files were silently truncated to a handful of frames.
    jobs = (
        # The default x264 lookahead buffers ~288 full-res frames (~1.8 GB at 1080p) and the
        # OOM killer destroys the encoder mid-stream on a 2 GB machine. Bounding rc-lookahead,
        # ref frames and threads keeps RSS flat at a few hundred MB.
        ("mp4", mp4, ["-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf),
                      "-x264-params", "rc-lookahead=16:ref=3:bframes=3",
                      "-threads", "2", "-pix_fmt", "yuv420p", "-profile:v", "high",
                      "-movflags", "+faststart"]),
        ("webm", webm, ["-c:v", "libvpx-vp9", "-crf", "38", "-b:v", "0", "-row-mt", "1",
                        "-threads", "2", "-tile-columns", "2", "-pix_fmt", "yuv420p",
                        "-deadline", "good", "-cpu-used", "5"]),
    )
    from PIL import Image

    for name, target, codec_args in jobs:
        print(f"encoding {name}...", flush=True)
        proc = spawn(target, codec_args)
        for i in range(args.frames):
            frame = render_frame(i, args.frames, height, channels, shad, (w, h), dn)
            try:
                proc.stdin.write(frame.tobytes())
            except BrokenPipeError:
                err = proc.stderr.read().decode()[-400:]
                print(f"ENCODER FAILURE ({name}) at frame {i}: {err or 'broken pipe'}")
                return 1
            if i == 0:
                Image.fromarray(frame).save(out / "terrapulse-hero-poster.jpg",
                                            quality=82, optimize=True)
        proc.stdin.close()
        err = proc.stderr.read().decode()[-400:]
        proc.stderr.close()
        rc = proc.wait()
        if rc != 0:
            print(f"ENCODER FAILURE ({name}) exit {rc}: {err}")
            return 1
        # Verify the result rather than trusting the exit code.
        size_mb = target.stat().st_size / 1e6
        print(f"  wrote {target.name} ({size_mb:.2f} MB)", flush=True)
        if size_mb < 0.2:
            print("  WARNING: suspiciously small output — expected a few MB for 12s at 1080p")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
