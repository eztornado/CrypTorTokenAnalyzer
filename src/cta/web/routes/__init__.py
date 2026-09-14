"""API routers aggregated under the /api prefix."""

from __future__ import annotations

from fastapi import APIRouter

from cta.web.routes import alerts, jobs, meta, projects, ranking, tokens

api_router = APIRouter(prefix="/api")
api_router.include_router(meta.router)
api_router.include_router(ranking.router)
api_router.include_router(projects.router)
api_router.include_router(tokens.router)
api_router.include_router(alerts.router)
api_router.include_router(jobs.router)
