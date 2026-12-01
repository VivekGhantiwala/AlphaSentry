"""Reproducible experiment orchestration and artifacts."""

from __future__ import annotations

import hashlib
import json
import platform
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from alphasentry.backtest import simulate_next_session
from alphasentry.data import DatasetManifest, validate_daily_bars
from alphasentry.evaluation import evaluate_predictions, walk_forward_splits
from alphasentry.features import (
    FEATURE_DEFINITIONS,
    LABEL_DEFINITION,
    build_features,
    build_labels,
)
from alphasentry.models import fit_logistic_baseline, prior_prevalence

_OUTCOME_COLUMNS = {
    "next_session",
    "gross_return",
    "net_return",
    "positive_net_return",
    "y_true",
    "probability",
    "raw_probability",
    "prevalence_probability",
    "label",
    "target",
    "distance",
}


@dataclass(frozen=True)
class ExperimentConfig:
    feature_version: str
    model_kind: str
    top_k: int
    train_sessions: int
    validation_sessions: int
    test_sessions: int
    purge_sessions: int
    cost_bps_per_side: float
    slippage_bps_per_side: float

    def __post_init__(self) -> None:
        if not self.feature_version.strip():
            raise ValueError("feature_version must not be empty")
        if self.model_kind != "logistic":
            raise ValueError("model_kind must be logistic")
        for name in (
            "top_k",
            "train_sessions",
            "validation_sessions",
            "test_sessions",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.purge_sessions < 0:
            raise ValueError("purge_sessions must be nonnegative")
        for name in ("cost_bps_per_side", "slippage_bps_per_side"):
            value = getattr(self, name)
            if not np.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")


@dataclass(frozen=True)
class ExperimentResult:
    experiment_id: str
    manifest: dict[str, Any]
    metrics: dict[str, Any]
    predictions: pd.DataFrame
    folds: pd.DataFrame


def experiment_id(config: ExperimentConfig, data_sha256: str) -> str:
    """Return a stable ID for one configuration and dataset digest."""
    if len(data_sha256) != 64 or any(
        character not in "0123456789abcdefABCDEF" for character in data_sha256
    ):
        raise ValueError("data_sha256 must contain 64 hexadecimal characters")
    return _sha256_json({"config": asdict(config), "data_sha256": data_sha256})[:16]


def find_analogs(
    features: pd.DataFrame,
    symbol: str,
    as_of: date,
    k: int = 20,
) -> pd.DataFrame:
    """Find scaled nearest feature rows strictly before the target date."""
    if not isinstance(k, int) or k <= 0:
        raise ValueError("k must be a positive integer")
    if not {"symbol", "session"}.issubset(features.columns):
        raise ValueError("features requires symbol and session columns")

    frame = features.copy()
    frame["session"] = pd.to_datetime(frame["session"], errors="coerce")
    if frame["session"].isna().any():
        raise ValueError("session must contain valid dates")
    target_session = pd.Timestamp(as_of)
    target = frame.loc[frame["symbol"].eq(symbol) & frame["session"].eq(target_session)]
    if len(target) != 1:
        raise ValueError("target symbol/as_of must identify exactly one feature row")
    prior = frame.loc[frame["session"].lt(target_session)].copy()
    if prior.empty:
        raise ValueError("no prior rows are available for analog search")

    excluded = {"symbol", "session"} | _OUTCOME_COLUMNS
    feature_columns = [
        column
        for column in frame.columns
        if column not in excluded and pd.api.types.is_numeric_dtype(frame[column])
    ]
    if not feature_columns:
        raise ValueError("no numeric feature columns are available")

    transformer = make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
    )
    prior_values = transformer.fit_transform(prior[feature_columns])
    target_values = transformer.transform(target[feature_columns])[0]
    prior["distance"] = np.linalg.norm(prior_values - target_values, axis=1)
    return (
        prior[["symbol", "session", *feature_columns, "distance"]]
        .sort_values(["distance", "session", "symbol"], kind="stable")
        .head(k)
        .reset_index(drop=True)
    )


def run_experiment(
    bars: pd.DataFrame,
    manifest: DatasetManifest,
    config: ExperimentConfig,
    *,
    sessions: Sequence[date],
) -> ExperimentResult:
    """Run fixed walk-forward logistic evaluation and retain all evidence."""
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
    folds = walk_forward_splits(
        panel["session"].tolist(),
        train_sessions=config.train_sessions,
        validation_sessions=config.validation_sessions,
        test_sessions=config.test_sessions,
        purge_sessions=config.purge_sessions,
    )

    fold_rows: list[dict[str, Any]] = []
    prediction_frames = []
    model_records = []
    fold_statuses = []
    for fold_number, fold in enumerate(folds):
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

        train = panel.iloc[fold.train].dropna(subset=["positive_net_return"])
        validation = panel.iloc[fold.validation].dropna(subset=["positive_net_return"])
        test = panel.iloc[fold.test]
        y_train = train["positive_net_return"].astype(int)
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
        calibrator_record = None
        y_validation = validation["positive_net_return"].astype(int)
        if y_validation.nunique() == 2:
            validation_raw = model.predict_proba(validation[feature_columns])[:, 1]
            calibrator = LogisticRegression(max_iter=1_000, random_state=0)
            calibrator.fit(validation_raw.reshape(-1, 1), y_validation)
            test_probability = calibrator.predict_proba(test_raw.reshape(-1, 1))[:, 1]
            calibration_status = "sigmoid fitted on chronological validation"
            calibrator_record = {
                "coefficient": calibrator.coef_.tolist(),
                "intercept": calibrator.intercept_.tolist(),
            }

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
        model_records.append(_model_record(fold_number, model, calibrator_record))
        fold_statuses.append(
            {
                "fold": fold_number,
                "model": "available",
                "calibration": calibration_status,
            }
        )

    folds_frame = pd.DataFrame(
        fold_rows,
        columns=["fold", "partition", "session", "row_count"],
    )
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
        "reason": (
            "session/block inference requires more out-of-sample sessions; "
            "independent-row resampling is prohibited"
        ),
    }
    metrics["liquidity_assumption"] = (
        "No volume or market-impact screen in this initial software slice."
    )
    metrics["capacity_assumption"] = (
        f"Equal notional across up to {config.top_k} selections per session."
    )
    metrics["survivorship_limit"] = manifest.universe_policy
    metrics["adjustment_limit"] = manifest.price_adjustment

    versions = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
    }
    hashes = {
        "data_sha256": manifest.sha256,
        "model_sha256": _sha256_json(model_records),
        "split_sha256": _sha256_json(folds_frame.to_dict(orient="records")),
    }
    calendar_values = [session.date().isoformat() for session in calendar]
    identifier = _sha256_json(
        {"configuration_id": experiment_id(config, manifest.sha256), "sessions": calendar_values}
    )[:16]
    experiment_manifest = {
        "experiment_id": identifier,
        "data": _jsonable(asdict(manifest)),
        "config": asdict(config),
        "sessions": calendar_values,
        "versions": versions,
        "feature_definitions": FEATURE_DEFINITIONS,
        "label_definition": LABEL_DEFINITION,
        "models": model_records,
        "hashes": hashes,
    }
    return ExperimentResult(
        experiment_id=identifier,
        manifest=experiment_manifest,
        metrics=metrics,
        predictions=predictions,
        folds=folds_frame,
    )


def save_experiment(result: ExperimentResult, directory: Path) -> Path:
    """Write one immutable JSON/CSV experiment directory."""
    output = directory / result.experiment_id
    output.mkdir(parents=True, exist_ok=False)
    (output / "manifest.json").write_text(
        json.dumps(_jsonable(result.manifest), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output / "metrics.json").write_text(
        json.dumps(_jsonable(result.metrics), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    result.predictions.to_csv(output / "predictions.csv", index=False)
    result.folds.to_csv(output / "folds.csv", index=False)
    return output


def _performance_metrics(trades: pd.DataFrame) -> dict[str, Any]:
    executed = trades.loc[trades["status"].eq("executed")]
    if executed.empty:
        return {
            "executed_trades": 0,
            "skipped_trades": len(trades),
            "gross_return": None,
            "net_return": None,
            "maximum_drawdown": None,
        }
    returns = trades[["signal_session", "gross_return", "net_return"]].copy()
    returns[["gross_return", "net_return"]] = returns[["gross_return", "net_return"]].fillna(0.0)
    by_session = returns.groupby("signal_session", sort=True)[["gross_return", "net_return"]].mean()
    gross_equity = (1 + by_session["gross_return"]).cumprod()
    net_equity = (1 + by_session["net_return"]).cumprod()
    drawdown = net_equity.div(net_equity.cummax().clip(lower=1.0)).sub(1)
    return {
        "executed_trades": len(executed),
        "skipped_trades": int(len(trades) - len(executed)),
        "gross_return": float(gross_equity.iloc[-1] - 1),
        "net_return": float(net_equity.iloc[-1] - 1),
        "mean_session_net_return": float(by_session["net_return"].mean()),
        "maximum_drawdown": float(drawdown.min()),
        "round_trip_cost_return": float(executed["cost_return"].iloc[0]),
    }


def _model_record(
    fold_number: int,
    model: Any,
    calibrator: dict[str, Any] | None,
) -> dict[str, Any]:
    imputer = model.named_steps["imputer"]
    scaler = model.named_steps["scaler"]
    classifier = model.named_steps["classifier"]
    return {
        "fold": fold_number,
        "imputer_statistics": imputer.statistics_.tolist(),
        "scaler_mean": scaler.mean_.tolist(),
        "scaler_scale": scaler.scale_.tolist(),
        "classifier_coefficient": classifier.coef_.tolist(),
        "classifier_intercept": classifier.intercept_.tolist(),
        "calibrator": calibrator,
    }


def _sha256_json(value: Any) -> str:
    payload = json.dumps(_jsonable(value), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if pd.isna(value):
        return None
    return value
