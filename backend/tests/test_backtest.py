from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from alphasentry import backtest


def two_session_bars(next_close: float = 102.0) -> tuple[pd.DataFrame, list[date]]:
    sessions = [date(2024, 1, 1), date(2024, 1, 2)]
    bars = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:ALPHA"],
            "session": sessions,
            "open": [90.0, 100.0],
            "high": [501.0, max(101.0, next_close + 1.0)],
            "low": [89.0, min(99.0, next_close - 1.0)],
            "close": [500.0, next_close],
            "volume": [1_000, 1_100],
        }
    )
    return bars, sessions


def one_pick(session: date) -> pd.DataFrame:
    return pd.DataFrame({"symbol": ["NSE:ALPHA"], "session": [session]})


def test_costs_turn_marginal_gain_into_loss() -> None:
    bars, sessions = two_session_bars(next_close=100.2)

    result = backtest.simulate_next_session(
        one_pick(sessions[0]),
        bars,
        sessions,
        cost_bps_per_side=10.0,
        slippage_bps_per_side=5.0,
    )

    assert result.loc[0, "gross_return"] == pytest.approx(0.002)
    assert result.loc[0, "net_return"] == pytest.approx(-0.001)


def test_additive_costs_match_documented_fixture() -> None:
    bars, sessions = two_session_bars(next_close=102.0)

    result = backtest.simulate_next_session(
        one_pick(sessions[0]),
        bars,
        sessions,
        cost_bps_per_side=10.0,
        slippage_bps_per_side=5.0,
    )

    assert result.loc[0, "net_return"] == pytest.approx(0.017)


def test_signal_never_fills_same_close() -> None:
    bars, sessions = two_session_bars(next_close=102.0)

    result = backtest.simulate_next_session(one_pick(sessions[0]), bars, sessions)

    assert result.loc[0, "signal_session"].date() == sessions[0]
    assert result.loc[0, "entry_session"].date() == sessions[1]
    assert result.loc[0, "entry_price"] == pytest.approx(100.0)
    assert result.loc[0, "entry_price"] != pytest.approx(500.0)


def test_missing_entry_is_skipped_and_counted() -> None:
    sessions = [date(2024, 1, 1), date(2024, 1, 2)]
    bars = pd.DataFrame(
        {
            "symbol": ["NSE:ALPHA", "NSE:BETA"],
            "session": sessions,
            "open": [100.0, 200.0],
            "high": [102.0, 202.0],
            "low": [99.0, 199.0],
            "close": [101.0, 201.0],
            "volume": [1_000, 1_000],
        }
    )

    result = backtest.simulate_next_session(one_pick(sessions[0]), bars, sessions)

    assert result.loc[0, "status"] == "skipped_missing_entry"
    assert pd.isna(result.loc[0, "entry_price"])
    assert result["status"].ne("executed").sum() == 1
