"""Project ficha endpoints (port of `cta inspect` / `news` / `alerts`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import (
    Alert,
    FundamentalSnapshot,
    GithubSnapshot,
    MarketSnapshot,
    NewsItem,
    Project,
    Token,
)
from cta.web.deps import get_db
from cta.web.queries import (
    latest_market,
    latest_score,
    project_alerts,
    project_news,
    project_snapshots,
    project_tokens,
)
from cta.web.schemas import (
    AlertOut,
    CountersOut,
    NewsItemOut,
    ProjectDetailOut,
    TokenWithScoreOut,
)
from cta.web.serializers import serialize_market_tile, serialize_score

router = APIRouter()


async def _get_project(db: AsyncSession, slug: str) -> Project:
    project = (
        await db.scalars(select(Project).where(Project.slug == slug).limit(1))
    ).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.get("/projects/{slug}", response_model=ProjectDetailOut)
async def project_detail(db: Annotated[AsyncSession, Depends(get_db)], slug: str) -> ProjectDetailOut:
    project = await _get_project(db, slug)
    tokens = await project_tokens(db, project.id)

    tokens_out: list[TokenWithScoreOut] = []
    primary_market = None
    for token in tokens:
        score = await latest_score(db, token.id)
        tokens_out.append(
            TokenWithScoreOut(
                id=token.id,
                symbol=token.symbol,
                name=token.name,
                chain=token.chain,
                address=token.address,
                image_url=token.image_url,
                coingecko_id=token.coingecko_id,
                cg_match_confidence=token.cg_match_confidence,
                score=serialize_score(score) if score else None,
            )
        )
        if primary_market is None and score is not None:
            primary_market = await latest_market(db, token.id)
    if primary_market is None and tokens:
        primary_market = await latest_market(db, tokens[0].id)

    counters = CountersOut(
        news=(await db.execute(
            select(func.count()).select_from(NewsItem).where(NewsItem.project_id == project.id)
        )).scalar_one(),
        alerts=(await db.execute(
            select(func.count()).select_from(Alert).where(Alert.project_id == project.id)
        )).scalar_one(),
        market_snapshots=(await db.execute(
            select(func.count())
            .select_from(MarketSnapshot)
            .join(Token, MarketSnapshot.token_id == Token.id)
            .where(Token.project_id == project.id)
        )).scalar_one(),
        fundamental_snapshots=(await db.execute(
            select(func.count())
            .select_from(FundamentalSnapshot)
            .where(FundamentalSnapshot.project_id == project.id)
        )).scalar_one(),
        github_snapshots=(await db.execute(
            select(func.count())
            .select_from(GithubSnapshot)
            .where(GithubSnapshot.project_id == project.id)
        )).scalar_one(),
    )

    return ProjectDetailOut(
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
        description=project.description,
        defillama_slug=project.defillama_slug,
        defillama_confidence=project.defillama_confidence,
        coingecko_id=project.coingecko_id,
        tokens=tokens_out,
        market=serialize_market_tile(primary_market),
        counters=counters,
    )


@router.get("/projects/{slug}/news", response_model=list[NewsItemOut])
async def project_news_route(
    db: Annotated[AsyncSession, Depends(get_db)],
    slug: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[NewsItemOut]:
    project = await _get_project(db, slug)
    items = await project_news(db, project.id, limit)
    return [NewsItemOut.model_validate(item) for item in items]


@router.get("/projects/{slug}/alerts", response_model=list[AlertOut])
async def project_alerts_route(
    db: Annotated[AsyncSession, Depends(get_db)],
    slug: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[AlertOut]:
    project = await _get_project(db, slug)
    items = await project_alerts(db, project.id, limit)
    return [
        AlertOut(
            created_at=alert.created_at,
            level=alert.level,
            kind=alert.kind,
            message=alert.message,
            data=alert.data,
            project_id=alert.project_id,
            project_slug=project.slug,
            symbol=await _symbol_for(db, alert.token_id),
        )
        for alert in items
    ]


@router.get("/projects/{slug}/snapshots", response_model=dict)
async def project_snapshots_route(
    db: Annotated[AsyncSession, Depends(get_db)],
    slug: str,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
) -> dict:
    """TVL / GitHub series for the ficha charts (ascending)."""
    project = await _get_project(db, slug)
    fundamental, github = await project_snapshots(db, project.id, limit)
    return {
        "fundamental": [
            {
                "t": s.observed_at,
                "tvl_usd": s.tvl_usd,
                "mcap_usd": s.mcap_usd,
                "fees_24h_usd": s.fees_24h_usd,
                "tvl_change_7d_pct": s.tvl_change_7d_pct,
            }
            for s in fundamental
        ],
        "github": [
            {
                "t": s.observed_at,
                "stars": s.stars,
                "commits_30d": s.commits_30d,
                "contributors": s.contributors,
            }
            for s in github
        ],
    }


async def _symbol_for(db: AsyncSession, token_id: int | None) -> str | None:
    if token_id is None:
        return None
    token = await db.get(Token, token_id)
    return token.symbol if token else None
