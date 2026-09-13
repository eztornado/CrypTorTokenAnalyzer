"""Feature engine: derive growth, acceleration and quality metrics from
immutable snapshot history (point-in-time safe by construction)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import (
    FundamentalSnapshot,
    GithubSnapshot,
    MarketSnapshot,
    NewsItem,
    Project,
    SecurityAssessment,
    Token,
)
from cta.util import aware, pct_change


def value_at(rows: Sequence[Any], attr: str, cutoff: datetime) -> Any:
    """Latest non-null value observed at or before `cutoff` (point-in-time)."""
    best = None
    for row in rows:
        observed = aware(row.observed_at)
        if observed is None or observed > cutoff:
            continue
        value = getattr(row, attr)
        if value is not None:
            best = value
    return best


def growth(rows: Sequence[Any], attr: str, now: datetime, days: int) -> float | None:
    """% change of `attr` between ~`days` ago and the latest observation."""
    current = value_at(rows, attr, now)
    past = value_at(rows, attr, now - timedelta(days=days))
    return pct_change(past, current)


def acceleration(rows: Sequence[Any], attr: str, now: datetime, window_days: int = 7) -> float | None:
    """Second derivative proxy: change of the change.

    accel = growth(last window) - growth(previous window)
    """
    now_growth = growth(rows, attr, now, window_days)
    prev_growth = growth(rows, attr, now - timedelta(days=window_days), window_days)
    if now_growth is None or prev_growth is None:
        return None
    return now_growth - prev_growth


async def load_market_history(db: AsyncSession, token_id: int, days: int = 90) -> list[MarketSnapshot]:
    since = datetime.now() - timedelta(days=days)  # naive compare OK for SQLite; filtered below
    rows = (
        await db.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.token_id == token_id)
            .order_by(MarketSnapshot.observed_at.asc())
        )
    ).all()
    cutoff = aware(since)
    return [r for r in rows if (aware(r.observed_at) or r.observed_at) >= cutoff]


async def build_feature_vector(
    db: AsyncSession,
    token: Token,
    project: Project,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assemble the full point-in-time feature dict used by scoring."""

    now = now or datetime.now(UTC)

    features: dict[str, Any] = {}

    # --- market ---
    market_rows = await load_market_history(db, token.id)
    latest = market_rows[-1] if market_rows else None
    features["price_usd"] = latest.price_usd if latest else None
    features["liquidity_usd"] = latest.liquidity_usd if latest else None
    features["volume_24h_usd"] = latest.volume_24h_usd if latest else None
    features["market_cap_usd"] = latest.market_cap_usd if latest else None
    features["fdv_usd"] = latest.fdv_usd if latest else None
    features["liquidity_7d_pct"] = growth(market_rows, "liquidity_usd", now, 7)
    features["liquidity_30d_pct"] = growth(market_rows, "liquidity_usd", now, 30)
    features["volume_7d_pct"] = growth(market_rows, "volume_24h_usd", now, 7)
    features["liquidity_accel"] = acceleration(market_rows, "liquidity_usd", now, 7)
    liq = latest.liquidity_usd if latest else None
    vol = latest.volume_24h_usd if latest else None
    features["volume_liquidity_ratio"] = (vol / liq) if (liq and vol is not None and liq > 0) else None
    features["price_7d_pct"] = growth(market_rows, "price_usd", now, 7)
    features["observations_market"] = len(market_rows)
    if latest and latest.txns_24h:
        buys = latest.buys_24h or 0
        sells = latest.sells_24h or 0
        features["buy_sell_imbalance"] = (buys - sells) / (buys + sells) if (buys + sells) else None
    else:
        features["buy_sell_imbalance"] = None

    # --- fundamentals (project-level) ---
    fund_rows = (
        await db.scalars(
            select(FundamentalSnapshot)
            .where(FundamentalSnapshot.project_id == project.id)
            .order_by(FundamentalSnapshot.observed_at.asc())
        )
    ).all()
    features["tvl_usd"] = value_at(fund_rows, "tvl_usd", now)
    features["fees_24h_usd"] = value_at(fund_rows, "fees_24h_usd", now)
    features["tvl_7d_pct"] = growth(fund_rows, "tvl_usd", now, 7)
    features["tvl_30d_pct"] = growth(fund_rows, "tvl_usd", now, 30)
    features["fees_7d_pct"] = growth(fund_rows, "fees_24h_usd", now, 7)
    features["tvl_accel"] = acceleration(fund_rows, "tvl_usd", now, 7)
    features["observations_fundamental"] = len(fund_rows)
    mcap = features["market_cap_usd"] or features["fdv_usd"]
    tvl = features["tvl_usd"]
    features["mcap_tvl_ratio"] = (mcap / tvl) if (mcap and tvl and tvl > 0) else None

    # --- tokenomics ---
    fdv = features["fdv_usd"]
    mc = features["market_cap_usd"]
    features["fdv_mcap_ratio"] = (fdv / mc) if (fdv and mc and mc > 0) else None

    # --- developers ---
    gh_rows = (
        await db.scalars(
            select(GithubSnapshot)
            .where(GithubSnapshot.project_id == project.id)
            .order_by(GithubSnapshot.observed_at.asc())
        )
    ).all()
    features["github_stars"] = value_at(gh_rows, "stars", now)
    features["github_commits_30d"] = value_at(gh_rows, "commits_30d", now)
    features["github_contributors"] = value_at(gh_rows, "contributors", now)
    features["github_stars_30d_pct"] = growth(gh_rows, "stars", now, 30)

    # --- narrative ---
    week_ago = now - timedelta(days=7)
    two_weeks = now - timedelta(days=14)
    news_rows = (
        await db.scalars(select(NewsItem).where(NewsItem.project_id == project.id))
    ).all()
    published = [n for n in news_rows if aware(n.published_at)]
    recent = [n for n in published if aware(n.published_at) >= week_ago]  # type: ignore[operator]
    prior = [n for n in published if week_ago > aware(n.published_at) >= two_weeks]  # type: ignore[operator]
    features["news_count_7d"] = len(recent)
    features["news_sources_7d"] = len({n.source for n in recent if n.source})
    if recent or prior:
        features["news_velocity_pct"] = pct_change(len(prior) or 1, len(recent))
    else:
        features["news_velocity_pct"] = None
    sentiments = [n.sentiment for n in recent if n.sentiment is not None]
    features["news_sentiment"] = sum(sentiments) / len(sentiments) if sentiments else None

    # --- security (latest assessment) ---
    sec = (
        await db.scalars(
            select(SecurityAssessment)
            .where(SecurityAssessment.token_id == token.id)
            .order_by(SecurityAssessment.assessed_at.desc())
            .limit(1)
        )
    ).first()
    features["security_score"] = sec.score if sec else None
    features["security_veto"] = sec.veto if sec else None
    features["security_assessed_at"] = aware(sec.assessed_at).isoformat() if sec else None

    return features
