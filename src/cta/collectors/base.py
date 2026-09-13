"""Collector base: the single contract every data source must honour.

Responsibilities per spec v1 §10:
- rate limiting (per-source token interval)
- retries with exponential backoff on 429/5xx/network errors
- raw payload preservation (audit trail) with size cap
- timeouts, error normalisation, structured logging
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, ClassVar

import httpx
import orjson
from sqlalchemy.ext.asyncio import AsyncSession

from cta.config import Settings
from cta.db.models import RawApiResponse
from cta.logging_setup import get_logger
from cta.util import sha256_hex

MAX_RAW_PAYLOAD_BYTES = 1_000_000  # store truncated marker above this size

log = get_logger("collectors")


class CollectorError(RuntimeError):
    pass


class RateLimiter:
    """Serialises requests per collector, keeping a minimum interval."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._next_slot = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._next_slot - now
            self._next_slot = max(now, self._next_slot) + self._min_interval
        if wait > 0:
            await asyncio.sleep(wait)


class BaseCollector:
    source: ClassVar[str] = "base"
    min_interval: ClassVar[float] = 0.5
    max_retries: ClassVar[int] = 3
    retry_base_delay: ClassVar[float] = 1.5

    def __init__(self, db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> None:
        self.db = db
        self.http = http
        self.settings = settings
        self.limiter = RateLimiter(self.min_interval)

    # --- public helpers -------------------------------------------------

    async def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        store_raw: bool = True,
    ) -> Any:
        return await self._request("GET", url, params=params, headers=headers, store_raw=store_raw)

    async def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        store_raw: bool = True,
    ) -> Any:
        return await self._request(
            "POST", url, params=params, headers=headers, json_body=json_body, store_raw=store_raw
        )

    # --- internals -------------------------------------------------------

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        store_raw: bool = True,
    ) -> Any:
        await self.limiter.acquire()
        delay = self.retry_base_delay
        last_error: Exception | None = None
        for _attempt in range(1, self.max_retries + 1):
            try:
                resp = await self.http.request(method, url, params=params, json=json_body, headers=headers)
            except httpx.HTTPError as exc:
                last_error = exc
                await asyncio.sleep(delay)
                delay *= 2
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                last_error = CollectorError(f"{self.source} {url} -> HTTP {resp.status_code}")
                # 429: honour the provider's pacing signal with extra patience
                await asyncio.sleep(delay * (2 if resp.status_code == 429 else 1))
                delay *= 2
                continue

            if resp.status_code >= 400:
                # Client error: retrying will not help.
                raise CollectorError(f"{self.source} {url} -> HTTP {resp.status_code}: {resp.text[:200]}")

            try:
                data = orjson.loads(resp.content)
            except orjson.JSONDecodeError:
                data = resp.text

            if store_raw:
                await self._store_raw(url, params, resp.status_code, resp.content, data)
            return data

        raise CollectorError(f"{self.source} {url} failed after {self.max_retries} attempts: {last_error}")

    async def _store_raw(
        self,
        url: str,
        params: dict[str, Any] | None,
        status_code: int,
        content: bytes,
        data: Any,
    ) -> None:
        digest = sha256_hex(content)
        if len(content) > MAX_RAW_PAYLOAD_BYTES:
            payload: Any = {"_truncated": True, "size_bytes": len(content), "sha256": digest}
        else:
            payload = data if isinstance(data, (dict, list, str)) else str(data)
        self.db.add(
            RawApiResponse(
                source=self.source,
                endpoint=url,
                status_code=status_code,
                payload_sha256=digest,
                payload=payload,
            )
        )
