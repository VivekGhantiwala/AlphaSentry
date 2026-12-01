"""Heuristics, not predictions: 20% drawdown crisis, SMA200 bearish, SMA50/SMA200 bullish."""

from __future__ import annotations

import math
from datetime import UTC, datetime, time, timedelta
from typing import Any, NotRequired, TypedDict

import numpy as np
import pandas as pd

from .data import validate_daily_bars
from .intelligence_contracts import (
    DISCLAIMER,
    FLOAT_TOLERANCE,
    IST,
    as_ist,
    at_least,
    validate_symbol,
)

_SCORE_INPUTS = (
    "close",
    "ema_20",
    "sma_50",
    "sma_200",
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_histogram",
    "previous_macd_histogram",
    "adx_14",
    "plus_di_14",
    "minus_di_14",
    "volume",
    "previous_volume_mean_20",
    "atr_14",
)


def _bars(bars: pd.DataFrame, *, cash_validation: bool = True) -> pd.DataFrame:
    frame = validate_daily_bars(bars)
    if frame["symbol"].nunique() > 1:
        raise ValueError("technical calculations require one symbol")
    if cash_validation and not frame.empty:
        validate_symbol(str(frame["symbol"].iloc[0]))
    return frame


def _smooth(values: np.ndarray, period: int, alpha: float | None = None) -> np.ndarray:
    """Seed with the first full mean, including leading transition warmups."""
    result = np.full(len(values), np.nan)
    valid = np.flatnonzero(np.isfinite(values))
    if not len(valid):
        return result
    start = int(valid[0])
    seed = start + period - 1
    if seed >= len(values):
        return result
    result[seed] = np.mean(values[start : seed + 1])
    weight = 1 / period if alpha is None else alpha
    for index in range(seed + 1, len(values)):
        result[index] = (1 - weight) * result[index - 1] + weight * values[index]
    return result


def _rolling(values: np.ndarray, period: int, operation: str = "mean") -> np.ndarray:
    window = pd.Series(values).rolling(period)
    return (window.std(ddof=0) if operation == "std" else getattr(window, operation)()).to_numpy()


def _oscillator(positive: np.ndarray, negative: np.ndarray) -> np.ndarray:
    """No flow is neutral; one-sided flow reaches its finite endpoint."""
    total = positive + negative
    result = np.full(len(total), np.nan)
    valid = np.isfinite(total)
    result[valid & (total == 0)] = 50
    np.divide(positive * 100, total, out=result, where=valid & (total != 0))
    result[valid & (positive > 0) & (negative == 0)] = 100
    result[valid & (positive == 0) & (negative > 0)] = 0
    return result


def _supertrend(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, tr: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    atr = _smooth(tr, 10)
    line = np.full(len(close), np.nan)
    direction = np.full(len(close), np.nan)
    upper = (high + low) / 2 + 3 * atr
    lower = (high + low) / 2 - 3 * atr
    for index in range(9, len(close)):
        if index == 9:
            direction[index] = 1
        else:
            if upper[index] >= upper[index - 1] and close[index - 1] <= upper[index - 1]:
                upper[index] = upper[index - 1]
            if lower[index] <= lower[index - 1] and close[index - 1] >= lower[index - 1]:
                lower[index] = lower[index - 1]
            direction[index] = direction[index - 1]
            if direction[index - 1] == -1 and close[index] > upper[index - 1]:
                direction[index] = 1
            elif direction[index - 1] == 1 and close[index] < lower[index - 1]:
                direction[index] = -1
        line[index] = lower[index] if direction[index] == 1 else upper[index]
    return line, direction


def _psar(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """Clamp to two prior extremes before reversal; reset acceleration on each flip."""
    result = np.full(len(close), np.nan)
    if len(close) < 2:
        return result
    bullish = close[1] >= close[0]
    result[1] = low[0] if bullish else high[0]
    extreme = high[1] if bullish else low[1]
    acceleration = 0.02
    for index in range(2, len(close)):
        candidate = result[index - 1] + acceleration * (extreme - result[index - 1])
        if bullish:
            candidate = min(candidate, low[index - 1], low[index - 2])
            if low[index] < candidate:
                candidate, extreme, acceleration, bullish = (
                    max(extreme, high[index]),
                    low[index],
                    0.02,
                    False,
                )
            elif high[index] > extreme:
                extreme = high[index]
                acceleration = min(0.20, acceleration + 0.02)
        else:
            candidate = max(candidate, high[index - 1], high[index - 2])
            if high[index] > candidate:
                candidate, extreme, acceleration, bullish = (
                    min(extreme, low[index]),
                    high[index],
                    0.02,
                    True,
                )
            elif low[index] < extreme:
                extreme = low[index]
                acceleration = min(0.20, acceleration + 0.02)
        result[index] = candidate
    return result


def _indicator_arrays(frame: pd.DataFrame) -> dict[str, np.ndarray]:
    close, high, low, volume = (
        frame[column].to_numpy(dtype=float) for column in ("close", "high", "low", "volume")
    )
    delta = np.full(len(close), np.nan)
    delta[1:] = np.diff(close)
    tr = high - low
    if len(close) > 1:
        tr[1:] = np.maximum.reduce(
            [tr[1:], np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])]
        )
    rsi = _oscillator(_smooth(np.maximum(delta, 0), 14), _smooth(np.maximum(-delta, 0), 14))
    macd = _smooth(close, 12, 2 / 13) - _smooth(close, 26, 2 / 27)
    signal = _smooth(macd, 9, 2 / 10)
    up, down = np.full(len(close), np.nan), np.full(len(close), np.nan)
    up[1:], down[1:] = np.diff(high), -np.diff(low)
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    transition_tr = tr.copy()
    if len(close):
        plus_dm[0] = minus_dm[0] = transition_tr[0] = np.nan
    di_tr = _smooth(transition_tr, 14)
    plus_di, minus_di = np.full(len(close), np.nan), np.full(len(close), np.nan)
    for movement, result in ((plus_dm, plus_di), (minus_dm, minus_di)):
        result[np.isfinite(di_tr) & (di_tr == 0)] = 0
        np.divide(
            100 * _smooth(movement, 14), di_tr, out=result, where=np.isfinite(di_tr) & (di_tr != 0)
        )
    di_total = plus_di + minus_di
    dx = np.full(len(close), np.nan)
    dx[np.isfinite(di_total) & (di_total == 0)] = 0
    np.divide(
        100 * np.abs(plus_di - minus_di),
        di_total,
        out=dx,
        where=np.isfinite(di_total) & (di_total != 0),
    )
    middle, sigma = _rolling(close, 20), _rolling(close, 20, "std")
    typical = (high + low + close) / 3
    flow_delta = np.full(len(close), np.nan)
    flow_delta[1:] = np.diff(typical)
    positive = np.where(flow_delta > 0, typical * volume, 0.0)
    negative = np.where(flow_delta < 0, typical * volume, 0.0)
    if len(close):
        positive[0] = negative[0] = np.nan
    supertrend, direction = _supertrend(high, low, close, tr)
    return {
        "rsi_14": rsi,
        "macd": macd,
        "macd_signal": signal,
        "macd_histogram": macd - signal,
        "adx_14": _smooth(dx, 14),
        "plus_di_14": plus_di,
        "minus_di_14": minus_di,
        "ema_20": _smooth(close, 20, 2 / 21),
        "sma_50": _rolling(close, 50),
        "sma_200": _rolling(close, 200),
        "bb_upper": middle + 2 * sigma,
        "bb_middle": middle,
        "bb_lower": middle - 2 * sigma,
        "atr_14": _smooth(tr, 14),
        "obv": np.cumsum(np.nan_to_num(np.sign(delta)) * volume),
        "mfi_14": _oscillator(_rolling(positive, 14, "sum"), _rolling(negative, 14, "sum")),
        "supertrend": supertrend,
        "supertrend_direction": direction,
        "psar": _psar(high, low, close),
        "chandelier_exit": _rolling(high, 22, "max") - 3 * _smooth(tr, 22),
    }


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _series(frame: pd.DataFrame, arrays: dict[str, np.ndarray]) -> dict[str, Any]:
    timestamps = [int(session.replace(tzinfo=UTC).timestamp()) for session in frame["session"]]
    return {
        "indicators": {
            name: [
                {"time": timestamp, "value": _number(value)}
                for timestamp, value in zip(timestamps, array, strict=True)
            ]
            for name, array in arrays.items()
        },
        "indicator_notes": {
            name: {"value": None, "reason": "insufficient_data"}
            for name, array in arrays.items()
            if not len(array) or not np.isfinite(array[-1])
        },
    }


def indicator_coverage(series: dict) -> dict:
    """Describe the validated OHLCV window, without modifying indicator values."""
    minima = {
        "rsi_14": 15,
        "macd": 26,
        "macd_signal": 34,
        "macd_histogram": 34,
        "adx_14": 28,
        "plus_di_14": 15,
        "minus_di_14": 15,
        "ema_20": 20,
        "sma_50": 50,
        "sma_200": 200,
        "bb_upper": 20,
        "bb_middle": 20,
        "bb_lower": 20,
        "atr_14": 14,
        "obv": 1,
        "mfi_14": 15,
        "supertrend": 10,
        "supertrend_direction": 10,
        "psar": 2,
        "chandelier_exit": 22,
    }
    result = {}
    for key, points in series.items():
        minimum = minima[key]
        ready = bool(points and points[-1]["value"] is not None)
        result[key] = dict(
            observed=len(points),
            minimum=minimum,
            state="ready"
            if ready
            else "warming_up"
            if len(points) < minimum
            else "missing_after_warmup",
        )
    return result


def calculate_indicators(bars: pd.DataFrame, *, catalog_cash: bool = False) -> dict[str, Any]:
    """Return aligned UTC-midnight chart points with null, never backfilled, warmups."""
    frame = _bars(bars, cash_validation=not catalog_cash)
    return _series(frame, _indicator_arrays(frame))


def _pivot_week(frame: pd.DataFrame, as_of: datetime) -> pd.DataFrame:
    cutoff = as_ist(as_of).date()
    monday = pd.Timestamp(cutoff - timedelta(days=cutoff.weekday()))
    eligible = frame[(frame["session"] < monday) & (frame["session"].dt.weekday < 5)]
    if eligible.empty:
        return eligible
    latest = eligible["session"].iloc[-1]
    start = latest - pd.Timedelta(days=latest.weekday())
    return eligible[eligible["session"] >= start]


def _pivots(week: pd.DataFrame) -> dict[str, float] | None:
    if week.empty:
        return None
    high, low, close = (
        float(week["high"].max()),
        float(week["low"].min()),
        float(week["close"].iloc[-1]),
    )
    pivot = (high + low + close) / 3
    return {
        "PP": pivot,
        "R1": 2 * pivot - low,
        "S1": 2 * pivot - high,
        "R2": pivot + high - low,
        "S2": pivot - high + low,
        "R3": high + 2 * (pivot - low),
        "S3": low - 2 * (high - pivot),
    }


def weekly_pivots(bars: pd.DataFrame, as_of: datetime) -> dict[str, float] | None:
    """Use observed bars from a prior calendar week, without claiming holiday certification."""
    return _pivots(_pivot_week(_bars(bars), as_of))


def fibonacci_extensions(a: float, b: float, c: float) -> list[float]:
    if any(_number(value) is None for value in (a, b, c)):
        raise ValueError("swing prices must be finite")
    if not 0 < a < c < b:
        return []
    return [c + (b - a) * ratio for ratio in (1.272, 1.618, 2.618)]


def _positive(value: float, name: str) -> float:
    number = _number(value)
    if number is None or number <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return number


def cluster_targets(levels: list[dict[str, Any]], entry: float, atr: float) -> list[dict[str, Any]]:
    """Cluster before distance filtering so a valid mean can retain near-boundary members."""
    entry, atr = _positive(entry, "entry price"), _positive(atr, "ATR risk")
    ordered = []
    for level in levels:
        price = _positive(level["price"], "level price")
        if level["method"] not in {"pivot", "fibonacci", "swing", "moving_average"}:
            raise ValueError("unknown resistance method")
        ordered.append({**level, "price": price})
    clusters: list[list[dict[str, Any]]] = []
    for level in sorted(ordered, key=lambda item: item["price"]):
        if clusters and at_least(
            clusters[-1][0]["price"] * 0.015, level["price"] - clusters[-1][0]["price"]
        ):
            clusters[-1].append(level)
        else:
            clusters.append([level])
    targets: list[dict[str, str | float | list[str] | bool]] = []
    for cluster in clusters:
        price = sum(item["price"] for item in cluster) / len(cluster)
        if not at_least(price - entry, atr) or not at_least(entry * 1.4, price):
            continue
        methods = sorted({item["method"] for item in cluster})
        targets.append(
            {
                "level": f"T{len(targets) + 1}",
                "price": price,
                "pct_from_price": (price - entry) / entry * 100,
                "confluence": "strong"
                if len(methods) >= 3
                else "moderate"
                if len(methods) == 2
                else "single_method",
                "methods": methods,
                "uses_unconfirmed_swing": any(
                    item.get("uses_unconfirmed_swing", False) for item in cluster
                ),
            }
        )
        if len(targets) == 3:
            break
    return targets


def calculate_stop(entry: float, atr: float, swing_low: float | None) -> dict[str, Any]:
    entry, atr = _positive(entry, "entry price"), _positive(atr, "ATR risk")
    price, method = entry - 2 * atr, "atr"
    if swing_low is not None:
        swing_low = _positive(swing_low, "swing price")
        if at_least(entry, swing_low) and at_least(3 * atr, entry - swing_low):
            price, method = swing_low - 0.5 * atr, "swing"
    price = min(price, entry - atr)
    if price <= 0 or price >= entry:
        raise ValueError("final stop price must be positive and below entry for valid risk")
    return {
        "price": price,
        "pct_below": (entry - price) / entry * 100,
        "method": method,
        "atr_multiple": (entry - price) / atr,
    }


def calculate_risk_reward(
    entry: float, stop: float, targets: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    entry, stop = _positive(entry, "entry price"), _positive(stop, "stop price")
    risk = entry - stop
    if risk <= 0:
        raise ValueError("stop must be below entry for positive risk")
    result = []
    for target in targets:
        price = _positive(target["price"], "target price")
        if price <= entry:
            raise ValueError("target price must exceed entry")
        ratio = (price - entry) / risk
        rating = next(
            (
                label
                for threshold, label in ((3, "excellent"), (2, "good"), (1.5, "acceptable"))
                if at_least(ratio, threshold)
            ),
            "poor",
        )
        result.append({"target": target["level"], "ratio": ratio, "rating": rating})
    return result


def score_profile(inputs: dict[str, float | None]) -> dict[str, Any]:
    """Missing signals earn zero; hard rejections override labels but preserve numeric evidence."""
    data = {key: _number(inputs.get(key)) for key in _SCORE_INPUTS}
    if data["close"] is not None and data["close"] <= 0:
        raise ValueError("close must be positive")
    if data["volume"] is not None and data["volume"] < 0:
        raise ValueError("volume must be nonnegative")
    if data["previous_volume_mean_20"] is not None and data["previous_volume_mean_20"] <= 0:
        data["previous_volume_mean_20"] = None

    def above(left: str, right: str | float) -> bool:
        a, b = data[left], data[right] if isinstance(right, str) else right
        return a is not None and b is not None and a > b + FLOAT_TOLERANCE

    trend = sum(
        points
        for left, right, points in (
            ("close", "ema_20", 5),
            ("close", "sma_50", 8),
            ("close", "sma_200", 10),
            ("sma_50", "sma_200", 7),
        )
        if above(left, right)
    )
    rsi = data["rsi_14"]
    rsi_points = (
        0
        if rsi is None
        else next(
            (
                points
                for threshold, points in ((80, 3), (70, 6), (60, 10), (50, 8), (40, 6), (25, 4))
                if at_least(rsi, threshold)
            ),
            1,
        )
    )
    momentum = (
        rsi_points
        + 8 * above("macd", "macd_signal")
        + 7 * above("macd_histogram", "previous_macd_histogram")
    )
    strength = 10 * above("adx_14", 25) + 10 * above("plus_di_14", "minus_di_14")
    volume = 0
    if data["volume"] is not None and data["previous_volume_mean_20"] is not None:
        ratio = data["volume"] / data["previous_volume_mean_20"]
        volume = next(
            (
                points
                for threshold, points in ((1.5, 15), (1, 10), (0.5, 5))
                if ratio > threshold + FLOAT_TOLERANCE
            ),
            0,
        )
    volatility = 0
    if data["atr_14"] is not None and data["close"] is not None:
        pct = data["atr_14"] / data["close"] * 100
        if at_least(pct, 1) and at_least(4, pct):
            volatility = 10
        elif at_least(pct, 0.5) and at_least(6, pct):
            volatility = 5
        else:
            volatility = 3 if pct < 0.5 else 2
    components = {
        "trend": trend,
        "momentum": momentum,
        "trend_strength": strength,
        "volume": volume,
        "volatility": volatility,
    }
    score = sum(components.values())
    reasons = []
    if (
        data["close"] is not None
        and data["sma_200"] is not None
        and data["close"] < 0.9 * data["sma_200"] - FLOAT_TOLERANCE
    ):
        reasons.append(
            f"Close {data['close']:g} is more than 10% below the "
            f"200-day average {data['sma_200']:g}."
        )
    if rsi is not None and rsi < 25 - FLOAT_TOLERANCE:
        reasons.append(f"RSI {rsi:g} is below 25.")
    if above("adx_14", 30) and above("minus_di_14", "plus_di_14"):
        reasons.append(
            f"Confirmed downtrend: ADX {data['adx_14']:g}, -DI {data['minus_di_14']:g} "
            f"exceeds +DI {data['plus_di_14']:g}."
        )
    if score < 40:
        reasons.append(f"Technical Score {score}/100 is below the 40-point research threshold.")
    label, token = next(
        (
            (label, token)
            for threshold, label, token in (
                (75, "Strong", "rise"),
                (55, "Moderate", "blue"),
                (40, "Cautious", "amber"),
            )
            if score >= threshold
        ),
        ("Avoid", "fall"),
    )
    if reasons:
        label, token = "Avoid", "fall"
    cautions = []
    if label == "Cautious":
        cautions.append("Technical profile is marginal. Targets are low-conviction.")
    if data["sma_200"] is None:
        cautions.append("insufficient history for 200-day average")
    return {
        "technical_score": {
            "title": "Technical Score",
            "value": score,
            "label": label,
            "token": token,
            "heuristic": True,
            "components": components,
            "missing_inputs": [key for key, value in data.items() if value is None],
        },
        "is_investable": not reasons,
        "rejection_reasons": reasons,
        "caution": " ".join(cautions) or None,
    }


def market_regime(bars: pd.DataFrame | None) -> dict[str, Any]:
    if bars is None:
        return {
            "state": "unavailable",
            "as_of": None,
            "warning": "Benchmark history unavailable; regime cannot be evaluated.",
        }
    frame = _bars(bars, cash_validation=False)
    as_of = frame["session"].iloc[-1].date().isoformat() if len(frame) else None
    if len(frame) < 252:
        return {
            "state": "unavailable",
            "as_of": as_of,
            "warning": "Insufficient benchmark history for the 252-session regime heuristic.",
        }
    close = float(frame["close"].iloc[-1])
    sma50, sma200 = (
        float(frame["close"].iloc[-50:].mean()),
        float(frame["close"].iloc[-200:].mean()),
    )
    high = float(frame["high"].iloc[-252:].max())
    if at_least(high * 0.8, close):
        state, warning = (
            "crisis",
            "Benchmark is at least 20% below its 252-session high; crisis heuristic.",
        )
    elif close < sma200 - FLOAT_TOLERANCE:
        state, warning = "bearish", "Benchmark is below its 200-day average; bearish heuristic."
    else:
        state = (
            "bullish"
            if close > sma50 + FLOAT_TOLERANCE and sma50 > sma200 + FLOAT_TOLERANCE
            else "neutral"
        )
        warning = None
    return {"state": state, "as_of": as_of, "warning": warning}


class _Swing(TypedDict):
    index: int
    price: float
    uses_unconfirmed_swing: NotRequired[bool]


def _swings(frame: pd.DataFrame, column: str, width: int = 2) -> list[_Swing]:
    """Recent right-edge extrema are unconfirmed; equal flat windows produce no swing."""
    values = frame[column].to_numpy(dtype=float)
    swings: list[_Swing] = []
    for index in range(width, len(values)):
        window = values[index - width : min(len(values), index + width + 1)]
        extreme = window.max() if column == "high" else window.min()
        if values[index] == extreme and window.max() > window.min():
            swings.append(
                {
                    "index": index,
                    "price": float(values[index]),
                    "uses_unconfirmed_swing": index + width >= len(values),
                }
            )
    return swings


def swing_resistance_levels(swings: list[_Swing], entry: float) -> list[dict]:
    """Extract density peaks from actual swings before mixing resistance methods."""
    entry = _positive(entry, "entry price")
    events: list[_Swing] = []
    for swing in sorted(swings, key=lambda item: item["index"]):
        price = _positive(swing["price"], "swing price")
        if price <= entry:
            continue
        event: _Swing = {**swing, "price": price}
        if events and event["index"] == events[-1]["index"] + 1 and price == events[-1]["price"]:
            events[-1]["index"] = event["index"]
            events[-1]["uses_unconfirmed_swing"] = events[-1].get(
                "uses_unconfirmed_swing", False
            ) or event.get("uses_unconfirmed_swing", False)
        else:
            events.append(event)
    if not events:
        return []
    width = entry * 0.015
    origin = math.floor(min(event["price"] for event in events) / width) * width
    # Sparse histogram retains contributors so representatives never invent prices.
    histogram: dict[int, list[_Swing]] = {}
    for event in events:
        index = math.floor((event["price"] - origin) / width)
        histogram.setdefault(index, []).append(event)
    plateaus: list[list[int]] = []
    for index in sorted(histogram):
        if (
            plateaus
            and index == plateaus[-1][-1] + 1
            and len(histogram[index]) == len(histogram[plateaus[-1][-1]])
        ):
            plateaus[-1].append(index)
        else:
            plateaus.append([index])
    levels = []
    for plateau in plateaus:
        height = len(histogram[plateau[0]])
        if height <= len(histogram.get(plateau[0] - 1, [])) or height <= len(
            histogram.get(plateau[-1] + 1, [])
        ):
            continue
        contributors = [event for index in plateau for event in histogram[index]]
        levels.append(
            {
                "price": sum(event["price"] for event in contributors) / len(contributors),
                "method": "swing",
                "uses_unconfirmed_swing": any(
                    event.get("uses_unconfirmed_swing", False) for event in contributors
                ),
            }
        )
    return levels


def analyze_technical(
    bars: pd.DataFrame,
    *,
    as_of: datetime | None = None,
    benchmark_bars: pd.DataFrame | None = None,
    catalog_cash: bool = False,
) -> dict[str, Any]:
    """Centered swings may be unconfirmed; never use them in prediction features or backtests."""
    now = as_ist(as_of if as_of is not None else datetime.now(IST))
    frame = _bars(bars, cash_validation=not catalog_cash)
    frame = frame[frame["session"].dt.date < now.date()].reset_index(drop=True)
    if frame.empty:
        raise ValueError("No completed daily bars before the IST as_of date")
    arrays = _indicator_arrays(frame)
    result = _series(frame, arrays)
    inputs = {name: _number(values[-1]) for name, values in arrays.items()}
    price = float(frame["close"].iloc[-1])
    inputs.update(
        close=price,
        volume=float(frame["volume"].iloc[-1]),
        previous_macd_histogram=_number(arrays["macd_histogram"][-2]) if len(frame) > 1 else None,
        previous_volume_mean_20=float(frame["volume"].iloc[-21:-1].mean())
        if len(frame) >= 21
        else None,
    )
    result.update(score_profile(inputs))
    session = frame["session"].iloc[-1].date()
    data_as_of = datetime.combine(session, time(15, 30), IST)
    previous_close = float(frame["close"].iloc[-2]) if len(frame) > 1 else None
    change_note = {
        "reason": "reference_calendar_unavailable",
        "calendar_verified": False,
        "comparison": "observed_closes",
    }
    if benchmark_bars is None:
        regime = {
            "state": "unavailable",
            "as_of": None,
            "warning": "Benchmark history unavailable; regime cannot be evaluated.",
        }
    else:
        benchmark = _bars(benchmark_bars, cash_validation=False)
        benchmark = benchmark[
            (benchmark["session"].dt.date < now.date()) & (benchmark["session"].dt.date <= session)
        ]
        regime = market_regime(benchmark)
        previous_close = None
        # Observed benchmark sessions are a reference, not a certified calendar.
        change_note = {
            "reason": "missing_previous_reference_session",
            "calendar_verified": False,
            "missing_date": None,
        }
        if benchmark.empty or benchmark["session"].iloc[-1].date() != session:
            change_note.update(
                reason="missing_current_reference_session", missing_date=session.isoformat()
            )
        elif len(benchmark) > 1:
            previous_session = benchmark["session"].iloc[-2]
            previous = frame.loc[frame["session"] == previous_session, "close"]
            if previous.empty:
                change_note["missing_date"] = previous_session.date().isoformat()
            elif frame["session"].iloc[-2] != previous_session:
                change_note["missing_date"] = frame["session"].iloc[-2].date().isoformat()
            else:
                previous_close = float(previous.iloc[0])
                change_note = {
                    "reason": "previous_reference_session",
                    "calendar_verified": False,
                    "reference_date": previous_session.date().isoformat(),
                }
    result.update(
        symbol=str(frame["symbol"].iloc[-1]),
        price=price,
        change_pct=(price / previous_close - 1) * 100 if previous_close is not None else None,
        change_note=change_note,
        analysis_session=session.isoformat(),
        data_as_of=data_as_of.isoformat(),
        regime=regime,
        patterns=[],
        disclaimer=DISCLAIMER,
        targets=None,
        stop_loss=None,
        risk_reward=None,
    )
    result["bars"] = [
        {
            "time": int(row.session.replace(tzinfo=UTC).timestamp()),
            **{
                name: float(getattr(row, name))
                for name in ("open", "high", "low", "close", "volume")
            },
        }
        for row in frame.itertuples()
    ]
    # Exclude the request's in-progress week, not the last observed bar's week.
    week = _pivot_week(frame, now)
    result["projection_notes"] = {
        "weekly_pivots": {
            "selection": "prior_calendar_week_relative_to_request_as_of",
            "calendar_verified": False,
            "observed_start": week["session"].iloc[0].date().isoformat() if len(week) else None,
            "observed_end": week["session"].iloc[-1].date().isoformat() if len(week) else None,
            "observed_sessions": len(week),
        },
        "swings": (
            "Centered two-bar-side extrema; right-edge swings are unconfirmed and may change."
        ),
    }
    atr = inputs["atr_14"]
    if atr is None or atr <= 0:
        result["is_investable"] = False
        result["rejection_reasons"].append(
            "ATR risk is unavailable or nonpositive; no valid stop can be calculated."
        )
    if not result["is_investable"] or atr is None:
        result["technical_score"].update(label="Avoid", token="fall")
        return result
    highs, lows = _swings(frame, "high"), _swings(frame, "low")
    levels = swing_resistance_levels(highs, price)
    pivots = _pivots(week)
    if pivots:
        levels.extend(
            {"price": pivots[key], "method": "pivot", "uses_unconfirmed_swing": False}
            for key in ("R1", "R2", "R3")
            if pivots[key] > price
        )
    if highs:
        b = highs[-1]
        preceding = [swing for swing in lows if swing["index"] < b["index"]]
        following = [swing for swing in lows if swing["index"] > b["index"]]
        if preceding and following:
            a, c = preceding[-1], following[-1]
            unconfirmed = any(swing["uses_unconfirmed_swing"] for swing in (a, b, c))
            levels.extend(
                {"price": target, "method": "fibonacci", "uses_unconfirmed_swing": unconfirmed}
                for target in fibonacci_extensions(a["price"], b["price"], c["price"])
            )
    levels.extend(
        {"price": average, "method": "moving_average", "uses_unconfirmed_swing": False}
        for average in (inputs["sma_50"], inputs["sma_200"])
        if average is not None and average > price
    )
    try:
        stop = calculate_stop(price, atr, lows[-1]["price"] if lows else None)
    except ValueError as error:
        result["is_investable"] = False
        result["technical_score"].update(label="Avoid", token="fall")
        result["rejection_reasons"].append(str(error))
        return result
    targets = cluster_targets(levels, price, atr)
    result.update(
        targets=targets,
        stop_loss=stop,
        risk_reward=calculate_risk_reward(price, stop["price"], targets),
    )
    return result
