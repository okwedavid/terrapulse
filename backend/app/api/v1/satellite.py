"""Satellite Vision: scene search, SAR water inference, model card."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import general_limiter
from app.config import get_settings
from app.providers.source_registry import SOURCES
from app.providers.stac import StacProvider, s3_to_https

log = logging.getLogger(__name__)
router = APIRouter(prefix="/satellite", tags=["satellite"], dependencies=[Depends(general_limiter)])


@router.get("/scenes", summary="Search satellite scenes (STAC)")
def search_scenes(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    half_deg: float = Query(default=0.2, gt=0.001, le=2.0),
    platform: str = Query(default="sentinel-1", pattern="^(sentinel-1|sentinel-2)$"),
    start: str | None = Query(default=None, description="ISO date"),
    end: str | None = Query(default=None, description="ISO date"),
    max_cloud: float = Query(default=40, ge=0, le=100),
    limit: int = Query(default=8, ge=1, le=30),
):
    bbox = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
    p = StacProvider()
    try:
        scenes = (p.search_sentinel1(bbox, start=start, end=end, limit=limit)
                  if platform == "sentinel-1"
                  else p.search_sentinel2(bbox, start=start, end=end, max_cloud=max_cloud, limit=limit))
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"STAC search unavailable: {str(exc)[:200]}") from exc
    src = "sentinel1_grd" if platform == "sentinel-1" else "sentinel2_l2a"
    return {
        "bbox": bbox, "platform": platform, "count": len(scenes),
        "scenes": [s.as_dict() for s in scenes],
        "provenance": {"source_id": src, "licence": SOURCES[src].licence,
                       "attribution": SOURCES[src].attribution},
    }


@router.post("/water/infer", summary="Predict water extent from Sentinel-1 SAR for a window")
def infer_water(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    half_deg: float = Query(default=0.015, gt=0.002, le=0.08),
):
    """Runs the U-Net on a live Sentinel-1 RTC window and returns a water mask.

    The mask is a model *prediction* derived from radar backscatter, not an observed flood
    map or an official inundation extent.
    """
    settings = get_settings()
    weights = settings.resolved_model_dir / "flood_segmentation_unet_v1.pt"
    if not weights.exists():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "segmentation model not trained; run `make train-segmentation`")
    import numpy as np

    from app.ml.flood_seg import search_rtc, scene_url
    from app.ml.sar import CALIBRATED_WATER_DB, lee_filter, to_db
    from app.providers.raster import read_window

    bbox = (lon - half_deg, lat - half_deg, lon + half_deg, lat + half_deg)
    scenes = search_rtc(bbox, "2024-01-01", "2024-12-31", limit=3)
    if not scenes:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "No Sentinel-1 RTC scene covers this window for 2024")
    scene = scenes[0]
    try:
        vv_url = scene_url(scene, "vv")
        vv_win = read_window(vv_url, bbox, max_size=128)
    except Exception as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"Sentinel-1 read failed: {str(exc)[:200]}") from exc
    vv_db = lee_filter(to_db(vv_win.data, vv_win.nodata))
    if not np.isfinite(vv_db).any():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "window contains no valid radar pixels")

    import torch

    from app.ml.unet import UNet

    art = torch.load(weights, map_location="cpu", weights_only=True)
    model = UNet(**art["arch"])
    model.load_state_dict(art["state_dict"])
    model.eval()
    norm = art.get("normalisation", {"mean_db": -9.0, "sd_db": 3.5})
    vv = np.nan_to_num((vv_db - norm["mean_db"]) / norm["sd_db"], nan=0.0)

    def fit(a):
        from app.providers.raster import resample_to_shape

        return resample_to_shape(a, (128, 128))

    x = np.stack([fit(vv), np.zeros((128, 128), dtype="float32")])[None].astype("float32")
    import time

    t0 = time.perf_counter()
    with torch.no_grad():
        prob = torch.sigmoid(model(torch.from_numpy(x))).numpy()[0, 0]
    latency_ms = (time.perf_counter() - t0) * 1000

    pred = prob > 0.5
    cell_km2 = ((bbox[2] - bbox[0]) * 111.32 * (bbox[3] - bbox[1]) * 111.32) / (128 * 128)
    return {
        "bbox": bbox,
        "scene": {"id": scene["id"], "acquired_at": scene["properties"].get("datetime"),
                  "platform": scene["properties"].get("platform")},
        "mask": {"shape": [128, 128], "values": pred.astype("int8").tolist()},
        "probability_png_base64": _png_b64(prob),
        "statistics": {
            "water_fraction": round(float(pred.mean()), 4),
            "water_area_km2": round(float(pred.mean()) * cell_km2 * 128 * 128 / max(1e-9, 1), 3),
            "mean_probability": round(float(prob.mean()), 4),
            "vv_db_median": round(float(np.nanmedian(vv_db)), 2),
        },
        "threshold_baseline": {
            "threshold_db": CALIBRATED_WATER_DB,
            "water_fraction": round(float((vv_db < CALIBRATED_WATER_DB).mean()), 4),
        },
        "inference_ms": round(latency_ms, 2),
        "model": {"id": "flood_segmentation_unet_v1", "architecture": art["arch"],
                  "label_threshold_db": art.get("label_threshold_db")},
        "kind": "predicted",
        "caveats": [
            "Model prediction from radar backscatter - not an observed flood map.",
            "Trained against a calibrated -7.5 dB threshold, not a field survey.",
            "Wind-roughened water and water under vegetation can be missed.",
        ],
        "provenance": {"source_id": "sentinel1_grd", "licence": SOURCES["sentinel1_grd"].licence,
                       "attribution": SOURCES["sentinel1_grd"].attribution},
    }


def _png_b64(arr) -> str:
    """Encode a 0..1 array as a base64 PNG for direct <img> display."""
    import base64
    import io

    import numpy as np
    from PIL import Image

    img = (np.clip(arr, 0, 1) * 255).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(img, mode="L").save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


@router.get("/model-card", summary="Segmentation model card with real metrics")
def model_card():
    settings = get_settings()
    card_path = settings.resolved_artifacts_dir / "reports" / "segmentation_eval.json"
    weights = settings.resolved_model_dir / "flood_segmentation_unet_v1.pt"
    if not card_path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No evaluation report; run training first")
    report = json.loads(Path(card_path).read_text())
    report["weights_present"] = weights.exists()
    report["weights_mb"] = round(weights.stat().st_size / 1e6, 2) if weights.exists() else None
    return report
