"""Scoring engine unit tests: availability weighting, confidence, risk adjust."""

from __future__ import annotations

from cta.scoring.engine import (
    data_confidence,
    fundamental_score,
    market_score,
    risk_adjusted_score,
    tokenomics_score,
)
from cta.scoring.vetoes import evaluate_token_security


def test_weighted_components_ignore_missing_data():
    # only one component available -> score is that component, not 0
    score = fundamental_score({"tvl_30d_pct": 150.0})
    assert score is not None
    assert score > 95  # max of the 0..150 linear map


def test_components_none_when_no_data():
    assert fundamental_score({}) is None
    assert market_score({}) is None
    assert tokenomics_score({}) is None


def test_score_is_none_not_zero_for_partial_absence():
    # a project with no fee data must not be punished as if fees were zero
    score = fundamental_score({"tvl_30d_pct": 100.0, "tvl_7d_pct": 50.0})
    assert score is not None and score > 50


def test_low_fdv_mcap_ratio_scores_high_tokenomics():
    good = tokenomics_score({"fdv_mcap_ratio": 1.0})
    bad = tokenomics_score({"fdv_mcap_ratio": 12.0})
    assert good is not None and bad is not None
    assert good > 90
    assert bad < 15


def test_risk_adjustment_zeroes_on_veto():
    assert risk_adjusted_score(90, security=95, liquidity_usd=1e6, confidence=90, vetoed=True) == 0.0


def test_risk_adjustment_penalises_unknown_security():
    known = risk_adjusted_score(80, security=90, liquidity_usd=1e6, confidence=80, vetoed=False)
    unknown = risk_adjusted_score(80, security=None, liquidity_usd=1e6, confidence=80, vetoed=False)
    assert known > unknown


def test_risk_adjustment_rewards_liquidity():
    liquid = risk_adjusted_score(80, security=80, liquidity_usd=5_000_000, confidence=80, vetoed=False)
    illiquid = risk_adjusted_score(80, security=80, liquidity_usd=20_000, confidence=80, vetoed=False)
    assert liquid > illiquid


def test_confidence_penalises_missing_security(settings):
    full = data_confidence(
        {
            "liquidity_usd": 1e6,
            "security_score": 90.0,
            "tvl_usd": 1e6,
            "github_commits_30d": 40,
            "news_count_7d": 5,
        },
        settings,
    )
    no_security = data_confidence(
        {"liquidity_usd": 1e6, "tvl_usd": 1e6, "github_commits_30d": 40, "news_count_7d": 5},
        settings,
    )
    assert full > no_security
    assert no_security < 70  # below the conviction-confidence bar


# --- security flag evaluation -------------------------------------------------


def test_honeypot_is_hard_veto():
    verdict = evaluate_token_security({"honeypot": "1", "is_open_source": "1"})
    assert verdict["veto"] is True
    assert verdict["score"] == 0.0
    codes = {f["code"] for f in verdict["findings"]}
    assert "HONEYPOT" in codes


def test_mintable_and_hidden_owner_score_low_but_not_veto():
    verdict = evaluate_token_security({"is_mintable": "1", "hidden_owner": "1"})
    assert verdict["veto"] is False
    assert verdict["score"] == 70.0  # 100 - 15 - 15


def test_high_buy_tax_flagged():
    verdict = evaluate_token_security({"buy_tax": "0.15"})
    codes = {f["code"] for f in verdict["findings"]}
    assert "BUY_TAX" in codes
    assert verdict["score"] < 100


def test_clean_contract_scores_100():
    verdict = evaluate_token_security({"is_open_source": "1", "is_in_dex": "1"})
    assert verdict["veto"] is False
    assert verdict["score"] == 100.0
    assert verdict["findings"] == []


def test_top10_holder_concentration_reported():
    verdict = evaluate_token_security({"top10_holder_percent": "0.82"})
    assert any(f["code"] == "TOP10_HOLDER_PERCENT" for f in verdict["findings"])
