"""Discovery pipeline: find new tokens, filter, persist entities + first snapshot."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.collectors.dexscreener import (
    DexScreenerCollector,
    best_pair,
    parse_pair,
)
from cta.config import Settings
from cta.db.models import MarketSnapshot, Project, ProjectStatus, Token
from cta.discovery.filters import apply_discovery_filters
from cta.logging_setup import get_logger
from cta.util import normalize_symbol, slugify

log = get_logger("discovery")


async def _get_or_create_project(db: AsyncSession, pair: dict[str, Any], source: str) -> Project:
    """v0.1 policy: one project per token until the resolver links a canonical
    identity (DefiLlama slug), which acts as the merge anchor."""
    symbol = normalize_symbol(pair.get("symbol")) or "UNKNOWN"
    chain = pair.get("chain") or "unknown"
    address = pair.get("address") or ""

    token = (
        await db.scalars(
            select(Token).where(Token.chain == chain, Token.address == address)
        )
    ).first()
    if token:
        project = await db.get(Project, token.project_id)
        if project:
            return project

    slug = f"{slugify(symbol)}-{chain}-{address[:8] or 'na'}"
    project = Project(name=pair.get("name") or symbol, slug=slug, first_source=source)
    db.add(project)
    await db.flush()
    return project


async def _get_or_create_token(
    db: AsyncSession, project: Project, pair: dict[str, Any]
) -> tuple[Token, bool]:
    """Return (token, created). Flushes new tokens so ids exist for snapshots."""
    chain = pair["chain"]
    address = pair["address"]
    token = (
        await db.scalars(select(Token).where(Token.chain == chain, Token.address == address))
    ).first()
    created = token is None
    if token is None:
        token = Token(
            project_id=project.id,
            chain=chain,
            address=address,
            # all NOT NULL columns must be set before the explicit flush below
            symbol=normalize_symbol(pair.get("symbol")) or "UNKNOWN",
            name=pair.get("name"),
            image_url=pair.get("image_url"),
        )
        db.add(token)
        await db.flush()  # assign id before snapshots reference it
    else:
        token.symbol = normalize_symbol(pair.get("symbol")) or token.symbol
        token.name = pair.get("name") or token.name
        token.image_url = pair.get("image_url") or token.image_url
    return token, created


async def record_market_snapshot(db: AsyncSession, token: Token, pair: dict[str, Any]) -> None:
    created_ms = pair.get("pair_created_at")
    created_dt: datetime | None = None
    if created_ms:
        try:
            created_dt = datetime.fromtimestamp(created_ms / 1000, tz=UTC)
        except (OSError, OverflowError, ValueError):
            pass
    db.add(
        MarketSnapshot(
            token_id=token.id,
            source="dexscreener",
            price_usd=pair.get("price_usd"),
            liquidity_usd=pair.get("liquidity_usd"),
            volume_24h_usd=pair.get("volume_24h_usd"),
            fdv_usd=pair.get("fdv_usd"),
            market_cap_usd=pair.get("market_cap_usd"),
            price_change_24h_pct=pair.get("price_change_24h_pct"),
            txns_24h=pair.get("txns_24h"),
            buys_24h=pair.get("buys_24h"),
            sells_24h=pair.get("sells_24h"),
            pair_address=pair.get("pair_address"),
            pair_created_at=created_dt,
        )
    )


async def run_discovery(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict[str, int]:
    """One discovery pass over DexScreener's latest token profiles + boosts."""
    ds = DexScreenerCollector(db, http, settings)
    stats = {"candidates": 0, "new_tokens": 0, "updated": 0, "filtered_out": 0, "tracked": 0}

    candidates: list[tuple[str, str, str]] = []  # (chain, address, source)
    seen: set[tuple[str, str]] = set()

    for fetch, source in (
        (ds.latest_token_profiles, "dexscreener:new_token_profiles"),
        (ds.latest_boosts, "dexscreener:boosts"),
    ):
        try:
            entries = await fetch()
        except Exception as exc:
            log.warning("discovery source %s failed: %s", source, exc)
            continue
        for entry in entries:
            chain = (entry.get("chainId") or "").lower()
            address = (entry.get("tokenAddress") or "").lower()
            if not chain or not address or (chain, address) in seen:
                continue
            if chain not in settings.chains:
                continue
            seen.add((chain, address))
            candidates.append((chain, address, source))

    stats["candidates"] = len(candidates)
    candidates = candidates[: settings.discovery_max_new_per_run]

    # Resolve market data in batches of 30 addresses.
    for i in range(0, len(candidates), settings.discovery_batch_size):
        batch = candidates[i : i + settings.discovery_batch_size]
        try:
            pairs_by_token = await ds.pairs_for_tokens([addr for _, addr, _ in batch])
        except Exception as exc:
            log.warning("pair batch failed: %s", exc)
            continue

        by_address: dict[str, list[dict[str, Any]]] = {}
        for pair in pairs_by_token:
            base = (pair.get("baseToken") or {}).get("address", "").lower()
            if base:
                by_address.setdefault(base, []).append(pair)

        for chain, address, source in batch:
            pair_raw = best_pair(by_address.get(address, []))
            if pair_raw is None:
                continue
            try:
                # savepoint per candidate: a bad row rolls back alone and the
                # session stays usable for the rest of the run
                async with db.begin_nested():
                    pair = parse_pair(pair_raw)
                    pair["chain"] = chain  # trust the discovery feed for the chain
                    outcome = apply_discovery_filters(pair, settings)
                    if not outcome.passed:
                        stats["filtered_out"] += 1
                        continue

                    project = await _get_or_create_project(db, pair, source)
                    token, created = await _get_or_create_token(db, project, pair)
                    await record_market_snapshot(db, token, pair)
                    if created:
                        stats["new_tokens"] += 1
                        project.status = ProjectStatus.DISCOVERED
                    else:
                        stats["updated"] += 1
                        if project.status == ProjectStatus.DISCOVERED:
                            project.status = ProjectStatus.WATCHLIST
                    stats["tracked"] += 1
            except Exception as exc:
                # one malformed candidate must not sink the whole discovery run
                log.warning("candidate %s/%s failed: %s", chain, address, repr(exc)[:300])
                stats["errors"] = stats.get("errors", 0) + 1

    await db.flush()
    log.info("discovery: %s", stats)
    return stats
