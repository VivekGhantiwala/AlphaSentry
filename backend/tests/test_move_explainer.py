"""Phase 3 synthetic references; no provider or socket access is permitted."""

import builtins
import importlib
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pandas as pd
import pytest
from _text_checks import has_emoji
from alphasentry.intelligence_contracts import DISCLAIMER, IST

pytestmark = pytest.mark.strict_offline


def module():
    try:
        return importlib.import_module("alphasentry.move_explainer")
    except ModuleNotFoundError as exc:
        if exc.name == "alphasentry.move_explainer":
            pytest.fail("Missing Phase 3 move explainer")
        raise


def returns(n=61, *, bm=1.0, bs=1.0, current=(7.0, 2.0, 5.0), noise=0.0):
    days = pd.bdate_range(end="2026-11-25", periods=n).date
    rng = np.random.default_rng(213)
    market = rng.normal(0, 1, n)
    excess = rng.normal(0, 1, n)
    stock = bm * market + bs * excess
    if noise:
        x = np.column_stack([market[:-1], excess[:-1], np.ones(n - 1)])
        eps = rng.normal(size=n - 1)
        eps -= x @ np.linalg.lstsq(x, eps, rcond=None)[0]
        stock[:-1] += eps / eps.std(ddof=0) * noise
    sector = market + excess
    stock[-1], market[-1], sector[-1] = current
    return tuple(pd.Series(v, index=days) for v in (stock, market, sector))


def fit(series=None, **kwargs):
    return module().fit_decomposition(*(series or returns()), session=date(2026, 11, 25), **kwargs)


def test_known_betas_boundary_and_no_current_day_fit():
    result = fit()
    assert result["betas"] == pytest.approx({"market": 1.0, "sector": 1.0})
    assert result["market_contribution"] == pytest.approx(2)
    assert result["sector_contribution"] == pytest.approx(3)
    assert result["residual"] == pytest.approx(2)
    assert result["z_score"] == pytest.approx(4)
    assert result["residual_significant"] is True
    assert result["model"] == "ols" and result["n_observations"] == 60
    extreme = returns(current=(100000.0, 2.0, 5.0))
    assert fit(extreme)["betas"] == pytest.approx(result["betas"])


def test_window_uses_latest_60_reference_dates_not_old_history():
    series = returns(101, bm=1.4, bs=-0.2)
    series[0].iloc[:40] = 1000000
    result = fit(series)
    assert result["betas"] == pytest.approx({"market": 1.4, "sector": -0.2})
    assert result["n_observations"] == 60


@pytest.mark.parametrize("observations,model", [(29, "market_only_default"), (30, "ols")])
def test_minimum_observations(observations, model):
    result = fit(returns(observations + 1, bm=2.0, bs=0.3))
    assert result["model"] == model
    if observations == 29:
        assert result["betas"] == {"market": 1.0, "sector": 0.0}
        assert result["residual"] == pytest.approx(5.0)


def test_population_sigma_and_floor():
    result = fit(returns(noise=2.0, current=(3.0, 2.0, 2.0)))
    assert result["residual"] == pytest.approx(1.0)
    assert result["z_score"] == pytest.approx(0.5)
    tiny = fit(returns(noise=0.01, current=(3.0, 2.0, 2.0)))
    assert tiny["z_score"] == pytest.approx(2.0)
    assert tiny["residual_significant"] is True


@pytest.mark.parametrize("which,value", [(0, np.nan), (1, np.inf), (2, np.nan)])
def test_missing_current_is_explicit_unavailable(which, value):
    series = returns()
    series[which].iloc[-1] = value
    result = fit(series)
    assert result["model"] == "unavailable"
    assert result["residual"] is None and result["z_score"] is None
    json.dumps(result, allow_nan=False)


def test_market_only_without_sector_and_aligned_missing_rows():
    stock, market, _ = returns(bm=1.5, bs=0.0)
    stock = stock.drop(stock.index[2])
    result = fit((stock, market, None))
    assert result["betas"] == pytest.approx({"market": 1.5, "sector": 0.0})
    assert result["n_observations"] == 59


def test_close_returns_do_not_bridge_a_missing_reference_session():
    days = pd.bdate_range(end="2026-11-25", periods=5)

    def close(values, sessions):
        return pd.DataFrame({"session": sessions, "close": values})

    stock = close([100.0, 110.0, 121.0, 133.1], days.delete(2))
    market = close([100.0, 101.0, 102.0, 103.0, 104.0], days)
    result = module().calculate_decomposition(stock, market, None, session=days[-1].date())
    assert result["n_observations"] == 1  # 20% gap return is not a one-session return.
    stock = stock.iloc[:-1]
    unavailable = module().calculate_decomposition(stock, market, None, session=days[-1].date())
    assert unavailable["model"] == "unavailable"


def bars(series, symbol):
    first = pd.Timestamp(series.index[0]) - pd.offsets.BDay(1)
    days = pd.DatetimeIndex([first, *pd.to_datetime(series.index)])
    closes = np.r_[100.0, 100 * np.cumprod(1 + series.to_numpy() / 100)]
    return pd.DataFrame(
        dict(
            symbol=symbol,
            session=days,
            open=closes,
            high=closes * 1.01,
            low=closes * 0.99,
            close=closes,
            volume=1000.0,
        )
    )


@pytest.mark.parametrize("n,gap,observations", [(61, 10, 58), (101, 70, 59)])
@pytest.mark.parametrize("with_sector", [False, True])
def test_historical_benchmark_gap_excludes_both_returns_without_changing_reference_window(
    n, gap, observations, with_sector
):
    stock, market, sector = returns(n, bm=2.0, bs=0.0, current=(4.0, 2.0, 5.0))
    market.iloc[gap : gap + 2] = [30.0, -20.0]
    stock.iloc[gap : gap + 2] = [60.0, -40.0]
    stock.iloc[: max(0, n - 62)] = 100.0  # Outside the window even after a market row is lost.
    stock_bars, market_bars = bars(stock, "NSE:INFY"), bars(market, "NSE:NIFTY 50")
    sector_bars = bars(sector, "NSE:NIFTY BANK") if with_sector else None
    complete = module().calculate_decomposition(
        stock_bars, market_bars, sector_bars, session=stock.index[-1]
    )
    assert complete["betas"] == pytest.approx({"market": 2.0, "sector": 0.0})
    assert complete["n_observations"] == 60
    market_bars = market_bars[market_bars.session.dt.date != market.index[gap]]
    result = module().calculate_decomposition(
        stock_bars, market_bars, sector_bars, session=stock.index[-1]
    )
    assert result["betas"] == pytest.approx({"market": 2.0, "sector": 0.0})
    assert result["n_observations"] == observations
    assert result["market_contribution"] == pytest.approx(4.0)
    assert result["residual"] == pytest.approx(0.0)


@pytest.mark.parametrize("missing", ["stock", "market", "sector"])
@pytest.mark.parametrize("offset", [-2, -1])
def test_close_decomposition_requires_current_and_immediately_prior_observed_closes(
    missing, offset
):
    series = returns()
    frames = [
        bars(values, symbol)
        for values, symbol in zip(
            series, ["NSE:INFY", "NSE:NIFTY 50", "NSE:NIFTY BANK"], strict=True
        )
    ]
    which = ["stock", "market", "sector"].index(missing)
    frames[which] = frames[which].drop(frames[which].index[offset])
    result = module().calculate_decomposition(*frames, session=series[0].index[-1])
    assert result["model"] == "unavailable"
    assert result["market_contribution"] is None and result["residual"] is None


class History:
    def __init__(self, series=None):
        stock, market, sector = series or returns()
        self.stock = bars(stock, "NSE:INFY")
        self.market = bars(market, "NSE:NIFTY 50")
        self.sector = bars(sector, "NSE:NIFTY BANK")
        self.calls = []

    def envelope(self, frame):
        return dict(
            bars=frame.copy(),
            analysis_session="2026-11-25",
            data_as_of="2026-11-25T15:30:00+05:30",
            data_sources=["synthetic test reference"],
            stale=False,
            error=None,
            calendar_uncertain=False,
        )

    def history(self, symbol):
        self.calls.append(symbol)
        return self.envelope(self.stock)

    def index_history(self, index):
        self.calls.append(index)
        return self.envelope(self.market if index == "NIFTY 50" else self.sector)


class NSE:
    def __init__(self, **payloads):
        self.payloads = payloads
        self.calls = []

    def read(self, method, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        value = self.payloads.get(method, [])
        if isinstance(value, Exception):
            raise value
        return value


def filing(stamp="25-Nov-2026 08:00:00", **changes):
    return dict(
        symbol="INFY",
        sm_name="Infosys Limited",
        desc="Financial Results",
        an_dt=stamp,
        attchmntFile="https://nsearchives.nseindia.com/test.pdf",
        attchmntText="Quarterly results",
        **changes,
    )


def news(stamp="2026-11-25T08:00:00+05:30", title="Infosys quarterly results"):
    return dict(title=title, link="https://news.google.com/articles/test", published=stamp)


def service(series=None, *, history=None, nse=None, fetcher=None, **kwargs):
    return module().MoveExplainerService(
        history or History(series),
        nse or NSE(),
        news_fetcher=fetcher or (lambda url: []),
        clock=lambda: datetime(2026, 11, 25, 16, tzinfo=IST),
        **kwargs,
    )


def explain(svc):
    return svc.explain("NSE:INFY", "Infosys Limited")


@pytest.mark.parametrize(
    "current,bm,bs,noise,cause",
    [
        ((1.0, 0.0, 0.0), 1.0, 0.0, 2.0, "normal_range"),
        ((5.0, 1.0, 4.2), 1.0, 1.0, 1.0, "sector_driven"),
        ((5.0, 4.2, 4.2), 1.0, 0.0, 1.0, "market_driven"),
        ((3.0 - 0.5e-9, 3.0, 3.0), 1.0, 0.0, 2.0, "market_driven"),
        ((2.999, 2.999, 2.999), 1.0, 0.0, 2.0, "normal_range"),
    ],
)
def test_driver_order_and_no_cascade(current, bm, bs, noise, cause):
    nse, fetcher = NSE(), Mock(return_value=[])
    configured = ("nifty bank",) if bs else ()
    nse.payloads["list_equity_stocks_by_index"] = {"data": [{"symbol": "INFY"}]}
    result = explain(
        service(
            returns(bm=bm, bs=bs, current=current, noise=noise),
            nse=nse,
            fetcher=fetcher,
            sector_indices=configured,
        )
    )
    assert result["cause_type"] == cause
    assert not any(call[0] in ("announcements", "actions", "board_meetings") for call in nse.calls)
    fetcher.assert_not_called()
    if cause.endswith("_driven"):
        assert "return" in result["primary_cause"]


def test_significant_z_precedes_large_sector_contribution():
    nse = NSE(announcements=[filing()], list_equity_stocks_by_index={"data": [{"symbol": "INFY"}]})
    result = explain(
        service(returns(current=(5.0, 1.0, 3.2)), nse=nse, sector_indices=("nifty bank",))
    )
    assert result["residual"] == pytest.approx(1.8)
    assert result["cause_type"] == "filing"


@pytest.mark.parametrize(
    "stamp,accepted",
    [
        ("25-Nov-2026 08:00:00", True),
        ("25-Nov-2026 09:30:00", True),
        ("25-Nov-2026 09:45:00", True),
        ("25-Nov-2026 09:50:00", False),
        ("25-Nov-2026 14:00:00", False),
        ("24-Nov-2026 15:30:00", True),
        ("24-Nov-2026 15:29:59", False),
        ("", False),
        ("invalid", False),
    ],
)
def test_material_filing_window(stamp, accepted):
    result = explain(service(nse=NSE(announcements=[filing(stamp)])))
    assert (result["cause_type"] == "filing") == accepted


def test_weekend_and_explicit_holiday_anchor_no_weekday_guess():
    history = History()
    for attr in ("stock", "market", "sector"):
        frame = getattr(history, attr)
        setattr(
            history, attr, frame[~frame.session.isin(pd.to_datetime(["2026-11-23", "2026-11-24"]))]
        )
    nse = NSE(announcements=[filing("21-Nov-2026 08:00:00")])
    result = explain(service(history=history, nse=nse))
    assert result["cause_type"] == "filing"
    kwargs = nse.calls[0][2]
    assert kwargs == dict(symbol="INFY", from_date=date(2026, 11, 20), to_date=date(2026, 11, 25))


def test_priority_filings_skip_lower_sources():
    nse = NSE(announcements=[filing()], actions=RuntimeError("private path"))
    fetcher = Mock(side_effect=RuntimeError("secret"))
    result = explain(service(nse=nse, fetcher=fetcher))
    assert result["source_type"] == "likely_catalyst"
    assert [call[0] for call in nse.calls] == ["announcements"]
    fetcher.assert_not_called()


def test_routine_compliance_skipped_and_board_event_beats_news():
    row = filing()
    row["desc"], row["attchmntText"] = "Compliance certificate", "Regulation 74(5)"
    event = dict(
        bm_symbol="INFY",
        sm_name="Infosys Limited",
        bm_desc="Board meeting results outcome",
        bm_purpose="Results",
        bm_date="25-Nov-2026",
        bm_timestamp="25-Nov-2026 08:30:00",
        attachment="https://nsearchives.nseindia.com/board.pdf",
    )
    fetcher = Mock(return_value=[news()])
    result = explain(service(nse=NSE(announcements=[row], board_meetings=[event]), fetcher=fetcher))
    assert result["cause_type"] == "event" and result["source_type"] == "likely_catalyst"
    fetcher.assert_not_called()


def test_date_only_corporate_action_not_a_publication_timestamp():
    action = dict(
        symbol="INFY",
        comp="Infosys Limited",
        subject="Dividend",
        exDate="25-Nov-2026",
        recDate="26-Nov-2026",
    )
    result = explain(service(nse=NSE(actions=[action]), fetcher=lambda url: [news()]))
    assert result["cause_type"] == "news"


@pytest.mark.parametrize(
    "title,accepted",
    [
        ("INFY announces results", True),
        ("infosys LIMITED reports", True),
        ("NotInfosysOther quarterly results", False),
        ("IT industry rallies", False),
        ("Limited announces results", False),
    ],
)
def test_news_company_specific_identity(title, accepted):
    result = explain(service(fetcher=lambda url: [news(title=title)]))
    assert (result["cause_type"] == "news") == accepted


def test_news_query_encodes_quoted_company_not_arbitrary_url():
    fetcher = Mock(return_value=[])
    svc = service(fetcher=fetcher)
    svc.explain("NSE:INFY", "Infosys Limited & NSE?")
    url = fetcher.call_args.args[0]
    assert urlsplit(url).hostname == "news.google.com"
    assert parse_qs(urlsplit(url).query)["q"] == ['"Infosys Limited & NSE?" NSE']


def test_all_sources_fail_does_not_promote_technical_and_sanitizes_errors():
    nse = NSE(
        **{
            key: RuntimeError("C:/secret/password")
            for key in ("announcements", "actions", "board_meetings")
        }
    )
    result = explain(service(nse=nse, fetcher=Mock(side_effect=RuntimeError("token=secret"))))
    assert result["cause_type"] == "unexplained"
    assert "All sources unreachable" in " ".join(result["notes"])
    for source in ("announcements", "actions", "board_meetings", "news"):
        assert any(source in note for note in result["notes"])
    assert "secret" not in json.dumps(result)


def test_successful_empty_sources_allow_prior_rsi_technical():
    history = History(returns(bm=1.0, bs=0.0, current=(7.0, 2.0, 2.0)))
    # Rising pre-session prices guarantee an independently known RSI=100.
    history.stock["close"] = np.r_[np.linspace(100, 200, len(history.stock) - 1), 214.0]
    for col, factor in [("open", 1), ("high", 1.01), ("low", 0.99)]:
        history.stock[col] = history.stock.close * factor
    result = explain(service(history=history))
    assert result["cause_type"] == "technical"
    assert "RSI" in result["primary_cause"] and "entering" in result["primary_cause"]


def test_failure_and_429_reserve_news_budget_until_300_seconds():
    tick = [1000.0]
    fetcher = Mock(side_effect=RuntimeError("429 secret"))
    svc = service(fetcher=fetcher, monotonic=lambda: tick[0])
    first = explain(svc)
    tick[0] += 299
    assert explain(svc)["notes"] == first["notes"]
    assert fetcher.call_count == 1
    tick[0] += 1
    explain(svc)
    assert fetcher.call_count == 2


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://user:password@news.google.com/a",
        "https://example.com/<script>",
        "file:///secret",
        "https://example.com/\x00",
        "https://example.com/\x7f",
    ],
)
def test_unsafe_source_url_is_never_returned(url):
    row = filing()
    row["attchmntFile"] = url
    result = explain(service(nse=NSE(announcements=[row])))
    assert result["cause_type"] != "filing"
    assert url not in json.dumps(result)


def test_output_no_nan_html_emoji_and_exact_disclaimer():
    row = filing()
    row["desc"] = "<b>Financial Results</b> \U0001f4c8"
    result = explain(service(nse=NSE(announcements=[row])))
    text = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert not has_emoji(text) and "<b>" not in text
    assert result["disclaimer"] == DISCLAIMER
    assert result["data_as_of"] == "2026-11-25T15:30:00+05:30"
    assert result["stale"] is False
    assert result["source_type"] in (
        "likely_catalyst",
        "possible_catalyst",
        "contributing_factor",
        "none",
    )
    assert "caused by" not in text.lower()


def test_missing_benchmark_current_never_defaults_to_fabricated_market():
    history = History()
    history.market = history.market.iloc[:-1]
    nse = NSE()
    result = explain(service(history=history, nse=nse))
    assert result["model"] == "unavailable"
    assert result["market_contribution"] is None
    assert result["stale"] is True and result["notes"]
    assert nse.calls == []


def test_unknown_sector_omitted_with_note_and_no_invented_requests():
    nse = NSE()
    result = explain(service(nse=nse))
    assert "NIFTY BANK" not in nse.calls
    assert any("sector" in note.lower() for note in result["notes"])
    assert result["sector_contribution"] == 0.0


def test_runtime_constituent_cache_seven_days_and_last_verified():
    tick = [1000.0]
    nse = NSE(list_equity_stocks_by_index={"data": [{"symbol": "INFY"}]})
    svc = service(nse=nse, sector_indices=("nifty bank",), monotonic=lambda: tick[0])
    result = explain(svc)
    assert result["sector_mapping"] == {"index": "nifty bank", "last_verified": "2026-11-25"}
    tick[0] += 7 * 86400 - 1
    explain(svc)
    assert sum(c[0] == "list_equity_stocks_by_index" for c in nse.calls) == 1
    tick[0] += 1
    explain(svc)
    assert sum(c[0] == "list_equity_stocks_by_index" for c in nse.calls) == 2


def test_invalid_symbol_rejected_before_sources():
    history, nse = History(), NSE()
    svc = service(history=history, nse=nse)
    with pytest.raises(ValueError):
        svc.explain("https://127.0.0.1")
    assert history.calls == [] and nse.calls == []


def test_injected_services_need_no_optional_dependencies(monkeypatch):
    original = builtins.__import__

    def restricted(name, *args, **kwargs):
        if name.split(".")[0] in ("nse", "yfinance", "feedparser", "httpx"):
            raise ModuleNotFoundError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", restricted)
    result = explain(service(nse=NSE(announcements=[filing()])))
    assert result["cause_type"] == "filing"


def test_native_feed_boundary_bounded_bytes_no_redirects(monkeypatch):
    import feedparser
    import httpx

    content = b"<rss/>"

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        status_code = 200

        def iter_bytes(self):
            return iter([content])

    stream = Mock(return_value=Response())
    parser = Mock(return_value=SimpleNamespace(entries=[]))
    monkeypatch.setattr(httpx, "stream", stream)
    monkeypatch.setattr(feedparser, "parse", parser)
    assert module()._fetch_feed("https://news.google.com/rss/search?q=INFY") == []
    assert stream.call_args.kwargs["timeout"] == 10
    assert stream.call_args.kwargs["follow_redirects"] is False
    parser.assert_called_once_with(content)
    Response.iter_bytes = lambda self: iter([b"x" * (1024 * 1024 + 1)])
    with pytest.raises(ValueError):
        module()._fetch_feed("https://news.google.com/rss/search?q=INFY")
    assert parser.call_count == 1


def test_missing_previous_benchmark_does_not_bridge_to_an_older_session():
    history = History()
    history.market = history.market.drop(history.market.index[-2])
    result = explain(service(history=history))
    assert result["model"] == "unavailable"
    assert result["market_contribution"] is None and result["residual"] is None


@pytest.mark.parametrize("missing_prior", [True, False])
@pytest.mark.parametrize("future_stock", [False, True])
def test_reference_gap_move_never_bridges_newer_observed_stock_session(missing_prior, future_stock):
    history = History()
    history.stock = history.stock.tail(3).copy()
    history.market = history.market.tail(3).copy()
    for frame, closes in (
        (history.stock, np.array([100.0, 110.0, 121.0])),
        (history.market, np.array([200.0, 220.0, 242.0])),
    ):
        for column, factor in [("open", 1), ("high", 1.01), ("low", 0.99), ("close", 1)]:
            frame[column] = closes * factor
    if missing_prior:
        history.market = history.market.drop(history.market.index[-2])
    if future_stock:
        future = history.stock.iloc[-1:].copy()
        future["session"], future["close"] = pd.Timestamp("2026-11-27"), 999.0
        history.stock = pd.concat([history.stock, future], ignore_index=True)
    nse, fetcher = NSE(), Mock(return_value=[])
    svc = module().MoveExplainerService(
        history, nse, news_fetcher=fetcher, clock=lambda: datetime(2026, 11, 26, 16, tzinfo=IST)
    )
    result = explain(svc)
    if missing_prior:
        assert result["move_pct"] is None
        assert result["model"] == "unavailable"
        assert (
            result["market_contribution"]
            is result["sector_contribution"]
            is result["residual"]
            is None
        )
        assert result["cause_type"] == "unexplained" and result["sources"] == []
        assert any(
            "reference session" in note.lower() and "2026-11-24" in note for note in result["notes"]
        )
        assert result["stale"] is True
    else:
        assert result["move_pct"] == pytest.approx(10)
        assert result["model"] == "market_only_default"
        assert result["market_contribution"] == pytest.approx(10)
        assert result["residual"] == pytest.approx(0)
        assert result["stale"] is False
    assert result["session_date"] == "2026-11-25"
    assert result["data_as_of"] == "2026-11-25T15:30:00+05:30"
    assert result["data_sources"] == ["synthetic test reference"]
    assert nse.calls == []
    fetcher.assert_not_called()
    json.dumps(result, allow_nan=False)


def test_bollinger_break_uses_prior_bands_previous20_volume_and_no_future():
    history = History()
    closes = np.array([100.0 + i % 2 for i in range(len(history.stock))])
    closes[-1] = 110.0
    history.stock["close"] = closes
    for col, factor in [("open", 1), ("high", 1.01), ("low", 0.99)]:
        history.stock[col] = closes * factor
    history.stock.loc[history.stock.index[-1], "volume"] = 1001.0
    result = explain(service(history=history))
    assert result["cause_type"] == "technical"
    assert "Bollinger" in result["primary_cause"]
    history.stock.loc[history.stock.index[-1], "volume"] = 1000.0
    no_volume = explain(service(history=history))
    assert no_volume["cause_type"] == "unexplained"
    future = history.stock.iloc[-1:].copy()
    future["session"], future["close"] = pd.Timestamp("2026-11-26"), 1e6
    history.stock = pd.concat([history.stock, future], ignore_index=True)
    assert explain(service(history=history)) == no_volume


def test_explicit_wrong_filing_identity_cannot_match_company_text():
    row = filing()
    row["symbol"], row["sm_name"] = "OTHER", "Infosys Limited"
    result = explain(service(nse=NSE(announcements=[row])))
    assert result["cause_type"] != "filing"


def test_news_utc_conversion_and_ineligible_naive_timestamp():
    result = explain(service(fetcher=lambda url: [news("Wed, 25 Nov 2026 04:00:00 GMT")]))
    assert result["cause_type"] == "news"
    assert result["sources"][0]["pub_date"] == "2026-11-25T09:30:00+05:30"
    result = explain(service(fetcher=lambda url: [news("2026-11-25T08:00:00")]))
    assert result["cause_type"] != "news"


def test_verified_configured_rss_fallback_is_material_and_correctly_attributed():
    fetcher = Mock(return_value=[news(title="INFY financial results")])
    result = explain(
        service(
            nse=NSE(announcements=RuntimeError("private")),
            fetcher=fetcher,
            nse_rss_urls=("https://nsearchives.nseindia.com/content/verified-test.xml",),
        )
    )
    assert result["cause_type"] == "filing"
    assert result["sources"][0]["source"] == "NSE RSS"
    assert result["source_type"] == "likely_catalyst"
    assert any(note == "announcements source unreachable" for note in result["notes"])
    assert fetcher.call_count == 1


@pytest.mark.parametrize(
    "ineligible",
    [
        news(title="INFY trading window compliance for financial results"),
        news(title="INFY business update"),
        news("2026-11-24T15:29:59+05:30", title="INFY financial results"),
        news("2026-11-25T09:50:00+05:30", title="INFY financial results"),
        news("2026-11-25T08:00:00", title="INFY financial results"),
        news(title="Other Company financial results"),
        dict(news(title="INFY financial results"), symbol="OTHER"),
    ],
)
def test_rss_scans_past_routine_or_ineligible_items_to_material_filing(ineligible):
    url = "https://nsearchives.nseindia.com/content/verified-test.xml"
    material = news("Wed, 25 Nov 2026 04:00:00 GMT", title="INFY dividend approval")
    fetcher = Mock(side_effect=lambda requested: [ineligible, material] if requested == url else [])
    result = explain(
        service(
            nse=NSE(announcements=RuntimeError("offline")), fetcher=fetcher, nse_rss_urls=(url,)
        )
    )
    assert result["cause_type"] == "filing"
    assert result["source_type"] == "likely_catalyst"
    assert result["sources"] == [
        dict(
            title="INFY dividend approval",
            url=material["link"],
            source="NSE RSS",
            pub_date="2026-11-25T09:30:00+05:30",
        )
    ]
    fetcher.assert_called_once_with(url)


def test_google_news_keeps_general_company_headlines_without_filing_materiality_filter():
    row = news(title="INFY trading window compliance")
    result = explain(service(fetcher=lambda url: [row]))
    assert result["cause_type"] == "news" and result["source_type"] == "possible_catalyst"
    assert result["sources"][0]["title"] == row["title"]
    assert result["sources"][0]["source"] == "Google News RSS"


def test_one_failed_source_and_successful_empty_others_not_all_unreachable():
    result = explain(service(nse=NSE(announcements=RuntimeError("private"))))
    assert not any("All sources unreachable" in note for note in result["notes"])
    assert "announcements source unreachable" in result["notes"]


def test_event_non_results_is_only_possible_catalyst():
    event = dict(
        bm_symbol="INFY",
        bm_desc="Dividend",
        bm_purpose="Dividend approval",
        bm_timestamp="25-Nov-2026 08:30:00",
        attachment="https://example.com/board.pdf",
    )
    result = explain(service(nse=NSE(board_meetings=[event])))
    assert result["cause_type"] == "event" and result["source_type"] == "possible_catalyst"


def test_native_news_429_caches_failure_and_missing_feedparser_is_safe(monkeypatch):
    import httpx

    tick = [1000.0]
    response = httpx.Response(429, request=httpx.Request("GET", "https://news.google.com/"))
    stream = Mock(
        side_effect=httpx.HTTPStatusError("private", request=response.request, response=response)
    )
    monkeypatch.setattr(httpx, "stream", stream)
    svc = module().MoveExplainerService(
        History(),
        NSE(),
        monotonic=lambda: tick[0],
        clock=lambda: datetime(2026, 11, 25, 16, tzinfo=IST),
    )
    first = explain(svc)
    assert "news source temporarily unavailable" in first["notes"]
    assert explain(svc) == first
    assert stream.call_count == 1
    original = builtins.__import__

    def restricted(name, *args, **kwargs):
        if name == "feedparser":
            raise ModuleNotFoundError("feedparser")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", restricted)
    tick[0] += 300
    assert "news source temporarily unavailable" in explain(svc)["notes"]
    assert stream.call_count == 1  # Dependency fails before any transport.


def test_unverified_feed_urls_not_invented_and_ssrf_target_rejected():
    nse = NSE(announcements=RuntimeError("offline"))
    result = explain(service(nse=nse))
    assert any("RSS" in note and "verification pending" in note for note in result["notes"])
    with pytest.raises(ValueError):
        service(nse_rss_urls=("http://127.0.0.1/private",))
