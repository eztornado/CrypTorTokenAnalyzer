"""FastAPI application factory: JSON API under /api + built SPA fallback.

The web service owns its engine (created in lifespan, disposed on shutdown);
it never shares the daemon's. Read-only: no route writes to the database.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from cta.config import Settings, load_settings
from cta.db.session import make_engine
from cta.web.routes import api_router


def create_app(
    *,
    database_url: str | None = None,
    engine: AsyncEngine | None = None,
    settings: Settings | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Build the app. ``engine``/``static_dir`` are injectable for tests."""
    settings = settings or load_settings()
    db_url = database_url or settings.database_url

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.engine = engine if engine is not None else make_engine(db_url)
        try:
            yield
        finally:
            if engine is None:  # injected engines belong to their owner
                await app.state.engine.dispose()

    app = FastAPI(
        title="CryptorTokenAnalyzer",
        version=_version(),
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.include_router(api_router)  # registered BEFORE the SPA catch-all

    dist = static_dir if static_dir is not None else settings.web_static_resolved
    if dist is not None:
        dist_resolved = dist.resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str) -> FileResponse:
            # Unknown API routes must stay JSON 404s, never the SPA shell.
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_resolved):
                # Vite emits hashed /assets/* files — cache them hard.
                return FileResponse(candidate, headers=_cache_headers(full_path))
            if full_path.startswith("assets/"):
                raise HTTPException(status_code=404, detail="asset not found")
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def _cache_headers(full_path: str) -> dict[str, str]:
    if full_path.startswith("assets/"):
        return {"Cache-Control": "public, max-age=31536000, immutable"}
    return {"Cache-Control": "no-cache"}


def _version() -> str:
    from cta.cli.app import VERSION

    return VERSION
