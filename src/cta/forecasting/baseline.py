"""Forecasting baseline.

v0.1 is deliberately modest:
- `heuristic_prior` converts the (calibrated) score into a probability via a
  logistic map. It is NOT trained and NOT validated — the terminal labels it
  as a heuristic prior everywhere it appears.
- `train_logistic` is the first real model. It refuses to train below a
  minimum sample count and uses time-ordered walk-forward splits so results
  mean something. LightGBM/xgboost arrive once labelled history exists.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cta.db.models import Prediction, ScoreRecord
from cta.util import aware, clamp

MIN_TRAIN_SAMPLES = 50
HEURISTIC_MODEL = "heuristic_prior_v0"
LOGISTIC_MODEL = "logistic_walkforward_v0"


def heuristic_prior(risk_adjusted: float | None, security: float | None, confidence: float | None) -> float:
    """Score -> probability via logistic map. Placeholder, honestly labelled."""
    base = (risk_adjusted if risk_adjusted is not None else 40.0)
    if security is None:
        base -= 8.0  # unknown security is a real risk, not neutral
    base -= max(0.0, (60.0 - (confidence or 0))) * 0.3
    return round(clamp(1 / (1 + math.exp(-(base - 55.0) / 12.0)), 0.02, 0.95), 3)


async def predict_for_token(
    db: AsyncSession,
    token_id: int,
    horizon_days: int = 30,
) -> Prediction | None:
    """Create a prediction from the latest score record (heuristic prior)."""
    score = (
        await db.scalars(
            select(ScoreRecord)
            .where(ScoreRecord.token_id == token_id)
            .order_by(ScoreRecord.computed_at.desc())
            .limit(1)
        )
    ).first()
    if score is None or score.vetoed:
        return None
    p = heuristic_prior(score.risk_adjusted, score.security, score.confidence)
    prediction = Prediction(
        token_id=token_id,
        predicted_at=aware(score.computed_at) or datetime.now().astimezone(),
        feature_cutoff_at=aware(score.computed_at) or datetime.now().astimezone(),
        horizon_days=horizon_days,
        model=HEURISTIC_MODEL,
        model_version="v0",
        p_outperform=p,
        features={
            "alpha": score.alpha,
            "security": score.security,
            "confidence": score.confidence,
        },
    )
    db.add(prediction)
    return prediction


# --- supervised baseline ------------------------------------------------------


class NotEnoughData(RuntimeError):
    pass


FEATURE_COLUMNS = [
    "alpha",
    "market",
    "security",
    "confidence",
    "fundamental",
    "tokenomics",
    "narrative",
    "developers",
    "onchain",
]


def _row_to_xy(row: dict[str, Any]) -> tuple[list[float], int]:
    x = [float(row.get(col) or 0.0) for col in FEATURE_COLUMNS]
    # missing indicator helps the model separate "absent" from "zero"
    x += [0.0 if row.get(col) is not None else 1.0 for col in FEATURE_COLUMNS]
    return x, int(row["price_up"])


def walk_forward_rows(rows: list[dict[str, Any]], n_folds: int = 3) -> list[tuple[list[dict], list[dict]]]:
    """Time-ordered expanding-window folds (never random-split time series)."""
    ordered = sorted(rows, key=lambda r: r["computed_at"])
    if len(ordered) < n_folds * 10:
        n_folds = 2
    folds = []
    fold_size = len(ordered) // (n_folds + 1)
    for k in range(1, n_folds + 1):
        split = fold_size * k
        folds.append((ordered[:split], ordered[split : split + fold_size]))
    return folds


def train_logistic(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Walk-forward logistic baseline. Requires enough labelled history."""
    usable = [r for r in rows if r.get("price_up") is not None]
    if len(usable) < MIN_TRAIN_SAMPLES:
        raise NotEnoughData(
            f"{len(usable)} labelled rows available; {MIN_TRAIN_SAMPLES} needed. "
            "Keep collecting snapshots — predictions stay heuristic until then."
        )

    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import brier_score_loss, roc_auc_score

    folds = walk_forward_rows(usable)
    oof_probs: list[float] = []
    oof_labels: list[int] = []
    for train, test in folds:
        x_train = [_row_to_xy(r)[0] for r in train]
        y_train = [_row_to_xy(r)[1] for r in train]
        x_test = [_row_to_xy(r)[0] for r in test]
        y_test = [_row_to_xy(r)[1] for r in test]
        if len(set(y_train)) < 2:
            continue
        model = LogisticRegression(max_iter=1000, class_weight="balanced")
        model.fit(x_train, y_train)
        oof_probs.extend(model.predict_proba(x_test)[:, 1].tolist())
        oof_labels.extend(y_test)

    if not oof_labels:
        raise NotEnoughData("no valid walk-forward folds")

    # final model on all usable data
    model = LogisticRegression(max_iter=1000, class_weight="balanced")
    model.fit([_row_to_xy(r)[0] for r in usable], [_row_to_xy(r)[1] for r in usable])

    return {
        "model": LOGISTIC_MODEL,
        "n_samples": len(usable),
        "n_folds": len(folds),
        "oof_auc": round(roc_auc_score(oof_labels, oof_probs), 3),
        "oof_brier": round(brier_score_loss(oof_labels, oof_probs), 3),
        "base_rate": round(sum(oof_labels) / len(oof_labels), 3),
    }
