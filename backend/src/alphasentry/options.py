"""Deterministic European option valuation and expiry risk.

Assumptions: European exercise, no dividends, supplied volatility/rate, and no
costs beyond each leg's entry premium. Theta is per calendar day; vega is per
one volatility percentage point.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

OptionType = Literal["CE", "PE"]


@dataclass(frozen=True)
class OptionValuation:
    premium: float
    delta: float
    gamma: float
    theta_per_day: float
    vega_per_vol_point: float


@dataclass(frozen=True)
class OptionLeg:
    underlying: str
    expiry: date
    option_type: OptionType
    strike: float
    side: Literal[-1, 1]
    lot_size: int
    lots: int
    entry_premium: float

    def __post_init__(self) -> None:
        if not isinstance(self.underlying, str) or not self.underlying.strip():
            raise ValueError("underlying must not be empty")
        if not isinstance(self.expiry, date):
            raise ValueError("expiry must be a date")
        if self.option_type not in ("CE", "PE"):
            raise ValueError("option_type must be CE or PE")
        if not math.isfinite(self.strike) or self.strike <= 0:
            raise ValueError("strike must be finite and positive")
        if type(self.side) is not int or self.side not in (-1, 1):
            raise ValueError("side must be -1 or 1")
        if type(self.lot_size) is not int or self.lot_size <= 0:
            raise ValueError("lot_size must be a positive integer")
        if type(self.lots) is not int or self.lots <= 0:
            raise ValueError("lots must be a positive integer")
        if not math.isfinite(self.entry_premium) or self.entry_premium < 0:
            raise ValueError("entry_premium must be finite and nonnegative")


@dataclass(frozen=True)
class StrategyBounds:
    net_debit: float
    maximum_loss: float | None
    maximum_profit: float | None
    breakevens: tuple[float, ...]


def price_european(
    spot: float,
    strike: float,
    years: float,
    volatility: float,
    option_type: OptionType,
    rate: float = 0.06,
) -> OptionValuation:
    """Price a no-dividend European option with Black-Scholes."""
    if not all(math.isfinite(value) for value in (spot, strike, years, volatility, rate)):
        raise ValueError("pricing inputs must be finite")
    if spot <= 0 or strike <= 0:
        raise ValueError("spot and strike must be positive")
    if years < 0:
        raise ValueError("years must be nonnegative")
    if volatility <= 0:
        raise ValueError("volatility must be positive")
    if option_type not in ("CE", "PE"):
        raise ValueError("option_type must be CE or PE")

    if years == 0:
        call = option_type == "CE"
        intrinsic = max(0.0, spot - strike if call else strike - spot)
        delta = (1.0 if spot > strike else 0.0) if call else (-1.0 if spot < strike else 0.0)
        return OptionValuation(intrinsic, delta, 0.0, 0.0, 0.0)

    root_time = math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate + volatility * volatility / 2) * years) / (
        volatility * root_time
    )
    d2 = d1 - volatility * root_time
    discount = math.exp(-rate * years)
    density = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
    call = option_type == "CE"

    if call:
        premium = spot * _normal_cdf(d1) - strike * discount * _normal_cdf(d2)
        delta = _normal_cdf(d1)
        annual_theta = -spot * density * volatility / (
            2 * root_time
        ) - rate * strike * discount * _normal_cdf(d2)
    else:
        premium = strike * discount * _normal_cdf(-d2) - spot * _normal_cdf(-d1)
        delta = _normal_cdf(d1) - 1
        annual_theta = -spot * density * volatility / (
            2 * root_time
        ) + rate * strike * discount * _normal_cdf(-d2)

    return OptionValuation(
        premium=max(0.0, premium),
        delta=delta,
        gamma=density / (spot * volatility * root_time),
        theta_per_day=annual_theta / 365,
        vega_per_vol_point=spot * density * root_time / 100,
    )


def expiry_payoff(legs: Sequence[OptionLeg], underlying_price: float) -> float:
    """Return strategy profit at expiry, including entry premiums but no costs."""
    if not math.isfinite(underlying_price) or underlying_price < 0:
        raise ValueError("underlying_price must be finite and nonnegative")
    _validate_strategy(legs)
    total = 0.0
    for leg in legs:
        intrinsic = max(
            0.0,
            underlying_price - leg.strike
            if leg.option_type == "CE"
            else leg.strike - underlying_price,
        )
        total += leg.side * leg.lot_size * leg.lots * (intrinsic - leg.entry_premium)
    return total


def strategy_bounds(legs: Sequence[OptionLeg]) -> StrategyBounds:
    """Return exact piecewise-linear expiry bounds for one underlying/expiry."""
    _validate_strategy(legs)
    if not legs:
        return StrategyBounds(0.0, 0.0, 0.0, ())

    points = sorted({0.0, *(leg.strike for leg in legs)})
    values = [expiry_payoff(legs, point) for point in points]
    tail_slope = sum(leg.side * leg.lot_size * leg.lots for leg in legs if leg.option_type == "CE")
    net_debit = sum(leg.side * leg.lot_size * leg.lots * leg.entry_premium for leg in legs)
    breakevens: list[float] = []
    tolerance = 1e-10

    for index in range(len(points) - 1):
        left, right = points[index], points[index + 1]
        left_value, right_value = values[index], values[index + 1]
        if abs(left_value) <= tolerance:
            breakevens.append(left)
        if left_value * right_value < 0:
            breakevens.append(left - left_value * (right - left) / (right_value - left_value))

    last_point, last_value = points[-1], values[-1]
    if abs(last_value) <= tolerance:
        breakevens.append(last_point)
    elif tail_slope:
        tail_root = last_point - last_value / tail_slope
        if tail_root > last_point:
            breakevens.append(tail_root)

    unique_breakevens: list[float] = []
    for value in sorted(breakevens):
        if not unique_breakevens or not math.isclose(
            value, unique_breakevens[-1], abs_tol=tolerance
        ):
            unique_breakevens.append(value)

    return StrategyBounds(
        net_debit=net_debit,
        maximum_loss=None if tail_slope < 0 else max(0.0, -min(values)),
        maximum_profit=None if tail_slope > 0 else max(0.0, max(values)),
        breakevens=tuple(unique_breakevens),
    )


def _normal_cdf(value: float) -> float:
    return 0.5 * (1 + math.erf(value / math.sqrt(2)))


def _validate_strategy(legs: Sequence[OptionLeg]) -> None:
    if any(not isinstance(leg, OptionLeg) for leg in legs):
        raise ValueError("strategy legs must be OptionLeg values")
    if not legs:
        return
    if len({leg.underlying for leg in legs}) != 1:
        raise ValueError("strategy legs must share one underlying")
    if len({leg.expiry for leg in legs}) != 1:
        raise ValueError("strategy legs must share one expiry")
