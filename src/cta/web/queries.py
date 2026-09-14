"""Read-only query builders for the web API.

Ports of the CLI query patterns (``cta top`` / ``cta inspect`` / ...) kept as
pure functions ``AsyncSession -> rows`` so they are testable without HTTP.
The web layer never writes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import (
    Alert,
    FundamentalSnapshot,
    GithubSnapshot,
    JobRun,
    MarketSnapshot,
    NewsItem,
    Outcome,
    Prediction,
    Project,
    ScoreRecord,
    SecurityAssessment,
    Token,
)

# Sort keys allowed by the API: real columns only (features JSON is not
# portable across SQLite/Postgres, so it never participates in ordering).
RANKING_SORTS = {
    "risk_adjusted": ScoreRecord.risk_adjusted,
    "alpha": ScoreRecord.alpha,
    "confidence": ScoreRecord.confidence,
    "updated_at": Project.updated_at,
}


def latest_scores_stmt():
    """Latest ScoreRecord per token, joined to Token+Project (port of `cta top`).

    ``IN (SELECT max(id) ... GROUP BY token_id)`` — the scalar-subquery
    comparison the CLI used silently returns one row on SQLite and errors on
    PostgreSQL once more than one token exists.
    """
    latest_id = select(func.max(ScoreRecord.id)).group_by(ScoreRecord.token_id)
    return (
        select(ScoreRecord, Token, Project)
        .join(Token, ScoreRecord.token_id == Token.id)
        .join(Project, Token.project_id == Project.id)
        .where(ScoreRecord.id.in_(latest_id))
    )


def latest_per_job_stmt():
    latest_id = select(func.max(JobRun.id)).group_by(JobRun.job_name).scalar_subquery()
    return select(JobRun).where(JobRun.id == latest_id)


async def count_stmt(db: AsyncSession, stmt) -> int:
    return (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()


async def find_token(db: AsyncSession, query: str) -> tuple[Token, Project] | None:
    """3-stage resolution, port of ``cta inspect``/``security``/``news``:
    address (0x… / Solana pubkey) → most-recently-scored symbol → any symbol."""
    q = query.strip()
    token: Token | None = None
    if q.startswith("0x") or len(q) in (43, 44):
        token = (
            await db.scalars(
                select(Token).where(Token.address.ilike(q)).order_by(Token.first_seen_at.asc()).limit(1)
            )
        ).first()
    if token is None:
        token = (
            await db.scalars(
                select(Token)
                .join(ScoreRecord, ScoreRecord.token_id == Token.id)
                .where(Token.symbol.ilike(q))
                .order_by(ScoreRecord.computed_at.desc())
                .limit(1)
            )
        ).first()
    if token is None:
        token = (await db.scalars(select(Token).where(Token.symbol.ilike(q)).limit(1))).first()
    if token is None:
        return None
    project = await db.get(Project, token.project_id)
    return token, project


async def latest_score(db: AsyncSession, token_id: int) -> ScoreRecord | None:
    return (
        await db.scalars(
            select(ScoreRecord)
            .where(ScoreRecord.token_id == token_id)
            .order_by(ScoreRecord.computed_at.desc(), ScoreRecord.id.desc())
            .limit(1)
        )
    ).first()


async def latest_market(db: AsyncSession, token_id: int) -> MarketSnapshot | None:
    return (
        await db.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.token_id == token_id)
            .order_by(MarketSnapshot.observed_at.desc(), MarketSnapshot.id.desc())
            .limit(1)
        )
    ).first()


async def latest_security(db: AsyncSession, token_id: int) -> SecurityAssessment | None:
    return (
        await db.scalars(
            select(SecurityAssessment)
            .where(SecurityAssessment.token_id == token_id)
            .order_by(SecurityAssessment.assessed_at.desc(), SecurityAssessment.id.desc())
            .limit(1)
        )
    ).first()


async def latest_prediction(db: AsyncSession, token_id: int) -> tuple[Prediction, Outcome] | None:
    row = (
        await db.execute(
            select(Prediction, Outcome)
            .outerjoin(Outcome, Outcome.prediction_id == Prediction.id)
            .where(Prediction.token_id == token_id)
            .order_by(Prediction.predicted_at.desc(), Prediction.id.desc())
            .limit(1)
        )
    ).first()
    return row


async def history_by_token(
    db: AsyncSession,
    model: type[MarketSnapshot] | type[ScoreRecord],
    ts_col,  # MarketSnapshot.observed_at | ScoreRecord.computed_at
    token_ids: list[int],
    per_token: int,
) -> dict[int, list[Any]]:
    """Last ``per_token`` rows per token in one query, grouped ascending.

    One ``IN (...)`` fetch with a cap — never N+1 per ranking row. The cap is
    approximate under heavy skew (one token can eat more rows), which is fine
    for sparkline-sized series.
    """
    by_token: dict[int, list[Any]] = {}
    if not token_ids:
        return by_token
    rows = (
        (
            await db.scalars(
                select(model)
                .where(model.token_id.in_(token_ids))
                .order_by(ts_col.desc(), model.id.desc())
                .limit(per_token * len(token_ids))
            )
        ).all()
    )
    for row in rows:  # newest first
        bucket = by_token.setdefault(row.token_id, [])
        if len(bucket) < per_token:
            bucket.append(row)
    return {tid: list(reversed(bucket)) for tid, bucket in by_token.items()}


async def project_news(db: AsyncSession, project_id: int, limit: int) -> list[NewsItem]:
    return list(
        (
            await db.scalars(
                select(NewsItem)
                .where(NewsItem.project_id == project_id)
                .order_by(NewsItem.published_at.desc().nullslast(), NewsItem.id.desc())
                .limit(limit)
            )
        ).all()
    )


async def project_alerts(db: AsyncSession, project_id: int, limit: int) -> list[Alert]:
    return list(
        (
            await db.scalars(
                select(Alert)
                .where(Alert.project_id == project_id)
                .order_by(Alert.created_at.desc(), Alert.id.desc())
                .limit(limit)
            )
        ).all()
    )


async def project_snapshots(db: AsyncSession, project_id: int, limit: int) -> tuple[list, list]:
    fundamental = list(
        (
            await db.scalars(
                select(FundamentalSnapshot)
                .where(FundamentalSnapshot.project_id == project_id)
                .order_by(FundamentalSnapshot.observed_at.desc(), FundamentalSnapshot.id.desc())
                .limit(limit)
            )
        ).all()
    )
    github = list(
        (
            await db.scalars(
                select(GithubSnapshot)
                .where(GithubSnapshot.project_id == project_id)
                .order_by(GithubSnapshot.observed_at.desc(), GithubSnapshot.id.desc())
                .limit(limit)
            )
        ).all()
    )
    return list(reversed(fundamental)), list(reversed(github))


async def project_tokens(db: AsyncSession, project_id: int) -> list[Token]:
    return list(
        (
            await db.scalars(select(Token).where(Token.project_id == project_id).order_by(Token.first_seen_at))
        ).all()
    )


async def meta_counts(db: AsyncSession) -> dict[str, Any]:
    counts = dict(
        (await db.execute(select(Project.status, func.count()).group_by(Project.status))).all()
    )
    chains = list(
        (await db.execute(select(distinct(Token.chain)).order_by(Token.chain))).scalars().all()
    )
    totals = {
        "projects": (await db.execute(select(func.count()).select_from(Project))).scalar_one(),
        "tokens": (await db.execute(select(func.count()).select_from(Token))).scalar_one(),
        "market_snapshots": (await db.execute(select(func.count()).select_from(MarketSnapshot))).scalar_one(),
        "score_records": (await db.execute(select(func.count()).select_from(ScoreRecord))).scalar_one(),
        "alerts": (await db.execute(select(func.count()).select_from(Alert))).scalar_one(),
    }
    last_score_at: datetime | None = (await db.execute(select(func.max(ScoreRecord.computed_at)))).scalar_one()
    last_job_at: datetime | None = (await db.execute(select(func.max(JobRun.started_at)))).scalar_one()
    return {
        "counts": counts,
        "chains": chains,
        "totals": totals,
        "last_score_at": last_score_at,
        "last_job_at": last_job_at,
    }
