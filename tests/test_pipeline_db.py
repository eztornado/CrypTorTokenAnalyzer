"""End-to-end DB integration: entities -> features -> scoring -> veto block."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from cta.db.models import (
    MarketSnapshot,
    Project,
    ProjectStatus,
    ScoreRecord,
    SecurityAssessment,
    Token,
)
from cta.features.engine import build_feature_vector
from cta.scoring.engine import run_scoring

NOW = datetime.now(UTC)


async def _seed_token(db, *, symbol="TEST", liquidity=250_000.0, chain="ethereum"):
    project = Project(name="Test Project", slug=f"test-{symbol.lower()}", status=ProjectStatus.DISCOVERED)
    db.add(project)
    await db.flush()
    token = Token(project_id=project.id, chain=chain, address="0xabc", symbol=symbol)
    db.add(token)
    await db.flush()
    # 30 days of growing liquidity + volume history
    for days_ago in range(30, -1, -2):
        factor = 1 + (30 - days_ago) / 30  # linear growth 1.0 -> 2.0
        db.add(
            MarketSnapshot(
                token_id=token.id,
                observed_at=NOW - timedelta(days=days_ago),
                price_usd=0.5 * factor,
                liquidity_usd=liquidity * factor,
                volume_24h_usd=liquidity * factor / 5,
                fdv_usd=1_000_000 * factor,
                market_cap_usd=800_000 * factor,
            )
        )
    await db.flush()
    return project, token


async def test_feature_vector_from_history(db, settings):
    _project, token = await _seed_token(db)
    project = await db.get(Project, token.project_id)
    features = await build_feature_vector(db, token, project)
    assert features["liquidity_usd"] == 500_000.0
    assert features["liquidity_7d_pct"] is not None and features["liquidity_7d_pct"] > 10
    assert features["fdv_mcap_ratio"] == 1.25
    assert features["security_score"] is None


async def test_scoring_creates_record_and_promotes_status(db, settings):
    project, token = await _seed_token(db)
    stats = await run_scoring(db, settings)
    assert stats["scored"] == 1
    score = (
        await db.scalars(select(ScoreRecord).where(ScoreRecord.token_id == token.id))
    ).first()
    assert score is not None
    assert score.alpha is not None
    assert score.confidence is not None
    # growth across every dimension -> watchlist at minimum
    assert project.status in (ProjectStatus.WATCHLIST, ProjectStatus.ANALYZED, ProjectStatus.HIGH_CONVICTION)


async def test_security_veto_blocks_project(db, settings):
    project, token = await _seed_token(db)
    db.add(
        SecurityAssessment(
            token_id=token.id,
            score=0.0,
            veto=True,
            findings=[{"code": "HONEYPOT", "severity": "critical", "message": "honeypot"}],
            raw_flags={"honeypot": "1"},
        )
    )
    await db.flush()
    stats = await run_scoring(db, settings)
    assert stats["vetoed"] == 1
    score = (
        await db.scalars(select(ScoreRecord).where(ScoreRecord.token_id == token.id))
    ).first()
    assert score.vetoed is True
    assert score.risk_adjusted == 0.0
    assert project.status == ProjectStatus.BLOCKED


async def test_tokens_without_market_data_are_skipped(db, settings):
    project = Project(name="Empty", slug="empty", status=ProjectStatus.DISCOVERED)
    db.add(project)
    await db.flush()
    db.add(Token(project_id=project.id, chain="ethereum", address="0xdead", symbol="EMPTY"))
    await db.flush()
    stats = await run_scoring(db, settings)
    assert stats["skipped"] == 1
    assert stats["scored"] == 0
