"""Security pipeline: automated token security scans (GoPlus for EVM).

Solana and deeper layers (static analysis via Slither, wallet graph) land in
v0.2 — the assessment schema already supports multi-source findings.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.collectors.goplus import GoPlusCollector
from cta.config import Settings
from cta.db.models import Alert, AlertLevel, SecurityAssessment, Token
from cta.logging_setup import get_logger
from cta.scoring.vetoes import evaluate_token_security

log = get_logger("security")


async def run_security_scan(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> dict[str, int]:
    """Scan tokens whose latest assessment is stale (or missing)."""
    stats = {"scanned": 0, "vetoes": 0, "errors": 0, "skipped_non_evm": 0}
    gp = GoPlusCollector(db, http, settings)
    now = datetime.now(UTC)
    stale_before = now - timedelta(seconds=settings.interval_security * 0.9)

    tokens = (await db.scalars(select(Token))).all()
    evm_tokens = [t for t in tokens if gp.supported(t.chain) and t.address.startswith("0x")]
    stats["skipped_non_evm"] = len(tokens) - len(evm_tokens)

    # Only tokens with recent market activity, most liquid first.
    candidates: list[Token] = []
    for token in evm_tokens:
        latest = (
            await db.scalars(
                select(SecurityAssessment)
                .where(SecurityAssessment.token_id == token.id)
                .order_by(SecurityAssessment.assessed_at.desc())
                .limit(1)
            )
        ).first()
        if latest is None or aware_latest(latest) < stale_before:
            candidates.append(token)
    candidates = candidates[: settings.security_max_tokens]

    for token in candidates:
        try:
            flags = await gp.token_security(token.chain, token.address)
        except Exception as exc:
            log.warning("security scan failed for %s/%s: %s", token.chain, token.address, exc)
            stats["errors"] += 1
            continue

        verdict = evaluate_token_security(flags or {})
        db.add(
            SecurityAssessment(
                token_id=token.id,
                source="goplus",
                score=verdict["score"],
                veto=verdict["veto"],
                findings=verdict["findings"],
                raw_flags=_slim_flags(flags or {}),
            )
        )
        stats["scanned"] += 1
        if verdict["veto"]:
            stats["vetoes"] += 1
            db.add(
                Alert(
                    token_id=token.id,
                    level=AlertLevel.CRITICAL,
                    kind="security_veto",
                    message=f"{token.symbol}: GoPlus hard veto ({_summary(verdict['findings'])})",
                    data={"findings": verdict["findings"]},
                )
            )

    await db.flush()
    log.info("security scan: %s", stats)
    return stats


def aware_latest(assessment: SecurityAssessment):
    from cta.util import aware

    ts = aware(assessment.assessed_at)
    return ts if ts else assessment.assessed_at


def _summary(findings: list[dict]) -> str:
    return ", ".join(f["code"] for f in findings[:3])


def _slim_flags(flags: dict) -> dict:
    """Keep the audit trail small but complete on meaningful flags."""
    keep = {}
    for key, value in flags.items():
        if value in (None, "", "0"):
            continue
        keep[key] = value
    return keep
