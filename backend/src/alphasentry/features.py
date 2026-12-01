"""Causal daily features and executable next-session labels."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

from alphasentry.data import validate_daily_bars

FEATURE_DEFINITIONS = {
    "return_1": "close / close[t-1] - 1",
    "return_5": "close / close[t-5] - 1",
    "return_20": "close / close[t-20] - 1",
    "volatility_20": (
        "20-session sample standard deviation of log returns \N{MULTIPLICATION SIGN} sqrt(252)"
    ),
    "volume_ratio_20": "current volume / mean volume over the prior 20 sessions",
    "atr_14_ratio": "14-session mean true range / close",
    "gap_from_previous_close": "open / previous close - 1",
    "close_location": "(close - low) / (high - low), or 0.5 for a flat bar",
}
LABEL_DEFINITION = {
    "horizon": "verified next exchange session open to same-session close",
    "gross_return": "close[next] / open[next] - 1",
    "net_return": "gross_return - 2 * cost_bps_per_side / 10000",
    "missing_symbol_session": "no label",
}
_LABEL_COLUMNS = [
    "symbol",
    "session",
    "next_session",
    "gross_return",
    "net_return",
    "positive_net_return",
]


def build_features(bars: pd.DataFrame) -> pd.DataFrame:
    """Build features available after each symbol's session close."""
    bars = validate_daily_bars(bars)
    by_symbol = bars.groupby("symbol", sort=False)
    result = bars[["symbol", "session"]].copy()

    for horizon in (1, 5, 20):
        result[f"return_{horizon}"] = by_symbol["close"].transform(
            lambda values, periods=horizon: values.div(values.shift(periods)).sub(1)
        )

    log_returns = by_symbol["close"].transform(lambda values: np.log(values.div(values.shift(1))))
    result["volatility_20"] = log_returns.groupby(bars["symbol"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).std(ddof=1)
    ) * np.sqrt(252)

    prior_volume_mean = by_symbol["volume"].transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).mean()
    )
    result["volume_ratio_20"] = bars["volume"].div(prior_volume_mean.where(prior_volume_mean.ne(0)))

    previous_close = by_symbol["close"].shift(1)
    true_range = pd.concat(
        [
            bars["high"].sub(bars["low"]),
            bars["high"].sub(previous_close).abs(),
            bars["low"].sub(previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr_14 = true_range.groupby(bars["symbol"], sort=False).transform(
        lambda values: values.rolling(14, min_periods=14).mean()
    )
    result["atr_14_ratio"] = atr_14.div(bars["close"])
    result["gap_from_previous_close"] = bars["open"].div(previous_close).sub(1)

    daily_range = bars["high"].sub(bars["low"])
    result["close_location"] = bars["close"].sub(bars["low"]).div(daily_range)
    result.loc[daily_range.eq(0), "close_location"] = 0.5
    return result


def build_labels(
    bars: pd.DataFrame,
    sessions: Sequence[date],
    cost_bps_per_side: float = 10.0,
) -> pd.DataFrame:
    """Build labels only when a symbol trades on the exact next session."""
    if not np.isfinite(cost_bps_per_side) or cost_bps_per_side < 0:
        raise ValueError("cost_bps_per_side must be finite and nonnegative")

    bars = validate_daily_bars(bars)
    calendar = pd.DatetimeIndex(pd.to_datetime(list(sessions), errors="coerce"))
    if calendar.hasnans or calendar.has_duplicates or not calendar.is_monotonic_increasing:
        raise ValueError("sessions must be unique, valid, and strictly increasing")
    if not calendar.equals(calendar.normalize()):
        raise ValueError("sessions must contain dates without times")
    if not bars["session"].isin(calendar).all():
        raise ValueError("every bar session must exist in the supplied calendar")
    if len(calendar) < 2:
        return pd.DataFrame(columns=_LABEL_COLUMNS)

    next_by_session = pd.Series(calendar[1:], index=calendar[:-1])
    candidates = bars[["symbol", "session"]].copy()
    candidates["next_session"] = candidates["session"].map(next_by_session)
    candidates = candidates.dropna(subset=["next_session"])

    next_bars = bars[["symbol", "session", "open", "close"]].rename(
        columns={
            "session": "next_session",
            "open": "next_open",
            "close": "next_close",
        }
    )
    result = candidates.merge(
        next_bars,
        how="inner",
        on=["symbol", "next_session"],
        validate="one_to_one",
    )
    result["gross_return"] = result["next_close"].div(result["next_open"]).sub(1)
    result["net_return"] = result["gross_return"].sub(2 * cost_bps_per_side / 10_000)
    result["positive_net_return"] = result["net_return"].gt(0)
    return (
        result.loc[:, _LABEL_COLUMNS]
        .sort_values(["session", "symbol"], kind="stable")
        .reset_index(drop=True)
    )
