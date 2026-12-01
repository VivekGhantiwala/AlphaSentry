"""Synthetic provider-boundary regressions; no permitted/live records."""

import importlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.strict_offline

IST = ZoneInfo("Asia/Kolkata")


def module():
    try:
        return importlib.import_module("alphasentry.market_movers")
    except ModuleNotFoundError as exc:
        if exc.name == "alphasentry.market_movers":
            pytest.fail("Missing Phase 2 market movers service")
        raise


class Clock:
    def __init__(self, stamp="2026-11-25T10:00:00+05:30"):
        self.now = datetime.fromisoformat(stamp)
        self.tick = 1000.0

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.tick += seconds


def row(symbol="INFY", change=2, stamp="25-Nov-2026 10:00:00"):
    return dict(
        symbol=symbol, pChange=change, lastPrice=100, totalTradedVolume=1200, lastUpdateTime=stamp
    )


class Provider:
    def __init__(self):
        self.calls = []
        self.exits = 0
        self.payload = {
            "data": [
                row(),
                row("M&M", 4),
                row("BAJAJ-AUTO", -3),
                row("ZERO", 0),
                row("NIFTY 500", 50),
            ]
        }
        self.status_rows = [
            dict(market="Capital Market", marketStatus="Open", tradeDate="25-Nov-2026")
        ]
        self.holiday_rows = {"CM": []}
        self.fail = None

    def list_equity_stocks_by_index(self, index):
        self.calls.append(("members", index))
        if self.fail:
            raise self.fail
        return self.payload

    def status(self):
        self.calls.append(("status",))
        return self.status_rows

    def holidays(self):
        self.calls.append(("holidays",))
        return self.holiday_rows

    def exit(self):
        self.exits += 1


def service(tmp_path, clock=None, provider=None, **kwargs):
    clock = clock or Clock()
    provider = provider or Provider()
    factories = []

    def factory(**options):
        factories.append(options)
        return provider

    obj = module().MarketMoversService(
        client_factory=factory,
        state_dir=tmp_path,
        clock=lambda: clock.now,
        monotonic=lambda: clock.tick,
        **kwargs,
    )
    return obj, provider, clock, factories


def test_lazy_one_owner_real_fields_shared_universe_and_close(tmp_path):
    obj, provider, _, factories = service(tmp_path)
    assert factories == []
    up = obj.snapshot("gainers")
    down = obj.snapshot("losers", 1)
    assert [x["symbol"] for x in up["items"]] == ["NSE:M&M", "NSE:INFY"]
    assert [x["symbol"] for x in down["items"]] == ["NSE:BAJAJ-AUTO"]
    assert up["items"][0] == dict(
        symbol="NSE:M&M",
        ltp=100.0,
        change_pct=4.0,
        volume=1200,
        data_as_of="2026-11-25T10:00:00+05:30",
    )
    assert not up["stale"] and up["market_state"] == "live"
    assert up["universe"] == "nifty 500"
    assert len(factories) == 1 and factories[0]["timeout"] == 10
    assert factories[0] == dict(download_folder=tmp_path / "nse", timeout=10)
    assert sum(c[0] == "members" for c in provider.calls) == 1
    obj.close()
    obj.close()
    assert provider.exits == 1
    assert obj.snapshot("gainers")["error"]["code"] == "service_closed"
    assert len(factories) == 1


@pytest.mark.parametrize(
    "direction,limit",
    [("up", 20), ("gainers", 0), ("losers", 51), ("gainers", True), ("losers", 1.5)],
)
def test_invalid_request_never_constructs_client(tmp_path, direction, limit):
    obj, provider, _, factories = service(tmp_path)
    with pytest.raises(ValueError):
        obj.snapshot(direction, limit)
    assert not factories and not provider.calls


def test_live_ttl_failure_reservation_and_stale_cache(tmp_path):
    obj, provider, clock, _ = service(tmp_path)
    first = obj.snapshot("gainers")
    clock.advance(59)
    assert obj.snapshot("gainers")["retrieved_at"] == first["retrieved_at"]
    clock.advance(1)
    provider.fail = TimeoutError("private upstream details")
    failed = obj.snapshot("gainers")
    assert failed["items"] == first["items"] and failed["stale"]
    assert failed["data_as_of"] == first["data_as_of"]
    assert failed["retrieved_at"] == first["retrieved_at"]
    assert "private upstream details" not in str(failed)
    attempts = len(provider.calls)
    clock.advance(59)
    obj.snapshot("losers")
    assert len(provider.calls) == attempts
    clock.advance(1)
    provider.fail = None
    assert obj.snapshot("gainers")["error"] is None


@pytest.mark.parametrize(
    "stamp,want",
    [
        ("2026-11-25T09:05:00+05:30", "pre_market"),
        ("2026-11-25T10:00:00+05:30", "live"),
        ("2026-11-25T16:00:00+05:30", "closed"),
        ("2026-11-28T10:00:00+05:30", "closed"),
        ("2026-11-25T04:30:00+00:00", "live"),
    ],
)
def test_clock_fallback_is_ist_and_explicitly_uncertain(tmp_path, stamp, want):
    provider = Provider()
    provider.status_rows = {"malformed": True}
    obj, _, _, _ = service(tmp_path, Clock(stamp), provider)
    result = obj.snapshot("gainers")
    assert result["market_state"] == want
    assert result["market_closed"] == (want == "closed")
    assert result["calendar_uncertain"] and result["stale"]


def test_holiday_fallback_closes_market_and_failed_closed_refresh_once(tmp_path):
    provider = Provider()
    provider.status_rows = []
    provider.holiday_rows = {"CM": [{"tradingDate": "25-Nov-2026"}]}
    provider.fail = RuntimeError("failure")
    obj, _, clock, _ = service(tmp_path, provider=provider)
    assert obj.snapshot("gainers")["market_state"] == "closed"
    attempts = len(provider.calls)
    clock.advance(3600)
    assert obj.snapshot("losers")["stale"]
    assert len(provider.calls) == attempts


def test_closed_cache_never_refreshes_and_next_live_session_can(tmp_path):
    obj, provider, clock, _ = service(tmp_path)
    obj.snapshot("gainers")
    clock.advance(6 * 3600)
    calls = len(provider.calls)
    result = obj.snapshot("losers")
    assert result["market_closed"] and result["stale"]
    assert len(provider.calls) == calls
    clock.advance(18 * 3600)
    obj.snapshot("gainers")
    assert len(provider.calls) > calls


def test_concurrent_misses_single_flight_and_detached_results(tmp_path):
    obj, provider, _, factories = service(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: obj.snapshot("gainers"), range(12)))
    assert len(factories) == 1
    assert sum(c[0] == "members" for c in provider.calls) == 1
    results[0]["items"][0]["ltp"] = -1
    assert obj.snapshot("gainers")["items"][0]["ltp"] == 100
    assert obj.summary()["advances"] == 2
    assert obj.summary()["declines"] == 1
    assert obj.summary()["unchanged"] == 1


@pytest.mark.parametrize("bad", [None, [], {}, {"data": None}, {"data": "not rows"}])
def test_malformed_top_level_never_published(tmp_path, bad):
    provider = Provider()
    provider.payload = bad
    obj, _, _, _ = service(tmp_path, provider=provider)
    result = obj.snapshot("gainers")
    assert result["items"] == [] and result["stale"] and result["error"]
    assert result["data_as_of"] is None and result["retrieved_at"] is None


def test_invalid_individual_rows_diagnosed_and_aggregate_excluded(tmp_path):
    provider = Provider()
    provider.payload["data"] += [
        None,
        row("BAD SYMBOL"),
        row("BAD", float("nan")),
        dict(row("NEG"), totalTradedVolume=-1),
        dict(row("BOOL"), lastPrice=True),
    ]
    obj, _, _, _ = service(tmp_path, provider=provider)
    result = obj.snapshot("gainers")
    assert [r["symbol"] for r in result["items"]] == ["NSE:M&M", "NSE:INFY"]
    assert result["diagnostics"]["invalid_rows"] == 5
    assert result["diagnostics"]["aggregate_rows"] == 1


@pytest.mark.parametrize("stamp", [None, "not a date", "25-Nov-2026", "25-Nov-2026 11:00:00"])
def test_unknown_or_future_market_time_not_replaced_with_cache_time(tmp_path, stamp):
    provider = Provider()
    provider.payload = {"data": [row(stamp=stamp)]}
    obj, _, _, _ = service(tmp_path, provider=provider)
    result = obj.snapshot("gainers")
    assert result["items"][0]["data_as_of"] is None
    assert result["data_as_of"] is None and result["stale"]
    assert result["retrieved_at"] == "2026-11-25T10:00:00+05:30"


def test_lazy_close_before_first_read_never_constructs(tmp_path):
    obj, provider, _, factories = service(tmp_path)
    obj.close()
    assert not factories and provider.exits == 0


def test_original_local_and_repo_storage_rejected_without_creating_it():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for path in (root / ".local" / "new-cache", root / "provider-cache"):
        with pytest.raises(ValueError):
            module().MarketMoversService(state_dir=path)


def test_constructor_failure_is_one_attempt_per_budget(tmp_path):
    clock = Clock()
    attempts = []

    def factory(**kwargs):
        attempts.append(clock.tick)
        raise TimeoutError("constructor cookie request failed")

    obj = module().MarketMoversService(
        client_factory=factory,
        state_dir=tmp_path,
        clock=lambda: clock.now,
        monotonic=lambda: clock.tick,
    )
    assert obj.snapshot("gainers")["error"]
    assert attempts == [1000.0]
    obj.snapshot("losers")
    assert len(attempts) == 1
    clock.advance(60)
    obj.snapshot("gainers")
    assert attempts == [1000.0, 1060.0]


def test_confirmed_closed_status_reserves_empty_attempt_all_session(tmp_path):
    provider = Provider()
    provider.status_rows[0]["marketStatus"] = "Closed"
    provider.fail = TimeoutError("closed session provider unavailable")
    obj, _, clock, _ = service(tmp_path, provider=provider)
    assert obj.snapshot("gainers")["market_closed"]
    attempts = len(provider.calls)
    clock.advance(3600)
    assert obj.snapshot("losers")["market_closed"]
    assert len(provider.calls) == attempts


@pytest.mark.parametrize("failure", [None, "constructor", "read"])
def test_injected_factory_without_optional_nse(monkeypatch, tmp_path, failure):
    import builtins

    original_import = builtins.__import__
    blocked = []

    def import_without_nse(name, *args, **kwargs):
        if name.split(".")[0] == "nse":
            blocked.append(name)
            raise ModuleNotFoundError("Optional nse is absent", name="nse")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_nse)
    provider, clock, attempts = Provider(), Clock(), []
    if failure == "read":
        provider.fail = TimeoutError("member request failed")

    def factory(**options):
        attempts.append(options)
        if failure == "constructor":
            raise TimeoutError("cookie request failed")
        return provider

    obj = module().MarketMoversService(
        client_factory=factory,
        state_dir=tmp_path,
        clock=lambda: clock.now,
        monotonic=lambda: clock.tick,
    )
    result = obj.snapshot("gainers")
    assert len(attempts) == 1 and not blocked
    assert attempts[0] == dict(download_folder=tmp_path / "nse", timeout=10)
    if failure:
        assert result["items"] == [] and result["error"]["code"] == "provider_unavailable"
    else:
        assert [item["symbol"] for item in result["items"]] == ["NSE:M&M", "NSE:INFY"]
        assert result["error"] is None
    obj.snapshot("losers")
    assert len(attempts) == 1
    obj.close()
    assert provider.exits == (0 if failure == "constructor" else 1)


def test_missing_optional_nse_returns_unavailable(monkeypatch, tmp_path):
    import builtins

    original_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name.split(".")[0] == "nse":
            raise ModuleNotFoundError("Optional nse is absent", name="nse")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    clock = Clock()
    obj = module().MarketMoversService(state_dir=tmp_path, clock=lambda: clock.now)
    result = obj.snapshot("gainers")
    assert result["items"] == [] and result["error"]["code"] == "provider_unavailable"
    obj.close()


def test_default_nse_factory_disables_retries(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    settings = []
    provider = Provider()

    def factory(**options):
        settings.append(options)
        return provider

    monkeypatch.setitem(
        sys.modules, "nse", SimpleNamespace(NSE=factory, RetryConfig=SimpleNamespace)
    )
    clock = Clock()
    obj = module().MarketMoversService(state_dir=tmp_path, clock=lambda: clock.now)
    assert obj.snapshot("gainers")["error"] is None
    assert len(settings) == 1
    assert settings[0]["retry_config"].total == 0
    assert settings[0]["timeout"] == 10
    assert settings[0]["download_folder"] == tmp_path / "nse"
    obj.close()


def test_shared_read_serialized_and_closed_owner_rejected(tmp_path):
    obj, _, _, factories = service(tmp_path)
    assert obj.read("holidays") == {"CM": []}
    assert len(factories) == 1
    obj.close()
    with pytest.raises(RuntimeError):
        obj.read("holidays")
