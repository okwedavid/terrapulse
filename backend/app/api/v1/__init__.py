"""Version 1 API router registry."""
from fastapi import APIRouter

from app.api.v1 import (
    admin, auth, community, environment, locations, notifications, reports, satellite, scenarios,
    system, terraguide,
)

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(locations.router)
api_router.include_router(environment.router)
api_router.include_router(scenarios.router)
api_router.include_router(satellite.router)
api_router.include_router(community.router)
api_router.include_router(terraguide.router)
api_router.include_router(reports.router)
api_router.include_router(notifications.router)
api_router.include_router(admin.router)
