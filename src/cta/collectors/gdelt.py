"""GDELT DOC 2.0 collector — global multilingual news monitoring (free).

Docs: https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from cta.collectors.base import BaseCollector
from cta.util import aware


class GdeltCollector(BaseCollector):
    source: ClassVar[str] = "gdelt"
    # GDELT DOC guidelines: ~1 request per 5s per IP; 429 = slow down.
    # Retries stay low: on a rate-limited IP it is better to give up fast and
    # let the news job cool down than to stall the whole cycle.
    min_interval: ClassVar[float] = 6.0
    max_retries: ClassVar[int] = 2
    retry_base_delay: ClassVar[float] = 8.0

    DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

    async def articles(
        self,
        query: str,
        *,
        timespan: str = "1w",
        max_records: int = 75,
        language: str | None = None,
    ) -> list[dict[str, Any]]:
        """Full-text news search over a rolling window.

        `query` examples: `"project name"`, `"project name" sourcelang:eng`
        """
        params: dict[str, Any] = {
            "query": query,
            "mode": "artlist",
            "maxrecords": str(max_records),
            "format": "json",
            "timespan": timespan,
            "sort": "datedesc",
        }
        if language:
            params["sourcelang"] = language
        data = await self.get_json(self.DOC_URL, params=params)
        articles = (data or {}).get("articles") or []
        return [a for a in articles if isinstance(a, dict)]


def parse_seen_date(raw: str | None) -> datetime | None:
    """GDELT seendate format: 20260913T120000Z."""
    if not raw:
        return None
    try:
        return aware(datetime.strptime(raw, "%Y%m%dT%H%M%SZ"))
    except (ValueError, TypeError):
        return None
