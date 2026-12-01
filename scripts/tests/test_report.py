from __future__ import annotations

import importlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
from alphasentry.data import DatasetManifest, load_daily_bars
from alphasentry.experiments import ExperimentConfig, ExperimentResult, run_experiment

from scripts.generate_demo_fixture import generate_demo_fixture


def _input(directory: Path, seed: int = 20261120):
    provenance = generate_demo_fixture(directory, seed)
    bars = load_daily_bars(directory / "bars.csv")
    sessions = sorted(bars["session"].dt.date.unique())
    manifest = DatasetManifest(
        source=str(provenance["source"]),
        data_mode="synthetic",
        retrieved_at=datetime(2026, 10, 1, tzinfo=UTC),
        licence_notes="Independently generated fixture; safe to redistribute.",
        price_adjustment="unadjusted generated OHLC",
        universe_policy="Three fixed fictional symbols",
        sha256=str(provenance["bars_sha256"]),
        coverage_start=sessions[0],
        coverage_end=sessions[-1],
    )
    config = ExperimentConfig(
        feature_version="daily-v1",
        model_kind="logistic",
        top_k=1,
        train_sessions=120,
        validation_sessions=40,
        test_sessions=20,
        purge_sessions=1,
        cost_bps_per_side=10.0,
        slippage_bps_per_side=5.0,
    )
    return bars, sessions, manifest, config


def test_no_shuffle_control_matches_production_exactly(tmp_path: Path) -> None:
    controls = importlib.import_module("scripts.evaluation_controls")
    bars, sessions, manifest, config = _input(tmp_path / "fixture")
    production = run_experiment(bars, manifest, config, sessions=sessions)

    control = controls.run_label_control(
        bars, manifest, config, sessions=sessions, permutation_seed=None
    )

    controls.assert_no_shuffle_parity(production, control)
    pd.testing.assert_frame_equal(control.predictions, production.predictions)
    pd.testing.assert_frame_equal(control.folds, production.folds)
    assert control.metrics == production.metrics


def test_shuffle_preserves_splits_test_truth_and_partition_counts(tmp_path: Path) -> None:
    controls = importlib.import_module("scripts.evaluation_controls")
    bars, sessions, manifest, config = _input(tmp_path / "fixture")
    production = run_experiment(bars, manifest, config, sessions=sessions)

    shuffled = controls.run_label_control(
        bars, manifest, config, sessions=sessions, permutation_seed=914_003
    )

    pd.testing.assert_frame_equal(shuffled.folds, production.folds)
    pd.testing.assert_frame_equal(
        shuffled.predictions[["symbol", "session", "y_true", "fold"]],
        production.predictions[["symbol", "session", "y_true", "fold"]],
    )
    assert shuffled.label_audit
    assert any(row["changed"] > 0 for row in shuffled.label_audit)
    assert all(row["available_before"] == row["available_after"] for row in shuffled.label_audit)
    assert all(row["positive_before"] == row["positive_after"] for row in shuffled.label_audit)
    assert all(row["missing_before"] == row["missing_after"] for row in shuffled.label_audit)


def test_cost_rescore_keeps_each_strategy_selection_fixed(tmp_path: Path) -> None:
    controls = importlib.import_module("scripts.evaluation_controls")
    bars, sessions, manifest, config = _input(tmp_path / "fixture")
    production = run_experiment(bars, manifest, config, sessions=sessions)

    rows = controls.rescore_costs(
        production.predictions,
        bars,
        sessions=sessions,
        top_k=1,
        cost_bps_per_side=(0, 5, 10, 20),
        slippage_bps_per_side=5,
    )

    assert {(row["strategy"], row["cost_bps_per_side"]) for row in rows} == {
        (strategy, cost) for strategy in ("model", "prior_return") for cost in (0, 5, 10, 20)
    }
    for strategy in ("model", "prior_return"):
        selected = [row for row in rows if row["strategy"] == strategy]
        assert len({row["selection_sha256"] for row in selected}) == 1
        assert [row["round_trip_bps"] for row in selected] == [10, 20, 30, 50]


def test_report_is_deterministic_and_records_twenty_controls(tmp_path: Path) -> None:
    report = importlib.import_module("scripts.generate_report")
    first = tmp_path / "first"
    second = tmp_path / "second"

    first_result = report.generate_report(first)
    second_result = report.generate_report(second)

    assert first_result["deterministic_files"] == second_result["deterministic_files"]
    for relative in first_result["deterministic_files"]:
        assert (first / relative).read_bytes() == (second / relative).read_bytes()
    summary = json.loads(
        (first / "assets/evaluation/evaluation-summary.json").read_text(encoding="utf-8")
    )
    assert (
        summary["title"] == "Pipeline validation on synthetic data — NOT evidence of market skill"
    )
    assert summary["data_mode"] == "synthetic"
    assert len(summary["runs"]) == 20
    assert len({row["generator_seed"] for row in summary["runs"]}) == 20
    assert all(row["generator_seed"] != row["permutation_seed"] for row in summary["runs"])
    assert summary["parity"]["status"] == "passed"
    assert summary["nondeterministic_files"] == ["assets/evaluation/run-metadata.json"]
    assert (first / "evaluation-report.md").is_file()
    assert len(list((first / "assets/evaluation").glob("*.png"))) >= 4


def test_unavailable_evidence_still_renders_all_figures(tmp_path: Path) -> None:
    report = importlib.import_module("scripts.generate_report")
    bars, sessions, manifest, config = _input(tmp_path / "fixture")
    production = run_experiment(bars, manifest, config, sessions=sessions)
    unavailable = ExperimentResult(
        experiment_id="unavailable",
        manifest={},
        metrics={"status": "unavailable", "fold_statuses": []},
        predictions=pd.DataFrame(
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
        ),
        folds=production.folds,
    )
    costs = [
        {"strategy": strategy, "round_trip_bps": 30, "net_return": None}
        for strategy in ("model", "prior_return")
    ]
    assets = tmp_path / "assets"
    assets.mkdir()

    report._write_figures(
        unavailable,
        bars,
        sessions,
        config,
        costs,
        [{"production": {}, "control": {}}],
        assets,
    )

    assert {path.name for path in assets.glob("*.png")} == {
        "fold-chronology.png",
        "reliability.png",
        "reference-returns.png",
        "cost-drag.png",
        "control-distribution.png",
    }


def test_failed_generation_keeps_previous_evidence(tmp_path: Path, monkeypatch) -> None:
    report = importlib.import_module("scripts.generate_report")
    output = tmp_path / "published"
    summary = output / "assets" / "evaluation" / "evaluation-summary.json"
    summary.parent.mkdir(parents=True)
    (output / "evaluation-report.md").write_text("previous report\n", encoding="utf-8")
    summary.write_text('{"status":"previous"}\n', encoding="utf-8")

    def fail(*_args, **_kwargs):
        raise RuntimeError("figure failure")

    monkeypatch.setattr(report, "_write_figures", fail, raising=False)
    with pytest.raises(RuntimeError, match="figure failure"):
        report.generate_report(output)

    assert (output / "evaluation-report.md").read_text(encoding="utf-8") == "previous report\n"
    assert summary.read_text(encoding="utf-8") == '{"status":"previous"}\n'


def test_persistent_shuffled_control_return_is_flagged() -> None:
    report = importlib.import_module("scripts.generate_report")
    distributions = {
        "production_baseline_delta": {"p2_5": -0.01},
        "control_baseline_delta": {"p2_5": -0.02},
        "production_reference_return": {"p2_5": -0.03},
        "control_reference_return": {"p2_5": 0.01},
    }

    warnings = report._possible_leakage_defects(distributions)

    assert warnings == [
        "control_reference_return remained positive at the 2.5th percentile; "
        "investigate leakage before reuse."
    ]
