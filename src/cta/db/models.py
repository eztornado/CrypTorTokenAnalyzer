"""Database schema.

Design principles (see spec v1):
- Immutable, append-only snapshots: growth/acceleration is computed from
  history, never overwritten.
- Raw API payloads preserved for auditability.
- Every score/prediction records its version and the data cutoff it used,
  so historical scores can be reconstructed without look-ahead bias.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cta.db.base import Base, JSONVariant
from cta.util import utcnow

# --- status vocabularies (plain strings: migration-friendly) ---


class ProjectStatus:
    DISCOVERED = "DISCOVERED"
    WATCHLIST = "WATCHLIST"
    ANALYZED = "ANALYZED"
    HIGH_CONVICTION = "HIGH_CONVICTION"
    REJECTED = "REJECTED"
    BLOCKED = "BLOCKED"  # hard security veto


class CandidateSource:
    DEXSCREENER_NEW = "dexscreener:new_token_profiles"
    DEXSCREENER_BOOST = "dexscreener:boosts"
    COINGECKO_TRENDING = "coingecko:trending"
    MANUAL = "manual"


class AlertLevel:
    INFO = "info"
    GOOD = "good"
    WARN = "warn"
    CRITICAL = "critical"


class JobStatus:
    OK = "ok"
    PARTIAL = "partial"
    ERROR = "error"


def _ts() -> datetime:
    return utcnow()


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256))
    website: Mapped[str | None] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    categories: Mapped[list[Any] | None] = mapped_column(JSONVariant, default=list)
    github_url: Mapped[str | None] = mapped_column(String(512))
    twitter: Mapped[str | None] = mapped_column(String(256))

    # entity resolution
    defillama_slug: Mapped[str | None] = mapped_column(String(160), index=True)
    defillama_confidence: Mapped[str | None] = mapped_column(String(16))  # high|medium|low
    coingecko_id: Mapped[str | None] = mapped_column(String(96), index=True)

    status: Mapped[str] = mapped_column(String(32), default=ProjectStatus.DISCOVERED, index=True)
    first_source: Mapped[str | None] = mapped_column(String(96))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, onupdate=_ts)

    tokens: Mapped[list[Token]] = relationship(back_populates="project")


class Token(Base):
    __tablename__ = "tokens"
    __table_args__ = (
        UniqueConstraint("chain", "address", name="uq_tokens_chain_address"),
        Index("ix_tokens_symbol", "symbol"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    chain: Mapped[str] = mapped_column(String(32))
    address: Mapped[str] = mapped_column(String(128))
    symbol: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(256))
    decimals: Mapped[int | None] = mapped_column(Integer)
    coingecko_id: Mapped[str | None] = mapped_column(String(96), index=True)
    cg_match_confidence: Mapped[str | None] = mapped_column(String(16))
    image_url: Mapped[str | None] = mapped_column(String(512))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, onupdate=_ts)

    project: Mapped[Project] = relationship(back_populates="tokens")


class RawApiResponse(Base):
    """Audit log of every external payload we base decisions on."""

    __tablename__ = "raw_api_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    endpoint: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int | None] = mapped_column(Integer)
    payload_sha256: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any] | list[Any] | str | None] = mapped_column(JSONVariant)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
    source: Mapped[str] = mapped_column(String(32), default="dexscreener")
    price_usd: Mapped[float | None] = mapped_column(Float)
    liquidity_usd: Mapped[float | None] = mapped_column(Float)
    volume_24h_usd: Mapped[float | None] = mapped_column(Float)
    fdv_usd: Mapped[float | None] = mapped_column(Float)
    market_cap_usd: Mapped[float | None] = mapped_column(Float)
    price_change_24h_pct: Mapped[float | None] = mapped_column(Float)
    txns_24h: Mapped[int | None] = mapped_column(Integer)
    buys_24h: Mapped[int | None] = mapped_column(Integer)
    sells_24h: Mapped[int | None] = mapped_column(Integer)
    pair_address: Mapped[str | None] = mapped_column(String(128))
    pair_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FundamentalSnapshot(Base):
    __tablename__ = "fundamental_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
    source: Mapped[str] = mapped_column(String(32), default="defillama")
    tvl_usd: Mapped[float | None] = mapped_column(Float)
    mcap_usd: Mapped[float | None] = mapped_column(Float)
    fees_24h_usd: Mapped[float | None] = mapped_column(Float)
    revenue_24h_usd: Mapped[float | None] = mapped_column(Float)
    tvl_change_7d_pct: Mapped[float | None] = mapped_column(Float)
    tvl_change_30d_pct: Mapped[float | None] = mapped_column(Float)
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)


class GithubSnapshot(Base):
    __tablename__ = "github_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
    stars: Mapped[int | None] = mapped_column(Integer)
    forks: Mapped[int | None] = mapped_column(Integer)
    open_issues: Mapped[int | None] = mapped_column(Integer)
    commits_30d: Mapped[int | None] = mapped_column(Integer)
    contributors: Mapped[int | None] = mapped_column(Integer)
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)


class NewsItem(Base):
    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("guid", name="uq_news_guid"),
        Index("ix_news_cluster", "cluster_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), index=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.id"))
    guid: Mapped[str] = mapped_column(String(512))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(256))  # domain / outlet
    language: Mapped[str | None] = mapped_column(String(16))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sentiment: Mapped[float | None] = mapped_column(Float)  # -1..1 if available
    # cheap news clustering: normalized bag-of-tokens of the title
    cluster_key: Mapped[str | None] = mapped_column(String(96), index=True)


class SecurityAssessment(Base):
    __tablename__ = "security_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"), index=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
    source: Mapped[str] = mapped_column(String(32), default="goplus")
    score: Mapped[float] = mapped_column(Float, default=100.0)
    veto: Mapped[bool] = mapped_column(Boolean, default=False)
    findings: Mapped[list[Any] | None] = mapped_column(JSONVariant, default=list)
    raw_flags: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)


class ScoreRecord(Base):
    __tablename__ = "score_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"), index=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
    version: Mapped[str] = mapped_column(String(16), default="v0.1")
    alpha: Mapped[float | None] = mapped_column(Float)
    risk_adjusted: Mapped[float | None] = mapped_column(Float)
    fundamental: Mapped[float | None] = mapped_column(Float)
    market: Mapped[float | None] = mapped_column(Float)
    onchain: Mapped[float | None] = mapped_column(Float)
    narrative: Mapped[float | None] = mapped_column(Float)
    tokenomics: Mapped[float | None] = mapped_column(Float)
    security: Mapped[float | None] = mapped_column(Float)
    developers: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    vetoed: Mapped[bool] = mapped_column(Boolean, default=False)
    components: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    features: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"), index=True)
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts)
    # Point-in-time guarantee: every feature used must be observed_at <= this.
    feature_cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    horizon_days: Mapped[int] = mapped_column(Integer, default=30)
    model: Mapped[str] = mapped_column(String(64))
    model_version: Mapped[str] = mapped_column(String(32), default="v0")
    p_outperform: Mapped[float | None] = mapped_column(Float)
    expected_return: Mapped[float | None] = mapped_column(Float)
    features: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)


class Outcome(Base):
    __tablename__ = "outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(
        ForeignKey("predictions.id"), unique=True, index=True
    )
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts)
    token_return_pct: Mapped[float | None] = mapped_column(Float)
    benchmark_return_pct: Mapped[float | None] = mapped_column(Float)
    outperformed: Mapped[bool | None] = mapped_column(Boolean)


class JobRun(Base):
    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_name: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default=JobStatus.OK)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    error: Mapped[str | None] = mapped_column(Text)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), index=True)
    token_id: Mapped[int | None] = mapped_column(ForeignKey("tokens.id"), index=True)
    level: Mapped[str] = mapped_column(String(16))  # info|good|warn|critical
    kind: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_ts, index=True)
