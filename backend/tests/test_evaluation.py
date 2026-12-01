from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest
from alphasentry import evaluation


def dates(count: int) -> list[date]:
    start = date(2024, 1, 1)
    return [start + timedelta(days=offset) for offset in range(count)]


def test_all_symbols_on_session_share_partition() -> None:
    panel_sessions = [session for session in dates(6) for _ in range(2)]

    fold = evaluation.walk_forward_splits(
        panel_sessions,
        train_sessions=2,
        validation_sessions=1,
        test_sessions=1,
        purge_sessions=1,
    )[0]

    memberships = {}
    for name in ("train", "validation", "test", "purged"):
        for row_index in getattr(fold, name):
            memberships[int(row_index)] = name
    for offset in range(0, len(panel_sessions), 2):
        assert memberships[offset] == memberships[offset + 1]


def test_purge_separates_label_horizon() -> None:
    calendar = dates(6)

    fold = evaluation.walk_forward_splits(
        calendar,
        train_sessions=2,
        validation_sessions=1,
        test_sessions=1,
        purge_sessions=1,
    )[0]

    assert fold.train.tolist() == [0, 1]
    assert fold.validation.tolist() == [3]
    assert fold.test.tolist() == [5]
    assert fold.purged.tolist() == [2, 4]


def test_one_class_fold_returns_unavailable_metric() -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA"],
            "session": dates(2),
            "y_true": [1, 1],
            "probability": [0.8, 0.9],
        }
    )

    metrics = evaluation.evaluate_predictions(frame, top_k=1)

    assert metrics["pr_auc"] is None
    assert metrics["pr_auc_status"] == "unavailable: one class"
    assert metrics["sample_count"] == 2


def test_calibration_uses_chronological_validation() -> None:
    calendar = dates(7)
    fold = evaluation.walk_forward_splits(
        calendar,
        train_sessions=2,
        validation_sessions=2,
        test_sessions=1,
        purge_sessions=1,
    )[0]
    y_true = pd.Series([0, 1, 0, 1, 0, 1, 0])
    probability = pd.Series([0.1, 0.8, 0.2, 0.9, 0.3, 0.7, 0.4])

    table = evaluation.calibration_table(
        y_true.iloc[fold.validation],
        probability.iloc[fold.validation],
        bins=2,
    )

    assert calendar[max(fold.validation)] < calendar[min(fold.test)]
    assert table["count"].sum() == len(fold.validation)
    assert table["event_rate"].tolist() == [0.0, 1.0]


def test_evaluation_reports_precision_brier_turnover_and_prior_return() -> None:
    first, second = dates(2)
    frame = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA", "NSE:ALPHA", "NSE:GAMMA"],
            "session": [first, first, second, second],
            "y_true": [1, 0, 0, 1],
            "probability": [0.9, 0.1, 0.2, 0.8],
            "prior_return": [0.1, 0.9, 0.9, 0.1],
        }
    )

    metrics = evaluation.evaluate_predictions(frame, top_k=1)

    assert metrics["precision_at_k"] == pytest.approx(1.0)
    assert metrics["prior_return_precision_at_k"] == pytest.approx(0.0)
    assert metrics["brier_score"] == pytest.approx(0.025)
    assert metrics["turnover"] == pytest.approx(1.0)
    assert metrics["session_count"] == 2


def test_calibration_table_rejects_invalid_probabilities() -> None:
    with pytest.raises(ValueError, match="probability"):
        evaluation.calibration_table(pd.Series([0, 1]), pd.Series([0.2, 1.2]))


def test_nondefault_index_does_not_change_prediction_metrics() -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA"],
            "session": [date(2024, 1, 1)] * 2,
            "y_true": [1, 0],
            "probability": [0.9, 0.1],
        },
        index=[2, 3],
    )
    metrics = evaluation.evaluate_predictions(frame, top_k=1)
    assert metrics["precision_at_k"] == 1.0
    assert metrics["brier_score"] == pytest.approx(0.01)


def test_unknown_top_ranked_outcome_is_not_replaced_by_known_runner_up() -> None:
    frame = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA"],
            "session": [date(2024, 1, 1)] * 2,
            "y_true": [None, 1],
            "probability": [0.9, 0.1],
        }
    )
    metrics = evaluation.evaluate_predictions(frame, top_k=1)
    assert metrics["precision_at_k"] is None
    assert metrics["prediction_count"] == 2
    assert metrics["unavailable_label_count"] == 1
    assert metrics["precision_at_k_by_session"][0]["selected_label_count"] == 0
