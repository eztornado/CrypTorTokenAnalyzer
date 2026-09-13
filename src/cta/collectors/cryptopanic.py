"""CryptoPanic collector — crypto-native news aggregator.

Docs: https://cryptopanic.com/developers/api/  (free tier requires a token)
"""

from __future__ import annotations

from typing import Any, ClassVar

from cta.collectors.base import BaseCollector


class CryptoPanicCollector(BaseCollector):
    source: ClassVar[str] = "cryptopanic"
    min_interval: ClassVar[float] = 1.5

    BASE = "https://cryptopanic.com/api/free/v1"

    def __init__(self, db, http, settings) -> None:
        super().__init__(db, http, settings)
        self._token = settings.cryptopanic_api_key

    def available(self) -> bool:
        return bool(self._token)

    async def posts(self, currencies: list[str] | None = None, *, limit: int = 50) -> list[dict[str, Any]]:
        if not self.available():
            return []
        params: dict[str, Any] = {
            "auth_token": self._token,
            "public": "true",
            "kind": "news",
        }
        if currencies:
            params["currencies"] = ",".join(c[:12] for c in currencies[:20])
        data = await self.get_json(f"{self.BASE}/posts/", params=params)
        results = (data or {}).get("results") or []
        out = []
        for r in results[:limit]:
            if not isinstance(r, dict):
                continue
            votes = r.get("votes") or {}
            positive = sum(votes.get(k, 0) or 0 for k in ("positive", "liked", "important"))
            negative = sum(votes.get(k, 0) or 0 for k in ("negative", "disliked", "toxic"))
            total = positive + negative
            out.append(
                {
                    "guid": str(r.get("id")),
                    "title": r.get("title") or "",
                    "url": r.get("url") or "",
                    "source": ((r.get("source") or {}).get("title")),
                    "published_at": r.get("published_at"),
                    "sentiment": (positive - negative) / total if total else None,
                    "currencies": [c.get("code") for c in r.get("currencies", []) if isinstance(c, dict)],
                }
            )
        return out
