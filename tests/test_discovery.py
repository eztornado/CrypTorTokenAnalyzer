"""Discovery filter + DexScreener payload parsing tests."""

from __future__ import annotations

import time

from cta.collectors.dexscreener import best_pair, parse_pair
from cta.config import Settings
from cta.discovery.filters import apply_discovery_filters


def _settings(**overrides) -> Settings:
    base = dict(
        database_url="sqlite+aiosqlite://",
        chains=["ethereum", "solana", "base", "bsc"],
    )
    base.update(overrides)
    return Settings(**base)


def _pair(**overrides) -> dict:
    pair = {
        "chain": "ethereum",
        "address": "0xabc",
        "symbol": "TEST",
        "name": "Test Token",
        "price_usd": 0.0012,
        "liquidity_usd": 50_000.0,
        "volume_24h_usd": 30_000.0,
        "fdv_usd": 5_000_000.0,
        "market_cap_usd": 2_000_000.0,
        "price_change_24h_pct": 12.5,
        "txns_24h": 300,
        "buys_24h": 180,
        "sells_24h": 120,
        "pair_created_at": int((time.time() - 3600 * 24 * 5) * 1000),
        "pair_address": "0xpair",
        "image_url": None,
        "dex_id": "uniswap",
    }
    pair.update(overrides)
    return pair


def test_pair_passes_filters():
    outcome = apply_discovery_filters(_pair(), _settings())
    assert outcome.passed


def test_liquidity_filter():
    outcome = apply_discovery_filters(_pair(liquidity_usd=5_000), _settings())
    assert not outcome.passed and outcome.reason == "min_liquidity"


def test_volume_filter():
    outcome = apply_discovery_filters(_pair(volume_24h_usd=100), _settings())
    assert not outcome.passed and outcome.reason == "min_volume_24h"


def test_chain_filter():
    outcome = apply_discovery_filters(_pair(chain="polygon"), _settings(chains=["ethereum"]))
    assert not outcome.passed and outcome.reason.startswith("chain:")


def test_old_pair_filtered():
    old = _pair(pair_created_at=int((time.time() - 3600 * 24 * 400) * 1000))
    outcome = apply_discovery_filters(old, _settings(max_pair_age_days=120))
    assert not outcome.passed and outcome.reason == "pair_too_old"


def test_parse_pair_normalises():
    raw = {
        "chainId": "base",
        "dexId": "aerodrome",
        "pairAddress": "0xpair",
        "baseToken": {"address": "0xABC", "name": "Test", "symbol": "test"},
        "priceUsd": "0.5",
        "txns": {"h24": {"buys": 10, "sells": 5}},
        "volume": {"h24": 1000.0},
        "priceChange": {"h24": 4.2},
        "liquidity": {"usd": 25000.0},
        "fdv": 100000.0,
        "marketCap": 90000.0,
        "pairCreatedAt": 1700000000000,
        "info": {"imageUrl": "http://img"},
    }
    parsed = parse_pair(raw)
    assert parsed["chain"] == "base"
    assert parsed["address"] == "0xabc"
    # parse_pair returns the raw symbol; normalisation happens at persistence
    assert parsed["symbol"] == "test"
    assert parsed["txns_24h"] == 15
    assert parsed["liquidity_usd"] == 25000.0


def test_best_pair_picks_most_liquid():
    a = {"liquidity": {"usd": 100}}
    b = {"liquidity": {"usd": 900}}
    assert best_pair([a, b]) is b
