"""Response schemas for the read-only web API.

Every datetime passes through :func:`cta.util.aware` (``UTCDatetime``): SQLite
returns naive UTC values, and the API contract is ISO-8601 with offset.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict

from cta.util import aware

T = TypeVar("T")

UTCDatetime = Annotated[datetime | None, BeforeValidator(aware)]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class HealthOut(BaseModel):
    status: str
    version: str


class ReadyOut(BaseModel):
    status: str
    database: str


class TotalsOut(BaseModel):
    projects: int
    tokens: int
    market_snapshots: int
    score_records: int
    alerts: int


class MetaOut(BaseModel):
    version: str
    database: str
    counts: dict[str, int]
    totals: TotalsOut
    chains: list[str]
    last_score_at: UTCDatetime
    last_job_at: UTCDatetime


class SubScoresOut(BaseModel):
    """Fixed order mirrors `cta inspect`: Fundamental, Market, On-chain,
    Narrative, Tokenomics, Security, Developers."""

    fundamental: float | None = None
    market: float | None = None
    onchain: float | None = None
    narrative: float | None = None
    tokenomics: float | None = None
    security: float | None = None
    developers: float | None = None


class ScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    token_id: int
    computed_at: UTCDatetime
    version: str
    alpha: float | None = None
    risk_adjusted: float | None = None
    confidence: float | None = None
    vetoed: bool = False
    subscores: SubScoresOut
    weights_effective: dict[str, float] | None = None
    features: dict[str, Any] | None = None


class ScorePointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    t: UTCDatetime
    alpha: float | None = None
    risk_adjusted: float | None = None


class SeriesPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    t: UTCDatetime
    price_usd: float | None = None
    liquidity_usd: float | None = None
    volume_24h_usd: float | None = None
    market_cap_usd: float | None = None


class TokenRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str | None = None
    chain: str
    address: str
    image_url: str | None = None
    coingecko_id: str | None = None
    cg_match_confidence: str | None = None


class MarketTileOut(BaseModel):
    """Market numbers as shown by `cta inspect` (MCAP/LIQUIDITY/VOL/PRICE/24H)."""

    mcap_usd: float | None = None
    liquidity_usd: float | None = None
    volume_24h_usd: float | None = None
    price_usd: float | None = None
    price_change_24h_pct: float | None = None


class ProjectSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    status: str
    categories: list[Any] | None = None
    website: str | None = None
    github_url: str | None = None
    twitter: str | None = None
    first_source: str | None = None
    first_seen_at: UTCDatetime
    updated_at: UTCDatetime


class HistoryOut(BaseModel):
    scores: list[ScorePointOut] = []
    price: list[SeriesPointOut] = []


class ProjectRowOut(ProjectSummaryOut):
    """One ranking row: project + its primary token + latest score/market."""

    token_id: int
    symbol: str
    chain: str
    score: ScoreOut | None = None
    market: MarketTileOut | None = None
    history: HistoryOut | None = None


class CountersOut(BaseModel):
    news: int
    alerts: int
    market_snapshots: int
    fundamental_snapshots: int
    github_snapshots: int


class TokenWithScoreOut(TokenRefOut):
    score: ScoreOut | None = None


class ProjectDetailOut(ProjectSummaryOut):
    description: str | None = None
    defillama_slug: str | None = None
    defillama_confidence: str | None = None
    coingecko_id: str | None = None
    tokens: list[TokenWithScoreOut] = []
    market: MarketTileOut | None = None
    counters: CountersOut


class SecurityFindingOut(BaseModel):
    code: str | None = None
    severity: str | None = None
    message: str | None = None


class SecurityAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    assessed_at: UTCDatetime
    source: str
    score: float
    veto: bool
    findings: list[SecurityFindingOut] = []


class NewsItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    published_at: UTCDatetime
    source: str | None = None
    title: str
    url: str
    sentiment: float | None = None
    language: str | None = None


class AlertOut(BaseModel):
    created_at: UTCDatetime
    level: str
    kind: str
    message: str
    data: dict[str, Any] | None = None
    project_id: int | None = None
    project_slug: str | None = None
    symbol: str | None = None


class JobRunOut(BaseModel):
    job_name: str
    started_at: UTCDatetime
    finished_at: UTCDatetime
    duration_s: float | None = None
    status: str
    stats: dict[str, Any] | None = None
    error: str | None = None


class JobsOut(BaseModel):
    runs: list[JobRunOut]
    names: list[str]
    last: dict[str, JobRunOut]


class OutcomeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    resolved_at: UTCDatetime
    token_return_pct: float | None = None
    benchmark_return_pct: float | None = None
    outperformed: bool | None = None


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    predicted_at: UTCDatetime
    feature_cutoff_at: UTCDatetime
    horizon_days: int
    model: str
    model_version: str
    p_outperform: float | None = None
    expected_return: float | None = None
    outcome: OutcomeOut | None = None


class TokenDetailOut(TokenRefOut):
    project_id: int
    project_slug: str
    project_name: str
    project_status: str
    score: ScoreOut | None = None
    market: MarketTileOut | None = None
    security: SecurityAssessmentOut | None = None
    prediction: PredictionOut | None = None


class SearchResultOut(BaseModel):
    type: str  # "project" | "token"
    project_slug: str
    project_name: str
    token_id: int | None = None
    symbol: str | None = None
    chain: str | None = None
    risk_adjusted: float | None = None
