"""Job definitions — the unit of work the scheduler (or the CLI) executes.

Every job is idempotent, returns a stats dict, and stores its own raw data
so a failed run never corrupts state: worst case, the next run redoes it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from cta.collectors.base import CollectorError
from cta.collectors.coingecko import CoinGeckoCollector
from cta.collectors.cryptopanic import CryptoPanicCollector
from cta.collectors.defillama import DefiLlamaCollector, fees_index
from cta.collectors.dexscreener import DexScreenerCollector, best_pair, parse_pair
from cta.collectors.gdelt import GdeltCollector, parse_seen_date
from cta.collectors.github import GitHubCollector
from cta.config import Settings
from cta.db.models import (
    FundamentalSnapshot,
    GithubSnapshot,
    MarketSnapshot,
    NewsItem,
    Project,
    Token,
)
from cta.discovery.pipeline import run_discovery
from cta.entities.resolver import link_entities
from cta.logging_setup import get_logger
from cta.util import aware, normalize_symbol

log = get_logger("jobs")


# --- discovery + market data ------------------------------------------------


async def job_discovery(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Discover new tokens via DexScreener (new profiles + boosts)."""
    return await run_discovery(db, http, settings)


async def job_market_refresh(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Refresh DEX market data for every tracked token (time-series backbone)."""
    ds = DexScreenerCollector(db, http, settings)
    stats = {"tokens": 0, "snapshots": 0, "errors": 0}

    tokens = (await db.scalars(select(Token))).all()
    for i in range(0, len(tokens), settings.discovery_batch_size):
        batch = tokens[i : i + settings.discovery_batch_size]
        try:
            pairs = await ds.pairs_for_tokens([t.address for t in batch])
        except Exception as exc:
            log.warning("market refresh batch failed: %s", exc)
            stats["errors"] += 1
            continue

        by_address: dict[str, list[dict[str, Any]]] = {}
        for pair in pairs:
            base = (pair.get("baseToken") or {}).get("address", "").lower()
            by_address.setdefault(base, []).append(pair)

        for token in batch:
            pair_raw = best_pair(by_address.get(token.address.lower(), []))
            if pair_raw is None:
                continue
            parsed = parse_pair(pair_raw)
            db.add(
                MarketSnapshot(
                    token_id=token.id,
                    source="dexscreener",
                    price_usd=parsed["price_usd"],
                    liquidity_usd=parsed["liquidity_usd"],
                    volume_24h_usd=parsed["volume_24h_usd"],
                    fdv_usd=parsed["fdv_usd"],
                    market_cap_usd=parsed["market_cap_usd"],
                    price_change_24h_pct=parsed["price_change_24h_pct"],
                    txns_24h=parsed["txns_24h"],
                    buys_24h=parsed["buys_24h"],
                    sells_24h=parsed["sells_24h"],
                    pair_address=parsed["pair_address"],
                )
            )
            stats["snapshots"] += 1
        stats["tokens"] += len(batch)

    return stats


# --- entity resolution + fundamentals ---------------------------------------


async def job_resolve_entities(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    return await link_entities(db, CoinGeckoCollector(db, http, settings), DefiLlamaCollector(db, http, settings))


async def job_fundamentals(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Snapshot TVL/fees/revenue for every project with a DefiLlama identity."""
    stats = {"projects": 0, "snapshots": 0, "no_identity": 0}
    dl = DefiLlamaCollector(db, http, settings)

    try:
        protocols = await dl.protocols()
    except Exception as exc:
        log.warning("defillama protocols failed: %s", exc)
        stats["error"] = str(exc)
        return stats

    by_slug = {p.get("slug"): p for p in protocols if p.get("slug")}
    try:
        fees = fees_index(await dl.fees_overview())
    except Exception as exc:
        log.warning("defillama fees failed (continuing without): %s", exc)
        fees = {}

    projects = (await db.scalars(select(Project).where(Project.defillama_slug.is_not(None)))).all()

    for project in projects:
        proto = by_slug.get(project.defillama_slug)
        if not proto:
            continue
        fee = fees.get(project.defillama_slug, {})
        db.add(
            FundamentalSnapshot(
                project_id=project.id,
                source="defillama",
                tvl_usd=_f(proto.get("tvl")),
                mcap_usd=_f(proto.get("mcap")),
                fees_24h_usd=_f(fee.get("fees_24h")),
                revenue_24h_usd=_f(fee.get("revenue_24h")),
                tvl_change_7d_pct=_f(proto.get("change_7d")),
                tvl_change_30d_pct=_f(proto.get("change_30d")),
                extra={
                    "tvl_change_1d_pct": _f(proto.get("change_1d")),
                    "chains": proto.get("chain"),
                },
            )
        )
        stats["snapshots"] += 1
    stats["projects"] = len(projects)
    return stats


async def job_enrich_projects(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Fill website/github/categories from CoinGecko coin detail (rate-limited)."""
    stats = {"enriched": 0, "checked": 0}
    cg = CoinGeckoCollector(db, http, settings)

    projects = (
        await db.scalars(
            select(Project).where(
                Project.coingecko_id.is_not(None),
                (Project.github_url.is_(None)) | (Project.website.is_(None)),
            )
        )
    ).all()
    for project in projects[: settings.enrichment_max_coins]:
        stats["checked"] += 1
        try:
            coin = await cg.coin(project.coingecko_id)
        except Exception as exc:
            log.warning("coin detail failed for %s: %s", project.coingecko_id, exc)
            continue
        links = coin.get("links") or {}
        homepages = [h for h in (links.get("homepage") or []) if h]
        repos = links.get("repos_url") or {}
        github_list = repos.get("github") or []
        project.website = project.website or (homepages[0] if homepages else None)
        project.github_url = project.github_url or (github_list[0] if github_list else None)
        if links.get("twitter_screen_name"):
            project.twitter = project.twitter or links["twitter_screen_name"]
        if coin.get("categories"):
            project.categories = [c for c in coin["categories"] if c][:8]
        if coin.get("description", {}).get("en"):
            project.description = coin["description"]["en"][:2000]
        stats["enriched"] += 1

    return stats


async def job_github(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Snapshot development activity for projects with a known repo."""
    stats = {"snapshots": 0, "errors": 0, "no_repo": 0}
    gh = GitHubCollector(db, http, settings)
    stale_before = datetime.now(UTC) - timedelta(seconds=settings.interval_github * 0.9)

    projects = (
        await db.scalars(select(Project).where(Project.github_url.is_not(None)))
    ).all()
    for project in projects[:30]:
        latest = (
            await db.scalars(
                select(GithubSnapshot)
                .where(GithubSnapshot.project_id == project.id)
                .order_by(GithubSnapshot.observed_at.desc())
                .limit(1)
            )
        ).first()
        if latest is not None and (aware(latest.observed_at) or latest.observed_at) > stale_before:
            continue
        try:
            snap = await gh.snapshot_for_repo(project.github_url)
        except ValueError as exc:
            # unparseable URL (e.g. an org page listed as repo by a provider):
            # invalidate so we stop retrying it every cycle
            log.warning("invalid github url for %s: %s", project.slug, exc)
            project.github_url = None
            stats["invalid_urls"] = stats.get("invalid_urls", 0) + 1
            continue
        except Exception as exc:
            log.warning("github snapshot failed for %s: %s", project.github_url, exc)
            stats["errors"] += 1
            continue
        pushed = None
        if snap.get("pushed_at"):
            try:
                pushed = datetime.fromisoformat(snap["pushed_at"].replace("Z", "+00:00"))
            except ValueError:
                pass
        db.add(
            GithubSnapshot(
                project_id=project.id,
                stars=snap.get("stars"),
                forks=snap.get("forks"),
                open_issues=snap.get("open_issues"),
                commits_30d=snap.get("commits_30d"),
                contributors=snap.get("contributors"),
                pushed_at=pushed,
                extra={"archived": snap.get("archived")},
            )
        )
        stats["snapshots"] += 1
    return stats


# --- news --------------------------------------------------------------------


def cluster_key_for(title: str) -> str:
    """Cheap news clustering: normalized bag of significant tokens."""
    words = {w.strip(".,:;!?'\"()").lower() for w in title.split()}
    significant = sorted(w for w in words if len(w) > 3)[:8]
    return "-".join(significant)[:96] or "untitled"


async def job_news(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict:
    """Collect news for the most interesting projects (GDELT + CryptoPanic)."""
    stats = {"projects": 0, "inserted": 0, "duplicates": 0}
    gdelt = GdeltCollector(db, http, settings)
    cp = CryptoPanicCollector(db, http, settings)

    projects = await _priority_projects(db, settings)
    by_symbol: dict[str, Project] = {}
    for project in projects:
        for token in project.tokens:
            by_symbol.setdefault(normalize_symbol(token.symbol), project)

    # TZ-safe dedup window: recent guids by primary key order.
    seen_guids = set(
        (await db.scalars(select(NewsItem.guid).order_by(NewsItem.id.desc()).limit(5000))).all()
    )

    for project in projects:
        stats["projects"] += 1
        symbols = [normalize_symbol(t.symbol) for t in project.tokens]

        # GDELT: multilingual global coverage. On rate-limit cooldown, stop
        # the GDELT part entirely — retrying per-project only burns the cycle.
        try:
            articles = await gdelt.articles(f'"{project.name}"', timespan="1w", max_records=50)
        except CollectorError:
            log.warning("gdelt rate-limited — skipping remaining projects this cycle")
            stats["gdelt_cooldown"] = True
            break
        except Exception as exc:
            log.warning("gdelt failed for %s: %s", project.name, exc)
            articles = []
        for a in articles:
            guid = a.get("url") or ""
            if not guid or guid in seen_guids:
                stats["duplicates"] += 1
                continue
            seen_guids.add(guid)
            db.add(
                NewsItem(
                    project_id=project.id,
                    guid=guid[:512],
                    title=a.get("title") or "",
                    url=a.get("url") or "",
                    source=a.get("domain"),
                    language=a.get("language"),
                    published_at=parse_seen_date(a.get("seendate")),
                    cluster_key=cluster_key_for(a.get("title") or ""),
                )
            )
            stats["inserted"] += 1

        # CryptoPanic: crypto-native sentiment
        if cp.available() and symbols:
            try:
                posts = await cp.posts(currencies=symbols)
            except Exception as exc:
                log.warning("cryptopanic failed: %s", exc)
                posts = []
            for p in posts:
                guid = f"cryptopanic:{p['guid']}"
                if not p.get("url") or guid in seen_guids:
                    stats["duplicates"] += 1
                    continue
                seen_guids.add(guid)
                published = _parse_iso(p.get("published_at"))
                db.add(
                    NewsItem(
                        project_id=by_symbol.get(normalize_symbol((p.get("currencies") or [""])[0]), project).id,
                        guid=guid[:512],
                        title=p["title"],
                        url=p["url"],
                        source=p.get("source"),
                        published_at=published,
                        sentiment=p.get("sentiment"),
                        cluster_key=cluster_key_for(p["title"]),
                    )
                )
                stats["inserted"] += 1

    return stats


async def _priority_projects(db: AsyncSession, settings: Settings) -> list[Project]:
    """News budget goes to watchlist/high-conviction projects first."""
    from cta.db.models import ProjectStatus

    projects = (
        await db.scalars(
            select(Project)
            .options(selectinload(Project.tokens))
            .where(Project.status.in_([ProjectStatus.WATCHLIST, ProjectStatus.HIGH_CONVICTION, ProjectStatus.ANALYZED]))
            .order_by(Project.updated_at.desc())
        )
    ).all()
    return list(projects[: settings.news_max_projects])


# --- helpers -----------------------------------------------------------------


def _f(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None
