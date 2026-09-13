"""Forecasting labels & point-in-time dataset construction.

The cardinal rule: a label for a prediction made at t0 may only use prices
from after t0, and only snapshots recorded before each measurement point.
Feature data is never recomputed retroactively — it is read from the stored
ScoreRecord row that produced the prediction.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.collectors.coingecko import CoinGeckoCollector
from cta.config import Settings
from cta.db.models import MarketSnapshot, Outcome, Prediction, ScoreRecord
from cta.logging_setup import get_logger
from cta.util import aware, pct_change

log = get_logger("forecast")


def price_at(rows: list[MarketSnapshot], when: datetime) -> float | None:
    """Nearest price observed at or before `when` (no future data)."""
    best: tuple[datetime, float] | None = None
    for row in rows:
        observed = aware(row.observed_at)
        if observed is None or observed > when or row.price_usd is None:
            continue
        if best is None or observed > best[0]:
            best = (observed, row.price_usd)
    return best[1] if best else None


def _nearest_btc_price(series: list[list[float]], when_ms: int) -> float | None:
    best = None
    best_delta = None
    for ts, price in series:
        delta = abs(ts - when_ms)
        if best_delta is None or delta < best_delta:
            best_delta = delta
            best = price
    # reject matches more than 36h away from the requested instant
    if best is None or best_delta > 36 * 3600 * 1000:
        return None
    return best


async def resolve_outcomes(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict[str, int]:
    """Resolve mature predictions (predicted_at + horizon <= now) into outcomes."""
    stats = {"resolved": 0, "pending": 0, "skipped_no_data": 0}
    now = datetime.now(UTC)

    predictions = (
        await db.scalars(
            select(Prediction).outerjoin(Outcome, Outcome.prediction_id == Prediction.id).where(
                Outcome.id.is_(None)
            )
        )
    ).all()
    if not predictions:
        stats["pending"] = 0
        return stats

    btc_series: list[list[float]] = []
    max_horizon = max(p.horizon_days for p in predictions)
    try:
        cg = CoinGeckoCollector(db, http, settings)
        btc_series = await cg.market_chart("bitcoin", days=max_horizon + 10)
    except Exception as exc:
        log.warning("btc benchmark unavailable (%s): outcomes will be token-only", exc)

    for pred in predictions:
        due = aware(pred.predicted_at) + timedelta(days=pred.horizon_days)
        if due > now:
            stats["pending"] += 1
            continue

        rows = (
            await db.scalars(
                select(MarketSnapshot)
                .where(MarketSnapshot.token_id == pred.token_id)
                .order_by(MarketSnapshot.observed_at.asc())
            )
        ).all()
        p0 = price_at(rows, aware(pred.predicted_at))
        p1 = price_at(rows, due)
        if p0 is None or p1 is None or p0 <= 0:
            stats["skipped_no_data"] += 1
            continue

        token_return = pct_change(p0, p1)
        benchmark_return: float | None = None
        if btc_series:
            btc0 = _nearest_btc_price(btc_series, int(aware(pred.predicted_at).timestamp() * 1000))
            btc1 = _nearest_btc_price(btc_series, int(due.timestamp() * 1000))
            benchmark_return = pct_change(btc0, btc1)

        outperformed: bool | None = None
        if token_return is not None and benchmark_return is not None:
            outperformed = token_return > benchmark_return

        db.add(
            Outcome(
                prediction_id=pred.id,
                token_return_pct=token_return,
                benchmark_return_pct=benchmark_return,
                outperformed=outperformed,
            )
        )
        stats["resolved"] += 1

    log.info("label resolution: %s", stats)
    return stats


def build_labelled_dataset(
    score_rows: list[ScoreRecord],
    prices_by_token: dict[int, list[MarketSnapshot]],
    horizon_days: int = 30,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Point-in-time (feature, label) rows from stored scores + later prices.

    Only scores old enough to have a full horizon are used, so no partial
    windows or future information can leak into training.
    """
    now = now or datetime.now(UTC)
    dataset: list[dict[str, Any]] = []
    for score in score_rows:
        computed = aware(score.computed_at)
        if computed is None:
            continue
        due = computed + timedelta(days=horizon_days)
        if due > now:
            continue
        prices = prices_by_token.get(score.token_id, [])
        p0 = price_at(prices, computed)
        p1 = price_at(prices, due)
        if p0 is None or p1 is None or p0 <= 0:
            continue
        token_return = pct_change(p0, p1)
        if token_return is None:
            continue
        dataset.append(
            {
                "token_id": score.token_id,
                "computed_at": computed.isoformat(),
                # features recorded at decision time (immutable snapshot)
                "alpha": score.alpha,
                "risk_adjusted": score.risk_adjusted,
                "fundamental": score.fundamental,
                "market": score.market,
                "onchain": score.onchain,
                "tokenomics": score.tokenomics,
                "narrative": score.narrative,
                "developers": score.developers,
                "security": score.security,
                "confidence": score.confidence,
                # label + evaluation target
                "token_return_pct": token_return,
                "price_up": 1 if token_return > 0 else 0,
            }
        )
    return dataset
