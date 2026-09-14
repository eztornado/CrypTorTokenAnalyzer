"""FastAPI dependencies: read-only session per request, list pagination."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Query, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker


def get_engine(request: Request) -> AsyncEngine:
    return request.app.state.engine


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Read-only session: the web layer never commits."""
    factory = async_sessionmaker(request.app.state.engine, expire_on_commit=False)
    async with factory() as session:
        yield session


class ListParams:
    """Shared limit/offset validation for list endpoints."""

    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=200)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> None:
        self.limit = limit
        self.offset = offset
