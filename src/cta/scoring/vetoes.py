"""GoPlus flag evaluation: security findings, score and hard vetoes.

Philosophy (spec v1 §12): a hard veto is not "-10 points". It blocks the
project from ever reaching HIGH_CONVICTION, regardless of narrative.
"""

from __future__ import annotations

from typing import Any

# (flag, severity, human message). severity: critical -> veto, high -> -15, medium -> -6.
FLAG_RULES: list[tuple[str, str, str]] = [
    ("honeypot", "critical", "Honeypot: buying may be possible but selling is blocked"),
    ("cannot_sell_all", "critical", "Sellers cannot sell their full balance"),
    ("selfdestruct", "critical", "Contract contains selfdestruct capability"),
    ("is_mintable", "high", "Mint authority: unlimited supply can be created"),
    ("hidden_owner", "high", "Hidden owner wallet (obfuscated privileges)"),
    ("can_take_back_ownership", "high", "Owner can take back ownership"),
    ("owner_change_balance", "high", "Owner can modify arbitrary balances"),
    ("transfer_pausable", "high", "Transfers can be paused by the owner"),
    ("anti_whale_modifiable", "medium", "Anti-whale limits can be modified"),
    ("slippage_modifiable", "medium", "Trading slippage/tax can be modified"),
    ("trading_cooldown", "medium", "Trading cooldown between transactions"),
    ("personal_slippage_modifiable", "medium", "Per-wallet slippage can be modified"),
    ("is_proxy", "medium", "Upgradeable proxy contract (logic can change)"),
    ("external_call", "medium", "External calls at transfer (reentrancy surface)"),
    ("blacklist", "medium", "Blacklist function present"),
    ("whitelist", "medium", "Whitelist-based trading restriction"),
]

TAX_HIGH = 0.10   # 10%
TAX_MEDIUM = 0.03

PENALTY = {"high": 15.0, "medium": 6.0}


def _flag(flags: dict[str, Any], key: str) -> bool:
    return str(flags.get(key, "0")).lower() in ("1", "true", "yes")


def _decimal(flags: dict[str, Any], key: str) -> float | None:
    try:
        raw = flags.get(key)
        return None if raw in (None, "") else float(raw)
    except (TypeError, ValueError):
        return None


def evaluate_token_security(flags: dict[str, Any]) -> dict[str, Any]:
    """Pure function: raw GoPlus flags -> {score, veto, findings}."""
    findings: list[dict[str, str]] = []

    for key, severity, message in FLAG_RULES:
        if _flag(flags, key):
            findings.append(
                {"code": key.upper(), "severity": severity, "message": message}
            )

    for kind in ("buy_tax", "sell_tax"):
        value = _decimal(flags, kind)
        if value is None:
            continue
        if value >= TAX_HIGH:
            findings.append(
                {"code": kind.upper(), "severity": "high",
                 "message": f"{kind.replace('_', ' ').title()} is {value * 100:.1f}%"}
            )
        elif value >= TAX_MEDIUM:
            findings.append(
                {"code": kind.upper(), "severity": "medium",
                 "message": f"{kind.replace('_', ' ').title()} is {value * 100:.1f}%"}
            )

    # Holder concentration context (informational -> medium findings)
    for key, label, threshold in (
        ("owner_percentage", "Owner wallet holds", 0.05),
        ("creator_percentage", "Creator wallet holds", 0.05),
        ("top10_holder_percent", "Top-10 holders hold", 0.50),
    ):
        value = _decimal(flags, key)
        if value is not None and value >= threshold:
            findings.append(
                {"code": key.upper(), "severity": "medium",
                 "message": f"{label} {value * 100:.1f}% of supply"}
            )

    veto = any(f["severity"] == "critical" for f in findings)
    score = 100.0
    if not veto:
        for f in findings:
            score -= PENALTY.get(f["severity"], 0.0)
    else:
        score = 0.0

    return {"score": max(0.0, score), "veto": veto, "findings": findings}
