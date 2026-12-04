"""Health, readiness, metrics and system information."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Response

from app import __version__
from app.config import get_settings
from app.db.session import check_database

router = APIRouter(tags=["system"])
STARTED = time.time()


@router.get("/health", summary="Liveness probe")
def health():
    return {"status": "ok", "version": __version__, "uptime_s": round(time.time() - STARTED, 1)}


@router.get("/ready", summary="Readiness probe (database + model availability)")
def ready(response: Response):
    s = get_settings()
    db = check_database()
    from app.ml.inference import model_path

    model_ok = model_path().exists()
    checks = {
        "database": db,
        "susceptibility_model": {"present": model_ok, "path": str(model_path().name)},
        "data_mode": s.data_mode,
        "network_enabled": s.allow_network,
    }
    critical_ok = db["database"] == "up"
    degraded = critical_ok and not model_ok
    status = "ok" if critical_ok and model_ok else ("degraded" if degraded else "down")
    if not critical_ok:
        response.status_code = 503
    response.headers["Cache-Control"] = "no-store"
    return {"status": status, "checks": checks}


@router.get("/info", summary="Configured capabilities")
def info():
    s = get_settings()
    return {
        "name": s.app_name,
        "version": __version__,
        "env": s.env,
        "data_mode": s.data_mode,
        "features": {
            "susceptibility_model": model_path_exists(),
            "segmentation_model": _seg_exists(),
            "grounded_assistant": True,
            "llm_provider": s.llm_provider,
            "notifications": s.notification_provider,
            "redis_cache": bool(s.redis_url),
        },
        "focus_region": {"country": "Nigeria", "regions": ["Niger Delta", "Benue floodplain"]},
        "safety": s.validate_production(),
    }


def model_path_exists() -> bool:
    from app.ml.inference import model_path

    return model_path().exists()


def _seg_exists() -> bool:
    from app.config import get_settings as gs

    return (gs().resolved_model_dir / "flood_segmentation_unet_v1.pt").exists()
