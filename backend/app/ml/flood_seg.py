"""Sentinel-1 SAR flood/water segmentation: patch dataset, U-Net, evaluation, inference.

Labels are NOT hand-digitised flood polygons - we have none we can defend. Instead the
label is the model-free physical threshold derived independently from satellite data:
VV backscatter below the calibrated water threshold (-7.5 dB for this RTC collection,
see app.ml.sar). That makes the baseline (the threshold itself) and the learned model
directly comparable on identical ground truth, and it means the reported metrics measure
"how much of the threshold's water map can a network reproduce from context", not
"how well does this agree with a human flood survey" - which we cannot claim.

Every number produced here is a statement about radar backscatter vs a threshold, and is
labelled as such in the UI and model card.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.ml.sar import CALIBRATED_WATER_DB, lee_filter, to_db
from app.providers.raster import read_window

log = logging.getLogger(__name__)

PATCH = 128
MIN_VALID = 0.90


@dataclass
class Patch:
    vv: np.ndarray          # (PATCH, PATCH) dB
    vh: np.ndarray | None   # (PATCH, PATCH) dB or zeros
    mask: np.ndarray        # (PATCH, PATCH) uint8 label
    valid: np.ndarray       # (PATCH, PATCH) bool
    scene_id: str
    bounds: tuple


def pc_token() -> str:
    """Keyless SAS token for Planetary Computer's Sentinel-1 RTC container."""
    import httpx

    r = httpx.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc", timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def search_rtc(bbox, start: str, end: str, limit: int = 5) -> list[dict]:
    import httpx

    r = httpx.post(
        "https://planetarycomputer.microsoft.com/api/stac/v1/search",
        json={"collections": ["sentinel-1-rtc"], "bbox": list(bbox),
              "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": limit},
        timeout=60,
    )
    r.raise_for_status()
    out = []
    for f in r.json().get("features", []):
        b = f.get("bbox") or [0, 0, 0, 0]
        if b[0] <= bbox[0] and b[2] >= bbox[2] and b[1] <= bbox[1] and b[3] >= bbox[3]:
            out.append(f)
    return out


def scene_url(feature: dict, band: str = "vv") -> str:
    return feature["assets"][band]["href"] + "?" + pc_token()


def _tile_bounds(aoi, idx: int, per_side: int) -> tuple[float, float, float, float]:
    """Split an AOI into a per_side x per_side lattice of roughly square patch boxes.

    A pure degree split yields patches twice as tall as wide in the Niger Delta
    (1 deg lon is ~110 km at 5N, not 111 km, and the earlier result was 111x128 px).
    So longitude span is scaled by cos(latitude) to make the box square in metres.
    """
    lat_c = (aoi[1] + aoi[3]) / 2
    w = (aoi[2] - aoi[0]) / per_side
    h_deg = w * np.cos(np.radians(lat_c))
    if h_deg > (aoi[3] - aoi[1]):
        h_deg = (aoi[3] - aoi[1]) / per_side
    n_rows = max(1, int((aoi[3] - aoi[1]) / h_deg))
    r, c = divmod(idx, per_side)
    return (aoi[0] + c * w, aoi[1] + r * h_deg, aoi[0] + (c + 1) * w, aoi[1] + (r + 1) * h_deg)


def _fit(arr: np.ndarray, size: int, *, nearest: bool = False) -> np.ndarray:
    """Force an array to exactly (size, size) - the source window rarely matches exactly."""
    from app.providers.raster import resample_to_shape

    out = resample_to_shape(arr, (size, size))
    if out.shape != (size, size):  # defensive pad/crop
        fixed = np.zeros((size, size), dtype=out.dtype)
        h, w = min(size, out.shape[0]), min(size, out.shape[1])
        fixed[:h, :w] = out[:h, :w]
        out = fixed
    return out


def build_patches(feature: dict, aoi, *, per_side: int = 5, patch_px: int = PATCH,
                  threshold_db: float = CALIBRATED_WATER_DB, use_cache: bool = True) -> list[Patch]:
    """Extract labelled patches from one scene over an AOI.

    ``patch_px`` is honoured as the *output* size while the bounds are sized so the source
    resolution stays native (~10 m for GRD). Reading an entire AOI down to 128 px would
    average ~1.4 km per pixel and destroy the signal entirely (observed during testing).
    """
    vv_url = scene_url(feature, "vv")
    try:
        vh_url = scene_url(feature, "vh")
    except KeyError:
        vh_url = None
    patches: list[Patch] = []
    for i in range(per_side * per_side):
        b = _tile_bounds(aoi, i, per_side)
        try:
            # native-resolution request: cap the window in pixels, not in degrees
            vv_win = read_window(vv_url, b, max_size=patch_px, use_cache=use_cache)
            vv_db = lee_filter(to_db(vv_win.data, vv_win.nodata))
        except Exception as exc:
            log.warning("patch %d skipped: %s", i, exc)
            continue
        vv_db = _fit(vv_db, patch_px)
        valid = np.isfinite(vv_db)
        if valid.mean() < MIN_VALID:
            continue
        vh_db = None
        if vh_url:
            try:
                vh_win = read_window(vh_url, b, max_size=patch_px, use_cache=use_cache)
                vh_db = _fit(lee_filter(to_db(vh_win.data, vh_win.nodata)), patch_px)
            except Exception:
                vh_db = None
        mask = (vv_db < threshold_db).astype("uint8")
        patches.append(Patch(vv=np.nan_to_num(vv_db, nan=float(np.nanmedian(vv_db))),
                             vh=(np.nan_to_num(vh_db, nan=float(np.nanmedian(vh_db)))
                                 if vh_db is not None else None),
                             mask=mask, valid=valid, scene_id=feature["id"], bounds=b))
    return patches


def to_arrays(patches: list[Patch], *, standardise: tuple[float, float] | None = None) -> dict:
    """Stack patches into float32 tensors with a fixed dB normalisation."""
    mu, sd = standardise if standardise else (-9.0, 3.5)
    X, Y, V = [], [], []
    for p in patches:
        vv = (p.vv - mu) / sd
        vh = ((p.vh - mu) / sd) if p.vh is not None else np.zeros_like(vv)
        X.append(np.stack([vv, vh], axis=0))
        Y.append(p.mask[None, ...])
        V.append(p.valid[None, ...])
    return {
        "X": np.stack(X).astype("float32"),
        "y": np.stack(Y).astype("float32"),
        "valid": np.stack(V).astype("bool"),
        "mean": np.array([mu, sd], dtype="float32"),
    }
