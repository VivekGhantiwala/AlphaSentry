"""Causal hypothetical risk levels; no executable quotes, accounts or orders."""

from __future__ import annotations

import math

import pandas as pd

from alphasentry.data import validate_daily_bars
from alphasentry.features import build_features

ATR_MULTIPLIERS = {1: 1.5, 5: 2.0, 21: 3.0}


def build_risk_plan(
    bars: pd.DataFrame,
    *,
    horizon_sessions: int,
    cost_bps: float,
    kind: str,
    as_of: str | None = None,
) -> dict | None:
    if type(horizon_sessions) is not int or horizon_sessions not in ATR_MULTIPLIERS:
        raise ValueError("Supported horizons are 1, 5 and 21 reference sessions.")
    if kind not in ("cash", "future", "option") or not math.isfinite(cost_bps) or cost_bps < 0:
        raise ValueError("Invalid risk-plan asset or research costs.")
    frame = validate_daily_bars(
        bars, zero_price_symbols=set(bars.symbol) if kind == "option" else None
    )
    if as_of is not None:
        frame = frame.loc[frame.session.le(pd.Timestamp(as_of))]
    if frame.symbol.nunique() != 1 or len(frame) < 21:
        return None
    if not frame[["open", "high", "low", "close"]].gt(0).all().all():
        return None
    feature = build_features(frame).iloc[-1]
    last = frame.iloc[-1]
    entry = float(last.close)
    atr = float(feature.atr_14_ratio * entry)
    risk = ATR_MULTIPLIERS[horizon_sessions] * atr
    if not math.isfinite(risk) or risk <= 0 or entry - risk <= 0:
        return None
    previous = frame.iloc[-2]
    span = float(last.high - last.low)
    candles = []
    if span == 0:
        candles.append("Flat range")
    else:
        if abs(last.close - last.open) / span <= 0.1:
            candles.append("Small body / indecision")
        if (last.high - max(last.open, last.close)) / span >= 0.6:
            candles.append("Long upper wick")
        if (min(last.open, last.close) - last.low) / span >= 0.6:
            candles.append("Long lower wick")
        if (last.close - last.low) / span >= 0.8:
            candles.append("Close near session high")
    if (
        last.close > last.open
        and previous.close < previous.open
        and last.open <= previous.close
        and last.close >= previous.open
    ):
        candles.append("Bullish engulfing body")
    if (
        last.close < last.open
        and previous.close > previous.open
        and last.open >= previous.close
        and last.close <= previous.open
    ):
        candles.append("Bearish engulfing body")
    if last.high <= previous.high and last.low >= previous.low:
        candles.append("Inside prior range")
    past = frame.iloc[:-1].tail(20)
    support = float(past.low.min())
    resistance = float(past.high.max())
    volume = float(feature.volume_ratio_20) if pd.notna(feature.volume_ratio_20) else None
    flags = [
        "Reference close is not an entry fill; recheck the actual opening quote.",
        "A stop trigger does not guarantee its fill price; gaps can exceed modeled loss.",
        "Targets are reward/risk scenarios, not forecast prices or tested hit probabilities.",
    ]
    if resistance < entry + risk:
        flags.append("Prior resistance is before Target 1; upside may be constrained.")
    if volume is not None and volume < 0.5:
        flags.append("Last-session volume is below half its prior average.")
    average = float(frame.close.tail(20).mean())
    return {
        "kind": kind,
        "as_of": last.session.date().isoformat(),
        "horizon_sessions": horizon_sessions,
        "entry": entry,
        "entry_is_reference": True,
        "stop_loss": entry - risk,
        "targets": [entry + risk * r for r in (1, 2, 3)],
        "targets_are_scenarios": True,
        "atr": atr,
        "atr_multiplier": ATR_MULTIPLIERS[horizon_sessions],
        "method": "14-session mean true range; explicit heuristic, not Wilder smoothing",
        "risk_per_unit": risk,
        "estimated_cost_per_unit": entry * cost_bps / 10000,
        "support": support,
        "resistance": resistance,
        "volume_ratio": volume,
        "gap_return": float(last.open / previous.close - 1),
        "previous_return": float(last.close / previous.close - 1),
        "trend_20": "Above average"
        if entry > average
        else "Below average"
        if entry < average
        else "At average",
        "candles": candles,
        "warnings": flags,
    }


def estimate_size(plan: dict, *, capital: float, risk_percent: float) -> dict:
    if (
        any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
            for x in (capital, risk_percent)
        )
        or capital <= 0
        or not 0 < risk_percent <= 5
    ):
        raise ValueError(
            "Use positive example capital and a risk percentage above 0 and at most 5."
        )
    if plan.get("kind") != "cash":
        raise ValueError(
            "Derivative sizing needs actual contract and margin/risk policy; "
            "no cash-share substitute."
        )
    entry = plan["entry"]
    unit_risk = plan["risk_per_unit"] + plan["estimated_cost_per_unit"]
    if not math.isfinite(entry) or not math.isfinite(unit_risk) or min(entry, unit_risk) <= 0:
        raise ValueError("A valid stored risk plan is required.")
    budget = capital * risk_percent / 100
    quantity = min(
        math.floor(budget / unit_risk),
        math.floor(capital / (entry + plan["estimated_cost_per_unit"])),
    )
    return {
        "quantity": quantity,
        "risk_budget": budget,
        "modeled_loss": quantity * unit_risk,
        "reference_notional": quantity * entry,
        "estimated_total_cost": quantity * plan["estimated_cost_per_unit"],
        "capital": capital,
        "risk_percent": risk_percent,
        "warning": (
            "Hypothetical integer cash shares only. Fees are assumptions; "
            "gaps can exceed this modeled loss."
        ),
    }
