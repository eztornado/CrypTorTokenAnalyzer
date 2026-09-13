"""Forecasting labels: point-in-time correctness is the core invariant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from cta.db.models import MarketSnapshot, ScoreRecord
from cta.forecasting.baseline import NotEnoughData, heuristic_prior, train_logistic, walk_forward_rows
from cta.forecasting.labels import build_labelled_dataset, price_at

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def _snap(token_id: int, price: float, when: datetime) -> MarketSnapshot:
    return MarketSnapshot(token_id=token_id, observed_at=when, price_usd=price)


def test_price_at_never_looks_forward():
    rows = [
        _snap(1, 1.0, NOW - timedelta(days=10)),
        _snap(1, 2.0, NOW - timedelta(days=5)),
        _snap(1, 4.0, NOW + timedelta(days=5)),  # future: must be ignored
    ]
    assert price_at(rows, NOW - timedelta(days=6)) == 1.0
    assert price_at(rows, NOW) == 2.0
    assert price_at(rows, NOW - timedelta(days=20)) is None


def _score(token_id: int, when: datetime, alpha: float = 70.0) -> ScoreRecord:
    return ScoreRecord(
        token_id=token_id,
        computed_at=when,
        alpha=alpha,
        risk_adjusted=alpha,
        market=60.0,
        security=80.0,
        confidence=75.0,
    )


def test_dataset_only_uses_matured_scores():
    scores = [_score(1, NOW - timedelta(days=40)), _score(1, NOW - timedelta(days=3))]
    prices = [
        _snap(1, 1.0, NOW - timedelta(days=40)),
        _snap(1, 1.5, NOW - timedelta(days=10)),
    ]
    dataset = build_labelled_dataset(scores, {1: prices}, horizon_days=30, now=NOW)
    # only the 40d-old score has a full 30d window
    assert len(dataset) == 1
    assert dataset[0]["token_return_pct"] == 50.0
    assert dataset[0]["price_up"] == 1


def test_dataset_skips_unresolvable_prices():
    scores = [_score(1, NOW - timedelta(days=40))]
    dataset = build_labelled_dataset(scores, {}, horizon_days=30, now=NOW)
    assert dataset == []


def _synthetic_rows(n: int = 60):
    """Rows where alpha > 70 strongly predicts price_up (learnable signal)."""
    import random

    rng = random.Random(42)
    rows = []
    base = NOW - timedelta(days=120)
    for i in range(n):
        alpha = rng.uniform(20, 95)
        p_up = 0.9 if alpha > 70 else 0.15
        label = 1 if rng.random() < p_up else 0
        rows.append(
            {
                "token_id": 1,
                "computed_at": (base + timedelta(days=i)).isoformat(),
                "alpha": round(alpha, 1),
                "market": round(alpha * 0.8, 1),
                "security": 80.0,
                "confidence": 70.0,
                "fundamental": None,
                "tokenomics": None,
                "narrative": None,
                "developers": None,
                "onchain": None,
                "token_return_pct": 10.0 if label else -8.0,
                "price_up": label,
            }
        )
    return rows


def test_walk_forward_respects_time_order():
    rows = _synthetic_rows(30)
    folds = walk_forward_rows(rows, n_folds=2)
    for train, test in folds:
        last_train = train[-1]["computed_at"]
        first_test = test[0]["computed_at"]
        assert last_train <= first_test


def test_train_logistic_learns_signal():
    pytest.importorskip("sklearn")
    rows = _synthetic_rows(120)
    metrics = train_logistic(rows)
    assert metrics["oof_auc"] > 0.7


def test_train_logistic_refuses_tiny_datasets():
    pytest.importorskip("sklearn")
    with pytest.raises(NotEnoughData):
        train_logistic(_synthetic_rows(10))


def test_heuristic_prior_is_monotone_and_bounded():
    low = heuristic_prior(30, 50, 50)
    high = heuristic_prior(85, 95, 90)
    assert 0.0 < low < high <= 0.95
    assert heuristic_prior(80, None, 80) < heuristic_prior(80, 80, 80)
