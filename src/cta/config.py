"""Central configuration for CryptorTokenAnalyzer.

Environment-driven (prefix ``CTA_``) with sensible free-tier defaults.
Scoring weights / thresholds can optionally be overridden from
``config/scoring.yaml`` so the scoring model stays tunable without code changes.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ScoringConfig(BaseModel):
    """Weights and thresholds used by the scoring engine.

    These are *starting* calibration values, to be tuned against measured
    outcomes once enough labelled history exists — not investment rules.
    """

    # Sub-score weights (must sum ~1.0). Unavailable sub-scores are excluded
    # and the remaining weights re-normalised, with coverage tracked.
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "fundamental": 0.24,
            "market": 0.18,
            "security": 0.18,
            "tokenomics": 0.10,
            "narrative": 0.10,
            "developers": 0.10,
            "onchain": 0.10,
        }
    )
    # Data-confidence penalty applied when security is unknown.
    security_unknown_penalty: float = 0.15
    # Confidence thresholds for HIGH_CONVICTION promotion.
    conviction_min_score: float = 72.0
    conviction_min_confidence: float = 65.0
    # Liquidity log-map range (USD) for market scoring.
    liquidity_low: float = 20_000.0
    liquidity_high: float = 5_000_000.0

    @model_validator(mode="after")
    def _check_weights(self) -> ScoringConfig:
        total = sum(self.weights.values())
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"scoring weights must sum to 1.0 (got {total:.3f})")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CTA_",
        env_file=(".env", str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- storage ---
    database_url: str = "sqlite+aiosqlite:///data/cta.db"
    data_dir: Path = PROJECT_ROOT / "data"

    # --- health endpoint for container platforms (0 disables it) ---
    health_port: int = 0
    health_host: str = "0.0.0.0"

    # --- read-only web UI (FastAPI + SPA) ---
    web_host: str = "0.0.0.0"
    web_port: int = 8080
    web_static_dir: Path | None = None

    # --- universe ---
    chains: list[str] = Field(default_factory=lambda: ["ethereum", "solana", "base", "bsc"])

    # --- HTTP ---
    request_timeout: float = 30.0
    max_concurrency: int = 8
    user_agent: str = "CryptorTokenAnalyzer/0.1 (research; +https://github.com/local)"
    log_level: str = "INFO"

    # --- credentials (optional) ---
    coingecko_api_key: str | None = None
    github_token: str | None = None
    cryptopanic_api_key: str | None = None

    # --- discovery filters (operational, not investment rules) ---
    min_liquidity_usd: float = 20_000.0
    min_volume_24h_usd: float = 10_000.0
    max_pair_age_days: float = 120.0
    discovery_batch_size: int = 30
    discovery_max_new_per_run: int = 120

    # --- job intervals (seconds) ---
    interval_discovery: int = 300
    interval_market: int = 900
    interval_fundamentals: int = 3600
    interval_security: int = 21_600
    interval_github: int = 21_600
    interval_news: int = 900
    interval_scoring: int = 1800
    interval_labels: int = 86_400

    # --- caps per run (keeps free-tier quotas healthy) ---
    enrichment_max_coins: int = 40
    news_max_projects: int = 40
    security_max_tokens: int = 150

    # Optional explicit path to the scoring calibration file.
    scoring_config: Path | None = None

    scoring: ScoringConfig = Field(default_factory=ScoringConfig)

    @model_validator(mode="after")
    def _load_scoring_yaml(self) -> Settings:
        # Resolution order: explicit override → ./config (container/repo cwd)
        # → project root (editable installs). With a wheel install PROJECT_ROOT
        # lives inside site-packages, so the cwd copy is what ships in Docker.
        candidates = [Path.cwd() / "config" / "scoring.yaml", PROJECT_ROOT / "config" / "scoring.yaml"]
        if self.scoring_config is not None:
            candidates.insert(0, Path(self.scoring_config))
        yaml_path = next((p for p in candidates if p.is_file()), None)
        if yaml_path is not None:
            try:
                raw = yaml.safe_load(yaml_path.read_text()) or {}
                self.scoring = ScoringConfig(**raw)
            except Exception as exc:  # fail fast on bad config, not mid-run
                raise ValueError(f"Invalid scoring config ({yaml_path}): {exc}") from exc
        return self

    # --- derived ---
    @property
    def web_static_resolved(self) -> Path | None:
        """Built SPA location: explicit override → ./web/dist → repo copy."""
        candidates: list[Path] = []
        if self.web_static_dir is not None:
            candidates.append(Path(self.web_static_dir))
        candidates += [Path.cwd() / "web" / "dist", PROJECT_ROOT / "web" / "dist"]
        return next((p for p in candidates if (p / "index.html").is_file()), None)

    @property
    def coingecko_base_url(self) -> str:
        return (
            "https://pro-api.coingecko.com/api/v3"
            if self.coingecko_api_key
            else "https://api.coingecko.com/api/v3"
        )

    @property
    def coingecko_rpm(self) -> float:
        # demo key: ~30 req/min; anonymous: conservative 10 req/min.
        return 30.0 if self.coingecko_api_key else 10.0


def load_settings() -> Settings:
    return Settings()
