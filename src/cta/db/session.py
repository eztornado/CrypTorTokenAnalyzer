"""Async engine / session helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from cta.db.base import Base


def make_engine(database_url: str) -> AsyncEngine:
    if database_url.startswith("sqlite:///") or database_url.startswith("sqlite+aiosqlite:///"):
        # Ensure the parent directory exists before SQLite touches the file.
        raw_path = database_url.split("///", 1)[1]
        if raw_path and raw_path != ":memory:":
            Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
    return create_async_engine(database_url, pool_pre_ping=True)


async def init_db(engine: AsyncEngine) -> None:
    """Create all tables (v0.1 schema bootstrap; Alembic arrives with v0.2)."""
    from cta.db import models  # noqa: F401  (register mappings)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def session_scope(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Transactional scope: commit on success, roll back on error."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
