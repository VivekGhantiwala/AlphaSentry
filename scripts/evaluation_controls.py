"""Scripts-only shuffled-label controls for production experiment parity."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from alphasentry.backtest import simulate_next_session
from alphasentry.data import DatasetManifest, validate_daily_bars
from alphasentry.evaluation import evaluate_predictions, walk_forward_splits
from alphasentry.experiments import ExperimentConfig, ExperimentResult, _performance_metrics
from alphasentry.features import FEATURE_DEFINITIONS, build_features, build_labels
from alphasentry.models import fit_logistic_baseline, prior_prevalence
from sklearn.linear_model import LogisticRegression


@dataclass(frozen=True)
class ControlResult:
    predictions: pd.DataFrame
    folds: pd.DataFrame
    metrics: dict[str, Any]
    label_audit: list[dict[str, Any]]


def _targets(
    values: pd.Series,
    rng: np.random.Generator | None,
    *,
    fold: int,
    partition: str,
) -> tuple[pd.Series, dict[str, Any]]:
    result = values.copy()
    observed = result.notna()
    before = result.loc[observed].astype(int).to_numpy()
    after = before.copy() if rng is None else rng.permutation(before)
    result.loc[observed] = after
    return result, {
        "fold": fold,
        "partition": partition,
        "available_before": int(observed.sum()),
        "available_after": int(result.notna().sum()),
        "missing_before": int((~observed).sum()),
        "missing_after": int(result.isna().sum()),
        "positive_before": int(before.sum()),
        "positive_after": int(after.sum()),
        "changed": int(np.count_nonzero(before != after)),
    }


def run_label_control(
    bars: pd.DataFrame,
    manifest: DatasetManifest,
    config: ExperimentConfig,
    *,
    sessions: Sequence[date],
    permutation_seed: int | None,
) -> ControlResult:
    """Repeat production orchestration, optionally shuffling only fit labels."""
    bars = validate_daily_bars(bars)
    calendar = pd.DatetimeIndex(pd.to_datetime(list(sessions), errors="coerce"))
    features = build_features(bars)
    labels = build_labels(
        bars,
        [session.date() for session in calendar],
        cost_bps_per_side=config.cost_bps_per_side,
    )
    feature_columns = list(FEATURE_DEFINITIONS)
    panel = features.merge(labels, on=["symbol", "session"], how="left")
    panel[feature_columns] = panel[feature_columns].replace([np.inf, -np.inf], np.nan)
    panel = panel.dropna(subset=feature_columns).reset_index(drop=True)
    splits = walk_forward_splits(
        panel["session"].tolist(),
        train_sessions=config.train_sessions,
        validation_sessions=config.validation_sessions,
        test_sessions=config.test_sessions,
        purge_sessions=config.purge_sessions,
    )

    rng = None if permutation_seed is None else np.random.default_rng(permutation_seed)
    fold_rows: list[dict[str, Any]] = []
    prediction_frames: list[pd.DataFrame] = []
    fold_statuses: list[dict[str, Any]] = []
    label_audit: list[dict[str, Any]] = []
    for fold_number, fold in enumerate(splits):
        for partition in ("train", "validation", "test", "purged"):
            indices = getattr(fold, partition)
            for session, rows in panel.iloc[indices].groupby("session", sort=True):
                fold_rows.append(
                    {
                        "fold": fold_number,
                        "partition": partition,
                        "session": session,
                        "row_count": len(rows),
                    }
                )

        train_panel = panel.iloc[fold.train]
        validation_panel = panel.iloc[fold.validation]
        train_target, train_audit = _targets(
            train_panel["positive_net_return"], rng, fold=fold_number, partition="train"
        )
        validation_target, validation_audit = _targets(
            validation_panel["positive_net_return"],
            rng,
            fold=fold_number,
            partition="validation",
        )
        label_audit.extend((train_audit, validation_audit))
        train_observed = train_target.notna()
        validation_observed = validation_target.notna()
        train = train_panel.loc[train_observed]
        validation = validation_panel.loc[validation_observed]
        test = panel.iloc[fold.test]
        y_train = train_target.loc[train_observed].astype(int)
        if y_train.nunique() != 2:
            fold_statuses.append(
                {
                    "fold": fold_number,
                    "model": "unavailable: one training class",
                    "calibration": "unavailable",
                }
            )
            continue

        model = fit_logistic_baseline(train[feature_columns], y_train)
        test_raw = model.predict_proba(test[feature_columns])[:, 1]
        calibration_status = "unavailable: one validation class"
        test_probability = test_raw
        y_validation = validation_target.loc[validation_observed].astype(int)
        if y_validation.nunique() == 2:
            validation_raw = model.predict_proba(validation[feature_columns])[:, 1]
            calibrator = LogisticRegression(max_iter=1_000, random_state=0)
            calibrator.fit(validation_raw.reshape(-1, 1), y_validation)
            test_probability = calibrator.predict_proba(test_raw.reshape(-1, 1))[:, 1]
            calibration_status = "sigmoid fitted on chronological validation"

        predictions = test[["symbol", "session", "positive_net_return"]].rename(
            columns={"positive_net_return": "y_true"}
        )
        predictions = predictions.assign(
            probability=test_probability,
            raw_probability=test_raw,
            prevalence_probability=prior_prevalence(y_train, len(test)),
            prior_return=test["return_1"].to_numpy(),
            fold=fold_number,
        )
        prediction_frames.append(predictions)
        fold_statuses.append(
            {
                "fold": fold_number,
                "model": "available",
                "calibration": calibration_status,
            }
        )

    folds = pd.DataFrame(fold_rows, columns=["fold", "partition", "session", "row_count"])
    if prediction_frames:
        predictions = pd.concat(prediction_frames, ignore_index=True)
        metrics = evaluate_predictions(predictions, top_k=config.top_k)
        selected = (
            predictions.sort_values(
                ["session", "probability", "symbol"],
                ascending=[True, False, True],
                kind="stable",
            )
            .groupby("session", sort=True, as_index=False)
            .head(config.top_k)[["symbol", "session"]]
        )
        trades = simulate_next_session(
            selected,
            bars,
            [session.date() for session in calendar],
            cost_bps_per_side=config.cost_bps_per_side,
            slippage_bps_per_side=config.slippage_bps_per_side,
        )
        metrics.update(_performance_metrics(trades))
        metrics["status"] = "complete"
        prior_precision = metrics["prior_return_precision_at_k"]
        metrics["baseline_delta_precision_at_k"] = (
            None
            if prior_precision is None or metrics["precision_at_k"] is None
            else metrics["precision_at_k"] - prior_precision
        )
    else:
        predictions = pd.DataFrame(
            columns=[
                "symbol",
                "session",
                "y_true",
                "probability",
                "raw_probability",
                "prevalence_probability",
                "prior_return",
                "fold",
            ]
        )
        metrics = {
            "status": "unavailable",
            "reason": "no fold had both training classes",
            "executed_trades": 0,
            "skipped_trades": 0,
        }

    metrics["fold_statuses"] = fold_statuses
    metrics["uncertainty"] = {
        "method": "not estimated",
        "reason": "session/block inference requires more out-of-sample sessions; "
        "independent-row resampling is prohibited",
    }
    metrics["liquidity_assumption"] = (
        "No volume or market-impact screen in this initial software slice."
    )
    metrics["capacity_assumption"] = (
        f"Equal notional across up to {config.top_k} selections per session."
    )
    metrics["survivorship_limit"] = manifest.universe_policy
    metrics["adjustment_limit"] = manifest.price_adjustment
    return ControlResult(predictions, folds, metrics, label_audit)


def assert_no_shuffle_parity(production: ExperimentResult, control: ControlResult) -> None:
    """Stop controls unless scripts-only orchestration exactly matches production."""
    pd.testing.assert_frame_equal(control.predictions, production.predictions)
    pd.testing.assert_frame_equal(control.folds, production.folds)
    if control.metrics != production.metrics:
        raise AssertionError("No-shuffle control metrics differ from production metrics.")


def rescore_costs(
    predictions: pd.DataFrame,
    bars: pd.DataFrame,
    *,
    sessions: Sequence[date],
    top_k: int,
    cost_bps_per_side: Sequence[float],
    slippage_bps_per_side: float,
) -> list[dict[str, Any]]:
    """Re-score fixed model and prior-return selections under requested costs."""
    rows: list[dict[str, Any]] = []
    for strategy, score in (("model", "probability"), ("prior_return", "prior_return")):
        selected = (
            predictions.sort_values(
                ["session", score, "symbol"],
                ascending=[True, False, True],
                kind="stable",
            )
            .groupby("session", sort=True, as_index=False)
            .head(top_k)[["symbol", "session"]]
        )
        payload = [
            {"symbol": row.symbol, "session": row.session.date().isoformat()}
            for row in selected.itertuples(index=False)
        ]
        selection_sha256 = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        for cost in cost_bps_per_side:
            trades = simulate_next_session(
                selected,
                bars,
                sessions,
                cost_bps_per_side=cost,
                slippage_bps_per_side=slippage_bps_per_side,
            )
            rows.append(
                {
                    "strategy": strategy,
                    "cost_bps_per_side": cost,
                    "slippage_bps_per_side": slippage_bps_per_side,
                    "round_trip_bps": 2 * (cost + slippage_bps_per_side),
                    "selection_sha256": selection_sha256,
                    **_performance_metrics(trades),
                }
            )
    return rows
