from __future__ import annotations

import math
from datetime import date

import pytest
from alphasentry import options

EXPIRY = date(2026, 12, 31)


def leg(
    strike: float,
    side: int,
    premium: float,
    option_type: str = "CE",
    underlying: str = "NSE:ALPHA",
    expiry: date = EXPIRY,
    lot_size: int = 25,
    lots: int = 1,
) -> options.OptionLeg:
    return options.OptionLeg(
        underlying=underlying,
        expiry=expiry,
        option_type=option_type,
        strike=strike,
        side=side,
        lot_size=lot_size,
        lots=lots,
        entry_premium=premium,
    )


def test_put_call_parity() -> None:
    spot = 100.0
    strike = 105.0
    years = 0.5
    rate = 0.06
    call = options.price_european(spot, strike, years, 0.25, "CE", rate)
    put = options.price_european(spot, strike, years, 0.25, "PE", rate)

    assert call.premium - put.premium == pytest.approx(
        spot - strike * math.exp(-rate * years), abs=1e-10
    )


def test_expiry_price_is_intrinsic() -> None:
    call = options.price_european(110.0, 100.0, 0.0, 0.2, "CE")
    put = options.price_european(90.0, 100.0, 0.0, 0.2, "PE")

    assert call.premium == pytest.approx(10.0)
    assert put.premium == pytest.approx(10.0)
    assert call.gamma == put.gamma == 0.0
    assert call.theta_per_day == put.theta_per_day == 0.0
    assert call.vega_per_vol_point == put.vega_per_vol_point == 0.0


def test_greek_signs_and_units() -> None:
    call = options.price_european(100.0, 100.0, 30 / 365, 0.2, "CE")
    put = options.price_european(100.0, 100.0, 30 / 365, 0.2, "PE")

    assert 0.0 < call.delta < 1.0
    assert -1.0 < put.delta < 0.0
    assert call.gamma > 0.0
    assert put.gamma == pytest.approx(call.gamma)
    assert call.theta_per_day < 0.0
    assert call.vega_per_vol_point > 0.0
    assert call.vega_per_vol_point < 1.0


@pytest.mark.parametrize(
    "arguments",
    [
        (0.0, 100.0, 1.0, 0.2, "CE"),
        (100.0, -1.0, 1.0, 0.2, "CE"),
        (100.0, 100.0, -0.1, 0.2, "CE"),
        (100.0, 100.0, 1.0, 0.0, "CE"),
        (100.0, 100.0, 1.0, 0.2, "CALL"),
    ],
)
def test_rejects_invalid_pricing_inputs(arguments: tuple[object, ...]) -> None:
    with pytest.raises(ValueError):
        options.price_european(*arguments)


def test_expiry_payoff_scales_lots_and_lot_size() -> None:
    call = leg(100.0, 1, 4.0, lot_size=25, lots=2)

    assert options.expiry_payoff([call], 110.0) == pytest.approx(300.0)


def test_rejects_mixed_underlyings() -> None:
    legs = [leg(100.0, 1, 10.0), leg(110.0, -1, 4.0, underlying="NSE:BETA")]

    with pytest.raises(ValueError, match="underlying"):
        options.strategy_bounds(legs)


def test_rejects_mixed_expiries() -> None:
    legs = [
        leg(100.0, 1, 10.0),
        leg(110.0, -1, 4.0, expiry=date(2027, 1, 31)),
    ]

    with pytest.raises(ValueError, match="expiry"):
        options.strategy_bounds(legs)


def test_bull_call_spread_bounds_and_breakeven() -> None:
    legs = [leg(100.0, 1, 10.0), leg(110.0, -1, 4.0)]

    bounds = options.strategy_bounds(legs)

    assert bounds.net_debit == pytest.approx(150.0)
    assert bounds.maximum_loss == pytest.approx(150.0)
    assert bounds.maximum_profit == pytest.approx(100.0)
    assert bounds.breakevens == pytest.approx((106.0,))


def test_naked_short_call_has_unbounded_loss() -> None:
    bounds = options.strategy_bounds([leg(100.0, -1, 4.0)])

    assert bounds.maximum_loss is None
    assert bounds.maximum_profit == pytest.approx(100.0)
    assert bounds.breakevens == pytest.approx((104.0,))
