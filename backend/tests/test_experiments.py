from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd
from alphasentry import experiments
from alphasentry.data import DatasetManifest


def config() -> experiments.ExperimentConfig:
    return experiments.ExperimentConfig(
        feature_version="daily-v1",
        model_kind="logistic",
        top_k=1,
        train_sessions=6,
        validation_sessions=3,
        test_sessions=3,
        purge_sessions=1,
        cost_bps_per_side=10.0,
        slippage_bps_per_side=5.0,
    )


def synthetic_bars(count: int = 42) -> pd.DataFrame:
    start = date(2024, 1, 1)
    rows = []
    for offset in range(count):
        session = start + timedelta(days=offset)
        for symbol_index, symbol in enumerate(("NSE:ALPHA", "NSE:BETA")):
            opening = 100.0 + offset + symbol_index * 20
            direction = 1 if (offset + symbol_index) % 2 == 0 else -1
            closing = opening * (1 + direction * 0.01)
            rows.append(
                {
                    "symbol": symbol,
                    "session": session,
                    "open": opening,
                    "high": max(opening, closing) + 1.0,
                    "low": min(opening, closing) - 1.0,
                    "close": closing,
                    "volume": 10_000 + offset * 10 + symbol_index,
                }
            )
    return pd.DataFrame(rows)


def manifest() -> DatasetManifest:
    return DatasetManifest(
        source="synthetic-test-fixture",
        data_mode="synthetic",
        retrieved_at=datetime(2026, 10, 31, 12, tzinfo=UTC),
        licence_notes="Generated values; safe to redistribute.",
        price_adjustment="unadjusted synthetic OHLC",
        universe_policy="Two fixed synthetic NSE symbols",
        sha256="b" * 64,
        coverage_start=date(2024, 1, 1),
        coverage_end=date(2024, 2, 11),
    )


def test_analogs_precede_as_of_and_exclude_outcomes() -> None:
    as_of = date(2024, 1, 4)
    frame = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA", "NSE:GAMMA", "NSE:ALPHA"],
            "session": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                as_of,
            ],
            "return_1": [0.01, 0.02, 0.03, 0.025],
            "volatility_20": [0.2, 0.3, 0.4, 0.35],
            "net_return": [0.5, -0.5, 0.7, 99.0],
            "positive_net_return": [True, False, True, True],
        }
    )

    result = experiments.find_analogs(frame, "NSE:ALPHA", as_of, k=2)

    assert len(result) == 2
    assert (result["session"].dt.date < as_of).all()
    assert "net_return" not in result.columns
    assert "positive_net_return" not in result.columns
    assert "distance" in result.columns


def test_experiment_id_is_deterministic() -> None:
    first = experiments.experiment_id(config(), "a" * 64)
    second = experiments.experiment_id(config(), "a" * 64)
    changed = experiments.experiment_id(
        replace(config(), top_k=2),
        "a" * 64,
    )

    assert first == second
    assert first != changed


def test_artifacts_include_data_model_and_split_hashes(tmp_path: Path) -> None:
    bars = synthetic_bars()
    result = experiments.run_experiment(
        bars, manifest(), config(), sessions=sorted(synthetic_bars().session.unique())
    )

    output = experiments.save_experiment(result, tmp_path)
    saved_manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))

    assert saved_manifest["hashes"]["data_sha256"] == "b" * 64
    assert len(saved_manifest["hashes"]["model_sha256"]) == 64
    assert len(saved_manifest["hashes"]["split_sha256"]) == 64
    assert saved_manifest["feature_definitions"]
    assert saved_manifest["label_definition"]
    assert (output / "metrics.json").is_file()
    assert (output / "predictions.csv").is_file()
    assert (output / "folds.csv").is_file()
    assert result.metrics["status"] == "complete"
    assert result.metrics["executed_trades"] > 0


def test_test_candidates_do_not_use_future_fill_availability() -> None:
    bars = synthetic_bars()
    complete = experiments.run_experiment(
        bars, manifest(), replace(config(), top_k=2), sessions=sorted(bars.session.unique())
    )
    missing = bars.loc[~(bars.symbol.eq("NSE:ALPHA") & bars.session.eq(date(2024, 2, 2)))]
    result = experiments.run_experiment(
        missing, manifest(), replace(config(), top_k=2), sessions=sorted(bars.session.unique())
    )
    before = complete.predictions.loc[complete.predictions.session.eq("2024-02-01")]
    after = result.predictions.loc[result.predictions.session.eq("2024-02-01")]
    assert set(after.symbol) == {"NSE:ALPHA", "NSE:BETA"}
    pd.testing.assert_series_equal(
        before.set_index("symbol").probability, after.set_index("symbol").probability
    )
    assert pd.isna(after.loc[after.symbol.eq("NSE:ALPHA"), "y_true"]).all()
    assert result.metrics["skipped_trades"] >= 1
    assert result.metrics["precision_at_k"] is None


def test_experiment_requires_verified_calendar_for_wholly_missing_session() -> None:
    bars = synthetic_bars()
    sessions = sorted(bars.session.unique())
    missing = bars.loc[~bars.session.eq(date(2024, 2, 2))]
    result = experiments.run_experiment(missing, manifest(), config(), sessions=sessions)
    before_gap = result.predictions.loc[result.predictions.session.eq("2024-02-01")]
    assert len(before_gap) == 2
    assert before_gap.y_true.isna().all()
    assert result.metrics["skipped_trades"] >= 1
    assert result.manifest["sessions"] == [item.isoformat() for item in sessions]


def test_initial_loss_counts_as_drawdown() -> None:
    trades = pd.DataFrame(
        {
            "status": ["executed"],
            "signal_session": [date(2024, 1, 1)],
            "gross_return": [-0.1],
            "net_return": [-0.1],
            "cost_return": [0.0],
        }
    )
    metrics = experiments._performance_metrics(trades)
    assert abs(metrics["maximum_drawdown"] - (-0.1)) < 1e-12


def test_zero_prior_volume_is_missing_not_infinite() -> None:
    import numpy as np
    from alphasentry.features import build_features

    bars = synthetic_bars()
    bars.loc[bars.symbol.eq("NSE:ALPHA") & bars.session.lt(date(2024, 1, 21)), "volume"] = 0
    features = build_features(bars)
    ratio = features.loc[
        features.symbol.eq("NSE:ALPHA") & features.session.eq("2024-01-21"), "volume_ratio_20"
    ]
    assert ratio.isna().all()
    assert not np.isinf(features.select_dtypes(include="number").to_numpy()).any()
    result = experiments.run_experiment(
        bars, manifest(), config(), sessions=sorted(synthetic_bars().session.unique())
    )
    assert result.metrics["status"] == "complete"


def test_missing_fill_leaves_cash_instead_of_resizing_surviving_position() -> None:
    trades = pd.DataFrame(
        {
            "status": ["executed", "skipped_missing_entry"],
            "signal_session": [date(2024, 1, 1)] * 2,
            "gross_return": [0.1, float("nan")],
            "net_return": [0.1, float("nan")],
            "cost_return": [0, 0],
        }
    )
    assert abs(experiments._performance_metrics(trades)["net_return"] - 0.05) < 1e-12
