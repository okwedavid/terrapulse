"""Sentinel-1 GRD preprocessing for water segmentation.

Pipeline: read VV/VH windows -> convert to dB -> speckle filter (Lee-style adaptive
averaging) -> local incident-angle-ish normalisation via percentile clipping -> stack.

Why this is not simply "threshold the backscatter": open water is specular and returns
almost nothing (very low dB), but so do smooth dry sand, tarmac, and radar shadow behind
buildings. Wind-roughened water, and water beneath emergent vegetation, return *high*
signal and look like land. A model that learns these confusions from labelled data
outperforms a fixed -17 dB threshold only if the training data covers them, which is
exactly what the evaluation reports on.
"""
from __future__ import annotations

import logging

import numpy as np
from scipy import ndimage

from app.providers.raster import read_window

log = logging.getLogger(__name__)


def to_db(dn: np.ndarray, nodata: float | None = None) -> np.ndarray:
    """GRD amplitude -> decibels. Values with no return are set to NaN, not 0 dB."""
    a = dn.astype("float32")
    if nodata is not None:
        a = np.where(a == nodata, np.nan, a)
    a = np.where(a <= 0, np.nan, a)
    return 10.0 * np.log10(np.maximum(a, 1e-10))


def lee_filter(img: np.ndarray, size: int = 5) -> np.ndarray:
    """Adaptive Lee speckle filter: smooths homogeneous areas, preserves edges."""
    img = np.where(np.isfinite(img), img, np.nan)
    nan_mask = ~np.isfinite(img)
    filled = np.where(nan_mask, np.nanmedian(img[np.isfinite(img)]) if np.isfinite(img).any() else 0.0, img)
    mean = ndimage.uniform_filter(filled, size=size)
    sq_mean = ndimage.uniform_filter(filled ** 2, size=size)
    var = np.maximum(sq_mean - mean ** 2, 0.0)
    noise_var = float(np.nanmedian(var)) if var.size else 1.0
    weight = var / (var + noise_var + 1e-9) if noise_var > 0 else np.zeros_like(var)
    out = mean + weight * (filled - mean)
    return np.where(nan_mask, np.nan, out)


def read_sar_patch(vv_url: str, vh_url: str | None, bounds: tuple[float, float, float, float],
                   *, size: int = 256, filter_size: int = 5) -> dict:
    """Read and preprocess a co-registered VV(/VH) patch over ``bounds`` (lon/lat)."""
    from rasterio.enums import Resampling

    vv_win = read_window(vv_url, bounds, max_size=size, resampling=Resampling.bilinear)
    vv_db = to_db(vv_win.data, vv_win.nodata)
    vv_f = lee_filter(vv_db, filter_size)
    layers = [vv_f]
    vh_f = None
    if vh_url:
        try:
            vh_win = read_window(vh_url, bounds, max_size=size, resampling=Resampling.bilinear)
            vh_db = to_db(vh_win.data, vh_win.nodata)
            vh_f = lee_filter(vh_db, filter_size)
            layers.append(vh_f)
        except Exception as exc:  # pragma: no cover - network variance
            log.warning("VH unavailable, continuing VV-only: %s", exc)
    stack = np.stack(layers, axis=0).astype("float32")
    # per-patch percentile stretch to reduce scene-to-scene calibration drift
    lo, hi = np.nanpercentile(stack, 2), np.nanpercentile(stack, 98)
    if np.isfinite(lo) and np.isfinite(hi) and hi > lo:
        stack = np.clip((stack - lo) / (hi - lo), 0, 1)
    return {
        "stack": np.nan_to_num(stack, nan=0.0),
        "vv_db": vv_f, "vh_db": vh_f,
        "valid": np.isfinite(vv_db),
        "valid_fraction": float(np.isfinite(vv_db).mean()),
        "stats": {
            "vv_db_p10": round(float(np.nanpercentile(vv_db, 10)), 2),
            "vv_db_p50": round(float(np.nanpercentile(vv_db, 50)), 2),
            "vv_db_p90": round(float(np.nanpercentile(vv_db, 90)), 2),
            "vh_db_p50": (round(float(np.nanpercentile(vh_f, 50)), 2) if vh_f is not None else None),
            "usable_fraction": round(float(np.isfinite(vv_db).mean()), 3),
        },
    }


# Calibrated, not assumed. The widely quoted -17 dB water threshold assumes a
# radiometrically calibrated product. On this Sentinel-1 RTC collection (noise-floor
# removal applied by the provider) the observed distribution over the eastern Niger Delta
# is: permanent water median -11.97 dB, dry land median -5.95 dB, and a Youden-optimal
# separator at -7.5 dB (water recall 0.83, 5% false positives on dry land). Using -17 dB
# here would have detected ~0% of water. The value and its derivation are reported
# alongside every threshold-baseline result.
CALIBRATED_WATER_DB = -7.5
TEXTBOOK_WATER_DB = -17.0


def fixed_threshold_water(vv_db: np.ndarray, threshold_db: float = CALIBRATED_WATER_DB) -> np.ndarray:
    """Classical SAR water baseline: VV below a threshold in dB.

    Kept as an explicit baseline because any ML claim must beat it on the same test set.
    """
    return (vv_db < threshold_db) & np.isfinite(vv_db)
