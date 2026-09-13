"""Scheduler daemon: asyncio job loop with DB-backed run history.

v0.1 runs jobs sequentially on one process: SQLite-safe, predictable on
free-tier API quotas, and every job is already isolated + idempotent so a
later move to Redis/Arq workers is a transport change, not a rewrite.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from cta.config import Settings
from cta.db.models import JobRun, JobStatus
from cta.db.session import session_scope
from cta.health import HealthServer
from cta.logging_setup import get_logger
from cta.scheduler import jobs as jobs_module
from cta.util import aware

log = get_logger("daemon")

# job name -> (callable, settings interval attribute)
JOB_REGISTRY: dict[str, tuple[Callable[..., Awaitable[dict]] | None, str]] = {
    "discovery": (jobs_module.job_discovery, "interval_discovery"),
    "market_refresh": (jobs_module.job_market_refresh, "interval_market"),
    "resolve_entities": (jobs_module.job_resolve_entities, "interval_fundamentals"),
    "fundamentals": (jobs_module.job_fundamentals, "interval_fundamentals"),
    "enrich_projects": (jobs_module.job_enrich_projects, "interval_github"),
    "github": (jobs_module.job_github, "interval_github"),
    "news": (jobs_module.job_news, "interval_news"),
    "security": (None, "interval_security"),  # needs http + db (wired below)
    "scoring": (None, "interval_scoring"),  # db only (wired below)
    "labels": (None, "interval_labels"),  # needs http + db (wired below)
}


def _resolve_job_callable(name: str):
    from cta.forecasting.labels import resolve_outcomes
    from cta.scoring.engine import run_scoring
    from cta.security.pipeline import run_security_scan

    wired = {
        "security": run_security_scan,
        "scoring": run_scoring,
        "labels": resolve_outcomes,
    }
    func = JOB_REGISTRY[name][0] or wired.get(name)
    if func is None:
        raise KeyError(f"unknown job: {name}")
    return func


def available_jobs() -> list[str]:
    return list(JOB_REGISTRY)


async def run_job(engine: AsyncEngine, settings: Settings, name: str) -> dict:
    """Execute one job with full run bookkeeping (works from daemon or CLI)."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    func = _resolve_job_callable(name)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        run = JobRun(job_name=name, status=JobStatus.OK)
        db.add(run)
        await db.commit()  # persist run id before work starts

        http: httpx.AsyncClient | None = None
        try:
            if name != "scoring":
                http = httpx.AsyncClient(
                    timeout=settings.request_timeout,
                    follow_redirects=True,
                    headers={"User-Agent": settings.user_agent},
                )
            stats = await func(db, http, settings) if http else await func(db, settings)
            run.finished_at = datetime.now(UTC)
            run.status = JobStatus.OK
            run.stats = stats
            await db.commit()
            return stats or {}
        except Exception as exc:
            log.exception("job %s failed", name)
            await db.rollback()  # discard partial work from the failed job
            run.finished_at = datetime.now(UTC)
            run.status = JobStatus.ERROR
            run.error = str(exc)[:2000]
            db.add(run)
            await db.commit()
            raise
        finally:
            if http is not None:
                await http.aclose()


async def last_run_at(engine: AsyncEngine, name: str) -> datetime | None:
    async with session_scope(engine) as db:
        run = (
            await db.scalars(
                select(JobRun).where(JobRun.job_name == name).order_by(JobRun.started_at.desc()).limit(1)
            )
        ).first()
        return aware(run.started_at) if run else None


async def daemon_loop(engine: AsyncEngine, settings: Settings, *, poll_seconds: int = 20) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # windows / restricted loops
            pass

    log.info("daemon started (jobs: %s)", ", ".join(available_jobs()))
    # Liveness/readiness probes for container platforms; off unless
    # CTA_HEALTH_PORT is set (the Docker image sets it to 8000).
    health = HealthServer(settings) if settings.health_port > 0 else None
    if health is not None:
        health.start()
    try:
        while not stop.is_set():
            now = datetime.now(UTC)
            for name in available_jobs():
                interval = getattr(settings, JOB_REGISTRY[name][1])
                # last_run_at sits inside the guard too: a transient database
                # hiccup must never take the whole daemon down.
                try:
                    last = await last_run_at(engine, name)
                    if last is not None and (now - last).total_seconds() < interval:
                        continue
                    stats = await run_job(engine, settings, name)
                    log.info("[job:%s] %s", name, stats)
                except Exception:
                    log.error("[job:%s] failed — will retry next interval", name)
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except TimeoutError:
                continue
    finally:
        if health is not None:
            health.stop()
    log.info("daemon stopped cleanly")
