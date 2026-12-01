from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from alphasentry import features

FEATURE_COLUMNS = [
    "return_1",
    "return_5",
    "return_20",
    "volatility_20",
    "volume_ratio_20",
    "atr_14_ratio",
    "gap_from_previous_close",
    "close_location",
]


def sessions(count: int, start: date = date(2024, 1, 1)) -> list[date]:
    return [start + timedelta(days=offset) for offset in range(count)]


def make_bars(
    symbol: str,
    session_dates: list[date],
    closes: list[float] | None = None,
) -> pd.DataFrame:
    close_values = closes or [100.0 + index for index in range(len(session_dates))]
    return pd.DataFrame(
        {
            "symbol": symbol,
            "session": session_dates,
            "open": [value - 0.5 for value in close_values],
            "high": [value + 1.0 for value in close_values],
            "low": [value - 1.0 for value in close_values],
            "close": close_values,
            "volume": [1_000 + index for index in range(len(session_dates))],
        }
    )


def test_future_changes_do_not_change_past_features() -> None:
    bars = make_bars("NSE:ALPHA", sessions(25))
    baseline = features.build_features(bars)
    changed = bars.copy()
    changed.loc[24, ["open", "high", "low", "close", "volume"]] = [
        200.0,
        202.0,
        199.0,
        201.0,
        99_999,
    ]

    result = features.build_features(changed)

    pd.testing.assert_frame_equal(
        baseline.iloc[:-1].reset_index(drop=True),
        result.iloc[:-1].reset_index(drop=True),
    )


def test_symbol_boundaries_do_not_mix() -> None:
    dates = sessions(21)
    bars = pd.concat(
        [
            make_bars("NSE:ALPHA", dates),
            make_bars("NSE:BETA", dates[:1], closes=[500.0]),
        ],
        ignore_index=True,
    )

    result = features.build_features(bars)
    beta = result.loc[result["symbol"].eq("NSE:BETA")].iloc[0]

    assert pd.isna(beta["return_1"])
    assert pd.isna(beta["gap_from_previous_close"])
    assert pd.isna(beta["volume_ratio_20"])


def test_feature_formulas_match_hand_derived_values() -> None:
    closes = [float(value) for value in range(100, 121)]
    result = features.build_features(make_bars("NSE:ALPHA", sessions(21), closes))
    first = result.iloc[0]
    last = result.iloc[-1]

    assert pd.isna(first["return_1"])
    assert pd.isna(first["return_20"])
    assert last["return_1"] == pytest.approx(120 / 119 - 1)
    assert last["return_5"] == pytest.approx(120 / 115 - 1)
    assert last["return_20"] == pytest.approx(0.2)
    expected_log_returns = np.log(np.arange(101, 121) / np.arange(100, 120))
    assert last["volatility_20"] == pytest.approx(expected_log_returns.std(ddof=1) * np.sqrt(252))
    assert last["volume_ratio_20"] == pytest.approx(1020 / 1009.5)
    assert last["atr_14_ratio"] == pytest.approx(2 / 120)
    assert last["gap_from_previous_close"] == pytest.approx(119.5 / 119 - 1)
    assert last["close_location"] == pytest.approx(0.5)


def test_flat_bar_close_location_is_half() -> None:
    bars = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA"],
            "session": [date(2024, 1, 1)],
            "open": [100.0],
            "high": [100.0],
            "low": [100.0],
            "close": [100.0],
            "volume": [1_000],
        }
    )

    result = features.build_features(bars)

    assert result.loc[0, "close_location"] == pytest.approx(0.5)


def test_label_uses_next_session_open_close() -> None:
    calendar = sessions(2)
    bars = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:ALPHA"],
            "session": calendar,
            "open": [98.0, 100.0],
            "high": [100.0, 103.0],
            "low": [97.0, 99.0],
            "close": [99.0, 102.0],
            "volume": [1_000, 1_100],
        }
    )

    result = features.build_labels(bars, calendar, cost_bps_per_side=10.0)

    assert list(result.columns) == [
        "symbol",
        "session",
        "next_session",
        "gross_return",
        "net_return",
        "positive_net_return",
    ]
    assert len(result) == 1
    assert result.loc[0, "gross_return"] == pytest.approx(0.02)
    assert result.loc[0, "net_return"] == pytest.approx(0.018)
    assert bool(result.loc[0, "positive_net_return"]) is True


def test_suspended_symbol_has_no_shifted_label() -> None:
    calendar = sessions(3)
    bars = make_bars(
        "NSE:ALPHA",
        [calendar[0], calendar[2]],
        closes=[100.0, 150.0],
    )

    result = features.build_labels(bars, calendar)

    assert result.empty


def test_rejects_negative_label_cost() -> None:
    calendar = sessions(2)
    bars = make_bars("NSE:ALPHA", calendar)

    with pytest.raises(ValueError, match="cost_bps_per_side"):
        features.build_labels(bars, calendar, cost_bps_per_side=-1.0)
