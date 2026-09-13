"""Operational discovery filters.

These are NOT investment rules: they only keep tokens that are logistically
worth tracking (enough liquidity/volume to have reliable data and to act on
if the research thesis holds).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from cta.config import Settings


@dataclass(slots=True)
class FilterOutcome:
    passed: bool
    reason: str | None = None


def apply_discovery_filters(pair: dict, settings: Settings, *, now: datetime | None = None) -> FilterOutcome:
    now = now or datetime.now(UTC)

    if pair.get("chain") not in settings.chains:
        return FilterOutcome(False, f"chain:{pair.get('chain')}")

    liquidity = pair.get("liquidity_usd") or 0
    if liquidity < settings.min_liquidity_usd:
        return FilterOutcome(False, "min_liquidity")

    volume = pair.get("volume_24h_usd") or 0
    if volume < settings.min_volume_24h_usd:
        return FilterOutcome(False, "min_volume_24h")

    created_ms = pair.get("pair_created_at")
    if created_ms is not None and settings.max_pair_age_days is not None:
        try:
            created = datetime.fromtimestamp(created_ms / 1000, tz=UTC)
            age_days = (now - created).total_seconds() / 86400
            if age_days > settings.max_pair_age_days:
                return FilterOutcome(False, "pair_too_old")
        except (OSError, OverflowError, ValueError):
            pass

    if not pair.get("symbol"):
        return FilterOutcome(False, "no_symbol")

    return FilterOutcome(True, None)
