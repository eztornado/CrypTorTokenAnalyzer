"""Feature engine tests on synthetic snapshot history."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from cta.db.models import MarketSnapshot
from cta.features.engine import acceleration, growth, value_at

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def _snap(liquidity: float, days_ago: float, price: float = 1.0) -> MarketSnapshot:
    return MarketSnapshot(
        token_id=1,
        observed_at=NOW - timedelta(days=days_ago),
        price_usd=price,
        liquidity_usd=liquidity,
        volume_24h_usd=liquidity / 10,
    )


def test_value_at_respects_point_in_time():
    rows = [_snap(100, 10), _snap(200, 3), _snap(300, 1)]
    assert value_at(rows, "liquidity_usd", NOW - timedelta(days=5)) == 100
    assert value_at(rows, "liquidity_usd", NOW) == 300
    assert value_at(rows, "liquidity_usd", NOW - timedelta(days=20)) is None


def test_growth_computes_pct_change():
    rows = [_snap(100, 30), _snap(400, 0)]
    assert growth(rows, "liquidity_usd", NOW, 30) == 300.0


def test_acceleration_detects_second_derivative():
    # week1: 100 -> 150 (+50%); week2: 150 -> 400 (+166.7%): positive acceleration
    rows = [
        _snap(100, 14),
        _snap(150, 7),
        _snap(400, 0),
    ]
    accel = acceleration(rows, "liquidity_usd", NOW, 7)
    assert accel is not None and accel > 100  # +166.7 - +50

    # constant growth rate -> zero acceleration
    steady = [_snap(100, 14), _snap(200, 7), _snap(400, 0)]
    assert acceleration(steady, "liquidity_usd", NOW, 7) == 0.0
