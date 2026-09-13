"""Scoring engine v0.1.

Deterministic, explainable, availability-weighted:
- Each sub-score is built from independently-weighted components; components
  without data are excluded and the remaining weights re-normalised.
- Coverage is tracked everywhere: a 90 built from 3 metrics is NOT a 90 built
  from 25 verified metrics. Data Confidence makes that explicit.
- Risk adjustment multiplies alpha by security/liquidity/confidence factors.
- Hard vetoes zero the final score regardless of anything else.

All thresholds are starting calibration, to be re-fitted once labelled
outcomes exist (see forecasting/).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.config import Settings
from cta.db.models import Alert, AlertLevel, Project, ProjectStatus, ScoreRecord, Token
from cta.features.engine import build_feature_vector
from cta.logging_setup import get_logger
from cta.util import clamp, linear_map, log_map

log = get_logger("scoring")

VERSION = "v0.1"


# --------------------------------------------------------------------------
# component scorers: feature dict -> 0..100 | None (unknown)
# --------------------------------------------------------------------------


def fundamental_score(f: dict[str, Any]) -> float | None:
    components: list[tuple[float | None, float]] = [
        (linear_map(f.get("tvl_30d_pct"), 0, 150), 0.30),
        (linear_map(f.get("tvl_7d_pct"), 0, 60), 0.20),
        (linear_map(f.get("fees_7d_pct"), 0, 80), 0.15),
        (linear_map(f.get("tvl_accel"), 0, 25), 0.20),
        # low MCAP/TVL = market values the protocol below its capital: good.
        (linear_map(f.get("mcap_tvl_ratio"), 0.3, 5.0, invert=True), 0.15),
    ]
    return _weighted(components)


def market_score(f: dict[str, Any]) -> float | None:
    components: list[tuple[float | None, float]] = [
        (log_map(f.get("liquidity_usd"), 20_000, 5_000_000), 0.30),
        (log_map(f.get("volume_liquidity_ratio"), 0.02, 1.5), 0.25),
        (linear_map(f.get("volume_7d_pct"), 0, 100), 0.15),
        # momentum counts, but modestly: chasing pumps is not the thesis.
        (linear_map(f.get("price_7d_pct"), 0, 50), 0.10),
        (linear_map(f.get("buy_sell_imbalance"), -0.2, 0.2), 0.20),
    ]
    return _weighted(components)


def onchain_score(f: dict[str, Any]) -> float | None:
    """v0.1 proxy: DEX-derived activity. Dedicated on-chain collector (Bitquery)
    lands in v0.2 — kept as a separate layer so it can grow independently."""
    components: list[tuple[float | None, float]] = [
        (linear_map(f.get("liquidity_accel"), 0, 50), 0.40),
        (log_map(f.get("volume_24h_usd"), 10_000, 2_000_000), 0.35),
        (linear_map(f.get("buy_sell_imbalance"), -0.3, 0.3), 0.25),
    ]
    return _weighted(components)


def tokenomics_score(f: dict[str, Any]) -> float | None:
    components: list[tuple[float | None, float]] = [
        # FDV/MCAP near 1 = most supply circulating; 10+ = heavy dilution ahead.
        (linear_map(f.get("fdv_mcap_ratio"), 1.0, 10.0, invert=True), 0.55),
        (linear_map(f.get("mcap_tvl_ratio"), 0.3, 8.0, invert=True), 0.25),
        (linear_map(f.get("fees_24h_usd"), 0, 20_000), 0.20),
    ]
    return _weighted(components)


def narrative_score(f: dict[str, Any]) -> float | None:
    if not f.get("news_count_7d") and f.get("news_sources_7d") is None:
        return None
    components: list[tuple[float | None, float]] = [
        (log_map(f.get("news_sources_7d"), 1, 10), 0.40),
        (linear_map(f.get("news_velocity_pct"), 0, 200), 0.30),
        (linear_map(f.get("news_sentiment"), -0.5, 0.5), 0.30),
    ]
    return _weighted(components)


def developers_score(f: dict[str, Any]) -> float | None:
    components: list[tuple[float | None, float]] = [
        (log_map(f.get("github_commits_30d"), 1, 100), 0.40),
        (log_map(f.get("github_contributors"), 1, 30), 0.30),
        (linear_map(f.get("github_stars_30d_pct"), 0, 50), 0.30),
    ]
    return _weighted(components)


def _weighted(components: list[tuple[float | None, float]]) -> float | None:
    """Weighted mean over available components; None if nothing is available."""
    total_weight = sum(w for v, w in components if v is not None)
    if total_weight == 0:
        return None
    total = sum(v * w for v, w in components if v is not None)
    return clamp(total / total_weight)


# --------------------------------------------------------------------------
# confidence & risk adjustment
# --------------------------------------------------------------------------

# Coverage contribution of each data source to Data Confidence.
SOURCE_COVERAGE = {
    "market": 0.30,
    "security": 0.25,
    "fundamental": 0.15,
    "developers": 0.15,
    "narrative": 0.15,
}


def data_confidence(f: dict[str, Any], settings: Settings) -> float:
    coverage = 0.0
    if f.get("liquidity_usd") is not None:
        coverage += SOURCE_COVERAGE["market"]
    if f.get("security_score") is not None:
        coverage += SOURCE_COVERAGE["security"]
    if f.get("tvl_usd") is not None or f.get("fees_24h_usd") is not None:
        coverage += SOURCE_COVERAGE["fundamental"]
    if f.get("github_commits_30d") is not None:
        coverage += SOURCE_COVERAGE["developers"]
    if f.get("news_count_7d") is not None and f.get("news_count_7d", 0) > 0:
        coverage += SOURCE_COVERAGE["narrative"]
    if f.get("security_score") is None:
        coverage -= settings.scoring.security_unknown_penalty
    return clamp(coverage * 100.0)


def risk_adjusted_score(
    alpha: float,
    *,
    security: float | None,
    liquidity_usd: float | None,
    confidence: float,
    vetoed: bool,
) -> float:
    if vetoed:
        return 0.0
    security_factor = 0.55 + 0.45 * (security / 100.0) if security is not None else 0.70
    liquidity_factor = 0.70 + 0.30 * ((log_map(liquidity_usd, 20_000, 5_000_000) or 0) / 100.0)
    confidence_factor = 0.60 + 0.40 * (confidence / 100.0)
    return clamp(alpha * security_factor * liquidity_factor * confidence_factor)


# --------------------------------------------------------------------------
# main scoring pass
# --------------------------------------------------------------------------


async def run_scoring(db: AsyncSession, settings: Settings) -> dict[str, int]:
    """Score every tracked token; update lifecycle status; emit alerts."""
    stats = {"scored": 0, "skipped": 0, "vetoed": 0, "conviction": 0, "alerts": 0}

    tokens = (
        await db.execute(select(Token, Project).join(Project, Token.project_id == Project.id))
    ).all()
    now = datetime.now(UTC)

    for token, project in tokens:
        features = await build_feature_vector(db, token, project, now=now)
        if features.get("liquidity_usd") is None:
            stats["skipped"] += 1
            continue

        subscores: dict[str, float | None] = {
            "fundamental": fundamental_score(features),
            "market": market_score(features),
            "onchain": onchain_score(features),
            "tokenomics": tokenomics_score(features),
            "narrative": narrative_score(features),
            "developers": developers_score(features),
            "security": features.get("security_score"),
        }

        weights = settings.scoring.weights
        available = {k: v for k, v in subscores.items() if v is not None and k in weights}
        if not available or "market" not in available:
            stats["skipped"] += 1
            continue

        weight_sum = sum(weights[k] for k in available)
        alpha = clamp(sum(subscores[k] * weights[k] for k in available) / weight_sum)
        confidence = data_confidence(features, settings)
        vetoed = bool(features.get("security_veto"))
        final = risk_adjusted_score(
            alpha,
            security=subscores.get("security"),
            liquidity_usd=features.get("liquidity_usd"),
            confidence=confidence,
            vetoed=vetoed,
        )

        db.add(
            ScoreRecord(
                token_id=token.id,
                version=VERSION,
                alpha=round(alpha, 1),
                risk_adjusted=round(final, 1),
                confidence=round(confidence, 1),
                vetoed=vetoed,
                fundamental=_r(subscores["fundamental"]),
                market=_r(subscores["market"]),
                onchain=_r(subscores["onchain"]),
                tokenomics=_r(subscores["tokenomics"]),
                narrative=_r(subscores["narrative"]),
                developers=_r(subscores["developers"]),
                security=_r(subscores["security"]),
                components={"weights_effective": {k: round(weights[k] / weight_sum, 4) for k in available}},
                features=features,
            )
        )
        stats["scored"] += 1

        # --- lifecycle + alerts (dedup per token+kind within 24h) ---
        candidates = _alerts_for(project, token, features, vetoed, final)
        new_alerts = await _dedup_alerts(db, candidates, now)
        for alert in new_alerts:
            db.add(alert)
        stats["alerts"] += len(new_alerts)

        if vetoed:
            stats["vetoed"] += 1
            if project.status != ProjectStatus.BLOCKED:
                project.status = ProjectStatus.BLOCKED
        elif final >= settings.scoring.conviction_min_score and confidence >= settings.scoring.conviction_min_confidence:
            if project.status != ProjectStatus.HIGH_CONVICTION:
                project.status = ProjectStatus.HIGH_CONVICTION
                stats["conviction"] += 1
        elif project.status == ProjectStatus.DISCOVERED:
            project.status = ProjectStatus.WATCHLIST

    await db.flush()
    log.info("scoring: %s", stats)
    return stats


def _r(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


def _alerts_for(
    project: Project,
    token: Token,
    features: dict[str, Any],
    vetoed: bool,
    final: float,
) -> list[Alert]:
    """Build alert candidates for one token (dedup applied by _dedup_alerts)."""
    alerts: list[Alert] = []

    def add(level: str, kind: str, message: str) -> None:
        alerts.append(
            Alert(
                project_id=project.id,
                token_id=token.id,
                level=level,
                kind=kind,
                message=message,
                data={"final_score": final},
            )
        )

    if vetoed:
        add(AlertLevel.CRITICAL, "security_veto", f"{token.symbol}: hard security veto — blocked")

    liq7 = features.get("liquidity_7d_pct")
    if liq7 is not None and liq7 >= 80:
        add(AlertLevel.GOOD, "liquidity_surge", f"{token.symbol}: liquidity +{liq7:.0f}% / 7d")

    tvl7 = features.get("tvl_7d_pct")
    if tvl7 is not None and tvl7 >= 50:
        add(AlertLevel.GOOD, "tvl_surge", f"{token.symbol}: TVL +{tvl7:.0f}% / 7d")

    sources = features.get("news_sources_7d") or 0
    if sources >= 5:
        add(AlertLevel.GOOD, "news_burst", f"{token.symbol}: {sources} independent news sources / 7d")

    price7 = features.get("price_7d_pct")
    if price7 is not None and price7 >= 100 and (tvl7 is None or tvl7 < 10):
        add(
            AlertLevel.WARN,
            "anomaly_pump_no_fundamentals",
            f"{token.symbol}: price +{price7:.0f}% without fundamental growth",
        )

    return alerts


async def _dedup_alerts(db: AsyncSession, alerts: list[Alert], now: datetime) -> list[Alert]:
    """Drop candidates of a kind already raised for the token in the last 24h."""
    if not alerts:
        return []
    token_ids = {a.token_id for a in alerts if a.token_id}
    kinds = {a.kind for a in alerts}
    since = now - timedelta(hours=24)
    rows = await db.execute(
        select(Alert.token_id, Alert.kind).where(
            Alert.token_id.in_(token_ids), Alert.kind.in_(kinds), Alert.created_at >= since
        )
    )
    recent = set(rows.all())
    return [a for a in alerts if (a.token_id, a.kind) not in recent]
