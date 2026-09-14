"""`cta top` as an endpoint: latest score per token + optional history."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import MarketSnapshot, Project, ScoreRecord, Token
from cta.web.deps import get_db
from cta.web.queries import (
    RANKING_SORTS,
    count_stmt,
    history_by_token,
    latest_market,
    latest_scores_stmt,
)
from cta.web.schemas import HistoryOut, Page, ProjectRowOut
from cta.web.serializers import (
    serialize_market_tile,
    serialize_score,
    serialize_score_point,
    serialize_series_point,
)

router = APIRouter()


@router.get("/ranking", response_model=Page[ProjectRowOut])
async def ranking(
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[str | None, Query(description="Filter by project status")] = None,
    chain: Annotated[str | None, Query(description="Filter by token chain")] = None,
    q: Annotated[str | None, Query(description="Symbol or project name substring")] = None,
    sort: Literal["risk_adjusted", "alpha", "confidence", "updated_at"] = "risk_adjusted",
    order: Literal["asc", "desc"] = "desc",
    include_history: bool = True,
    history_points: Annotated[int, Query(ge=5, le=120)] = 40,
) -> Page[ProjectRowOut]:
    stmt = latest_scores_stmt()
    if status:
        stmt = stmt.where(Project.status == status)
    if chain:
        stmt = stmt.where(Token.chain == chain)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Token.symbol.ilike(like) | Project.name.ilike(like))

    total = await count_stmt(db, stmt)
    column = RANKING_SORTS[sort]
    ordered = stmt.order_by(column.desc() if order == "desc" else column.asc())
    rows = (await db.execute(ordered.limit(limit).offset(offset))).all()

    # Two batched IN(...) fetches for every row's series — never N+1.
    token_ids = [token.id for _score, token, _project in rows]
    scores_hist: dict[int, list[ScoreRecord]] = {}
    markets_hist: dict[int, list[MarketSnapshot]] = {}
    if include_history and token_ids:
        scores_hist = await history_by_token(
            db, ScoreRecord, ScoreRecord.computed_at, token_ids, history_points
        )
        markets_hist = await history_by_token(
            db, MarketSnapshot, MarketSnapshot.observed_at, token_ids, history_points
        )

    items = []
    for score, token, project in rows:
        history = None
        if include_history:
            history = HistoryOut(
                scores=[serialize_score_point(s) for s in scores_hist.get(token.id, [])],
                price=[serialize_series_point(m) for m in markets_hist.get(token.id, [])],
            )
        items.append(
            ProjectRowOut(
                id=project.id,
                slug=project.slug,
                name=project.name,
                status=project.status,
                categories=project.categories,
                website=project.website,
                github_url=project.github_url,
                twitter=project.twitter,
                first_source=project.first_source,
                first_seen_at=project.first_seen_at,
                updated_at=project.updated_at,
                token_id=token.id,
                symbol=token.symbol,
                chain=token.chain,
                score=serialize_score(score),
                market=serialize_market_tile(await latest_market(db, token.id)),
                history=history,
            )
        )
    return Page(items=items, total=total, limit=limit, offset=offset)
