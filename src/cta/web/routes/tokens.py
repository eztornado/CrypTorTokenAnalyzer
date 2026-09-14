"""Token endpoints: full detail + chart-ready history series."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import (
    MarketSnapshot,
    Outcome,
    Prediction,
    Project,
    ScoreRecord,
    SecurityAssessment,
    Token,
)
from cta.web.deps import get_db
from cta.web.queries import (
    find_token,
    latest_market,
    latest_prediction,
    latest_score,
    latest_security,
)
from cta.web.schemas import (
    OutcomeOut,
    PredictionOut,
    ScoreOut,
    SearchResultOut,
    SecurityAssessmentOut,
    SeriesPointOut,
    TokenDetailOut,
)
from cta.web.serializers import (
    serialize_market_tile,
    serialize_score,
    serialize_series_point,
)

router = APIRouter()


async def _get_token(db: AsyncSession, token_id: int) -> tuple[Token, Project]:
    token = await db.get(Token, token_id)
    if token is None:
        raise HTTPException(status_code=404, detail="token not found")
    project = await db.get(Project, token.project_id)
    assert project is not None  # FK guarantees it
    return token, project


@router.get("/tokens/{token_id}", response_model=TokenDetailOut)
async def token_detail(db: Annotated[AsyncSession, Depends(get_db)], token_id: int) -> TokenDetailOut:
    token, project = await _get_token(db, token_id)
    score = await latest_score(db, token.id)
    market = await latest_market(db, token.id)
    security = await latest_security(db, token.id)
    prediction = await latest_prediction(db, token.id)
    return TokenDetailOut(
        id=token.id,
        symbol=token.symbol,
        name=token.name,
        chain=token.chain,
        address=token.address,
        image_url=token.image_url,
        coingecko_id=token.coingecko_id,
        cg_match_confidence=token.cg_match_confidence,
        project_id=project.id,
        project_slug=project.slug,
        project_name=project.name,
        project_status=project.status,
        score=serialize_score(score) if score else None,
        market=serialize_market_tile(market),
        security=SecurityAssessmentOut.model_validate(security) if security else None,
        prediction=_prediction_out(*prediction) if prediction else None,
    )


def _prediction_out(prediction, outcome) -> PredictionOut:
    out = PredictionOut.model_validate(prediction)
    out.outcome = OutcomeOut.model_validate(outcome) if outcome is not None else None
    return out


@router.get("/tokens/{token_id}/scores", response_model=list[ScoreOut])
async def token_scores(
    db: Annotated[AsyncSession, Depends(get_db)],
    token_id: int,
    limit: Annotated[int, Query(ge=1, le=500)] = 90,
) -> list[ScoreOut]:
    await _get_token(db, token_id)  # 404 when unknown
    rows = (
        await db.scalars(
            select(ScoreRecord)
            .where(ScoreRecord.token_id == token_id)
            .order_by(ScoreRecord.computed_at.desc(), ScoreRecord.id.desc())
            .limit(limit)
        )
    ).all()
    return [serialize_score(s) for s in reversed(rows)]


@router.get("/tokens/{token_id}/market", response_model=list[SeriesPointOut])
async def token_market(
    db: Annotated[AsyncSession, Depends(get_db)],
    token_id: int,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> list[SeriesPointOut]:
    await _get_token(db, token_id)
    rows = (
        await db.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.token_id == token_id)
            .order_by(MarketSnapshot.observed_at.desc(), MarketSnapshot.id.desc())
            .limit(limit)
        )
    ).all()
    return [serialize_series_point(m) for m in reversed(rows)]


@router.get("/tokens/{token_id}/security", response_model=list[SecurityAssessmentOut])
async def token_security(
    db: Annotated[AsyncSession, Depends(get_db)],
    token_id: int,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[SecurityAssessmentOut]:
    await _get_token(db, token_id)
    rows = (
        await db.scalars(
            select(SecurityAssessment)
            .where(SecurityAssessment.token_id == token_id)
            .order_by(SecurityAssessment.assessed_at.desc(), SecurityAssessment.id.desc())
            .limit(limit)
        )
    ).all()
    return [SecurityAssessmentOut.model_validate(a) for a in rows]


@router.get("/tokens/{token_id}/predictions", response_model=list[PredictionOut])
async def token_predictions(
    db: Annotated[AsyncSession, Depends(get_db)],
    token_id: int,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[PredictionOut]:
    await _get_token(db, token_id)
    rows = (
        await db.execute(
            select(Prediction, Outcome)
            .outerjoin(Outcome, Outcome.prediction_id == Prediction.id)
            .where(Prediction.token_id == token_id)
            .order_by(Prediction.predicted_at.desc(), Prediction.id.desc())
            .limit(limit)
        )
    ).all()
    return [_prediction_out(prediction, outcome) for prediction, outcome in rows]


@router.get("/search", response_model=list[SearchResultOut])
async def search(
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str, Query(min_length=1, max_length=120)],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> list[SearchResultOut]:
    found = await find_token(db, q)
    results: list[SearchResultOut] = []
    if found is not None:
        token, project = found
        latest = await latest_score(db, token.id)
        results.append(
            SearchResultOut(
                type="token",
                project_slug=project.slug,
                project_name=project.name,
                token_id=token.id,
                symbol=token.symbol,
                chain=token.chain,
                risk_adjusted=latest.risk_adjusted if latest else None,
            )
        )
    # Project-level slug/name matches for the same query.
    like = f"%{q.strip()}%"
    projects = (
        await db.scalars(
            select(Project).where(Project.slug.ilike(like) | Project.name.ilike(like)).limit(limit)
        )
    ).all()
    for project in projects:
        if any(r.project_slug == project.slug for r in results):
            continue
        results.append(
            SearchResultOut(
                type="project",
                project_slug=project.slug,
                project_name=project.name,
            )
        )
    return results[:limit]
