"""Risk levels are frozen scenarios, not target-hit predictions."""

import numpy as np
import pandas as pd
import pytest


def bars():
    return pd.DataFrame(
        {
            "symbol": "NSE:ALPHA",
            "session": pd.bdate_range("2026-01-01", periods=30),
            "open": 100.0,
            "high": 102.0,
            "low": 98.0,
            "close": 100.0,
            "volume": 1000.0,
        }
    )


@pytest.mark.parametrize(
    "horizon,stop,targets",
    [(1, 94, [106, 112, 118]), (5, 92, [108, 116, 124]), (21, 88, [112, 124, 136])],
)
def test_risk_levels_use_closed_true_range_and_explicit_reward_scenarios(horizon, stop, targets):
    from alphasentry.risk import build_risk_plan

    plan = build_risk_plan(bars(), horizon_sessions=horizon, cost_bps=20, kind="cash")
    assert plan["entry"] == 100
    assert plan["atr"] == 4
    assert plan["stop_loss"] == stop
    assert plan["targets"] == targets
    assert plan["estimated_cost_per_unit"] == pytest.approx(0.2)
    assert plan["support"] == 98 and plan["resistance"] == 102
    assert plan["targets_are_scenarios"] is True
    assert plan["entry_is_reference"] is True


def test_risk_plan_is_causal_to_requested_cutoff():
    from alphasentry.risk import build_risk_plan

    frame = bars()
    cutoff = frame.iloc[-2].session.date().isoformat()
    original = build_risk_plan(frame, as_of=cutoff, horizon_sessions=1, cost_bps=20, kind="cash")
    frame.loc[frame.index[-1], ["open", "high", "low", "close"]] = [200, 300, 100, 250]
    assert (
        build_risk_plan(frame, as_of=cutoff, horizon_sessions=1, cost_bps=20, kind="cash")
        == original
    )
    assert original["as_of"] == cutoff


def test_flat_or_short_windows_do_not_create_executable_risk_levels():
    from alphasentry.risk import build_risk_plan

    frame = bars()
    frame[["open", "high", "low", "close"]] = 100
    assert build_risk_plan(frame, horizon_sessions=1, cost_bps=20, kind="cash") is None
    assert build_risk_plan(bars().iloc[:10], horizon_sessions=1, cost_bps=20, kind="cash") is None


def test_hypothetical_size_includes_cost_and_respects_integer_affordability():
    from alphasentry.risk import build_risk_plan, estimate_size

    plan = build_risk_plan(bars(), horizon_sessions=1, cost_bps=20, kind="cash")
    size = estimate_size(plan, capital=1000, risk_percent=1)
    assert size["quantity"] == 1
    assert size["risk_budget"] == 10
    assert size["modeled_loss"] == pytest.approx(6.2)
    assert estimate_size(plan, capital=100, risk_percent=1)["quantity"] == 0
    tight = {**plan, "risk_per_unit": 0.1}
    assert estimate_size(tight, capital=1000, risk_percent=5)["quantity"] == 9


@pytest.mark.parametrize("capital,risk", [(0, 1), (np.nan, 1), (1000, 0), (1000, 6)])
def test_size_rejects_invalid_example_budget(capital, risk):
    from alphasentry.risk import estimate_size

    with pytest.raises(ValueError):
        estimate_size(
            {"entry": 100, "risk_per_unit": 6, "estimated_cost_per_unit": 0.2, "kind": "cash"},
            capital=capital,
            risk_percent=risk,
        )


def test_example_capital_reserves_declared_round_trip_costs():
    from alphasentry.risk import estimate_size

    size = estimate_size(
        {"entry": 100, "risk_per_unit": 0.1, "estimated_cost_per_unit": 0.2, "kind": "cash"},
        capital=1000,
        risk_percent=5,
    )
    assert size["quantity"] * 100 + size["quantity"] * 0.2 <= 1000
