"""GitHub collector — development activity metrics.

API docs: https://docs.github.com/rest  (60 req/h anonymous, 5000 with token)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpx

from cta.collectors.base import BaseCollector
from cta.config import Settings


class GitHubCollector(BaseCollector):
    source: ClassVar[str] = "github"
    min_interval: ClassVar[float] = 2.5

    BASE = "https://api.github.com"

    def __init__(self, db, http: httpx.AsyncClient, settings: Settings) -> None:
        super().__init__(db, http, settings)
        self._headers = {
            "Accept": "application/vnd.github+json",
            **({"Authorization": f"Bearer {settings.github_token}"} if settings.github_token else {}),
        }

    async def repo(self, owner: str, name: str) -> dict[str, Any]:
        return await self.get_json(f"{self.BASE}/repos/{owner}/{name}", headers=self._headers)

    async def commits_since(self, owner: str, name: str, since: datetime) -> int:
        """Count commits since a date (single page strategy via per_page=100)."""
        data = await self.get_json(
            f"{self.BASE}/repos/{owner}/{name}/commits",
            params={"since": since.isoformat(), "per_page": 100},
            headers=self._headers,
        )
        return len(data) if isinstance(data, list) else 0

    async def contributors_count(self, owner: str, name: str) -> int:
        """Approximate contributor count via last-page Link header."""
        url = f"{self.BASE}/repos/{owner}/{name}/contributors"
        await self.limiter.acquire()
        resp = await self.http.get(url, params={"per_page": 1, "anon": "true"}, headers=self._headers)
        if resp.status_code == 409:  # empty repo
            return 0
        if resp.status_code == 429 or resp.status_code >= 500:
            raise RuntimeError(f"github contributors {owner}/{name} -> HTTP {resp.status_code}")
        resp.raise_for_status()
        link = resp.headers.get("Link", "")
        if 'rel="last"' in link:
            try:
                last_page = int(link.split('rel="last"')[0].rsplit("page=", 1)[1].split(">")[0].strip(";& "))
                return last_page
            except (IndexError, ValueError):
                pass
        try:
            return len(resp.json())
        except Exception:
            return 0

    async def snapshot_for_repo(self, repo_url: str) -> dict[str, Any]:
        """Full dev-activity snapshot from a repo URL."""
        owner, name = parse_repo_url(repo_url)
        if not owner:
            raise ValueError(f"cannot parse repo url: {repo_url}")
        meta = await self.repo(owner, name)
        commits_30d = await self.commits_since(
            owner, name, datetime.now(UTC) - timedelta(days=30)
        )
        contributors = await self.contributors_count(owner, name)
        return {
            "stars": meta.get("stargazers_count"),
            "forks": meta.get("forks_count"),
            "open_issues": meta.get("open_issues_count"),
            "commits_30d": commits_30d,
            "contributors": contributors,
            "pushed_at": meta.get("pushed_at"),
            "archived": meta.get("archived", False),
            "created_at": meta.get("created_at"),
        }


def parse_repo_url(url: str | None) -> tuple[str | None, str | None]:
    if not url or "github.com" not in url:
        return None, None
    parts = [p.strip("/") for p in url.split("github.com", 1)[1].split("/")]
    parts = [p for p in parts if p]
    if len(parts) >= 2:
        owner, name = parts[0], parts[1]
        # strip trailing ".git" and anchors
        return owner, name.removesuffix(".git")
    return None, None
