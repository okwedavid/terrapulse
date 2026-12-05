"""TerraPulse FastAPI application factory."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app import __version__
from app.api.v1 import api_router
from app.config import get_settings
from app.logging import configure_logging, correlation_id, new_correlation_id

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    problems = settings.validate_production()
    if problems:
        for p in problems:
            log.error("UNSAFE PRODUCTION CONFIG: %s", p)
        if settings.is_production:
            raise RuntimeError("Refusing to start in production with unsafe configuration: "
                               + "; ".join(problems))
    # Warn (do not fail) if ML artifacts are missing - the app still serves honestly.
    from app.ml.inference import model_path

    if not model_path().exists():
        log.warning("susceptibility model artifact missing at %s - "
                    "assessment endpoints will report the model as unavailable", model_path())
    log.info("TerraPulse %s starting (env=%s, data_mode=%s)", __version__, settings.env, settings.data_mode)
    yield
    log.info("TerraPulse shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="TerraPulse API",
        description=(
            "Environmental intelligence and early-warning API for Nigeria: geospatial "
            "analytics, satellite imagery, machine learning and grounded AI.\n\n"
            "**Data honesty contract:** every value carries `kind` (observed / reanalysis / "
            "forecast / predicted / simulated / reported), `source`, `licence` and an access "
            "timestamp. Unavailable providers are reported as unavailable and are never "
            "replaced with fabricated values."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        expose_headers=["X-Correlation-ID", "X-TerraPulse-Report-Id", "X-TerraPulse-Checksum"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def correlation_and_timing(request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID") or new_correlation_id()
        token = correlation_id.set(cid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            correlation_id.reset(token)
        elapsed = (time.perf_counter() - started) * 1000
        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Response-Time-ms"] = f"{elapsed:.1f}"
        # Security headers (the frontend also sets these; defence in depth)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self)")
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security",
                                        "max-age=31536000; includeSubDomains")
        if request.url.path.startswith(settings.api_prefix):
            log.info("request", extra={"path": request.url.path, "method": request.method,
                                       "status": response.status_code, "duration_ms": round(elapsed, 1),
                                       "event": "http_request"})
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # pragma: no cover
        log.exception("unhandled error on %s", request.url.path)
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"code": "internal_error",
                     "message": "An internal error occurred. The correlation id in the "
                                "X-Correlation-ID header identifies this request in the logs."},
        )

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "name": "TerraPulse API",
            "version": __version__,
            "tagline": "Understand Earth. Anticipate Change. Protect Tomorrow.",
            "docs": "/docs",
            "api": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
            "notice": ("Decision-support platform. Not an official emergency authority. "
                       "Model outputs are not official warnings."),
        }

    return app


app = create_app()
