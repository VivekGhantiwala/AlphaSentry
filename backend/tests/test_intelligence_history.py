"""Adjusted daily history, synthetic data only; all external boundaries replaced."""

import importlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.strict_offline


@pytest.fixture(autouse=True)
def isolated_yahoo_budget(monkeypatch, tmp_path):
    # A new provider cache directory must not be the budget owner in production.
    monkeypatch.setattr(
        module(), "_YAHOO_BUDGET_PATH", tmp_path / "yahoo-budget.json", raising=False
    )
    monkeypatch.setattr(module(), "_YAHOO_STATE_ERROR", False, raising=False)
    monkeypatch.setattr(module(), "_YAHOO_LAST_START", float("-inf"), raising=False)
    # Isolate independent tests only; never reset shared deadlines between clients.
    monkeypatch.setattr(module(), "_YAHOO_COOLDOWN", None, raising=False)


def module():
    try:
        return importlib.import_module("alphasentry.intelligence_history")
    except ModuleNotFoundError as exc:
        if exc.name == "alphasentry.intelligence_history":
            pytest.fail("Missing Phase 2 adjusted history service")
        raise


class Clock:
    def __init__(self):
        self.now = datetime.fromisoformat("2026-11-25T16:00:00+05:30")
        self.tick = 1000.0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.advance(seconds)

    def advance(self, seconds):
        self.tick += seconds
        self.now += timedelta(seconds=seconds)


def frame():
    # Last row is deliberately current-day and must not enter analysis.
    return pd.DataFrame(
        dict(
            Open=[100.0, 110.0, 120.0],
            High=[102.0, 112.0, 122.0],
            Low=[98.0, 108.0, 118.0],
            Close=[101.0, 111.0, 121.0],
            Volume=[1000, 2000, 3000],
        ),
        index=pd.DatetimeIndex(
            ["2026-11-20", "2026-11-24", "2026-11-25"], tz="Asia/Kolkata", name="Date"
        ),
    )


class Ticker:
    def __init__(self, symbol, provider):
        self.ticker = symbol
        self.provider = provider

    def history(self, **kwargs):
        self.provider.calls.append((self.ticker, kwargs))
        self.provider.starts.append(self.provider.clock.tick)
        if self.provider.fail:
            raise self.provider.fail
        return self.provider.frame.copy()

    def get_history_metadata(self):
        return dict(self.provider.metadata, symbol=self.provider.identity or self.ticker)


class Provider:
    def __init__(self, clock):
        self.clock = clock
        self.frame = frame()
        self.metadata = dict(
            currency="INR",
            exchangeTimezoneName="Asia/Kolkata",
            instrumentType="EQUITY",
            exchangeName="NSI",
        )
        self.identity = None
        self.calls, self.starts = [], []
        self.fail = None

    def factory(self, symbol):
        return Ticker(symbol, self)


def service(tmp_path, **kwargs):
    clock = Clock()
    provider = Provider(clock)
    obj = module().IntelligenceHistoryService(
        state_dir=tmp_path,
        ticker_factory=provider.factory,
        clock=lambda: clock.now,
        monotonic=lambda: clock.tick,
        sleep=clock.sleep,
        **kwargs,
    )
    return obj, provider, clock


@pytest.mark.parametrize(
    "symbol,ticker",
    [("NSE:INFY", "INFY.NS"), ("NSE:M&M", "M&M.NS"), ("NSE:BAJAJ-AUTO", "BAJAJ-AUTO.NS")],
)
def test_adjusted_two_year_daily_basis_identity_and_today_exclusion(tmp_path, symbol, ticker):
    obj, provider, _ = service(tmp_path)
    assert not provider.calls
    result = obj.history(symbol)
    assert result["error"] is None
    assert provider.calls == [
        (
            ticker,
            dict(
                period="2y",
                interval="1d",
                auto_adjust=True,
                timeout=10,
                actions=False,
                repair=False,
            ),
        )
    ]
    assert result["bars"]["close"].tolist() == [101.0, 111.0]
    assert result["bars"]["symbol"].tolist() == [symbol, symbol]
    assert result["bars"]["session"].dt.strftime("%Y-%m-%d").tolist() == [
        "2026-11-20",
        "2026-11-24",
    ]
    assert result["data_as_of"] == "2026-11-24T15:30:00+05:30"
    assert result["analysis_session"] == "2026-11-24"
    assert result["price_adjustment"] == "yahoo_auto_adjust"
    assert result["currency"] == "INR" and result["timezone"] == "Asia/Kolkata"
    assert result["provider_symbol"] == ticker and result["data_sources"] == [
        "Yahoo Finance via yfinance"
    ]
    assert result["stale"] and result["calendar_uncertain"]


@pytest.mark.parametrize("bad", ["INFY", "BSE:INFY", "NSE:../INFY", "NSE:NIFTY 50", None])
def test_invalid_stock_identity_rejected_before_provider(tmp_path, bad):
    obj, provider, _ = service(tmp_path)
    with pytest.raises(ValueError):
        obj.history(bad)
    assert not provider.calls


def test_single_flight_cache_spacing_and_deep_copy(tmp_path):
    obj, provider, clock = service(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: obj.history("NSE:INFY"), range(10)))
    assert len(provider.calls) == 1
    results[0]["bars"].loc[0, "close"] = -100
    assert obj.history("NSE:INFY")["bars"].loc[0, "close"] == 101
    obj.history("NSE:M&M")
    assert provider.starts == [1000.0, 1001.0]
    assert clock.sleeps == [1.0]


def test_failure_and_rate_limit_global_cooldown_preserves_cache_time(tmp_path):
    obj, provider, clock = service(tmp_path)
    cached = obj.history("NSE:INFY")
    clock.advance(300)
    provider.fail = module()._TransferFailure("provider_rate_limited")
    failed = obj.history("NSE:INFY")
    assert failed["bars"].equals(cached["bars"]) and failed["stale"]
    assert failed["error"]["code"] == "provider_rate_limited"
    assert failed["data_as_of"] == cached["data_as_of"]
    assert failed["retrieved_at"] == cached["retrieved_at"]
    assert obj.history("NSE:M&M")["error"]["code"] == "provider_rate_limited"
    clock.advance(299)
    obj.history("NSE:BAJAJ-AUTO")
    assert len(provider.calls) == 2
    clock.advance(1)
    provider.fail = None
    assert obj.history("NSE:INFY")["error"] is None
    assert len(provider.calls) == 3


@pytest.mark.parametrize("failure", [TimeoutError("timeout"), RuntimeError("private detail")])
def test_all_failures_consume_attempt_and_return_unavailable(tmp_path, failure):
    obj, provider, clock = service(tmp_path)
    provider.fail = failure
    result = obj.history("NSE:INFY")
    assert result["bars"].empty and result["error"] and result["stale"]
    assert result["data_as_of"] is None and result["retrieved_at"] is None
    assert "private detail" not in str(result)
    obj.history("NSE:INFY")
    assert len(provider.calls) == 1
    clock.advance(300)
    provider.fail = None
    assert obj.history("NSE:INFY")["error"] is None


@pytest.mark.parametrize(
    "kind",
    [
        "empty",
        "nan",
        "infinite",
        "negative_volume",
        "bad_ohlc",
        "duplicate_date",
        "intraday",
        "naive",
        "future",
        "wrong_tz",
        "missing_column",
        "bool_price",
        "bad_index",
    ],
)
def test_malformed_history_never_cached_as_success(tmp_path, kind):
    obj, provider, _ = service(tmp_path)
    bars = provider.frame
    if kind == "empty":
        bars = bars.iloc[:0]
    elif kind == "nan":
        bars.loc[bars.index[0], "Close"] = np.nan
    elif kind == "infinite":
        bars.loc[bars.index[0], "High"] = np.inf
    elif kind == "negative_volume":
        bars.loc[bars.index[0], "Volume"] = -1
    elif kind == "bad_ohlc":
        bars.loc[bars.index[0], "Low"] = 150
    elif kind == "duplicate_date":
        bars = pd.concat([bars, bars.iloc[:1]])
    elif kind == "intraday":
        bars.index += pd.Timedelta(hours=10)
    elif kind == "naive":
        bars.index = bars.index.tz_localize(None)
    elif kind == "future":
        bars.index += pd.Timedelta(days=100)
    elif kind == "wrong_tz":
        bars.index = bars.index.tz_convert("America/New_York")
    elif kind == "missing_column":
        bars = bars.drop(columns="Open")
    elif kind == "bool_price":
        bars = bars.astype({"Close": object})
        bars.loc[bars.index[0], "Close"] = True
    elif kind == "bad_index":
        bars.index = ["bad", "dates", "here"]
    provider.frame = bars
    result = obj.history("NSE:INFY")
    assert result["error"] and result["bars"].empty and result["data_as_of"] is None
    assert result["stale"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("symbol", "WRONG.NS"),
        ("currency", "USD"),
        ("exchangeTimezoneName", "America/New_York"),
        ("instrumentType", "FUTURE"),
        ("exchangeName", "NYQ"),
    ],
)
def test_provider_metadata_identity_currency_and_zone_fail_closed(tmp_path, field, value):
    obj, provider, _ = service(tmp_path)
    if field == "symbol":
        provider.identity = value
    else:
        provider.metadata[field] = value
    result = obj.history("NSE:INFY")
    assert result["bars"].empty and result["error"]


@pytest.mark.parametrize(
    "layout", ["field_first", "ticker_first", "multiple_tickers", "wrong_ticker"]
)
def test_multiindex_single_matching_ticker_only(tmp_path, layout):
    obj, provider, _ = service(tmp_path)
    base = provider.frame
    if layout in ("multiple_tickers", "wrong_ticker"):
        provider.frame = pd.concat({"OTHER.NS": base}, axis=1)
        if layout == "multiple_tickers":
            provider.frame = pd.concat({"INFY.NS": base, "OTHER.NS": base}, axis=1)
    elif layout == "ticker_first":
        provider.frame = pd.concat({"INFY.NS": base}, axis=1)
    else:
        provider.frame = pd.concat({"INFY.NS": base}, axis=1).swaplevel(axis=1)
    result = obj.history("NSE:INFY")
    if layout in ("multiple_tickers", "wrong_ticker"):
        assert result["bars"].empty and result["error"]
    else:
        assert result["error"] is None and result["bars"]["close"].tolist() == [101.0, 111.0]


@pytest.fixture(params=["simulated", "installed"])
def yahoo_transport(request, monkeypatch):
    """Always test the public seam; additionally characterize installed extras."""
    import sys
    from types import ModuleType, SimpleNamespace

    if request.param == "installed":
        pytest.importorskip("yfinance", reason="Optional installed transport characterization")
        curl = pytest.importorskip(
            "curl_cffi", reason="Optional installed transport characterization"
        )
        requests = importlib.import_module("curl_cffi.requests")
        return SimpleNamespace(
            CurlOpt=curl.CurlOpt, Session=requests.Session, Response=requests.Response
        )
    options = SimpleNamespace(TIMEOUT_MS="timeout_ms", CONNECTTIMEOUT_MS="connecttimeout_ms")

    class Session:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)
            self.impersonate = None

        def request(self, *args, **kwargs):
            raise AssertionError("Unexpected transfer; replace public request boundary")

        def get(self, url, **kwargs):
            return self.request("GET", url, **kwargs)

        def close(self):
            pass

    class RequestException(Exception):
        pass

    modules = {
        "curl_cffi": dict(CurlOpt=options),
        "curl_cffi.requests": dict(Session=Session),
        "curl_cffi.requests.exceptions": dict(RequestException=RequestException),
        "yfinance": dict(set_tz_cache_location=lambda path: None),
    }
    for name, attrs in modules.items():
        fake = ModuleType(name)
        fake.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, fake)
    return SimpleNamespace(CurlOpt=options, Session=Session, Response=SimpleNamespace)


def test_private_transport_supported_timeout_caps_auxiliary_requests(tmp_path, yahoo_transport):
    CurlOpt = yahoo_transport.CurlOpt
    session = module()._new_yahoo_session(tmp_path)
    try:
        assert session.timeout == 10
        assert session.curl_options[CurlOpt.TIMEOUT_MS] == 10000
        assert session.curl_options[CurlOpt.CONNECTTIMEOUT_MS] == 10000
        assert not session.impersonate
    finally:
        session.close()


@pytest.mark.parametrize("mapping", ["stdlib", "installed_yfinance"])
def test_lazy_history_metadata_mapping_without_intraday(monkeypatch, tmp_path, mapping):
    from collections import UserDict
    from types import SimpleNamespace

    if mapping == "installed_yfinance":
        # Optional upstream characterization; stdlib Mapping behavior always runs.
        HistoryMetadata = pytest.importorskip(
            "yfinance.scrapers.history", reason="Optional installed yfinance characterization"
        ).HistoryMetadata

    def metadata(ticker):
        raw = dict(ticker.provider.metadata, symbol=ticker.ticker)
        return (
            UserDict(raw)
            if mapping == "stdlib"
            else HistoryMetadata(SimpleNamespace(_history_metadata=raw))
        )

    monkeypatch.setattr(Ticker, "get_history_metadata", metadata)
    obj, _, _ = service(tmp_path)
    assert obj.history("NSE:INFY")["error"] is None


def test_supported_transport_caps_effective_timeout_even_when_auxiliary_asks_30(
    monkeypatch, tmp_path
):
    # The effective libcurl option-order assumption needs the optional real extra.
    pytest.importorskip("yfinance", reason="Optional installed curl/yfinance characterization")
    curl = pytest.importorskip("curl_cffi", reason="Optional installed libcurl characterization")
    Curl, CurlOpt = curl.Curl, curl.CurlOpt
    recorded = []
    original = Curl.setopt

    def capture(curl, option, value):
        recorded.append((option, value))
        return original(curl, option, value)

    class NoTransfer(RuntimeError):
        pass

    def stop(curl):
        raise NoTransfer("transport boundary reached without network")

    monkeypatch.setattr(Curl, "setopt", capture)
    monkeypatch.setattr(Curl, "perform", stop)
    session = module()._new_yahoo_session(tmp_path)
    try:
        with pytest.raises(NoTransfer):
            session.get("https://example.invalid/auxiliary", timeout=30)
        timeouts = [v for k, v in recorded if k == CurlOpt.TIMEOUT_MS]
        assert timeouts[0] == 30000 and timeouts[-1] == 10000
        assert [v for k, v in recorded if k == CurlOpt.CONNECTTIMEOUT_MS][-1] == 10000
    finally:
        session.close()


@pytest.mark.parametrize("failure", ["rate_limit", "timeout"])
def test_supported_session_blocks_library_fallback_transfers_for_300_seconds(
    monkeypatch, tmp_path, failure, yahoo_transport
):
    Session, Response = yahoo_transport.Session, yahoo_transport.Response
    clock = Clock()
    transfers = []

    def request(session, method, url, **kwargs):
        transfers.append(clock.tick)
        if failure == "timeout":
            raise TimeoutError("auxiliary request failed")
        response = Response()
        response.status_code = 429
        return response

    monkeypatch.setattr(Session, "request", request)
    from types import SimpleNamespace

    monkeypatch.setattr(
        module(), "clock_time", SimpleNamespace(monotonic=lambda: clock.tick, sleep=clock.sleep)
    )
    monkeypatch.setattr(module(), "_utc_now", lambda: clock.now.astimezone(UTC))
    session = module()._new_yahoo_session(tmp_path)
    try:
        with pytest.raises(module()._TransferFailure):
            session.get("https://example.invalid/auxiliary", timeout=30)
        with pytest.raises(module()._TransferFailure):
            session.get("https://example.invalid/chart", timeout=10)
        assert transfers == [1000.0]
        clock.advance(299)
        with pytest.raises(module()._TransferFailure):
            session.get("https://example.invalid/chart", timeout=10)
        assert len(transfers) == 1
        clock.advance(1)
        with pytest.raises(module()._TransferFailure):
            session.get("https://example.invalid/chart", timeout=10)
        assert transfers == [1000.0, 1300.0]
    finally:
        session.close()


def test_supported_session_spaces_every_auxiliary_transfer(monkeypatch, tmp_path, yahoo_transport):
    Session, Response = yahoo_transport.Session, yahoo_transport.Response
    from types import SimpleNamespace

    clock = Clock()
    starts = []

    def request(session, method, url, **kwargs):
        starts.append(clock.tick)
        response = Response()
        response.status_code = 200
        return response

    monkeypatch.setattr(Session, "request", request)
    monkeypatch.setattr(
        module(), "clock_time", SimpleNamespace(monotonic=lambda: clock.tick, sleep=clock.sleep)
    )
    monkeypatch.setattr(module(), "_utc_now", lambda: clock.now.astimezone(UTC))
    session = module()._new_yahoo_session(tmp_path)
    try:
        session.get("https://example.invalid/cookie")
        session.get("https://example.invalid/crumb")
        session.get("https://example.invalid/chart")
        assert starts == [1000.0, 1001.0, 1002.0]
    finally:
        session.close()


def test_close_prevents_new_reads_and_does_not_start_client(tmp_path):
    obj, provider, _ = service(tmp_path)
    obj.close()
    obj.close()
    result = obj.history("NSE:INFY")
    assert result["error"]["code"] == "service_closed"
    assert not provider.calls


def test_index_primary_schema_and_identity_no_adjustment_mixing(tmp_path):
    class NSE:
        def __init__(self):
            self.calls = []

        def read(self, method, **kwargs):
            self.calls.append((method, kwargs))
            return [
                dict(
                    EOD_INDEX_NAME="NIFTY 50",
                    EOD_TIMESTAMP="24-NOV-2026",
                    EOD_OPEN_INDEX_VAL=100,
                    EOD_HIGH_INDEX_VAL=102,
                    EOD_LOW_INDEX_VAL=98,
                    EOD_CLOSE_INDEX_VAL=101,
                    HIT_TRADED_QTY=1000,
                )
            ]

    nse = NSE()
    obj, provider, _ = service(tmp_path, nse_service=nse)
    result = obj.index_history("NIFTY 50")
    assert result["error"] is None and result["bars"]["symbol"].tolist() == ["NSE:NIFTY 50"]
    assert result["bars"]["close"].tolist() == [101.0]
    assert result["price_adjustment"] == "index_level_not_equity_adjusted"
    assert result["data_sources"] == ["NSE index history"]
    assert not provider.calls
    assert nse.calls[0][0] == "fetch_historical_index_data"
    assert nse.calls[0][1]["to_date"].isoformat() == "2026-11-24"


@pytest.mark.parametrize("failure", [None, TimeoutError("timeout"), RuntimeError("private detail")])
def test_injected_factory_without_optional_yfinance(monkeypatch, tmp_path, failure):
    import builtins

    original_import = builtins.__import__
    blocked = []

    def missing(name, *args, **kwargs):
        if name.split(".")[0] in ("yfinance", "curl_cffi"):
            blocked.append(name)
            raise ModuleNotFoundError("Optional provider is absent", name=name.split(".")[0])
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    obj, provider, clock = service(tmp_path)
    provider.fail = failure
    result = obj.history("NSE:INFY")
    assert not blocked
    if failure:
        assert result["bars"].empty and result["error"]["code"] == "provider_unavailable"
        assert "private detail" not in str(result)
        obj.history("NSE:M&M")
        assert len(provider.calls) == 1
        clock.advance(300)
        provider.fail = None
        assert obj.history("NSE:INFY")["error"] is None
    else:
        assert result["error"] is None and result["bars"]["close"].tolist() == [101.0, 111.0]
    obj.close()


def test_missing_optional_yfinance_returns_unavailable(monkeypatch, tmp_path):
    import builtins

    original_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name.split(".")[0] in ("yfinance", "curl_cffi", "nse"):
            raise ModuleNotFoundError("Optional provider is absent", name=name.split(".")[0])
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    clock = Clock()
    obj = module().IntelligenceHistoryService(
        state_dir=tmp_path, clock=lambda: clock.now, monotonic=lambda: clock.tick, sleep=clock.sleep
    )
    result = obj.history("NSE:INFY")
    assert result["bars"].empty and result["error"]["code"] == "provider_unavailable"
    clock.advance(300)
    result = obj.index_history("NIFTY 50")
    assert result["bars"].empty and result["error"]["code"] == "provider_unavailable"
    obj.close()


def test_real_provider_boundary_classifies_rate_limit_without_exception_import(
    monkeypatch, tmp_path
):
    import builtins
    import sys
    from types import ModuleType, SimpleNamespace

    class RateLimitError(Exception):
        pass

    clock = Clock()
    provider = Provider(clock)
    yf = ModuleType("yfinance")
    yf.Ticker = lambda identity, session: provider.factory(identity)
    exceptions = ModuleType("yfinance.exceptions")
    exceptions.YFRateLimitError = RateLimitError
    monkeypatch.setitem(sys.modules, "yfinance", yf)
    monkeypatch.setitem(sys.modules, "yfinance.exceptions", exceptions)
    session = SimpleNamespace(check_ready=lambda: None, close=lambda: None)
    monkeypatch.setattr(module(), "_new_yahoo_session", lambda *args, **kwargs: session)
    obj = module().IntelligenceHistoryService(
        state_dir=tmp_path, clock=lambda: clock.now, monotonic=lambda: clock.tick, sleep=clock.sleep
    )
    assert obj.history("NSE:INFY")["error"] is None
    clock.advance(300)
    original_import = builtins.__import__

    def fail_after_history(name, *args, **kwargs):
        if name == "yfinance.exceptions" and provider.fail is not None:
            raise AssertionError("Exception handling must not import optional packages")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_after_history)
    # Raise at the real provider method boundary, after its exception type was loaded.
    original_history = Ticker.history

    def limited(ticker, **kwargs):
        provider.fail = RateLimitError("private rate-limit response")
        return original_history(ticker, **kwargs)

    monkeypatch.setattr(Ticker, "history", limited)
    result = obj.history("NSE:INFY")
    assert result["error"]["code"] == "provider_rate_limited"
    assert result["bars"]["close"].tolist() == [101.0, 111.0]
    assert "private rate-limit response" not in str(result)
    obj.close()


def test_index_invalid_name_never_upstream(tmp_path):
    obj, provider, _ = service(tmp_path)
    with pytest.raises(ValueError):
        obj.index_history("made up index")
    assert not provider.calls


@pytest.fixture
def guarded_transport(monkeypatch, tmp_path, yahoo_transport):
    from types import SimpleNamespace

    clock = Clock()
    starts = []
    reply = SimpleNamespace(status_code=429, headers={})

    def request(session, method, url, **kwargs):
        starts.append(clock.tick)
        if isinstance(reply.status_code, Exception):
            raise reply.status_code
        response = yahoo_transport.Response()
        response.status_code, response.headers = reply.status_code, reply.headers
        return response

    monkeypatch.setattr(yahoo_transport.Session, "request", request)
    monkeypatch.setattr(module(), "_utc_now", lambda: clock.now.astimezone(UTC), raising=False)

    def session(cache="first"):
        return module()._new_yahoo_session(
            tmp_path / cache, monotonic=lambda: clock.tick, sleep=clock.sleep
        )

    return SimpleNamespace(clock=clock, starts=starts, reply=reply, session=session)


@pytest.mark.parametrize(
    "header,delay",
    [
        ("7200", 7200),
        ("Wed, 25 Nov 2026 12:30:00 GMT", 7200),
        (None, 300),
        ("private malformed header", 300),
        ("-7", 300),
        ("1.5", 300),
        ("0", 300),
        ("Wed, 25 Nov 2026 09:00:00 GMT", 300),
    ],
)
def test_retry_after_is_a_lower_bound_not_a_capped_delay(guarded_transport, header, delay):
    transport = guarded_transport
    if header is not None:
        transport.reply.headers = {"Retry-After": header}
    session = transport.session()
    with pytest.raises(module()._TransferFailure):
        session.get("https://example.invalid/crumb")
    transport.clock.advance(delay - 1)
    with pytest.raises(module()._TransferFailure):
        session.get("https://example.invalid/chart")
    assert transport.starts == [1000.0]
    transport.clock.advance(1)
    transport.reply.status_code = 200
    assert session.get("https://example.invalid/chart").status_code == 200
    assert transport.starts == [1000.0, 1000.0 + delay]
    session.close()


def test_sessions_share_backoff_cap_reset_and_spacing(guarded_transport):
    t = guarded_transport
    first, second = t.session(), t.session("fresh-probe-cache")
    for delay in (300, 600, 1200, 2400, 3600, 3600):
        with pytest.raises(module()._TransferFailure):
            first.get("https://example.invalid/crumb")
        count = len(t.starts)
        t.clock.advance(delay - 1)
        with pytest.raises(module()._TransferFailure):
            second.get("https://example.invalid/chart")
        assert len(t.starts) == count
        t.clock.advance(1)
    t.reply.status_code = 200
    first.get("https://example.invalid/chart")
    second.get("https://example.invalid/chart")
    assert t.starts[-1] - t.starts[-2] == 1
    t.reply.status_code = 429
    with pytest.raises(module()._TransferFailure):
        second.get("https://example.invalid/chart")
    t.clock.advance(300)
    t.reply.status_code = 200
    assert first.get("https://example.invalid/chart").status_code == 200
    first.close()
    second.close()


def assert_budget_rejected_after_process_restart(path, now, code):
    import subprocess
    import sys

    child = """
import sys
from pathlib import Path
from datetime import datetime
from alphasentry import intelligence_history as history
history._YAHOO_BUDGET_PATH = Path(sys.argv[1])
history._utc_now = lambda: datetime.fromisoformat(sys.argv[2])
try:
    history._yahoo_ready()
except history._TransferFailure as exc:
    print(exc.code)
else:
    raise AssertionError('Restart granted admission')
"""
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            child,
            str(path),
            now.astimezone(UTC).isoformat(),
        ],
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == code


def test_persisted_budget_survives_module_restart_and_new_cache(guarded_transport, monkeypatch):
    t = guarded_transport
    t.reply.headers = {"Retry-After": "7200", "Set-Cookie": "secret-cookie"}
    first = t.session()
    with pytest.raises(module()._TransferFailure):
        first.get("https://example.invalid/crumb?private-token")
    first.close()
    path = module()._YAHOO_BUDGET_PATH
    assert path.exists(), "A process restart must not discard the cooldown"
    saved = json.loads(path.read_text())
    assert saved["retry_at"] == "2026-11-25T12:30:00+00:00"
    assert saved["failure_count"] == 1
    assert_budget_rejected_after_process_restart(path, t.clock.now, "provider_rate_limited")
    assert not any(
        word in path.read_text() for word in ("secret", "Cookie", "private-token", "Retry-After")
    )
    # A fresh module namespace has no session/monotonic/global state from the writer.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "alphasentry._restarted_history", module().__file__
    )
    restarted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(restarted)
    monkeypatch.setattr(restarted, "_YAHOO_BUDGET_PATH", path)
    monkeypatch.setattr(restarted, "_utc_now", lambda: t.clock.now.astimezone(UTC))
    session = restarted._new_yahoo_session(
        path.parent / "another-cache", monotonic=lambda: t.clock.tick, sleep=t.clock.sleep
    )
    t.clock.advance(7199)
    with pytest.raises(restarted._TransferFailure) as exc:
        session.get("https://example.invalid/chart")
    assert exc.value.code == "provider_rate_limited"
    assert t.starts == [1000.0]
    t.clock.advance(1)
    t.reply.status_code = 200
    assert session.get("https://example.invalid/chart").status_code == 200
    session.close()


def test_concurrent_clients_reserve_one_failure_and_space_successes(guarded_transport):
    t = guarded_transport
    sessions = [t.session(str(i)) for i in range(6)]

    def read(session):
        try:
            return session.get("https://example.invalid/chart").status_code
        except module()._TransferFailure as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(read, sessions)) == ["provider_rate_limited"] * 6
    assert t.starts == [1000.0]
    t.clock.advance(300)
    t.reply.status_code = 200
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(read, sessions)) == [200] * 6
    assert t.starts == [1000.0, 1300.0, 1301.0, 1302.0, 1303.0, 1304.0, 1305.0]
    for session in sessions:
        session.close()


@pytest.mark.parametrize("state", ["malformed", "naive_deadline", "unreadable"])
def test_invalid_budget_fails_closed_without_transfers(guarded_transport, state):
    t = guarded_transport
    path = module()._YAHOO_BUDGET_PATH
    if state == "unreadable":
        path.mkdir()  # read_text raises, even on Windows/admin test runners.
    elif state == "naive_deadline":
        path.write_text(
            json.dumps(
                dict(
                    retry_at="2026-11-25T12:30:00",
                    failure_count=1,
                    code="provider_rate_limited",
                    last_transfer_at=None,
                    pending=False,
                )
            )
        )
    else:
        path.write_text("{broken private-cookie")
    session = t.session()
    with pytest.raises(module()._TransferFailure) as exc:
        session.get("https://example.invalid/chart")
    assert exc.value.code == "provider_budget_unavailable"
    assert not t.starts
    session.close()


@pytest.mark.parametrize("when", ["admission", "failure"])
def test_persistence_failure_blocks_all_further_transfers(guarded_transport, monkeypatch, when):
    t = guarded_transport
    first, second = t.session(), t.session("fresh")
    import os

    replace = os.replace
    writes = []

    def fail(source, target):
        writes.append(target)
        if when == "admission" or len(writes) == 2:
            raise OSError("private path or token must not escape")
        return replace(source, target)

    monkeypatch.setattr(os, "replace", fail)
    for session in (first, second):
        with pytest.raises(module()._TransferFailure) as exc:
            session.get("https://example.invalid/chart")
        assert exc.value.code == "provider_budget_unavailable"
        assert "private" not in str(exc.value)
    assert len(t.starts) == (0 if when == "admission" else 1)
    t.clock.advance(8000)
    if when == "failure":
        assert_budget_rejected_after_process_restart(
            module()._YAHOO_BUDGET_PATH, t.clock.now, "provider_budget_unavailable"
        )
    with pytest.raises(module()._TransferFailure):
        second.get("https://example.invalid/chart")
    assert len(t.starts) == (0 if when == "admission" else 1)
    first.close()
    second.close()


def test_recreated_service_stale_cache_and_swallowed_auxiliary_retry_time(
    guarded_transport, tmp_path
):
    t = guarded_transport
    provider = Provider(t.clock)
    obj = module().IntelligenceHistoryService(
        state_dir=tmp_path,
        ticker_factory=provider.factory,
        clock=lambda: t.clock.now,
        monotonic=lambda: t.clock.tick,
        sleep=t.clock.sleep,
    )
    cached = obj.history("NSE:INFY")
    obj._session = t.session()
    t.clock.advance(300)
    t.reply.headers = {"Retry-After": "7200", "Set-Cookie": "secret"}

    def swallowed(**kwargs):
        try:
            obj._session.get("https://example.invalid/crumb")
        except module()._TransferFailure:
            pass
        return provider.frame.copy()

    ticker = Ticker("INFY.NS", provider)
    ticker.history = swallowed
    obj._ticker_factory = lambda _: ticker
    result = obj.history("NSE:INFY")
    assert result["error"] == dict(
        code="provider_rate_limited",
        message="Intelligence history unavailable",
        retry_at="2026-11-25T12:35:00+00:00",
    )
    assert result["bars"].equals(cached["bars"])
    assert result["retrieved_at"] == cached["retrieved_at"]
    assert result["data_as_of"] == cached["data_as_of"]
    fresh = module().IntelligenceHistoryService(
        state_dir=tmp_path / "new-service",
        ticker_factory=provider.factory,
        clock=lambda: t.clock.now,
        monotonic=lambda: t.clock.tick,
        sleep=t.clock.sleep,
    )
    fresh._session = t.session("new-service-cache")
    assert fresh.history("NSE:M&M")["error"] == result["error"]
    assert len(t.starts) == 1
    assert "secret" not in str(result["error"]) and str(tmp_path) not in str(result["error"])
    obj.close()
    fresh.close()


@pytest.mark.parametrize("header,delay", [(None, 300), ("7200", 7200)])
def test_forward_wall_jump_keeps_shared_cooldown(guarded_transport, tmp_path, header, delay):
    t = guarded_transport
    if header is not None:
        t.reply.headers = {"Retry-After": header}
    first = t.session()
    with pytest.raises(module()._TransferFailure):
        first.get("https://example.invalid/crumb")
    first.close()
    t.clock.now += timedelta(hours=2)  # No elapsed monotonic time, despite UTC correction.
    second = t.session("new-client-after-clock-jump")
    with pytest.raises(module()._TransferFailure) as exc:
        second.get("https://example.invalid/chart")
    assert exc.value.code == "provider_rate_limited"
    assert t.starts == [1000.0]
    assert t.clock.tick == 1000.0
    provider = Provider(t.clock)
    fresh = module().IntelligenceHistoryService(
        state_dir=tmp_path / "fresh-service",
        ticker_factory=provider.factory,
        clock=lambda: t.clock.now,
        monotonic=lambda: t.clock.tick,
        sleep=t.clock.sleep,
    )
    fresh._session = t.session("fresh-service-cache")
    assert fresh.history("NSE:M&M")["error"]["code"] == "provider_rate_limited"
    assert not provider.calls and t.starts == [1000.0]
    fresh.close()
    t.clock.advance(delay - 1)
    with pytest.raises(module()._TransferFailure):
        second.check_ready()
    assert t.starts == [1000.0]
    t.clock.advance(1)
    t.reply.status_code = 200
    assert second.get("https://example.invalid/chart").status_code == 200
    assert t.starts == [1000.0, 1000.0 + delay]
    second.close()


@pytest.mark.parametrize(
    "header,delay",
    [
        ("Wed Nov 25 12:30:00 2026", 7200),
        ("Wednesday, 25-Nov-26 12:30:00 GMT", 7200),
        ("25 Nov 2026 12:30:00", 300),  # Email-style naive date is not HTTP asctime.
        ("Wed, 25 Nov 2026 12:30:00", 300),
        (datetime(2026, 11, 25, 12, 30), 300),
    ],
)
def test_asctime_retry_after_uses_utc_and_exact_boundary(guarded_transport, header, delay):
    t = guarded_transport
    assert t.clock.now.astimezone(UTC).isoformat() == "2026-11-25T10:30:00+00:00"
    t.reply.headers = {"Retry-After": header}
    first = t.session()
    with pytest.raises(module()._TransferFailure) as exc:
        first.get("https://example.invalid/crumb")
    assert exc.value.retry_at == t.clock.now.astimezone(UTC) + timedelta(seconds=delay)
    saved = json.loads(module()._YAHOO_BUDGET_PATH.read_text())
    assert saved["retry_at"] == exc.value.retry_at.isoformat()
    first.close()
    second = t.session("another-client")
    t.clock.advance(delay - 1)
    with pytest.raises(module()._TransferFailure):
        second.get("https://example.invalid/chart")
    assert t.starts == [1000.0]
    t.clock.advance(1)
    t.reply.status_code = 200
    assert second.get("https://example.invalid/chart").status_code == 200
    assert t.starts == [1000.0, 1000.0 + delay]
    second.close()


def test_restored_cooldown_maps_remaining_utc_once(guarded_transport, monkeypatch):
    t = guarded_transport
    t.reply.headers = {"Retry-After": "7200"}
    first = t.session()
    with pytest.raises(module()._TransferFailure):
        first.get("https://example.invalid/crumb")
    first.close()
    # A genuinely fresh module restores once into its own injected monotonic domain.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "alphasentry._fix1_restarted_history", module().__file__
    )
    restarted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(restarted)
    monkeypatch.setattr(restarted, "_YAHOO_BUDGET_PATH", module()._YAHOO_BUDGET_PATH)
    monkeypatch.setattr(restarted, "_utc_now", lambda: t.clock.now.astimezone(UTC))
    session = restarted._new_yahoo_session(
        module()._YAHOO_BUDGET_PATH.parent / "restored-cache",
        monotonic=lambda: t.clock.tick,
        sleep=t.clock.sleep,
    )
    with pytest.raises(restarted._TransferFailure):
        session.check_ready()
    # A backward jump and repeated checks must NOT remap/extend the monotonic deadline.
    t.clock.now -= timedelta(hours=1)
    with pytest.raises(restarted._TransferFailure):
        session.check_ready()
    t.clock.now += timedelta(hours=3)
    with pytest.raises(restarted._TransferFailure):
        session.check_ready()
    t.clock.advance(7199)
    with pytest.raises(restarted._TransferFailure):
        session.check_ready()
    assert t.starts == [1000.0]
    t.clock.advance(1)
    t.reply.status_code = 200
    assert session.get("https://example.invalid/chart").status_code == 200
    assert t.starts == [1000.0, 8200.0]
    session.close()


def test_wall_clock_jump_cannot_bypass_monotonic_transfer_spacing(guarded_transport):
    t = guarded_transport
    first, second = t.session(), t.session("other")
    t.reply.status_code = 200
    first.get("https://example.invalid/cookie")
    t.clock.now += timedelta(hours=2)  # Wall clock jumps, monotonic time does not.
    second.get("https://example.invalid/crumb")
    assert t.starts == [1000.0, 1001.0]
    first.close()
    second.close()


def test_metadata_auxiliary_failure_cannot_publish_success(guarded_transport, tmp_path):
    t = guarded_transport
    provider = Provider(t.clock)
    session = t.session()
    ticker = Ticker("INFY.NS", provider)

    def metadata():
        try:
            session.get("https://example.invalid/crumb")
        except module()._TransferFailure:
            pass
        return dict(provider.metadata, symbol="INFY.NS")

    ticker.get_history_metadata = metadata
    obj = module().IntelligenceHistoryService(
        state_dir=tmp_path,
        ticker_factory=lambda _: ticker,
        clock=lambda: t.clock.now,
        monotonic=lambda: t.clock.tick,
        sleep=t.clock.sleep,
    )
    obj._session = session
    result = obj.history("NSE:INFY")
    assert result["error"] is not None and result["error"]["code"] == "provider_rate_limited"
    assert result["bars"].empty
    assert len(t.starts) == 1
    obj.close()
