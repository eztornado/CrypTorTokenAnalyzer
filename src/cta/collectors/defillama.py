"""DefiLlama collector — DeFi fundamentals (TVL, fees, revenue, raises).

Docs: https://defillama.com/docs/api  (free, no key required)
"""

from __future__ import annotations

from typing import Any, ClassVar

from cta.collectors.base import BaseCollector


class DefiLlamaCollector(BaseCollector):
    source: ClassVar[str] = "defillama"
    min_interval: ClassVar[float] = 1.1  # be polite: unauthenticated public API

    BASE = "https://api.llama.fi"

    async def protocols(self) -> list[dict[str, Any]]:
        """All tracked protocols with current TVL and change metrics.

        Payload is large (~10 MB) so raw storage is skipped.
        """
        data = await self.get_json(f"{self.BASE}/protocols", store_raw=False)
        return data if isinstance(data, list) else []

    async def fees_overview(self) -> list[dict[str, Any]]:
        """Per-protocol 24h fees/revenue across all tracked protocols."""
        data = await self.get_json(
            f"{self.BASE}/overview/fees",
            params={"excludeTotalDataChart": "true", "excludeTotalDataChartBreakdown": "true"},
            store_raw=False,
        )
        return (data or {}).get("protocols") or []

    async def raises(self) -> list[dict[str, Any]]:
        """Fundraising rounds dataset."""
        data = await self.get_json("https://api.defillama.com/raises", store_raw=False)
        return data if isinstance(data, list) else []


def fees_index(protocols: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """slug -> {fees_24h, revenue_24h} from the fees overview payload."""
    index: dict[str, dict[str, Any]] = {}
    for p in protocols:
        slug = p.get("slug")
        if not slug:
            continue
        index[slug] = {
            "fees_24h": p.get("total24h"),
            "revenue_24h": p.get("total24h") if p.get("total24h") is not None else None,
        }
    return index
