"""Panel-safe folds and prediction diagnostics."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from typing import Any, cast

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss


@dataclass(frozen=True)
class Fold:
    train: np.ndarray
    validation: np.ndarray
    test: np.ndarray
    purged: np.ndarray


def walk_forward_splits(
    sessions: Sequence[date],
    train_sessions: int = 252,
    validation_sessions: int = 21,
    test_sessions: int = 21,
    purge_sessions: int = 1,
) -> list[Fold]:
    """Create expanding date-level folds while preserving panel rows."""
    for name, value in (
        ("train_sessions", train_sessions),
        ("validation_sessions", validation_sessions),
        ("test_sessions", test_sessions),
    ):
        if not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(purge_sessions, int) or purge_sessions < 0:
        raise ValueError("purge_sessions must be a nonnegative integer")

    row_sessions = pd.DatetimeIndex(pd.to_datetime(list(sessions), errors="coerce"))
    if row_sessions.hasnans or not row_sessions.equals(row_sessions.normalize()):
        raise ValueError("sessions must contain valid dates without times")
    unique_sessions = row_sessions.unique().sort_values()
    required = train_sessions + validation_sessions + test_sessions + 2 * purge_sessions
    folds: list[Fold] = []
    train_end = train_sessions

    while train_end + required - train_sessions <= len(unique_sessions):
        first_purge_end = train_end + purge_sessions
        validation_end = first_purge_end + validation_sessions
        second_purge_end = validation_end + purge_sessions
        test_end = second_purge_end + test_sessions

        train_dates = unique_sessions[:train_end]
        first_purge = unique_sessions[train_end:first_purge_end]
        validation_dates = unique_sessions[first_purge_end:validation_end]
        second_purge = unique_sessions[validation_end:second_purge_end]
        test_dates = unique_sessions[second_purge_end:test_end]

        folds.append(
            Fold(
                train=np.flatnonzero(row_sessions.isin(train_dates)),
                validation=np.flatnonzero(row_sessions.isin(validation_dates)),
                test=np.flatnonzero(row_sessions.isin(test_dates)),
                purged=np.flatnonzero(row_sessions.isin(first_purge.append(second_purge))),
            )
        )
        train_end += test_sessions

    return folds


def calibration_table(
    y_true: pd.Series,
    probability: pd.Series,
    bins: int = 10,
) -> pd.DataFrame:
    """Summarize observed event rates in fixed probability bins."""
    if not isinstance(bins, int) or bins <= 0:
        raise ValueError("bins must be a positive integer")
    target, scores = _validated_predictions(y_true, probability)
    edges = np.linspace(0.0, 1.0, bins + 1)
    bin_index = np.minimum((scores.to_numpy() * bins).astype(int), bins - 1)
    rows = []
    for index in range(bins):
        selected = bin_index == index
        count = int(selected.sum())
        if count == 0:
            continue
        rows.append(
            {
                "bin": index,
                "lower": float(edges[index]),
                "upper": float(edges[index + 1]),
                "count": count,
                "mean_probability": float(scores.loc[selected].mean()),
                "event_rate": float(target.loc[selected].mean()),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "bin",
            "lower",
            "upper",
            "count",
            "mean_probability",
            "event_rate",
        ],
    )


def evaluate_predictions(frame: pd.DataFrame, top_k: int = 10) -> dict[str, Any]:
    """Evaluate saved out-of-sample probabilities without inventing metrics."""
    required = {"symbol", "session", "y_true", "probability"}
    if not isinstance(frame, pd.DataFrame) or not required.issubset(frame.columns):
        raise ValueError(f"prediction frame requires columns {sorted(required)}")
    if frame.empty:
        raise ValueError("prediction frame must not be empty")
    if not isinstance(top_k, int) or top_k <= 0:
        raise ValueError("top_k must be a positive integer")

    result = frame.copy().reset_index(drop=True)
    result["session"] = pd.to_datetime(result["session"], errors="coerce")
    if result["session"].isna().any():
        raise ValueError("session must contain valid dates")
    observed = result["y_true"].notna()
    _, all_scores = _validated_predictions(pd.Series(np.zeros(len(result))), result["probability"])
    result["probability"] = all_scores.to_numpy()
    if observed.any():
        target, scores = _validated_predictions(
            result.loc[observed, "y_true"], result.loc[observed, "probability"]
        )
        result.loc[observed, "y_true"] = target.to_numpy()
    else:
        target, scores = pd.Series(dtype=int), pd.Series(dtype=float)

    precision_rows, selected_symbols = _precision_by_session(result, "probability", top_k)
    if target.nunique() == 2:
        pr_auc: float | None = float(average_precision_score(target, scores))
        pr_auc_status = "available"
    else:
        pr_auc = None
        pr_auc_status = "unavailable: one class" if len(target) else "unavailable: no labels"

    prior_precision = None
    if "prior_return" in result.columns:
        prior = pd.to_numeric(result["prior_return"], errors="coerce")
        if prior.isna().any() or not np.isfinite(prior.to_numpy(dtype=float)).all():
            raise ValueError("prior_return must be finite")
        result["prior_return"] = prior
        prior_rows, _ = _precision_by_session(result, "prior_return", top_k)
        if all(row["precision"] is not None for row in prior_rows):
            prior_precision = float(np.mean([row["precision"] for row in prior_rows]))

    return {
        "pr_auc": pr_auc,
        "pr_auc_status": pr_auc_status,
        "precision_at_k": float(np.mean([row["precision"] for row in precision_rows]))
        if all(row["precision"] is not None for row in precision_rows)
        else None,
        "precision_at_k_by_session": precision_rows,
        "prior_return_precision_at_k": prior_precision,
        "brier_score": float(brier_score_loss(target, scores)) if len(target) else None,
        "calibration_table": calibration_table(target, scores).to_dict(orient="records")
        if len(target)
        else [],
        "turnover": _mean_turnover(selected_symbols),
        "sample_count": len(target),
        "prediction_count": len(result),
        "unavailable_label_count": int((~observed).sum()),
        "positive_count": int(target.sum()),
        "negative_count": int(len(target) - target.sum()),
        "session_count": int(result["session"].nunique()),
        "coverage_start": result["session"].min().date().isoformat(),
        "coverage_end": result["session"].max().date().isoformat(),
    }


def _validated_predictions(
    y_true: pd.Series, probability: pd.Series
) -> tuple[pd.Series, pd.Series]:
    target = pd.to_numeric(y_true, errors="coerce").reset_index(drop=True)
    scores = pd.to_numeric(probability, errors="coerce").reset_index(drop=True)
    if len(target) == 0 or len(target) != len(scores):
        raise ValueError("target and probability must have equal nonzero length")
    if target.isna().any() or not target.isin([0, 1]).all():
        raise ValueError("y_true must be binary")
    if (
        scores.isna().any()
        or not np.isfinite(scores.to_numpy(dtype=float)).all()
        or not scores.between(0, 1, inclusive="both").all()
    ):
        raise ValueError("probability must be finite and between zero and one")
    return target.astype(int), scores.astype(float)


def _precision_by_session(
    frame: pd.DataFrame,
    score_column: str,
    top_k: int,
) -> tuple[list[dict[str, Any]], list[set[str]]]:
    rows: list[dict[str, Any]] = []
    selections: list[set[str]] = []
    for session, group in frame.groupby("session", sort=True):
        selected = group.sort_values(
            [score_column, "symbol"], ascending=[False, True], kind="stable"
        ).head(top_k)
        rows.append(
            {
                # The caller has converted sessions with pd.to_datetime.
                "session": cast(datetime, session).date().isoformat(),
                "precision": float(selected["y_true"].mean())
                if selected["y_true"].notna().all()
                else None,
                "selected_label_count": int(selected["y_true"].notna().sum()),
                "selected_count": len(selected),
            }
        )
        selections.append(set(selected["symbol"].astype(str)))
    return rows, selections


def _mean_turnover(selections: list[set[str]]) -> float | None:
    if len(selections) < 2:
        return None
    values = []
    for previous, current in pairwise(selections):
        denominator = max(len(previous), len(current))
        values.append(1.0 - len(previous & current) / denominator)
    return float(np.mean(values))
