"""Job run history (port of `cta jobs` + scheduler registry info)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import JobRun
from cta.scheduler.daemon import available_jobs
from cta.web.deps import get_db
from cta.web.queries import latest_per_job_stmt
from cta.web.schemas import JobsOut
from cta.web.serializers import serialize_job_run

router = APIRouter()


@router.get("/jobs", response_model=JobsOut)
async def jobs(
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    name: Annotated[str | None, Query(description="Filter by job name")] = None,
) -> JobsOut:
    names = available_jobs()
    if name and name not in names:
        return JobsOut(runs=[], names=names, last={})

    stmt = select(JobRun).order_by(JobRun.started_at.desc(), JobRun.id.desc())
    if name:
        stmt = stmt.where(JobRun.job_name == name)
    runs = (await db.scalars(stmt.limit(limit))).all()

    last_rows = (await db.scalars(latest_per_job_stmt())).all()
    last = {run.job_name: serialize_job_run(run) for run in last_rows}

    return JobsOut(
        runs=[serialize_job_run(run) for run in runs],
        names=names,
        last=last,
    )
