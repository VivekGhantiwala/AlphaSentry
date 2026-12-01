"""Generate deterministic synthetic evaluation evidence for AlphaSentry."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from alphasentry.backtest import simulate_next_session
from alphasentry.data import DatasetManifest, load_daily_bars
from alphasentry.experiments import ExperimentConfig, ExperimentResult, run_experiment

from scripts.evaluation_controls import (
    assert_no_shuffle_parity,
    rescore_costs,
    run_label_control,
)
from scripts.generate_demo_fixture import generate_demo_fixture

TITLE = "Pipeline validation on synthetic data — NOT evidence of market skill"
STAMP = "DEMO DATA — synthetic"
GENERATOR_SEEDS = tuple(range(20261120, 20261140))
PERMUTATION_SEEDS = tuple(range(914000, 914020))
COSTS = (0, 5, 10, 20)
DETERMINISTIC_FILES = (
    "evaluation-report.md",
    "assets/evaluation/evaluation-summary.json",
    "assets/evaluation/fold-chronology.png",
    "assets/evaluation/reliability.png",
    "assets/evaluation/reference-returns.png",
    "assets/evaluation/cost-drag.png",
    "assets/evaluation/control-distribution.png",
)
BLUE = "#2a78d6"
ORANGE = "#eb6834"
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
SECONDARY = "#52514e"
GRID = "#e1e0d9"


def _config() -> ExperimentConfig:
    return ExperimentConfig(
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


def _input(directory: Path, seed: int):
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
    return provenance, bars, sessions, manifest


def _metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "status",
        "reason",
        "pr_auc",
        "pr_auc_status",
        "precision_at_k",
        "prior_return_precision_at_k",
        "baseline_delta_precision_at_k",
        "brier_score",
        "net_return",
        "gross_return",
        "maximum_drawdown",
        "executed_trades",
        "skipped_trades",
        "sample_count",
        "prediction_count",
        "unavailable_label_count",
        "fold_statuses",
        "uncertainty",
    )
    return {key: metrics.get(key) for key in keys if key in metrics}


def _distribution(values: list[float | None]) -> dict[str, Any]:
    available = np.asarray([value for value in values if value is not None], dtype=float)
    if not len(available):
        return {"count": 0, "status": "unavailable"}
    return {
        "count": len(available),
        "mean": float(available.mean()),
        "standard_deviation": float(available.std(ddof=1)) if len(available) > 1 else None,
        "minimum": float(available.min()),
        "p2_5": float(np.percentile(available, 2.5)),
        "median": float(np.median(available)),
        "p97_5": float(np.percentile(available, 97.5)),
        "maximum": float(available.max()),
        "interpretation": (
            "Distribution across generated fixtures; not a market confidence interval."
        ),
    }


def _selected(predictions: pd.DataFrame, score: str, top_k: int) -> pd.DataFrame:
    return (
        predictions.sort_values(
            ["session", score, "symbol"],
            ascending=[True, False, True],
            kind="stable",
        )
        .groupby("session", sort=True, as_index=False)
        .head(top_k)[["symbol", "session"]]
    )


def _return_curve(
    result: ExperimentResult,
    bars: pd.DataFrame,
    sessions: list,
    config: ExperimentConfig,
    score: str,
) -> pd.Series:
    trades = simulate_next_session(
        _selected(result.predictions, score, config.top_k),
        bars,
        sessions,
        cost_bps_per_side=config.cost_bps_per_side,
        slippage_bps_per_side=config.slippage_bps_per_side,
    )
    by_session = (
        trades[["signal_session", "net_return"]]
        .assign(net_return=lambda frame: frame["net_return"].fillna(0.0))
        .groupby("signal_session", sort=True)["net_return"]
        .mean()
    )
    return (1 + by_session).cumprod().sub(1)


def _figure(path: Path, *, width: float = 9.0, height: float = 5.0):
    figure, axis = plt.subplots(figsize=(width, height), facecolor=SURFACE)
    axis.set_facecolor(SURFACE)
    axis.tick_params(colors=SECONDARY, labelsize=8)
    axis.grid(axis="y", color=GRID, linewidth=0.7)
    axis.set_axisbelow(True)
    for spine in axis.spines.values():
        spine.set_color(GRID)
    figure.text(
        0.985, 0.012, STAMP, ha="right", va="bottom", color=SECONDARY, fontsize=8, weight="bold"
    )
    return figure, axis


def _save(figure, path: Path) -> None:
    figure.tight_layout(rect=(0.02, 0.04, 0.98, 0.98))
    figure.savefig(
        path,
        dpi=144,
        facecolor=SURFACE,
        metadata={"Software": "AlphaSentry report generator"},
    )
    plt.close(figure)


def _plot_folds(result: ExperimentResult, path: Path) -> None:
    figure, axis = _figure(path, height=4.6)
    colors = {"train": "#184f95", "purged": "#86b6ef", "validation": "#3987e5", "test": "#cde2fb"}
    summary = result.folds.groupby(["fold", "partition"], sort=True)["session"].agg(["min", "max"])
    for (fold, partition), row in summary.iterrows():
        start = matplotlib.dates.date2num(row["min"])
        end = matplotlib.dates.date2num(row["max"])
        axis.barh(
            fold, end - start + 1, left=start, height=0.22, color=colors[partition], label=partition
        )
    handles, labels = axis.get_legend_handles_labels()
    unique = dict(zip(labels, handles, strict=True))
    axis.legend(
        unique.values(), unique.keys(), ncol=4, frameon=False, fontsize=8, loc="upper center"
    )
    axis.xaxis_date()
    axis.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y-%m"))
    axis.set_title("Chronological fold partitions", color=INK, loc="left", weight="bold")
    axis.set_xlabel("Generated weekday", color=SECONDARY)
    axis.set_ylabel("Fold", color=SECONDARY)
    axis.invert_yaxis()
    _save(figure, path)


def _plot_reliability(result: ExperimentResult, path: Path) -> None:
    figure, axis = _figure(path)
    table = pd.DataFrame(result.metrics.get("calibration_table", []))
    axis.plot([0, 1], [0, 1], color="#898781", linewidth=1.5, label="Ideal reference")
    if not table.empty:
        axis.plot(
            table["mean_probability"],
            table["event_rate"],
            color=BLUE,
            marker="o",
            markersize=6,
            linewidth=2,
            label="Logistic pipeline",
        )
    else:
        axis.text(0.5, 0.45, "Reliability unavailable", ha="center", color=SECONDARY)
    axis.legend(frameon=False, fontsize=8)
    axis.set_title("Reliability on generated test rows", color=INK, loc="left", weight="bold")
    axis.set_xlabel("Mean predicted probability", color=SECONDARY)
    axis.set_ylabel("Observed generated-label rate", color=SECONDARY)
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    _save(figure, path)


def _plot_returns(
    result: ExperimentResult,
    bars: pd.DataFrame,
    sessions: list,
    config: ExperimentConfig,
    path: Path,
) -> None:
    figure, axis = _figure(path)
    has_values = False
    for label, score, color in (
        ("Model selection", "probability", BLUE),
        ("Prior-return baseline", "prior_return", ORANGE),
    ):
        curve = _return_curve(result, bars, sessions, config, score)
        has_values = has_values or not curve.empty
        axis.plot(curve.index, curve.values, color=color, linewidth=2, label=label)
    if not has_values:
        axis.text(
            0.5,
            0.45,
            "Reference returns unavailable",
            ha="center",
            transform=axis.transAxes,
            color=SECONDARY,
        )
    axis.axhline(0, color="#898781", linewidth=1)
    axis.legend(frameon=False, fontsize=8)
    axis.set_title(
        "Reference return curves · generated bars only", color=INK, loc="left", weight="bold"
    )
    axis.set_xlabel("Signal session", color=SECONDARY)
    axis.set_ylabel("Cumulative equal-notional return", color=SECONDARY)
    axis.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    _save(figure, path)


def _plot_costs(rows: list[dict[str, Any]], path: Path) -> None:
    figure, axis = _figure(path)
    frame = pd.DataFrame(rows)
    has_values = False
    for strategy, label, color in (
        ("model", "Model selection", BLUE),
        ("prior_return", "Prior-return baseline", ORANGE),
    ):
        subset = frame.loc[frame["strategy"].eq(strategy)].copy()
        subset["net_return"] = pd.to_numeric(subset["net_return"], errors="coerce")
        available = subset.dropna(subset=["net_return"])
        has_values = has_values or not available.empty
        axis.plot(
            available["round_trip_bps"],
            available["net_return"],
            color=color,
            marker="o",
            markersize=6,
            linewidth=2,
            label=label,
        )
    if not has_values:
        axis.text(
            0.5,
            0.45,
            "Cost sensitivity unavailable",
            ha="center",
            transform=axis.transAxes,
            color=SECONDARY,
        )
    axis.axhline(0, color="#898781", linewidth=1)
    axis.legend(frameon=False, fontsize=8)
    axis.set_title("Cost drag with selections held fixed", color=INK, loc="left", weight="bold")
    axis.set_xlabel("Round-trip cost + slippage (bps)", color=SECONDARY)
    axis.set_ylabel("Cumulative reference return", color=SECONDARY)
    axis.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    _save(figure, path)


def _plot_controls(runs: list[dict[str, Any]], path: Path) -> None:
    figure, axis = _figure(path)
    index = np.arange(1, len(runs) + 1)
    production = np.asarray(
        [row["production"].get("baseline_delta_precision_at_k", np.nan) for row in runs],
        dtype=float,
    )
    controls = np.asarray(
        [row["control"].get("baseline_delta_precision_at_k", np.nan) for row in runs],
        dtype=float,
    )
    axis.plot(
        index,
        production,
        color=BLUE,
        marker="o",
        markersize=5,
        linewidth=2,
        label="Unshuffled production path",
    )
    axis.plot(
        index,
        controls,
        color=ORANGE,
        marker="o",
        markersize=5,
        linewidth=2,
        label="Shuffled-label control",
    )
    if np.isnan(production).all() and np.isnan(controls).all():
        axis.text(
            0.5,
            0.45,
            "Baseline comparison unavailable",
            ha="center",
            transform=axis.transAxes,
            color=SECONDARY,
        )
    axis.axhline(0, color="#898781", linewidth=1)
    axis.legend(frameon=False, fontsize=8)
    axis.set_title(
        "Baseline-relative precision across generated fixtures",
        color=INK,
        loc="left",
        weight="bold",
    )
    axis.set_xlabel("Generator seed index", color=SECONDARY)
    axis.set_ylabel("Precision@1 minus prior-return baseline", color=SECONDARY)
    _save(figure, path)


def _write_figures(
    result: ExperimentResult,
    bars: pd.DataFrame,
    sessions: list,
    config: ExperimentConfig,
    cost_sensitivity: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    assets: Path,
) -> None:
    assets.mkdir(parents=True, exist_ok=True)
    _plot_folds(result, assets / "fold-chronology.png")
    _plot_reliability(result, assets / "reliability.png")
    _plot_returns(result, bars, sessions, config, assets / "reference-returns.png")
    _plot_costs(cost_sensitivity, assets / "cost-drag.png")
    _plot_controls(runs, assets / "control-distribution.png")


def _possible_leakage_defects(
    distributions: dict[str, dict[str, Any]],
) -> list[str]:
    return [
        f"{name} remained positive at the 2.5th percentile; investigate leakage before reuse."
        for name, distribution in distributions.items()
        if distribution.get("p2_5") is not None and distribution["p2_5"] > 0
    ]


def _fmt(value: Any, *, percent: bool = False) -> str:
    if value is None:
        return "unavailable"
    return f"{value:.2%}" if percent else f"{value:.4f}"


def _report(summary: dict[str, Any]) -> str:
    primary = summary["primary_run"]["metrics"]
    distribution = summary["distributions"]
    warnings = summary["possible_leakage_defects"]
    warning_text = "\n".join(f"- **POSSIBLE LEAKAGE DEFECT:** {item}" for item in warnings) or (
        "- No persistent positive association threshold triggered across these generated "
        "fixtures. This does not prove absence of leakage."
    )
    cost_rows = "\n".join(
        f"| {row['strategy']} | {row['cost_bps_per_side']} | {row['slippage_bps_per_side']} | "
        f"{row['round_trip_bps']} | {_fmt(row['net_return'], percent=True)} |"
        for row in summary["cost_sensitivity"]
    )
    rates = {"precision_at_k", "prior_return_precision_at_k", "baseline_delta_precision_at_k"}
    metrics = {
        name: _fmt(primary.get(name), percent=name in rates)
        for name in rates | {"pr_auc", "brier_score"}
    }
    ranges = {
        name: {key: _fmt(values.get(key), percent=True) for key in ("mean", "p2_5", "p97_5")}
        for name, values in distribution.items()
    }
    template = Path(__file__).with_name("evaluation-report.md.in").read_text(encoding="utf-8")
    return template.format_map(
        {
            **summary,
            "title": TITLE,
            "stamp": STAMP,
            "metrics": metrics,
            "ranges": ranges,
            "warning_text": warning_text,
            "cost_rows": cost_rows,
        }
    )


def _generate_report(output: Path) -> dict[str, Any]:
    """Build one complete report tree in a disposable directory."""
    started = time.perf_counter()
    output = output.resolve()
    assets = output / "assets" / "evaluation"
    assets.mkdir(parents=True, exist_ok=True)
    config = _config()
    runs: list[dict[str, Any]] = []
    primary_result = None
    primary_bars = None
    primary_sessions = None
    primary_provenance = None
    cost_sensitivity = None

    with tempfile.TemporaryDirectory(prefix="alphasentry-evaluation-") as temporary:
        base = Path(temporary)
        for index, (generator_seed, permutation_seed) in enumerate(
            zip(GENERATOR_SEEDS, PERMUTATION_SEEDS, strict=True)
        ):
            provenance, bars, sessions, manifest = _input(
                base / str(generator_seed), generator_seed
            )
            production = run_experiment(bars, manifest, config, sessions=sessions)
            if index == 0:
                parity = run_label_control(
                    bars, manifest, config, sessions=sessions, permutation_seed=None
                )
                assert_no_shuffle_parity(production, parity)
                primary_result = production
                primary_bars = bars
                primary_sessions = sessions
                primary_provenance = provenance
                cost_sensitivity = rescore_costs(
                    production.predictions,
                    bars,
                    sessions=sessions,
                    top_k=config.top_k,
                    cost_bps_per_side=COSTS,
                    slippage_bps_per_side=config.slippage_bps_per_side,
                )
            control = run_label_control(
                bars,
                manifest,
                config,
                sessions=sessions,
                permutation_seed=permutation_seed,
            )
            runs.append(
                {
                    "generator_seed": generator_seed,
                    "permutation_seed": permutation_seed,
                    "bars_sha256": provenance["bars_sha256"],
                    "catalog_sha256": provenance["catalog_sha256"],
                    "experiment_id": production.experiment_id,
                    "production": _metrics(production.metrics),
                    "control": _metrics(control.metrics),
                    "label_audit": control.label_audit,
                }
            )

    assert primary_result is not None and primary_bars is not None
    assert primary_sessions is not None and primary_provenance is not None
    assert cost_sensitivity is not None
    production_delta = [row["production"].get("baseline_delta_precision_at_k") for row in runs]
    control_delta = [row["control"].get("baseline_delta_precision_at_k") for row in runs]
    production_returns = [row["production"].get("net_return") for row in runs]
    control_returns = [row["control"].get("net_return") for row in runs]
    distributions = {
        "production_baseline_delta": _distribution(production_delta),
        "control_baseline_delta": _distribution(control_delta),
        "production_reference_return": _distribution(production_returns),
        "control_reference_return": _distribution(control_returns),
    }
    warnings = _possible_leakage_defects(distributions)

    summary = {
        "title": TITLE,
        "data_mode": "synthetic",
        "stamp": STAMP,
        "generator": primary_provenance["generator"],
        "planted_signal": False,
        "generator_run_count": len(runs),
        "generator_seeds": list(GENERATOR_SEEDS),
        "permutation_seeds": list(PERMUTATION_SEEDS),
        "configuration": asdict(config),
        "coverage": {
            "start": primary_sessions[0].isoformat(),
            "end": primary_sessions[-1].isoformat(),
            "sessions": len(primary_sessions),
            "symbols": int(primary_bars["symbol"].nunique()),
            "rows": len(primary_bars),
            "calendar": primary_provenance["calendar"],
        },
        "parity": {"status": "passed", "scope": ["predictions", "folds", "metrics"]},
        "primary_run": {
            "generator_seed": GENERATOR_SEEDS[0],
            "bars_sha256": primary_provenance["bars_sha256"],
            "catalog_sha256": primary_provenance["catalog_sha256"],
            "experiment_id": primary_result.experiment_id,
            "metrics": _metrics(primary_result.metrics),
            "manifest_hashes": primary_result.manifest["hashes"],
        },
        "runs": runs,
        "distributions": distributions,
        "possible_leakage_defects": warnings,
        "cost_sensitivity": cost_sensitivity,
        "deterministic_files": list(DETERMINISTIC_FILES),
        "nondeterministic_files": ["assets/evaluation/run-metadata.json"],
        "nondeterministic_fields": ["elapsed_seconds"],
        "limitations": primary_provenance["limitations"],
    }

    (assets / "evaluation-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output / "evaluation-report.md").write_text(_report(summary), encoding="utf-8")
    _write_figures(
        primary_result,
        primary_bars,
        primary_sessions,
        config,
        cost_sensitivity,
        runs,
        assets,
    )
    elapsed = time.perf_counter() - started
    (assets / "run-metadata.json").write_text(
        json.dumps(
            {
                "elapsed_seconds": round(elapsed, 6),
                "nondeterministic_fields": ["elapsed_seconds"],
                "excluded_from_byte_comparison": True,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "deterministic_files": list(DETERMINISTIC_FILES),
        "nondeterministic_files": ["assets/evaluation/run-metadata.json"],
        "elapsed_seconds": elapsed,
    }


def generate_report(output: Path) -> dict[str, Any]:
    """Generate a complete report before replacing published evidence files."""
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="alphasentry-report-stage-", dir=output.parent
    ) as temporary:
        staging = Path(temporary) / "report"
        result = _generate_report(staging)
        for relative in result["deterministic_files"] + result["nondeterministic_files"]:
            source = staging / relative
            destination = output / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument(
        "output", nargs="?", type=Path, default=Path(__file__).resolve().parents[1] / "docs"
    )
    arguments = parser.parse_args()
    result = generate_report(arguments.output)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
