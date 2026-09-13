"""Entity resolver: link tokens/projects to CoinGecko and DefiLlama identities.

Identity strength (spec v1 §8):
- HIGH   : contract address match (DefiLlama tokens map) or confirmed gecko_id link
- MEDIUM : unique symbol match across the reference universe
- LOW    : never auto-assigned; requires manual confirmation

Never merge two tokens by ticker alone — different contracts with the same
symbol are different assets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from cta.collectors.coingecko import CoinGeckoCollector
from cta.collectors.defillama import DefiLlamaCollector
from cta.db.models import Project, Token
from cta.logging_setup import get_logger
from cta.util import normalize_symbol

log = get_logger("resolver")


@dataclass(slots=True)
class LlamaIndexes:
    by_gecko_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_slug: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_symbol: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    # (chain, lowercase address) -> protocol payload
    by_address: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)


def build_llama_indexes(protocols: list[dict[str, Any]]) -> LlamaIndexes:
    idx = LlamaIndexes()
    for p in protocols:
        slug = p.get("slug")
        if not slug:
            continue
        idx.by_slug[slug] = p
        gecko = p.get("gecko_id")
        if gecko:
            idx.by_gecko_id[gecko] = p
        symbol = normalize_symbol(p.get("symbol") or p.get("tokenSymbol"))
        if symbol:
            idx.by_symbol.setdefault(symbol, []).append(p)
        chain = (p.get("chain") or "").lower()
        address = (p.get("address") or "").lower()
        if chain and address.startswith("0x"):
            idx.by_address[(chain, address)] = p
    return idx


def build_cgecko_symbol_index(markets: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    idx: dict[str, list[dict[str, Any]]] = {}
    for m in markets:
        symbol = normalize_symbol(m.get("symbol"))
        if symbol:
            idx.setdefault(symbol, []).append(m)
    return idx


def _match_confidence(candidates: list[dict[str, Any]]) -> str | None:
    """Unique-match policy: only auto-link when exactly one candidate exists."""
    return "medium" if len(candidates) == 1 else None


async def link_entities(db: AsyncSession, cg: CoinGeckoCollector, dl: DefiLlamaCollector) -> dict[str, int]:
    """Resolve identities for all unresolved tokens/projects. Idempotent."""
    stats = {"tokens_linked": 0, "projects_linked": 0, "tokens_seen": 0, "projects_seen": 0}

    protocols = await dl.protocols()
    idx = build_llama_indexes(protocols)

    markets = await cg.markets(page=1, per_page=250)
    cg_symbols = build_cgecko_symbol_index(markets)

    tokens = (await db.scalars(select(Token))).all()
    for token in tokens:
        stats["tokens_seen"] += 1
        if token.coingecko_id:
            continue
        symbol = normalize_symbol(token.symbol)
        candidates = cg_symbols.get(symbol, [])
        match = _match_confidence(candidates)
        if match:
            token.coingecko_id = candidates[0].get("id")
            token.cg_match_confidence = match
            stats["tokens_linked"] += 1

    # eager-load relationships: lazy access is not allowed in async sessions
    projects = (await db.scalars(select(Project).options(selectinload(Project.tokens)))).all()
    for project in projects:
        stats["projects_seen"] += 1
        if project.defillama_slug:
            continue

        resolved = False

        # 1) high confidence: any token address present in DefiLlama protocol record
        for token in project.tokens:
            hit = idx.by_address.get((token.chain, token.address.lower()))
            if hit and hit.get("slug"):
                project.defillama_slug = hit["slug"]
                project.defillama_confidence = "high"
                resolved = True
                break

        # 2) high confidence: token's confirmed gecko id maps to a DefiLlama gecko_id
        if not resolved:
            for token in project.tokens:
                if token.coingecko_id and token.coingecko_id in idx.by_gecko_id:
                    project.defillama_slug = idx.by_gecko_id[token.coingecko_id]["slug"]
                    project.defillama_confidence = "high"
                    resolved = True
                    break

        # 3) medium: unique symbol match in DefiLlama universe
        if not resolved and project.tokens:
            symbol = normalize_symbol(project.tokens[0].symbol)
            llama_candidates = idx.by_symbol.get(symbol, [])
            if len(llama_candidates) == 1:
                project.defillama_slug = llama_candidates[0]["slug"]
                project.defillama_confidence = "medium"
                resolved = True

        if resolved:
            # keep identities consistent project <-> tokens
            if not project.coingecko_id:
                project.coingecko_id = idx.by_slug.get(project.defillama_slug, {}).get("gecko_id")
            for token in project.tokens:
                if not token.coingecko_id and project.coingecko_id:
                    token.coingecko_id = project.coingecko_id
                    token.cg_match_confidence = project.defillama_confidence
            stats["projects_linked"] += 1

    await db.flush()
    log.info(
        "entity resolution: %s/%s tokens linked, %s/%s projects linked",
        stats["tokens_linked"], stats["tokens_seen"], stats["projects_linked"], stats["projects_seen"],
    )
    return stats
