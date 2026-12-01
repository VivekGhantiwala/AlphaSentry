"""Phase 1 RED contracts; fixtures are SYNTHETIC, never market evidence.

Proposed pure interfaces are pinned here before production implementation.
Bars use the existing strict symbol/session/open/high/low/close/volume frame,
with date-only sessions; as_of is an aware datetime. Series use UTC-midnight
Unix seconds (the existing chart convention), aligned one-for-one with bars.
calculate_indicators returns {indicators, indicator_notes}; missing values are
None. SMA-seeded EMA20/MACD, Wilder RSI/DI/ADX, population Bollinger sigma,
zero-seeded OBV and 14-transition MFI are deliberate numerical conventions.
ATR14/ATR22 use descriptive Wilder smoothing (first TR = high-low);
SuperTrend uses Wilder ATR10, initialized bullish at its first valid bar.
SAR starts at the second bar, clamps to the prior two extremes before reversal.
TA-Lib is disabled: never install/import/execute it; parity is explicitly skipped.
"""

import builtins
import importlib
import json
import math
from datetime import UTC, datetime

import pandas as pd
import pytest
from _text_checks import has_emoji

pytestmark = pytest.mark.strict_offline


SERIES = (
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_histogram",
    "adx_14",
    "plus_di_14",
    "minus_di_14",
    "ema_20",
    "sma_50",
    "sma_200",
    "bb_upper",
    "bb_middle",
    "bb_lower",
    "atr_14",
    "obv",
    "mfi_14",
    "supertrend",
    "supertrend_direction",
    "psar",
    "chandelier_exit",
)
DISCLAIMER = (
    "Technical projections based on historical price patterns. Not investment\n"
    "advice, not a validated model. Past patterns do not guarantee future results.\n"
    "Not affiliated with any broker or exchange."
)
AS_OF = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def forbid_talib(monkeypatch):
    original_import = builtins.__import__
    original_import_module = importlib.import_module

    def guarded_import_module(name, *args, **kwargs):
        if name.split(".")[0].lower() == "talib":
            pytest.fail("TA-Lib is disabled by the compatibility decision", pytrace=False)
        return original_import_module(name, *args, **kwargs)

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0].lower() == "talib":
            pytest.fail("TA-Lib is disabled by the compatibility decision", pytrace=False)
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(importlib, "import_module", guarded_import_module)


def engine(name):
    """Load inside tests so absent functionality yields RED, not collection errors."""
    try:
        module = importlib.import_module("alphasentry.technical")
    except ModuleNotFoundError as error:
        if error.name in {"alphasentry.technical", "alphasentry.intelligence_contracts"}:
            pytest.fail(f"Missing Phase 1 implementation: {error.name}.{name}", pytrace=False)
        raise
    function = getattr(module, name, None)
    if not callable(function):
        pytest.fail(f"Missing Phase 1 implementation: alphasentry.technical.{name}", pytrace=False)
    return function


def bars(closes, *, volumes=None, width=1.0, sessions=None, symbol="NSE:SYNTH"):
    """Labeled synthetic OHLCV; no provider, file or private-state dependency."""
    closes = list(closes)
    return pd.DataFrame(
        {
            "symbol": [symbol] * len(closes),
            "session": list(sessions)
            if sessions is not None
            else pd.bdate_range("2024-01-01", periods=len(closes)),
            "open": closes,
            "high": [value + width for value in closes],
            "low": [value - width for value in closes],
            "close": closes,
            "volume": list(volumes) if volumes is not None else [1000.0] * len(closes),
        }
    )


def values(result, name):
    return [point["value"] for point in result["indicators"][name]]


def profile(**overrides):
    """All five independently hand-scored components sum to 100 by default."""
    inputs = {
        "close": 100.0,
        "ema_20": 90.0,
        "sma_50": 80.0,
        "sma_200": 70.0,
        "rsi_14": 62.0,
        "macd": 1.0,
        "macd_signal": 0.5,
        "macd_histogram": 0.5,
        "previous_macd_histogram": 0.4,
        "adx_14": 28.0,
        "plus_di_14": 30.0,
        "minus_di_14": 10.0,
        "volume": 200.0,
        "previous_volume_mean_20": 100.0,
        "atr_14": 2.0,
    }
    inputs.update(overrides)
    return inputs


def assert_json_safe(value):
    """Reject nonfinite numbers AND emoji in every nested string/key."""
    json.dumps(value, allow_nan=False)
    if isinstance(value, dict):
        for key, item in value.items():
            assert not has_emoji(str(key))
            assert_json_safe(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            assert_json_safe(item)
    elif isinstance(value, str):
        assert not has_emoji(value)
    elif isinstance(value, (float, int)):
        assert math.isfinite(value)


def test_emoji_guard_sanity_cannot_pass_vacuously():
    for text in ("\U0001f4c8", "⚠️", "✅"):
        assert has_emoji(text)
    for text in ("₹", "→", "\u00d7"):
        assert not has_emoji(text)


def test_all_series_preserve_alignment_null_warmups_and_missing_notes():
    result = engine("calculate_indicators")(bars([100.0] * 100))
    assert set(result["indicators"]) == set(SERIES)
    for name in SERIES:
        points = result["indicators"][name]
        assert len(points) == 100
        assert points[0]["time"] == 1704067200
        assert points[1]["time"] == 1704153600
    assert values(result, "sma_200") == [None] * 100
    assert result["indicator_notes"]["sma_200"] == {"value": None, "reason": "insufficient_data"}
    assert_json_safe(result)


def test_rsi_wilder_seed_and_two_nontrivial_recurrences():
    # Seven +2 and seven -1 deltas: gain=1, loss=1/2, RSI=200/3.
    closes = [100, 102, 101, 103, 102, 104, 103, 105, 104, 106, 105, 107, 106, 108, 107, 104, 108]
    rsi = values(engine("calculate_indicators")(bars(closes)), "rsi_14")
    assert rsi[:14] == [None] * 14
    assert rsi[14:] == pytest.approx([200 / 3, 520 / 9, 45000 / 697])


def test_sma_seeded_ema_and_population_bollinger_not_sample_sigma():
    result = engine("calculate_indicators")(bars([100] * 19 + [120, 80, 110]))
    assert values(result, "ema_20")[:19] == [None] * 19
    assert values(result, "ema_20")[19:] == pytest.approx([101, 99, 2101 / 21])
    assert values(result, "bb_middle")[19:21] == pytest.approx([101, 100])
    assert values(result, "bb_upper")[19:21] == pytest.approx(
        [109.71779788708135, 112.64911064067351]
    )
    assert values(result, "bb_lower")[19:21] == pytest.approx(
        [92.28220211291865, 87.35088935932649]
    )
    assert values(result, "bb_upper")[:19] == [None] * 19


def test_sma_50_and_200_have_exact_distinct_warmups():
    result = engine("calculate_indicators")(bars([100] * 199 + [120, 80]))
    assert values(result, "sma_50")[:49] == [None] * 49
    assert values(result, "sma_50")[49] == 100
    assert values(result, "sma_50")[199:] == pytest.approx([100.4, 100])
    assert values(result, "sma_200")[:199] == [None] * 199
    assert values(result, "sma_200")[199:] == pytest.approx([100.1, 100])


def test_macd_independent_ema_seeds_and_nine_line_signal_seed():
    result = engine("calculate_indicators")(bars([100] * 32 + [113, 87, 100]))
    line = values(result, "macd")
    signal = values(result, "macd_signal")
    histogram = values(result, "macd_histogram")
    assert line[:25] == [None] * 25
    assert line[25:32] == pytest.approx([0] * 7)
    assert line[32:34] == pytest.approx([28 / 27, -2240 / 9477])
    assert signal[:33] == [None] * 33
    assert signal[33] == pytest.approx(7588 / 85293)
    assert histogram[:33] == [None] * 33
    assert histogram[33] == pytest.approx(-27748 / 85293)
    # Next fast=100-44/169, slow=100-1300/19683; signal alpha=1/5.
    assert line[34] == pytest.approx(-44 / 169 + 1300 / 19683)
    assert signal[34] == pytest.approx(4 * 7588 / (5 * 85293) + (-44 / 169 + 1300 / 19683) / 5)


def test_atr_wilder_recurrence_and_chandelier_use_the_same_22_period():
    result = engine("calculate_indicators")(bars([100] * 21 + [110, 100]))
    atr = values(result, "atr_14")
    exit_line = values(result, "chandelier_exit")
    assert atr[:13] == [None] * 13
    assert atr[13:21] == pytest.approx([2] * 8)
    assert atr[21:] == pytest.approx([37 / 14, 635 / 196])
    assert exit_line[:21] == [None] * 21
    assert exit_line[21:] == pytest.approx([2283 / 22, 49659 / 484])


def test_wilder_di_adx_double_warmup_and_reversal_recurrence():
    result = engine("calculate_indicators")(bars([100] * 27 + [102, 100]))
    plus = values(result, "plus_di_14")
    minus = values(result, "minus_di_14")
    adx = values(result, "adx_14")
    assert plus[:14] == minus[:14] == [None] * 14
    assert plus[14:27] == minus[14:27] == pytest.approx([0] * 13)
    assert plus[27:] == pytest.approx([200 / 29, 2600 / 419])
    assert minus[27:] == pytest.approx([0, 2800 / 419])
    assert adx[:27] == [None] * 27
    assert adx[27:] == pytest.approx([50 / 7, 9125 / 1323])


def test_obv_equal_close_adds_nothing_and_decline_subtracts_volume():
    result = engine("calculate_indicators")(
        bars([100, 102, 102, 99, 101], volumes=[10, 20, 999, 7, 11])
    )
    assert values(result, "obv") == [0, 20, 20, 13, 24]


def test_mfi_uses_typical_price_times_volume_and_rolling_signed_flows():
    closes = [100, 102, 100, 102, 100, 102, 100, 102, 100, 102, 100, 102, 100, 102, 100, 104]
    result = engine("calculate_indicators")(bars(closes, volumes=[10] * 15 + [20]))
    mfi = values(result, "mfi_14")
    assert mfi[:14] == [None] * 14
    assert mfi[14:] == pytest.approx([35700 / 707, 1025 / 19])
    # OHLC asymmetry makes typical price rise while the close falls.
    frame = bars([100] * 14 + [99])
    frame.loc[14, "high"] = 110
    result = engine("calculate_indicators")(frame)
    assert values(result, "mfi_14")[14] == 100


def test_supertrend_wilder_atr_trailing_bands_and_both_direction_flips():
    result = engine("calculate_indicators")(bars([100] * 10 + [110, 90, 115]))
    assert values(result, "supertrend")[:9] == [None] * 9
    assert values(result, "supertrend_direction")[:9] == [None] * 9
    assert values(result, "supertrend")[9:] == pytest.approx([94, 101.3, 104.13, 94.483])
    assert values(result, "supertrend_direction")[9:] == [1, 1, -1, 1]


def test_psar_two_bar_clamp_acceleration_and_both_reversals():
    result = engine("calculate_indicators")(bars([100, 102, 104, 103, 95, 97, 105]))
    assert values(result, "psar")[0] is None
    assert values(result, "psar")[1:] == pytest.approx([99, 99, 99.24, 105, 104.78, 94])


def test_psar_acceleration_stops_increasing_at_point_twenty():
    result = engine("calculate_indicators")(bars(range(100, 128, 2)))
    assert values(result, "psar")[11:14] == pytest.approx(
        [111.24408673229865, 113.59526938583892, 115.87621550867114]
    )


@pytest.mark.parametrize("movement,want", [(0, 50), (1, 100), (-1, 0)])
def test_rsi_and_mfi_zero_denominator_conventions_are_finite(movement, want):
    frame = bars([100 + movement * index for index in range(30)])
    result = engine("calculate_indicators")(frame)
    assert values(result, "rsi_14")[-1] == want
    assert values(result, "mfi_14")[-1] == want
    assert_json_safe(result)


def test_indicator_ranges_on_nonmonotonic_history_and_json_safe_output():
    frame = bars([100 + index / 10 + (index % 7 - 3) * 0.3 for index in range(270)])
    result = engine("calculate_indicators")(frame)
    for name in ("rsi_14", "mfi_14"):
        assert all(0 <= value <= 100 for value in values(result, name) if value is not None)
    for name in ("adx_14", "atr_14", "plus_di_14", "minus_di_14"):
        assert all(value >= 0 for value in values(result, name) if value is not None)
    assert_json_safe(result)


def test_flat_zero_volume_has_neutral_money_flow_zero_obv_and_no_nan():
    result = engine("calculate_indicators")(bars([100] * 252, width=0, volumes=[0] * 252))
    assert values(result, "rsi_14")[-1] == 50
    assert values(result, "mfi_14")[-1] == 50
    assert values(result, "atr_14")[-1] == 0
    assert values(result, "adx_14")[-1] == 0
    assert values(result, "obv") == [0] * 252
    assert_json_safe(result)


def test_completed_week_pivots_do_not_use_current_week_or_future_rows():
    frame = bars(
        [100, 100, 100, 100, 100, 999, 999, 999],
        sessions=pd.to_datetime(
            [
                "2024-01-15",
                "2024-01-16",
                "2024-01-17",
                "2024-01-18",
                "2024-01-19",
                "2024-01-22",
                "2024-01-23",
                "2024-01-24",
            ]
        ),
    )
    frame.loc[:4, "high"] = [102, 110, 105, 103, 101]
    frame.loc[:4, "low"] = [99, 98, 90, 97, 99]
    pivots = engine("weekly_pivots")(frame, datetime.fromisoformat("2024-01-24T18:00:00+05:30"))
    assert pivots == pytest.approx(
        {"PP": 100, "R1": 110, "S1": 90, "R2": 120, "S2": 80, "R3": 130, "S3": 70}
    )


@pytest.mark.parametrize(
    "as_of", ["2024-01-29T00:00:00+05:30", "2024-01-31T18:00:00+05:30", "2024-01-28T18:30:00+00:00"]
)
def test_thursday_ended_holiday_week_is_complete_even_on_monday_ist(as_of):
    frame = bars(
        [98, 100, 101, 100, 999],
        sessions=pd.to_datetime(
            [
                "2024-01-22",
                "2024-01-23",
                "2024-01-24",
                "2024-01-25",
                "2024-01-29",
            ]
        ),
    )
    frame.loc[:3, "high"] = [101, 110, 104, 102]
    frame.loc[:3, "low"] = [90, 97, 98, 99]
    assert engine("weekly_pivots")(frame, datetime.fromisoformat(as_of))["R3"] == 130


def test_pivots_do_not_fabricate_a_completed_week_from_in_progress_history():
    frame = bars([100, 101], sessions=pd.to_datetime(["2024-01-29", "2024-01-30"]))
    assert (
        engine("weekly_pivots")(frame, datetime.fromisoformat("2024-01-31T18:00:00+05:30")) is None
    )


def test_fibonacci_extensions_exact_abc_reference():
    assert engine("fibonacci_extensions")(100, 120, 110) == pytest.approx([135.44, 142.36, 162.36])


@pytest.mark.parametrize("abc", [(100, 120, 100), (100, 120, 99), (100, 120, 120), (120, 100, 110)])
def test_fibonacci_invalid_swing_order_has_no_levels(abc):
    assert engine("fibonacci_extensions")(*abc) == []


def level(price, method="pivot", unconfirmed=False):
    return {"price": price, "method": method, "uses_unconfirmed_swing": unconfirmed}


def test_clusters_anchor_to_first_price_not_the_previous_member():
    result = engine("cluster_targets")(
        [
            level(113.2, "swing"),
            level(111.65, "fibonacci", True),
            level(110, "pivot"),
        ],
        100,
        2,
    )
    assert [target["price"] for target in result] == pytest.approx([110.825, 113.2])
    assert result[0]["confluence"] == "moderate"
    assert set(result[0]["methods"]) == {"pivot", "fibonacci"}
    assert result[0]["uses_unconfirmed_swing"] is True
    assert result[1]["uses_unconfirmed_swing"] is False


def test_clusters_filter_after_mean_including_atr_and_forty_percent_boundaries():
    result = engine("cluster_targets")(
        [
            level(99),
            level(101.9),
            level(105),
            level(140),
            level(143),
        ],
        100,
        2,
    )
    assert [target["price"] for target in result] == pytest.approx([105, 140])
    boundary = engine("cluster_targets")([level(102)], 100, 2)
    assert boundary[0]["price"] == 102
    # Filter the cluster MEAN, not each level before clustering.
    merged = engine("cluster_targets")([level(101.9), level(102.1, "swing")], 100, 2)
    assert merged[0]["price"] == 102


@pytest.mark.parametrize(
    "methods,want",
    [
        (["pivot", "pivot"], "single_method"),
        (["pivot", "swing"], "moderate"),
        (["pivot", "swing", "fibonacci", "moving_average"], "strong"),
    ],
)
def test_confluence_counts_distinct_methods_not_number_of_levels(methods, want):
    result = engine("cluster_targets")([level(110, method) for method in methods], 100, 2)
    assert result[0]["confluence"] == want
    assert len(result[0]["methods"]) == len(set(methods))
    assert "confidence" not in result[0]


def test_three_lowest_targets_are_sorted_labeled_and_percentages_are_points():
    result = engine("cluster_targets")([level(price) for price in [140, 125, 110, 120]], 100, 2)
    assert [target["level"] for target in result] == ["T1", "T2", "T3"]
    assert [target["price"] for target in result] == [110, 120, 125]
    assert [target["pct_from_price"] for target in result] == [10, 20, 25]
    assert engine("cluster_targets")([], 100, 2) == []


@pytest.mark.parametrize(
    "swing,want,multiple",
    [(95.6, 94.6, 2.7), (92, 96, 2), (99.4, 98, 1), (None, 96, 2), (94, 93, 3.5)],
)
def test_stop_swing_precedence_distance_cutoff_and_one_atr_floor(swing, want, multiple):
    result = engine("calculate_stop")(100, 2, swing)
    assert result["price"] == pytest.approx(want)
    assert result["pct_below"] == pytest.approx(100 - want)
    assert result["atr_multiple"] == pytest.approx(multiple)
    assert result["method"] == ("atr" if swing in (92, None) else "swing")


@pytest.mark.parametrize("atr", [0, -1, float("nan"), float("inf")])
def test_stop_rejects_nonpositive_or_nonfinite_risk_instead_of_zero_division(atr):
    with pytest.raises(ValueError, match=r"(?i)atr|risk"):
        engine("calculate_stop")(100, atr, None)


def test_stop_rejects_nonpositive_final_price():
    with pytest.raises(ValueError, match=r"(?i)price|stop|risk"):
        engine("calculate_stop")(1, 2, None)


@pytest.mark.parametrize(
    "target,ratio,rating",
    [(115, 3, "excellent"), (110, 2, "good"), (107.5, 1.5, "acceptable"), (107, 1.4, "poor")],
)
def test_risk_reward_uses_actual_stop_and_exact_rating_boundaries(target, ratio, rating):
    result = engine("calculate_risk_reward")(100, 95, [{"level": "T1", "price": target}])
    assert result == [{"target": "T1", "ratio": pytest.approx(ratio), "rating": rating}]


@pytest.mark.parametrize("stop", [100, 101])
def test_risk_reward_rejects_zero_or_negative_risk(stop):
    with pytest.raises(ValueError, match=r"(?i)risk|stop"):
        engine("calculate_risk_reward")(100, stop, [{"level": "T1", "price": 115}])


def test_uptrend_profile_has_exact_five_component_total_and_heuristic_label():
    result = engine("score_profile")(profile())
    score = result["technical_score"]
    assert score["components"] == {
        "trend": 30,
        "momentum": 25,
        "trend_strength": 20,
        "volume": 15,
        "volatility": 10,
    }
    assert score["value"] == 100
    assert score["label"] == "Strong"
    assert score["title"] == "Technical Score"
    assert score["heuristic"] is True
    assert result["is_investable"] is True
    assert result["rejection_reasons"] == []
    assert "Quality Score" not in json.dumps(result)
    assert_json_safe(result)


@pytest.mark.parametrize(
    "overrides,trend",
    [({"ema_20": 100}, 25), ({"sma_50": 100}, 22), ({"sma_200": 100}, 13), ({"sma_50": 70}, 23)],
)
def test_each_trend_rule_is_strict_state_not_crossover(overrides, trend):
    assert (
        engine("score_profile")(profile(**overrides))["technical_score"]["components"]["trend"]
        == trend
    )


@pytest.mark.parametrize(
    "rsi,points",
    [
        (24, 1),
        (25, 4),
        (35, 4),
        (40, 6),
        (45, 6),
        (50, 8),
        (55, 8),
        (60, 10),
        (65, 10),
        (70, 6),
        (75, 6),
        (80, 3),
        (85, 3),
    ],
)
def test_rsi_band_boundaries_and_unimodal_curve(rsi, points):
    result = engine("score_profile")(
        profile(rsi_14=rsi, macd=0, macd_signal=0, macd_histogram=0, previous_macd_histogram=0)
    )
    assert result["technical_score"]["components"]["momentum"] == points


@pytest.mark.parametrize(
    "overrides,momentum,strength",
    [
        ({"macd": 0.5}, 17, 20),
        ({"macd_histogram": 0.4}, 18, 20),
        ({"adx_14": 25}, 25, 10),
        ({"plus_di_14": 10}, 25, 10),
    ],
)
def test_macd_histogram_adx_and_di_use_strict_comparisons(overrides, momentum, strength):
    components = engine("score_profile")(profile(**overrides))["technical_score"]["components"]
    assert components["momentum"] == momentum
    assert components["trend_strength"] == strength


@pytest.mark.parametrize(
    "volume,points", [(0, 0), (50, 0), (51, 5), (100, 5), (101, 10), (150, 10), (151, 15)]
)
def test_volume_scoring_exact_strict_ratio_boundaries(volume, points):
    assert (
        engine("score_profile")(profile(volume=volume))["technical_score"]["components"]["volume"]
        == points
    )


@pytest.mark.parametrize(
    "atr,points", [(0.49, 3), (0.5, 5), (0.99, 5), (1, 10), (4, 10), (4.01, 5), (6, 5), (6.01, 2)]
)
def test_volatility_scoring_is_percentage_points_not_fraction(atr, points):
    assert (
        engine("score_profile")(profile(atr_14=atr))["technical_score"]["components"]["volatility"]
        == points
    )


def test_missing_indicators_score_zero_and_sma200_rejection_is_unavailable():
    inputs = profile(**{key: None for key in profile() if key not in {"close", "volume"}})
    result = engine("score_profile")(inputs)
    assert result["technical_score"]["value"] == 0
    assert set(result["technical_score"]["missing_inputs"]) == set(inputs) - {"close", "volume"}
    assert "insufficient history for 200-day average" in result["caution"]
    assert_json_safe(result)
    result = engine("score_profile")(profile(sma_200=None))
    assert result["technical_score"]["components"]["trend"] == 13
    assert result["is_investable"] is True
    assert "insufficient history for 200-day average" in result["caution"]


def test_zero_previous_volume_mean_is_missing_not_infinite_confirmation():
    result = engine("score_profile")(profile(previous_volume_mean_20=0))
    assert result["technical_score"]["components"]["volume"] == 0
    assert "previous_volume_mean_20" in result["technical_score"]["missing_inputs"]
    assert_json_safe(result)


@pytest.mark.parametrize(
    "overrides,score,label,token",
    [
        (
            {
                "ema_20": 100,
                "sma_50": 100,
                "sma_200": 100,
                "rsi_14": 45,
                "macd": 0,
                "macd_histogram": 0,
                "volume": 110,
                "atr_14": 0.4,
            },
            39,
            "Avoid",
            "fall",
        ),
        (
            {
                "ema_20": 100,
                "sma_50": 100,
                "sma_200": 100,
                "rsi_14": None,
                "macd": 0,
                "macd_histogram": 0,
                "volume": 110,
            },
            40,
            "Cautious",
            "amber",
        ),
        (
            {
                "adx_14": 20,
                "plus_di_14": 5,
                "rsi_14": 35,
                "macd": 0,
                "macd_histogram": 0,
                "volume": 110,
            },
            54,
            "Cautious",
            "amber",
        ),
        (
            {"adx_14": 20, "plus_di_14": 5, "rsi_14": None, "macd": 0, "macd_histogram": 0},
            55,
            "Moderate",
            "blue",
        ),
        ({"rsi_14": 85, "macd_histogram": 0, "volume": 110, "atr_14": 0.4}, 74, "Moderate", "blue"),
        ({"rsi_14": None, "macd": 0, "macd_histogram": 0}, 75, "Strong", "rise"),
    ],
)
def test_score_label_thresholds_and_cautious_remains_investable(overrides, score, label, token):
    result = engine("score_profile")(profile(**overrides))
    assert result["technical_score"]["value"] == score
    assert result["technical_score"]["label"] == label
    assert result["technical_score"]["token"] == token
    assert result["is_investable"] is (score >= 40)
    if label == "Cautious":
        assert result["caution"] == "Technical profile is marginal. Targets are low-conviction."


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"sma_200": 118}, "200"),
        ({"rsi_14": 22}, "RSI"),
        ({"adx_14": 35, "minus_di_14": 40}, "downtrend"),
    ],
)
def test_each_hard_rejection_overrides_other_bullish_signals(overrides, reason):
    result = engine("score_profile")(profile(**overrides))
    assert result["technical_score"]["value"] >= 55
    assert result["technical_score"]["label"] == "Avoid"
    assert result["is_investable"] is False
    assert any(reason.lower() in item.lower() for item in result["rejection_reasons"])


def test_combined_downtrend_preserves_every_rejection_and_numeric_evidence():
    result = engine("score_profile")(
        profile(close=85, sma_200=100, rsi_14=22, adx_14=35, minus_di_14=40)
    )
    reasons = result["rejection_reasons"]
    assert len(reasons) == 3
    assert any("200" in item and "85" in item and "100" in item for item in reasons)
    assert any("RSI" in item and "22" in item for item in reasons)
    assert any("downtrend" in item.lower() and "35" in item and "40" in item for item in reasons)


def test_hard_rejection_equalities_and_shared_inclusive_tolerance():
    result = engine("score_profile")(
        profile(close=90, sma_200=100, rsi_14=25, adx_14=30, minus_di_14=40)
    )
    assert result["rejection_reasons"] == []
    result = engine("score_profile")(profile(rsi_14=25 - 5e-10, atr_14=1 - 5e-10))
    assert result["rejection_reasons"] == []
    assert result["technical_score"]["components"]["volatility"] == 10


@pytest.mark.parametrize(
    "closes,want",
    [
        ([100] * 251 + [80], "crisis"),
        ([100] * 251 + [90], "bearish"),
        ([100] * 200 + [101 + index / 10 for index in range(52)], "bullish"),
        ([100] * 252, "neutral"),
    ],
)
def test_regime_crisis_precedence_and_moving_average_states(closes, want):
    # Zero-width positive bars make the 252-day high exactly 100 or 110.
    result = engine("market_regime")(bars(closes, width=0, symbol="NSE:NIFTY50"))
    assert result["state"] == want
    assert bool(result["warning"]) is (want in {"crisis", "bearish"})
    assert result["as_of"] == "2024-12-17"
    assert_json_safe(result)


def test_regime_drops_highs_outside_the_252_session_window():
    result = engine("market_regime")(bars([200] + [100] * 252, width=0, symbol="NSE:NIFTY50"))
    assert result["state"] == "neutral"


def test_missing_benchmark_regime_is_explicitly_unavailable():
    result = engine("market_regime")(None)
    assert result["state"] == "unavailable"
    assert result["warning"]


def test_regime_accepts_real_index_identity_without_cash_symbol_validation():
    result = engine("market_regime")(bars([100] * 252, width=0, symbol="NSE:NIFTY 50"))
    assert result["state"] == "neutral"


def test_analysis_accepts_real_index_benchmark_without_relaxing_stock_identity():
    result = engine("analyze_technical")(
        bars([100] * 252),
        as_of=AS_OF,
        benchmark_bars=bars([100] * 252, width=0, symbol="NSE:NIFTY 50"),
    )
    assert result["regime"]["state"] == "neutral"
    with pytest.raises(ValueError, match=r"(?i)symbol"):
        engine("analyze_technical")(
            bars([100] * 252, symbol="NSE:NIFTY 50"),
            as_of=AS_OF,
        )


def test_short_benchmark_is_explicitly_unavailable_not_neutral():
    result = engine("market_regime")(bars([100] * 100, symbol="NSE:NIFTY50"))
    assert result["state"] == "unavailable"
    assert result["warning"]


def test_analysis_rejects_downtrend_and_nulls_every_projection():
    frame = bars([100] * 230 + list(range(99, 74, -1)))
    result = engine("analyze_technical")(frame, as_of=AS_OF, benchmark_bars=None)
    assert result["is_investable"] is False
    assert result["technical_score"]["label"] == "Avoid"
    assert result["targets"] is result["stop_loss"] is result["risk_reward"] is None
    assert result["rejection_reasons"]
    assert result["regime"]["state"] == "unavailable"
    assert result["disclaimer"] == DISCLAIMER
    assert_json_safe(result)


def test_analysis_real_calculation_targets_and_unconfirmed_swing_provenance():
    # A low near 100, B high 121, and latest pullback low 110 (unconfirmed).
    closes = [100] * 240 + [100, 103, 106, 110, 115, 120, 117, 113, 112, 111]
    frame = bars(closes, volumes=[1000] * (len(closes) - 1) + [1510])
    frame.loc[len(frame) - 1, "high"] = 116
    analyze = engine("analyze_technical")
    result = analyze(frame, as_of=AS_OF, benchmark_bars=bars([100] * 252, symbol="NSE:NIFTY50"))
    assert result["is_investable"] is True
    assert result["technical_score"]["value"] >= 40
    # 1510 / previous mean 1000 > 1.5; including today yields < 1.5.
    assert result["technical_score"]["components"]["volume"] == 15
    assert result["targets"]
    assert any(target["uses_unconfirmed_swing"] for target in result["targets"])
    assert "unconfirmed" in (analyze.__doc__ or "").lower()
    assert "prediction" in (analyze.__doc__ or "").lower()
    assert result["patterns"] == []
    assert result["price"] == 111
    assert result["change_pct"] == pytest.approx(-100 / 112)
    assert result["analysis_session"] == "2024-12-13"
    assert result["data_as_of"] == "2024-12-13T15:30:00+05:30"
    assert result["disclaimer"] == DISCLAIMER
    assert result["stop_loss"]["price"] < result["price"]
    for target, rr in zip(result["targets"], result["risk_reward"], strict=True):
        assert 111 < target["price"] <= 155.4
        assert rr["target"] == target["level"]
        assert rr["ratio"] == pytest.approx(
            (target["price"] - 111) / (111 - result["stop_loss"]["price"])
        )
    assert_json_safe(result)


def test_cautious_analysis_keeps_pivot_targets_and_exact_marginal_caution():
    # Fixed H/L suppress DM; wide ATR scores 2. Rising closes earn trend 30,
    # RSI 3 + MACD 8, volume ratio exactly 1 earns 5: total 48 (Cautious).
    frame = bars([100] * 200 + [100 + index / 5.1 for index in range(52)])
    frame["high"] = 112
    frame["low"] = 96
    result = engine("analyze_technical")(frame, as_of=AS_OF, benchmark_bars=None)
    assert result["technical_score"]["value"] == 48
    assert result["technical_score"]["label"] == "Cautious"
    assert result["is_investable"] is True
    assert result["caution"] == "Technical profile is marginal. Targets are low-conviction."
    assert result["targets"]
    assert any("pivot" in target["methods"] for target in result["targets"])
    assert result["stop_loss"] is not None
    assert result["risk_reward"]
    assert result["patterns"] == []
    assert_json_safe(result)


def test_analysis_short_history_is_nullable_honest_and_patterns_always_empty():
    result = engine("analyze_technical")(bars([100] * 100), as_of=AS_OF, benchmark_bars=None)
    assert values(result, "sma_200")[-1] is None
    assert result["indicator_notes"]["sma_200"] == {"value": None, "reason": "insufficient_data"}
    assert "insufficient history for 200-day average" in result["caution"]
    assert result["regime"]["state"] == "unavailable"
    assert result["patterns"] == []
    assert result["disclaimer"] == DISCLAIMER
    assert_json_safe(result)


def test_flat_zero_risk_analysis_rejects_with_explanation_not_divide_by_zero():
    result = engine("analyze_technical")(
        bars([100] * 252, width=0), as_of=AS_OF, benchmark_bars=None
    )
    assert result["is_investable"] is False
    assert result["targets"] is result["stop_loss"] is result["risk_reward"] is None
    assert any(
        "risk" in reason.lower() or "atr" in reason.lower()
        for reason in result["rejection_reasons"]
    )
    assert_json_safe(result)


def test_analysis_filters_today_and_future_rows_using_ist_not_utc_date():
    frame = bars([100] * 30, sessions=pd.bdate_range("2024-01-01", periods=30))
    result = engine("analyze_technical")(
        frame, as_of=datetime.fromisoformat("2024-01-29T18:30:00+00:00"), benchmark_bars=None
    )
    assert result["analysis_session"] == "2024-01-29"
    assert result["data_as_of"] == "2024-01-29T15:30:00+05:30"
    assert len(result["bars"]) == 21
    assert len(result["indicators"]["obv"]) == 21


@pytest.mark.parametrize(
    "kind",
    [
        "zero_price",
        "nan_price",
        "infinite_volume",
        "negative_volume",
        "invalid_range",
        "duplicate",
        "bad_session",
        "missing_column",
        "mixed_symbols",
    ],
)
def test_indicator_boundary_rejects_malformed_frames(kind):
    calculate = engine("calculate_indicators")
    frame = bars([100] * 30)
    if kind == "zero_price":
        frame.loc[0, ["open", "high", "low", "close"]] = 0
    elif kind == "nan_price":
        frame.loc[0, "close"] = float("nan")
    elif kind == "infinite_volume":
        frame.loc[0, "volume"] = float("inf")
    elif kind == "negative_volume":
        frame.loc[0, "volume"] = -1
    elif kind == "invalid_range":
        frame.loc[0, "high"] = 99
    elif kind == "duplicate":
        frame = pd.concat([frame, frame.iloc[:1]], ignore_index=True)
    elif kind == "bad_session":
        frame["session"] = frame["session"].astype(object)
        frame.loc[0, "session"] = "not-a-date"
    elif kind == "missing_column":
        frame = frame.drop(columns="volume")
    else:
        frame.loc[0, "symbol"] = "NSE:OTHER"
    with pytest.raises(ValueError):
        calculate(frame)


def test_empty_and_single_bar_history_remain_json_safe_without_fake_warmups():
    calculate = engine("calculate_indicators")
    empty = calculate(bars([]))
    assert all(points == [] for points in empty["indicators"].values())
    single = calculate(bars([100]))
    assert values(single, "obv") == [0]
    for name in set(SERIES) - {"obv"}:
        assert values(single, name) == [None]
        assert single["indicator_notes"][name] == {"value": None, "reason": "insufficient_data"}
    assert_json_safe(empty)
    assert_json_safe(single)


def test_analysis_requires_aware_as_of_and_does_not_mutate_input():
    analyze = engine("analyze_technical")
    frame = bars([100] * 100)
    snapshot = frame.copy(deep=True)
    with pytest.raises(ValueError, match=r"(?i)aware|timezone"):
        analyze(frame, as_of=datetime(2026, 1, 1), benchmark_bars=None)
    analyze(frame, as_of=AS_OF, benchmark_bars=None)
    pd.testing.assert_frame_equal(frame, snapshot)


def test_inline_talib_parity_not_run_while_backend_is_disabled():
    pytest.skip(
        "TA-Lib parity not run: optional backend disabled by 2026-11-25 compatibility decision; "
        "no import or ABI probe"
    )


# Round 2 regressions: crossed bands, outside candles, reference gaps, density
# extraction before cross-method mixing, and request-relative completed weeks.
def test_round2_supertrend_reverses_against_previous_direction_band():
    result = engine("calculate_indicators")(bars([100] * 10 + [120, 107]))
    assert values(result, "supertrend_direction")[-1] == -1
    assert values(result, "supertrend")[-1] == pytest.approx(121.73)


@pytest.mark.parametrize(
    "ohlc,want",
    [
        ([(101, 99, 100), (103, 101, 102), (110, 95, 97)], 110),
        ([(101, 99, 100), (99, 97, 98), (105, 90, 103)], 90),
    ],
)
def test_round2_psar_reset_is_outside_reversal_candle(ohlc, want):
    frame = bars([row[2] for row in ohlc])
    frame["high"], frame["low"] = [row[0] for row in ohlc], [row[1] for row in ohlc]
    assert values(engine("calculate_indicators")(frame), "psar")[-1] == want


@pytest.mark.parametrize(
    "stock_dates,benchmark_dates,reason,missing_date,want",
    [
        (
            ["2024-12-17", "2024-12-19"],
            ["2024-12-17", "2024-12-18", "2024-12-19"],
            "missing_previous_reference_session",
            "2024-12-18",
            None,
        ),
        (
            ["2024-12-18", "2024-12-19"],
            ["2024-12-17", "2024-12-18", "2024-12-19"],
            "previous_reference_session",
            None,
            10,
        ),
        (
            ["2024-12-17", "2024-12-19"],
            ["2024-12-17", "2024-12-18"],
            "missing_current_reference_session",
            "2024-12-19",
            None,
        ),
        (
            ["2024-12-17", "2024-12-19"],
            ["2024-12-19"],
            "missing_previous_reference_session",
            None,
            None,
        ),
    ],
)
def test_round2_change_requires_exact_previous_benchmark_session(
    stock_dates, benchmark_dates, reason, missing_date, want
):
    result = engine("analyze_technical")(
        bars([100, 110], sessions=pd.to_datetime(stock_dates)),
        as_of=AS_OF,
        benchmark_bars=bars(
            [200] * len(benchmark_dates),
            sessions=pd.to_datetime(benchmark_dates),
            symbol="NSE:NIFTY 50",
        ),
    )
    if want is None:
        assert result["change_pct"] is None
    else:
        assert result["change_pct"] == pytest.approx(want)
    assert result["change_note"]["reason"] == reason
    if missing_date is not None:
        assert result["change_note"]["missing_date"] == missing_date
    assert result["change_note"]["calendar_verified"] is False
    assert_json_safe(result)


@pytest.mark.parametrize("missing_prior", [True, False])
@pytest.mark.parametrize("future_stock", [False, True])
def test_reference_gap_change_never_bridges_newer_observed_stock_session(
    missing_prior, future_stock
):
    sessions = pd.to_datetime(["2026-11-23", "2026-11-24", "2026-11-25"])
    stock = bars([100, 110, 121], sessions=sessions)
    benchmark = bars([200, 220, 242], sessions=sessions, symbol="NSE:NIFTY 50")
    if missing_prior:
        benchmark = benchmark.drop(1)
    if future_stock:
        stock = pd.concat(
            [stock, bars([999], sessions=pd.to_datetime(["2026-11-27"]))], ignore_index=True
        )
    result = engine("analyze_technical")(
        stock,
        as_of=datetime.fromisoformat("2026-11-26T16:00:00+05:30"),
        benchmark_bars=benchmark,
    )
    if missing_prior:
        assert result["change_pct"] is None
        assert result["change_note"] == {
            "reason": "missing_previous_reference_session",
            "calendar_verified": False,
            "missing_date": "2026-11-24",
        }
    else:
        assert result["change_pct"] == pytest.approx(10)
        assert result["change_note"]["reason"] == "previous_reference_session"
        assert result["change_note"]["reference_date"] == "2026-11-24"
    assert result["price"] == 121
    assert [bar["close"] for bar in result["bars"]] == [100, 110, 121]
    assert result["analysis_session"] == "2026-11-25"
    assert result["data_as_of"] == "2026-11-25T15:30:00+05:30"
    assert_json_safe(result)


@pytest.mark.parametrize("closes,want", [([100, 110], 10), ([100], None)])
def test_round2_absent_calendar_preserves_only_uncertified_observed_change(closes, want):
    result = engine("analyze_technical")(bars(closes), as_of=AS_OF)
    if want is None:
        assert result["change_pct"] is None
    else:
        assert result["change_pct"] == pytest.approx(want)
    assert result["change_note"]["reason"] == "reference_calendar_unavailable"
    assert result["change_note"]["calendar_verified"] is False
    assert result["change_note"]["comparison"] == "observed_closes"


def swing(index, price, unconfirmed=False):
    return {"index": index, "price": price, "uses_unconfirmed_swing": unconfirmed}


def test_round2_swing_histogram_discards_adjacent_sparse_nonpeak_bin():
    # Width 1.5, origin 120: counts 3/1/0/3. Means of actual peak events,
    # not centers 120.75/125.25 and not the raw cross-method mean 121.475.
    observations = [
        swing(2, 121),
        swing(5, 121.2),
        swing(8, 121.4),
        swing(11, 122.1, True),
        swing(14, 125),
        swing(17, 125.2),
        swing(20, 125.4, True),
    ]
    result = engine("swing_resistance_levels")(observations, 100)
    assert [item["price"] for item in result] == pytest.approx([121.2, 125.2])
    assert [item["method"] for item in result] == ["swing", "swing"]
    assert [item["uses_unconfirmed_swing"] for item in result] == [False, True]
    assert_json_safe(result)


def test_round2_swing_plateau_is_one_event_before_pivot_combination():
    frame = bars([100] * 8)
    frame["high"] = [101, 101, 110, 110, 110, 110, 101, 101]
    observations = engine("_swings")(frame, "high")
    assert [item["index"] for item in observations] == [2, 3, 4, 5]
    observations[-1]["uses_unconfirmed_swing"] = True
    levels = engine("swing_resistance_levels")(observations, 100)
    assert levels == [level(110, "swing", True)]
    targets = engine("cluster_targets")([*levels, level(111.5)], 100, 2)
    assert targets[0]["price"] == pytest.approx(110.75)
    assert targets[0]["confluence"] == "moderate"
    assert targets[0]["uses_unconfirmed_swing"] is True


@pytest.mark.parametrize(
    "observations,want",
    [
        ([], []),
        ([swing(2, 99), swing(5, 100)], []),
        # Independent 110 events share [109.5,111); the lone 111 event is a
        # lower-density neighboring bin, so it must not bias the peak mean.
        ([swing(2, 110), swing(5, 110), swing(8, 111)], [110]),
        ([swing(2, 109.6), swing(5, 111.1)], [110.35]),
        (
            [swing(2, 109.6), swing(5, 109.8), swing(8, 111.1), swing(11, 112.6), swing(14, 112.8)],
            [109.7, 112.7],
        ),
    ],
)
def test_round2_swing_histogram_empty_filter_independent_events_and_peak_plateaus(
    observations, want
):
    result = engine("swing_resistance_levels")(observations, 100)
    assert [item["price"] for item in result] == pytest.approx(want)


def test_round2_analysis_extracts_swing_plateau_before_mixing_pivot():
    # Prior week H=117.25,L=100,C=100 => PP105.75,R1=111.5.
    # An older four-bar plateau H110 must contribute once, not four times.
    sessions = pd.bdate_range(end="2024-01-26", periods=252)
    frame = bars([99] * 230 + [100] * 22, sessions=sessions)
    frame.loc[237:240, "high"] = 110
    frame.loc[247:251, "high"] = 117.25
    frame.loc[247:251, "low"] = 100
    result = engine("analyze_technical")(
        frame, as_of=datetime.fromisoformat("2024-01-29T00:00:00+05:30")
    )
    assert result["is_investable"] is True
    target = next(item for item in result["targets"] if set(item["methods"]) == {"pivot", "swing"})
    assert target["price"] == pytest.approx(110.75)


@pytest.mark.parametrize("as_of", ["2024-01-29T00:00:00+05:30", "2024-01-28T18:30:00+00:00"])
def test_round2_integrated_monday_pivots_use_requested_aware_date(as_of):
    sessions = pd.bdate_range(end="2024-01-29", periods=253)
    frame = bars([100] * 253, sessions=sessions)
    frame.loc[247:251, "high"] = 110
    frame.loc[247:251, "low"] = 90
    frame.loc[252, ["open", "high", "low", "close"]] = [999, 1000, 998, 999]
    request = datetime.fromisoformat(as_of)
    result = engine("analyze_technical")(frame, as_of=request)
    note = result["projection_notes"]["weekly_pivots"]
    assert note["observed_start"] == "2024-01-22"
    assert note["observed_end"] == "2024-01-26"
    assert note["observed_sessions"] == 5
    assert note["calendar_verified"] is False
    assert note["selection"] == "prior_calendar_week_relative_to_request_as_of"
    assert result["analysis_session"] == "2024-01-26"
    assert result["price"] == 100
    assert engine("weekly_pivots")(frame, request)["R1"] == 110
