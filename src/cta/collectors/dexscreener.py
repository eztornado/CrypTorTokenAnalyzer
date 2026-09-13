"""DexScreener collector — new-token discovery and DEX pair data.

Docs: https://docs.dexscreener.com/api/reference
Endpoints used:
  GET /token-profiles/latest/v1        (newly listed token profiles)
  GET /token-boosts/latest/v1          (boosted tokens = paid attention signal)
  GET /latest/dex/tokens/{addresses}   (pairs; up to 30 comma-separated addresses)
  GET /latest/dex/search?q={query}
"""

from __future__ import annotations

from typing import Any, ClassVar

from cta.collectors.base import BaseCollector


class DexScreenerCollector(BaseCollector):
    source: ClassVar[str] = "dexscreener"
    min_interval: ClassVar[float] = 0.25  # public allowance is generous (~300 rpm)

    BASE = "https://api.dexscreener.com"

    async def latest_token_profiles(self) -> list[dict[str, Any]]:
        data = await self.get_json(f"{self.BASE}/token-profiles/latest/v1")
        return data if isinstance(data, list) else []

    async def latest_boosts(self) -> list[dict[str, Any]]:
        data = await self.get_json(f"{self.BASE}/token-boosts/latest/v1")
        return data if isinstance(data, list) else []

    async def pairs_for_tokens(self, addresses: list[str]) -> list[dict[str, Any]]:
        """Fetch all DEX pairs for up to 30 token addresses (chain-agnostic)."""
        if not addresses:
            return []
        chunk = addresses[:30]
        data = await self.get_json(f"{self.BASE}/latest/dex/tokens/{','.join(chunk)}")
        pairs = (data or {}).get("pairs") or []
        return [p for p in pairs if isinstance(p, dict)]

    async def search_pairs(self, query: str) -> list[dict[str, Any]]:
        data = await self.get_json(f"{self.BASE}/latest/dex/search", params={"q": query})
        pairs = (data or {}).get("pairs") or []
        return [p for p in pairs if isinstance(p, dict)]


def best_pair(pairs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the most liquid pair for a token address."""
    def liquidity(p: dict[str, Any]) -> float:
        liq = (p.get("liquidity") or {}).get("usd")
        try:
            return float(liq or 0)
        except (TypeError, ValueError):
            return 0.0

    return max(pairs, key=liquidity, default=None)


def parse_pair(pair: dict[str, Any]) -> dict[str, Any]:
    """Normalise a DexScreener pair into our snapshot vocabulary."""
    txns = (pair.get("txns") or {}).get("h24") or {}
    volume = pair.get("volume") or {}
    price_change = pair.get("priceChange") or {}
    base = pair.get("baseToken") or {}
    liquidity = pair.get("liquidity") or {}
    return {
        "chain": (pair.get("chainId") or "").lower(),
        "dex_id": pair.get("dexId"),
        "pair_address": pair.get("pairAddress"),
        "address": (base.get("address") or "").lower(),
        "symbol": base.get("symbol"),
        "name": base.get("name"),
        "price_usd": _float(pair.get("priceUsd")),
        "liquidity_usd": _float(liquidity.get("usd")),
        "volume_24h_usd": _float(volume.get("h24")),
        "fdv_usd": _float(pair.get("fdv")),
        "market_cap_usd": _float(pair.get("marketCap")),
        "price_change_24h_pct": _float(price_change.get("h24")),
        "txns_24h": _int(txns.get("buys", 0) or 0) + _int(txns.get("sells", 0) or 0),
        "buys_24h": _int(txns.get("buys")),
        "sells_24h": _int(txns.get("sells")),
        "pair_created_at": pair.get("pairCreatedAt"),  # epoch ms or None
        "image_url": ((pair.get("info") or {}).get("imageUrl")),
    }


def _float(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None
