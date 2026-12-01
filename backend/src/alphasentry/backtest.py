"""Cost-aware next-session paper execution."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import cast

import numpy as np
import pandas as pd

from alphasentry.data import validate_daily_bars

_RESULT_COLUMNS = [
    "symbol",
    "signal_session",
    "entry_session",
    "entry_price",
    "exit_price",
    "gross_return",
    "cost_return",
    "net_return",
    "status",
]


def simulate_next_session(
    picks: pd.DataFrame,
    bars: pd.DataFrame,
    sessions: Sequence[date],
    cost_bps_per_side: float = 10.0,
    slippage_bps_per_side: float = 5.0,
) -> pd.DataFrame:
    """Paper-fill picks at exact next-session open and exit at its close."""
    for name, value in (
        ("cost_bps_per_side", cost_bps_per_side),
        ("slippage_bps_per_side", slippage_bps_per_side),
    ):
        if not np.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be finite and nonnegative")
    if not isinstance(picks, pd.DataFrame) or not {"symbol", "session"}.issubset(picks.columns):
        raise ValueError("picks requires symbol and session columns")

    bars = validate_daily_bars(bars)
    calendar = pd.DatetimeIndex(pd.to_datetime(list(sessions), errors="coerce"))
    if (
        calendar.hasnans
        or calendar.has_duplicates
        or not calendar.is_monotonic_increasing
        or not calendar.equals(calendar.normalize())
    ):
        raise ValueError("sessions must be unique, valid, and strictly increasing")

    selected = picks[["symbol", "session"]].copy()
    selected["session"] = pd.to_datetime(selected["session"], errors="coerce")
    if selected.isna().any().any() or selected.duplicated(["symbol", "session"]).any():
        raise ValueError("picks must contain unique, nonmissing symbol/session rows")
    if not selected["session"].isin(calendar).all():
        raise ValueError("every pick session must exist in the supplied calendar")

    next_by_session = pd.Series(calendar[1:], index=calendar[:-1])
    bar_lookup = bars.set_index(["symbol", "session"])
    round_trip_cost = 2 * (cost_bps_per_side + slippage_bps_per_side) / 10_000
    rows = []

    for pick in selected.itertuples(index=False):
        entry_session = next_by_session.get(pick.session)
        row = {
            "symbol": pick.symbol,
            "signal_session": pick.session,
            "entry_session": entry_session,
            "entry_price": np.nan,
            "exit_price": np.nan,
            "gross_return": np.nan,
            "cost_return": round_trip_cost,
            "net_return": np.nan,
            "status": "skipped_no_next_session",
        }
        key = (pick.symbol, entry_session)
        if pd.notna(entry_session) and key in bar_lookup.index:
            # A full, unique key selects a row containing only numeric bar values.
            next_bar = cast("pd.Series[int | float]", bar_lookup.xs(key))
            gross_return = float(next_bar["close"] / next_bar["open"] - 1)
            row.update(
                {
                    "entry_price": float(next_bar["open"]),
                    "exit_price": float(next_bar["close"]),
                    "gross_return": gross_return,
                    "net_return": gross_return - round_trip_cost,
                    "status": "executed",
                }
            )
        elif pd.notna(entry_session):
            row["status"] = "skipped_missing_entry"
        rows.append(row)

    return pd.DataFrame(rows, columns=_RESULT_COLUMNS)
