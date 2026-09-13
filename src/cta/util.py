"""Small shared helpers (time, math)."""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def aware(dt: datetime | None) -> datetime | None:
    """Normalise DB datetimes: SQLite returns naive UTC values."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def pct_change(old: float | None, new: float | None) -> float | None:
    """Percentage change in [-inf, inf]; None if not computable."""
    if old is None or new is None or old == 0:
        return None
    return (new - old) / abs(old) * 100.0


def log_map(value: float | None, low: float, high: float) -> float | None:
    """Map a positive value onto 0-100 on a logarithmic scale."""
    if value is None or value <= 0 or low <= 0 or high <= low:
        return None
    lo, hi = math.log10(low), math.log10(high)
    return clamp((math.log10(value) - lo) / (hi - lo) * 100.0)


def linear_map(value: float | None, low: float, high: float, *, invert: bool = False) -> float | None:
    """Map value from [low, high] to [0, 100] (inverted: high -> 0)."""
    if value is None or high == low:
        return None
    score = (value - low) / (high - low) * 100.0
    if invert:
        score = 100.0 - score
    return clamp(score)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_symbol(symbol: str | None) -> str:
    return (symbol or "").strip().upper()


def slugify(name: str) -> str:
    out = "".join(ch if ch.isalnum() else "-" for ch in name.lower()).strip("-")
    while "--" in out:
        out = out.replace("--", "-")
    return out or "unknown"
