"""Health, readiness and universe metadata."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cta.cli.app import VERSION
from cta.web.deps import get_db
from cta.web.queries import meta_counts
from cta.web.schemas import HealthOut, MetaOut, ReadyOut, TotalsOut

router = APIRouter()


@router.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok", version=VERSION)


@router.get("/ready", response_model=ReadyOut)
async def ready(db: Annotated[AsyncSession, Depends(get_db)]) -> ReadyOut:
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(  # noqa: B904 (probe contract: 503, not 500)
            status_code=503,
            detail={"status": "unavailable", "database": "down"},
        )
    return ReadyOut(status="ready", database="up")


@router.get("/meta", response_model=MetaOut)
async def meta(db: Annotated[AsyncSession, Depends(get_db)]) -> MetaOut:
    data = await meta_counts(db)
    totals = data["totals"]
    return MetaOut(
        version=VERSION,
        database=db.bind.dialect.name if db.bind is not None else "unknown",
        counts=data["counts"],
        totals=TotalsOut(**totals),
        chains=data["chains"],
        last_score_at=data["last_score_at"],
        last_job_at=data["last_job_at"],
    )
