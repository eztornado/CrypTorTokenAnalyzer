"""GoPlus Security collector — automated token security for EVM chains.

Docs: https://docs.gopluslabs.io/  (open/free API)
"""

from __future__ import annotations

from typing import Any, ClassVar

from cta.collectors.base import BaseCollector

# GoPlus chain id mapping (EVM chains we track).
GOPLUS_CHAIN_IDS: dict[str, int] = {
    "ethereum": 1,
    "bsc": 56,
    "base": 8453,
    "polygon": 137,
    "arbitrum": 42161,
    "optimism": 10,
    "avalanche": 43114,
}


class GoPlusCollector(BaseCollector):
    source: ClassVar[str] = "goplus"
    min_interval: ClassVar[float] = 1.1

    BASE = "https://api.gopluslabs.io"

    def supported(self, chain: str) -> bool:
        return chain in GOPLUS_CHAIN_IDS

    async def token_security(self, chain: str, address: str) -> dict[str, Any]:
        """Security flags for an EVM token contract.

        Returns the raw flag dict for the token (values are strings "0"/"1"/decimal).
        Endpoint: GET /api/v1/token_security/{chain_id}?contract_addresses={address}
        """
        chain_id = GOPLUS_CHAIN_IDS[chain]
        data = await self.get_json(
            f"{self.BASE}/api/v1/token_security/{chain_id}",
            params={"contract_addresses": address.lower()},
        )
        if (data or {}).get("code") != 1:
            raise ValueError(f"goplus error: {data}")
        result = (data or {}).get("result") or {}
        return result.get(address.lower(), {})
