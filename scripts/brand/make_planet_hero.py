"""Procedural hero backdrop for TerraPulse - the art direction from the brand mockups.

The reference boards show one idea repeatedly: a dark, near-black teal field; the curved limb of
a planet low in frame with a thin, incandescent atmosphere catching the sun; and, along that limb,
city light trails and a warm horizon glow. Everything else (dashboards, satellites) sits *on* that
composition. This file draws the background only, at full 1920x1080, with the left third kept
deliberately calm and dark so headline copy stays legible on top of it.

It is fully procedural (numpy), periodic in `t` at the frame level, so the encoded clip loops
without a cross-fade, and it renders in about a minute on a laptop CPU.

Composition, left to right:
    left   deep space + faint starfield (text lives here)
    centre the planet limb curving up from bottom-centre, atmosphere rim glowing cyan-white
    right  the "term" boundary - warm amber sunrise bleed, aurora ribbons, city lights and
           arterial light trails following the surface

Usage:
    python scripts/brand/make_planet_hero.py --preview 4
    python scripts/brand/make_planet_hero.py --size 1920x1080 --frames 288 --fps 24
"""
from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

import numpy as np

# --------------------------------------------------------------------------- palette
# sRGB 0..1, tuned against the brand boards: near-black teal space, cyan atmosphere,
# jade growth, amber sunrise.
SPACE_TOP = np.array([0.012, 0.031, 0.043])      # almost black, cool
SPACE_BOTTOM = np.array([0.020, 0.070, 0.078])   # teal lift toward the limb
DEEP_OCEAN = np.array([0.012, 0.062, 0.078])
OCEAN = np.array([0.020, 0.118, 0.135])
LAND = np.array([0.055, 0.180, 0.150])
LAND_LIT = np.array([0.105, 0.290, 0.205])
ATMO_CORE = np.array([0.780, 0.980, 1.000])      # white-hot rim
ATMO_CYAN = np.array([0.180, 0.760, 0.860])
ATMO_JADE = np.array([0.180, 0.820, 0.560])
SUN = np.array([1.000, 0.760, 0.420])            # sunrise amber
SUN_HOT = np.array([1.000, 0.900, 0.720])
CITY = np.array([1.000, 0.840, 0.560])
TRAIL = np.array([1.000, 0.720, 0.360])


# --------------------------------------------------------------------------- noise
def _smooth(t: np.ndarray) -> np.ndarray:
    return t * t * (3.0 - 2.0 * t)


def value_noise(shape: tuple[int, int], res: int, rng: np.random.Generator) -> np.ndarray:
    """Bilinear value-noise octave with smoothstep weights (no visible lattice seams)."""
    h, w = shape
    grid = rng.random((res + 1, res + 1)).astype(np.float32)
    ys = np.linspace(0, res, h, endpoint=False)
    xs = np.linspace(0, res, w, endpoint=False)
    y0, x0 = ys.astype(np.int32), xs.astype(np.int32)
    fy = _smooth((ys - y0).astype(np.float32))[:, None]
    fx = _smooth((xs - x0).astype(np.float32))[None, :]
    a = grid[np.ix_(y0, x0)]
    b = grid[np.ix_(y0, x0 + 1)]
    c = grid[np.ix_(y0 + 1, x0)]
    d = grid[np.ix_(y0 + 1, x0 + 1)]
    top = a + (b - a) * fx
    bot = c + (d - c) * fx
    return top + (bot - top) * fy


def fbm(shape: tuple[int, int], octaves: int, res: int, rng: np.random.Generator,
        persistence: float = 0.5) -> np.ndarray:
    out = np.zeros(shape, np.float32)
    amp, total = 1.0, 0.0
    for _ in range(octaves):
        out += value_noise(shape, res, rng) * amp
        total += amp
        amp *= persistence
        res *= 2
    return out / total


def _box_blur(a: np.ndarray, radius: int) -> np.ndarray:
    """Separable box blur; two passes approximate a gaussian closely enough for bloom."""
    if radius < 1:
        return a
    out = a.astype(np.float32, copy=True)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(out, pad, mode="edge")
        cs = np.cumsum(padded, axis=axis, dtype=np.float32)
        n = 2 * radius + 1
        if axis == 0:
            out = (cs[n - 1:, :] - np.vstack([np.zeros((1, cs.shape[1]), np.float32), cs[:-n, :]])) / n
        else:
            out = (cs[:, n - 1:] - np.hstack([np.zeros((cs.shape[0], 1), np.float32), cs[:, :-n]])) / n
    return out


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    """Smooth ramp, valid for descending edges too (edge1 < edge0 gives an inverted ramp).

    The span is guarded on its magnitude, not on max(span, eps): clamping a negative span up to
    a positive epsilon turned every descending ramp in this file into a near-zero mask, which is
    why the aurora silently rendered as pure black on the first pass.
    """
    span = edge1 - edge0
    if abs(span) < 1e-6:
        span = 1e-6 if span >= 0 else -1e-6
    t = np.clip((x - edge0) / span, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# --------------------------------------------------------------------------- static scene
class Scene:
    """Everything that does not change between frames.

    Memory note: this box has ~1 GB of headroom, and a full-HD float32 plane is 8.3 MB, so the
    number of *stored* maps matters. The surface texture is baked once into a single RGB plane
    (terrain, coastline and cloud tint combined) instead of the five separate masks the first
    version kept, and derived quantities are recomputed per frame into preallocated buffers.
    """

    def __init__(self, size: tuple[int, int]):
        w, h = size
        self.w, self.h = w, h
        rng = np.random.default_rng(20261204)

        # Grid coordinates as float32 (np.mgrid yields float64, which would double the cost).
        self.y = np.repeat(np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None], w, axis=1)
        self.x = np.repeat(np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :], h, axis=0)

        # --- planet geometry: disc whose top edge is the limb ------------------------------
        # Centre sits far below the frame so the visible limb is a shallow, cinematic arc.
        self.cx, self.cy = 0.60 * w, 3.55 * h
        radius = 3.16 * h
        self.radius = radius
        dx = (self.x * w - self.cx) / radius
        dy = (self.y * h - self.cy) / radius
        r = np.sqrt(dx * dx + dy * dy)
        self.surface = (r < 1.0).astype(np.float32)
        # height above the limb, in pixels (positive = space)
        self.above_px = (r - 1.0) * radius
        del dx, dy, r

        # --- atmosphere masks ---------------------------------------------------------------
        # These must be gated on the *sign* of the altitude: clipping negative altitude to zero
        # makes every pixel of the lit surface evaluate as "rim", which floods the lower half of
        # the frame with white.
        up = np.clip(self.above_px, 0.0, None)
        down = np.clip(-self.above_px, 0.0, None)
        self.rim = (np.exp(-(up / (0.0034 * h)) ** 1.7) * (1.0 - self.surface)).astype(np.float32)
        self.halo = (np.exp(-(up / (0.048 * h)) ** 1.5) * (1.0 - self.surface)).astype(np.float32)
        self.inner = (np.exp(-down / (0.011 * h)) * self.surface).astype(np.float32)
        del up, down

        # --- day/night terminator ----------------------------------------------------------
        # Driven by *screen* x, not by the angle around the disc: with a radius 3x the frame
        # height the visible arc spans only ~20 degrees, so an angle-based ramp put the whole
        # terminator outside the frame and lit everything evenly.
        tangent = self.x + 0.16 * (self.y - 0.42)
        self.day = smoothstep(0.22, 1.05, tangent).astype(np.float32)
        # Warm band right at the terminator: sunrise, not noon.
        self.warm = (np.exp(-((tangent - 0.66) ** 2) / 0.055) * 0.85 + 0.05).astype(np.float32)
        del tangent

        # Brightness falls away rapidly with depth below the limb: the visible surface is a thin
        # lit sliver, not a lit hemisphere. Without this the frame's lower half goes white.
        depth = np.clip(-self.above_px / radius, 0.0, None)   # 0 at the limb, 1 at the core
        # Two-term falloff: a bright 1-2% band right under the limb, then a long, dim body so the
        # planet still has form. Too little of the second term and the frame reads as a black
        # rectangle with a glowing edge.
        self.depth_light = ((np.exp(-depth / 0.022) * 1.05 + np.exp(-depth / 0.55) * 0.26)
                            * self.surface).astype(np.float32)
        del depth

        # --- surface texture, baked into one RGB plane -------------------------------------
        land_field = fbm((h, w), 6, 3, rng, 0.58)
        land = smoothstep(0.44, 0.58, land_field)
        coast = np.exp(-((land_field - 0.51) / 0.012) ** 2)
        del land_field
        relief = (fbm((h, w), 6, 10, rng, 0.55) - 0.5) * 2.0
        clouds = smoothstep(0.54, 0.78, fbm((h, w), 5, 4, rng, 0.52))

        ocean = DEEP_OCEAN + (OCEAN - DEEP_OCEAN) * np.clip(0.5 + 0.55 * relief, 0, 1)[..., None]
        veg = LAND + (LAND_LIT - LAND) * np.clip(0.30 + 0.75 * relief, 0, 1)[..., None]
        surf = ocean + (veg - ocean) * (land * 0.95)[..., None]
        surf += (coast * 0.10)[..., None] * np.array([0.45, 0.85, 0.72], np.float32)
        surf += (clouds * 0.20)[..., None] * np.array([0.82, 0.93, 0.96], np.float32)
        surf += (relief * 0.03)[..., None]
        self.surface_rgb = np.clip(surf, 0, 1).astype(np.float32)
        del ocean, veg, surf, land, coast, relief, clouds

        # --- stars ------------------------------------------------------------------------
        stars = np.zeros((h, w), np.float32)
        count = int(w * h / 2600)
        sx = rng.integers(0, w, count)
        sy = rng.integers(0, int(h * 0.66), count)
        mag = rng.random(count).astype(np.float32) ** 3.4
        stars[sy, sx] = 0.30 + mag
        for _ in range(22):
            px, py = int(rng.integers(0, w)), int(rng.integers(0, int(h * 0.55)))
            rr = int(rng.integers(2, 4))
            y0, y1 = max(0, py - rr * 3), min(h, py + rr * 3 + 1)
            x0, x1 = max(0, px - rr * 3), min(w, px + rr * 3 + 1)
            gy, gx = np.mgrid[y0:y1, x0:x1]
            d = np.hypot(gx - px, gy - py) / (rr * 3)
            stars[y0:y1, x0:x1] += (np.exp(-d * d * 3.0) * 0.40).astype(np.float32)
        stars *= smoothstep(0.0, 0.12, np.clip(self.above_px, 0, None) / max(1.0, 0.05 * h))
        self.stars = np.clip(stars, 0, 1.6).astype(np.float32)
        del stars, sx, sy, mag

        # --- city lights: only on the night side, hugging the limb -------------------------
        # Placed in *screen* space along the visible arc. Walking angles around the full circle
        # (the first attempt) put almost every cluster off-canvas, because the visible arc is
        # only a few degrees wide.
        def limb_y(xs: np.ndarray) -> np.ndarray:
            dxs = (xs * w - self.cx) / radius
            return self.cy - np.sqrt(np.clip(radius * radius - (radius * dxs) ** 2, 0, None))

        cities = np.zeros((h, w), np.float32)
        # A few big conurbations plus a long tail of small towns: a coastline population pattern,
        # not a uniform string of equal beads.
        for k in range(44):
            scale = 1.0 if k < 7 else (0.62 if k < 18 else 0.34)
            cxp = (0.02 + 0.60 * rng.random() ** 1.08) * w
            cyp = float(limb_y(np.array([cxp / w]))[0]) + (0.005 + 0.030 * rng.random() ** 1.5) * h
            spread = (0.0035 + rng.random() * 0.0070) * h * scale
            n_dots = int((28 if scale > 0.9 else 12) * (1.0 + rng.random()))
            ox = rng.normal(0, spread * 1.9, n_dots)
            oy = rng.normal(0, spread * 0.75, n_dots)
            xs = np.clip((cxp + ox).astype(np.int32), 0, w - 1)
            ys = np.clip((cyp + oy).astype(np.int32), 0, h - 1)
            np.add.at(cities, (ys, xs), ((0.25 + 0.75 * rng.random(n_dots))
                                        * (0.9 if scale > 0.9 else 0.6)).astype(np.float32))
            if scale > 0.9:
                for _ in range(2):
                    a0 = (0.08 + 0.30 * rng.random()) * (1 if rng.random() > 0.5 else -1)
                    length = spread * (2.5 + rng.random() * 3.0)
                    steps = np.linspace(0.1, 1.0, 120)
                    px = (cxp + np.cos(a0) * length * steps).astype(np.int32)
                    py = (cyp + np.sin(a0) * length * steps * 0.5).astype(np.int32)
                    ok = (px >= 0) & (px < w) & (py >= 0) & (py < h)
                    np.add.at(cities, (py[ok], px[ok]), 0.10)

        # Bloom: tight core plus a wide faint halo. Single pixels read as noise; bloomed points
        # read as lit settlements seen from orbit.
        r_core = max(1, int(h * 0.0016))
        r_wide = max(2, int(h * 0.0075))
        wide = _box_blur(cities, r_wide)
        glow = _box_blur(cities, r_core) * 1.5 + wide * 0.55 + _box_blur(wide, r_wide) * 0.35
        del wide
        cities = cities * 0.55 + glow * 1.15
        del glow
        cities *= np.exp(-np.clip(-self.above_px, 0, None) / (0.050 * h))
        cities *= (1.0 - self.day) ** 0.9
        self.cities = np.clip(cities, 0, 1.6).astype(np.float32)
        del cities

        # --- aurora ribbons, night side only ---------------------------------------------
        wobble = (np.sin(self.x * 5.0 * np.pi) * 0.5 + np.sin(self.x * 11.5 * np.pi + 2.1) * 0.25)
        centre = 0.15 + 0.045 * wobble
        thick = 0.042 + 0.016 * np.sin(self.x * 3.1 * np.pi)
        band = np.exp(-((self.y - centre) / thick) ** 2)
        band *= fbm((h, w), 4, 7, rng) ** 1.4 * 3.4
        band *= smoothstep(0.34, 0.02, self.x)          # left only, smooth tail
        band *= smoothstep(0.0, 0.08, self.y) * smoothstep(0.34, 0.10, self.y)
        self.aurora = band.astype(np.float32)
        del band, wobble, centre, thick

        # --- vignette + calm left column (where the headline sits) -------------------------
        vig = 1.0 - 0.55 * (((self.x - 0.66) ** 2) / 0.55 + ((self.y - 0.50) ** 2) / 1.1)
        vig = np.clip(vig, 0.25, 1.0)
        # This has to be a smooth ramp: a hard `x < 0.42` step drew a visible vertical seam.
        vig *= 1.0 - 0.34 * smoothstep(0.62, 0.10, self.x) ** 1.4
        vig *= 1.0 - 0.26 * np.exp(-((self.y - 0.62) / 0.55) ** 2) * smoothstep(0.80, 0.10, self.x)
        self.shade = vig.astype(np.float32)
        del vig

        # Preallocated per-frame working buffers keep peak memory flat while encoding.
        self._buf_rgb = np.empty((h, w, 3), np.float32)
        self._buf_a = np.empty((h, w), np.float32)
        self._buf_b = np.empty((h, w), np.float32)
        self._buf_c = np.empty((h, w), np.float32)


# --------------------------------------------------------------------------- frame render
def render(scene: Scene, t: float, frames: int) -> np.ndarray:
    """Render one frame. `t` in [0,1) is the loop phase; every mover is periodic in it."""
    h, w = scene.h, scene.w
    phase = 2.0 * math.pi * t

    # 1. space: near-black with a teal lift toward the limb -------------------------------
    img = scene._buf_rgb
    img[:] = SPACE_TOP
    img += (SPACE_BOTTOM - SPACE_TOP) * (scene.y[..., None] ** 1.6)

    # 2. starfield, gently twinkling (periodic, so the loop is seamless) ------------------
    tw = scene._buf_a
    np.multiply(np.sin(phase * 2.0 + scene.x * 13.0), 0.18, out=tw)
    tw += 0.82
    tw *= scene.stars
    img += tw[..., None] * np.array([0.78, 0.88, 0.98], np.float32) * 0.50

    # 3. aurora ---------------------------------------------------------------------------
    np.multiply(np.sin(phase + scene.x * 4.0), 0.45, out=tw)
    tw += 0.55
    tw *= scene.aurora
    img += tw[..., None] * np.array([0.06, 0.36, 0.29], np.float32) * 2.8
    img += (scene.aurora ** 3)[..., None] * np.array([0.20, 0.66, 0.50], np.float32) * 0.7

    # 4. planet surface: bake * light ------------------------------------------------
    shift = int(round(t * 30))
    light = scene._buf_a
    np.multiply(scene.day, 0.10 + 1.15 * scene.depth_light, out=light)
    light += 0.62 * (scene.inner * (1.0 - scene.day))
    np.clip(light, 0.0, 2.0, out=light)
    inv = 1.0 - scene.surface
    for c in range(3):
        surf_c = scene.surface_rgb[:, :, c]
        rolled = np.roll(surf_c * light, shift, axis=1)
        img[:, :, c] = img[:, :, c] * inv + rolled

    # 5. sunrise: bloom just above the limb, plus a horizontal haze streak ----------------
    sun_x, sun_y = 0.82, 0.50
    sun_d = scene._buf_a
    np.subtract(scene.x * 1.35, sun_x * 1.35, out=sun_d)
    np.multiply(sun_d, sun_d, out=sun_d)
    np.subtract(scene.y, sun_y, out=scene._buf_b)
    np.multiply(scene._buf_b, scene._buf_b, out=scene._buf_b)
    sun_d += scene._buf_b
    np.sqrt(sun_d, out=sun_d)
    glow = scene._buf_b
    np.multiply(sun_d, -1.0 / 0.075, out=glow)
    np.exp(glow, out=glow)
    np.multiply(glow, glow, out=glow)
    glow *= 0.48
    glow += 0.22 * np.exp(-sun_d / 0.42)
    img += glow[..., None] * SUN
    img += (np.exp(-(sun_d / 0.011) ** 2) * 1.15)[..., None] * SUN_HOT
    np.abs(scene.y - sun_y, out=scene._buf_c)
    streak = np.exp(-(scene._buf_c / 0.020) ** 2)
    streak *= np.exp(-((scene.x - sun_x) / 0.34) ** 2)
    img += (streak * 0.16)[..., None] * SUN

    # 6. atmosphere: hot rim, cyan falloff, wide jade halo -------------------------------
    breath = 0.93 + 0.07 * math.sin(phase)
    tint_mix = (scene.day[..., None] * np.array([1.00, 0.86, 0.70], np.float32)
                + (1.0 - scene.day[..., None]) * np.array([0.50, 0.90, 1.00], np.float32))
    atmo = scene._buf_c
    np.multiply(scene.halo, 0.55, out=atmo)
    atmo += scene.rim * 1.05
    img += atmo[..., None] * tint_mix * (breath * (0.30 + 0.70 * scene.day))[..., None]
    img += (scene.halo ** 2 * 0.42 * breath)[..., None] * ATMO_JADE
    img += (scene.inner * (0.22 + 0.10 * scene.day))[..., None] * ATMO_CYAN

    # 7. city lights + a flare tracking the sunrise along the limb ----------------------
    flicker = 0.90 + 0.10 * np.sin(phase * 3.0 + scene.cities * 11.0)
    img += (scene.cities * flicker)[..., None] * CITY * 0.80
    img += (scene.cities ** 0.6 * flicker * 0.16)[..., None] * np.array([1.0, 0.55, 0.26], np.float32)
    sweep_a = 0.5 + 0.5 * math.sin(phase - math.pi / 2)
    trail = np.exp(-((scene.x - (0.15 + 0.65 * sweep_a)) / 0.085) ** 2) * scene.rim
    img += (trail * 0.35)[..., None] * TRAIL

    # 8. vignette, calm column, grain, soft shoulder ------------------------------------
    img *= scene.shade[..., None]
    rng = np.random.default_rng(int(t * 997) + 11)
    g = rng.random((h // 3 + 1, w // 3 + 1)).astype(np.float32)
    g = np.repeat(np.repeat(g, 3, axis=0), 3, axis=1)[:h, :w]
    img += (g[..., None] - 0.5) * 0.010
    del g
    np.divide(img, 1.0 + img * 0.35, out=img)
    np.clip(img, 0.0, 1.0, out=img)
    img *= 255.0
    return img.astype(np.uint8)


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--frames", type=int, default=288)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out", default="frontend/public/hero")
    ap.add_argument("--crf", type=int, default=26)
    ap.add_argument("--preview", type=int, default=0, help="render N stills to /tmp instead")
    ap.add_argument("--poster", action="store_true", help="rewrite the poster still")
    ap.add_argument("--codecs", default="mp4,webm",
                    help="comma-separated encoders to run. The build box has ~1 GB of headroom, so "
                         "the encoders are run in separate passes rather than streaming the same "
                         "frames into x264 and libvpx at once (which got the process OOM-killed).")
    args = ap.parse_args()

    w, h = (int(v) for v in args.size.lower().split("x"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print(f"building scene {w}x{h} ...", flush=True)
    scene = Scene((w, h))

    if args.preview:
        from PIL import Image

        for k in range(args.preview):
            t = k / max(1, args.preview)
            Image.fromarray(render(scene, t, args.frames)).save(f"/tmp/planet_preview_{k}.png")
            print("wrote", f"/tmp/planet_preview_{k}.png")
        return 0

    try:
        import imageio_ffmpeg

        ff = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        print("ffmpeg not found:", exc)
        return 1

    mp4 = out / "terrapulse-hero.mp4"
    webm = out / "terrapulse-hero.webm"

    def encoder(target: Path, codec: list[str]) -> subprocess.Popen:
        return subprocess.Popen(
            [ff, "-y", "-loglevel", "error",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(args.fps), "-i", "-",
             *codec, str(target)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )

    want = {c.strip() for c in args.codecs.split(",") if c.strip()}
    p_mp4 = encoder(mp4, ["-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf),
                          "-threads", "2", "-pix_fmt", "yuv420p", "-profile:v", "high",
                          "-movflags", "+faststart"]) if "mp4" in want else None
    p_webm = encoder(webm, ["-c:v", "libvpx-vp9", "-crf", "40", "-b:v", "0", "-threads", "1",
                            "-pix_fmt", "yuv420p", "-deadline", "good", "-cpu-used", "5"]) \
        if "webm" in want else None

    poster = not (out / "terrapulse-hero-poster.jpg").exists() or args.poster
    for i in range(args.frames):
        frame = render(scene, i / args.frames, args.frames)
        if p_mp4:
            p_mp4.stdin.write(frame.tobytes())
        if p_webm:
            p_webm.stdin.write(frame.tobytes())
        if poster:
            from PIL import Image

            Image.fromarray(frame).save(out / "terrapulse-hero-poster.jpg", quality=84, optimize=True)
            poster = False
        if i % 24 == 0:
            print(f"  frame {i}/{args.frames}", flush=True)

    bad = []
    for name, proc in (("mp4", p_mp4), ("webm", p_webm)):
        if proc is None:
            continue
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        err = proc.stderr.read().decode()[-600:]
        proc.stderr.close()
        rc = proc.wait()
        if rc != 0:
            bad.append(f"{name} exited {rc}: {err.strip()[:300]}")
    if bad:
        for b in bad:
            print("ENCODER FAILURE:", b)
        return 1
    for f in (mp4, webm):
        if f.exists():
            print(f"wrote {f} ({f.stat().st_size / 1e6:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
