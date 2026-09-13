"""CoinGecko collector — market data backbone and identity cross-reference.

Docs: https://docs.coingecko.com/reference
Free/demo tier friendly: conservative default rate (10 req/min without key).
"""

from __future__ import annotations

from typing import Any, ClassVar

from cta.collectors.base import BaseCollector
from cta.config import Settings


class CoinGeckoCollector(BaseCollector):
    source: ClassVar[str] = "coingecko"
    min_interval: ClassVar[float] = 6.5  # overridden per-settings in __init__

    BASE_FALLBACK = "https://api.coingecko.com/api/v3"

    def __init__(self, db, http, settings: Settings) -> None:
        super().__init__(db, http, settings)
        self.base_url = settings.coingecko_base_url
        # anonymous ~10-30 rpm; demo key 30 rpm. Leave headroom.
        self.limiter.min_interval = 60.0 / (settings.coingecko_rpm * 0.8)

    def _headers(self) -> dict[str, str]:
        if self.settings.coingecko_api_key:
            return {"x-cg-demo-api-key": self.settings.coingecko_api_key}
        return {}

    async def markets(
        self,
        *,
        page: int = 1,
        per_page: int = 250,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "vs_currency": "usd",
            "order": "market_cap_desc",
            "per_page": per_page,
            "page": page,
            "price_change_percentage": "24h,7d,30d",
        }
        if category:
            params["category"] = category
        data = await self.get_json(
            f"{self.base_url}/coins/markets", params=params, headers=self._headers()
        )
        return data if isinstance(data, list) else []

    async def trending(self) -> list[dict[str, Any]]:
        data = await self.get_json(f"{self.base_url}/search/trending", headers=self._headers())
        return [item.get("item", {}) for item in (data or {}).get("coins", []) if isinstance(item, dict)]

    async def coin(self, coin_id: str) -> dict[str, Any]:
        data = await self.get_json(
            f"{self.base_url}/coins/{coin_id}",
            params={
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "false",
                "developer_data": "false",
            },
            headers=self._headers(),
        )
        return data or {}

    async def market_chart(self, coin_id: str, days: int = 30) -> list[list[float]]:
        data = await self.get_json(
            f"{self.base_url}/coins/{coin_id}/market_chart",
            params={"vs_currency": "usd", "days": days, "interval": "daily"},
            headers=self._headers(),
        )
        return (data or {}).get("prices") or []

    async def simple_price(self, ids: str, vs_currencies: str = "usd") -> dict[str, Any]:
        return await self.get_json(
            f"{self.base_url}/simple/price",
            params={"ids": ids, "vs_currencies": vs_currencies},
            headers=self._headers(),
        )
