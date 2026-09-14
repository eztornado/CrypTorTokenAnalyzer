"""ORM row → response schema mapping (mirrors the CLI renderers' choices)."""

from __future__ import annotations

from cta.db.models import JobRun, MarketSnapshot, ScoreRecord
from cta.web.schemas import (
    HistoryOut,
    JobRunOut,
    MarketTileOut,
    ScoreOut,
    ScorePointOut,
    SeriesPointOut,
    SubScoresOut,
)


def serialize_score(score: ScoreRecord) -> ScoreOut:
    weights = None
    if isinstance(score.components, dict):
        raw = score.components.get("weights_effective")
        weights = raw if isinstance(raw, dict) else None
    return ScoreOut(
        token_id=score.token_id,
        computed_at=score.computed_at,
        version=score.version,
        alpha=score.alpha,
        risk_adjusted=score.risk_adjusted,
        confidence=score.confidence,
        vetoed=score.vetoed,
        subscores=SubScoresOut(
            fundamental=score.fundamental,
            market=score.market,
            onchain=score.onchain,
            narrative=score.narrative,
            tokenomics=score.tokenomics,
            security=score.security,
            developers=score.developers,
        ),
        weights_effective=weights,
        features=score.features,
    )


def serialize_market_tile(market: MarketSnapshot | None) -> MarketTileOut | None:
    if market is None:
        return None
    # `cta inspect` shows MCAP as market_cap falling back to FDV.
    return MarketTileOut(
        mcap_usd=market.market_cap_usd if market.market_cap_usd is not None else market.fdv_usd,
        liquidity_usd=market.liquidity_usd,
        volume_24h_usd=market.volume_24h_usd,
        price_usd=market.price_usd,
        price_change_24h_pct=market.price_change_24h_pct,
    )


def serialize_score_point(score: ScoreRecord) -> ScorePointOut:
    return ScorePointOut(t=score.computed_at, alpha=score.alpha, risk_adjusted=score.risk_adjusted)


def serialize_series_point(snapshot: MarketSnapshot) -> SeriesPointOut:
    return SeriesPointOut(
        t=snapshot.observed_at,
        price_usd=snapshot.price_usd,
        liquidity_usd=snapshot.liquidity_usd,
        volume_24h_usd=snapshot.volume_24h_usd,
        market_cap_usd=snapshot.market_cap_usd,
    )


def serialize_history(
    scores: list[ScoreRecord] | None, markets: list[MarketSnapshot] | None
) -> HistoryOut:
    return HistoryOut(
        scores=[serialize_score_point(s) for s in scores or []],
        price=[serialize_series_point(m) for m in markets or []],
    )


def serialize_job_run(run: JobRun) -> JobRunOut:
    finished = run.finished_at
    duration = (
        (finished - run.started_at).total_seconds() if finished and run.started_at else None
    )
    return JobRunOut(
        job_name=run.job_name,
        started_at=run.started_at,
        finished_at=finished,
        duration_s=duration,
        status=run.status,
        stats=run.stats,
        error=run.error,
    )
