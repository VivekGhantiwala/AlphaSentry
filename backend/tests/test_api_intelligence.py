"""Offline Phase 4 contracts: real composition, synthetic history, no sockets."""

from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from _text_checks import has_emoji
from alphasentry.api import create_app
from alphasentry.intelligence_contracts import DISCLAIMER, IST
from alphasentry.repository import LocalRepository
from fastapi.testclient import TestClient

pytestmark = pytest.mark.strict_offline(asgi=True)


class Clock:
    now = datetime(2026, 11, 25, 16, tzinfo=IST)
    tick = 0.0

    def advance(self, seconds):
        self.tick += seconds
        self.now += timedelta(seconds=seconds)


class History:
    def __init__(self, clock):
        self.clock = clock
        self.calls = []
        self.closed = 0
        self.fail = False
        self.missing_benchmark = False
        sessions = pd.bdate_range(end="2026-11-24", periods=280)
        close = 100 + np.arange(280) * 0.1 + np.sin(np.arange(280) / 3)
        self.frame = pd.DataFrame(
            dict(
                symbol="NSE:ALPHA",
                session=sessions,
                open=close,
                high=close + 2,
                low=close - 2,
                close=close,
                volume=100000,
            )
        )

    def envelope(self, symbol):
        frame = self.frame.copy()
        frame["symbol"] = symbol
        return dict(
            bars=frame,
            data_as_of="2026-11-24T15:30:00+05:30",
            data_sources=["Synthetic adjusted history"],
            price_adjustment="auto_adjust=True",
            analysis_session="2026-11-24",
            stale=False,
            calendar_uncertain=False,
            error=None,
        )

    def history(self, symbol):
        self.calls.append(symbol)
        if self.fail:
            raise OSError("C:/private/secret/provider detail")
        return self.envelope(symbol)

    def index_history(self, index):
        self.calls.append(index)
        if self.missing_benchmark:
            raise RuntimeError("secret")
        return self.envelope("NSE:NIFTY 50")

    def close(self):
        self.closed += 1


class Movers:
    def __init__(self, clock):
        self.clock = clock
        self.calls = []
        self.closed = 0
        self.state = "closed"
        self.last_close = "2026-11-24T15:30:00+05:30"
        self.stamp = self.last_close
        self.uncertain = False

    def market_context(self):
        return dict(
            market_state=self.state,
            market_closed=self.state == "closed",
            calendar_uncertain=self.uncertain,
            last_completed_session_close=self.last_close,
        )

    def snapshot(self, direction, limit):
        self.calls.append((direction, limit))
        return dict(
            **self.market_context(),
            data_as_of=self.stamp,
            stale=False,
            data_sources=["Synthetic NSE universe"],
            universe="nifty 500",
            error=None,
            diagnostics=dict(invalid_rows=0, aggregate_rows=1),
            retrieved_at=self.stamp,
            items=[
                dict(
                    symbol="NSE:ALPHA",
                    ltp=9999,
                    change_pct=2 if direction == "gainers" else -2,
                    volume=20000,
                    data_as_of=self.stamp,
                )
            ],
        )

    def summary(self):
        value = self.snapshot("gainers", 20)
        value.pop("items")
        value.update(advances=2, declines=1, unchanged=0, members=3)
        return value

    def close(self):
        self.closed += 1


class Explainer:
    def __init__(self):
        self.calls = []

    def explain(self, symbol, name):
        self.calls.append((symbol, name))
        return dict(
            symbol=symbol,
            session_date="2026-11-24",
            move_pct=1.2,
            primary_cause="No published catalyst identified before this move.",
            cause_type="unexplained",
            source_type="none",
            supporting_factors=[],
            sources=[],
            disclaimer=DISCLAIMER,
            data_as_of="2026-11-24T15:30:00+05:30",
            data_sources=["Synthetic history"],
            stale=False,
            sector_mapping=None,
            betas=dict(market=1.0, sector=0.0),
            market_contribution=0.5,
            sector_contribution=0.0,
            residual=0.7,
            z_score=0.6,
            residual_significant=False,
            model="ols",
            n_observations=60,
            notes=["News unavailable; no causal attribution"],
        )


@pytest.fixture
def setup(tmp_path):
    # Import in the test body so RED is an assertion about the missing feature, not collection.
    import importlib.util

    assert importlib.util.find_spec("alphasentry.intelligence_api") is not None, (
        "Phase 4 API missing"
    )
    from alphasentry.intelligence_api import IntelligenceService

    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            dict(
                cash=[["NSE", s, s + " Industries"] for s in ("ALPHA", "M&M", "BAJAJ-AUTO")],
                indices=[["NSE", "INDEX", "Test index"]],
                derivatives=[],
            )
        ),
        encoding="utf-8",
    )
    repo = LocalRepository(catalog, tmp_path / "experiments", public_history=False)
    clock = Clock()
    history, movers, explainer = History(clock), Movers(clock), Explainer()
    owner = IntelligenceService(
        repo,
        movers=movers,
        history=history,
        explainer=explainer,
        clock=lambda: clock.now,
        monotonic=lambda: clock.tick,
    )
    app = create_app(repo, intelligence_service=owner, run_scheduler=False)
    return SimpleNamespace(
        repo=repo,
        clock=clock,
        history=history,
        movers=movers,
        explainer=explainer,
        owner=owner,
        app=app,
        client=TestClient(app, client=("192.0.2.10", 1234)),
    )


def test_feature_exists():
    import importlib.util

    assert importlib.util.find_spec("alphasentry.intelligence_api") is not None, (
        "Phase 4 API missing"
    )


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


@pytest.mark.parametrize(
    "path",
    [
        "/api/market/gainers",
        "/api/market/losers",
        "/api/market/summary",
        "/api/analysis/NSE:ALPHA",
        "/api/analysis/NSE:ALPHA/why",
    ],
)
def test_routes_typed_success(setup, path):
    response = setup.client.get(path)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["data_as_of"] == setup.movers.stamp
    assert data["data_sources"] and isinstance(data["stale"], bool)
    assert not any(has_emoji(s) for s in strings(data))
    if "/analysis/" in path:
        assert data["disclaimer"] == DISCLAIMER


@pytest.mark.parametrize("missing_prior", [True, False])
@pytest.mark.parametrize("suffix", ["", "/why"])
def test_reference_gap_http_preserves_null_return_and_valid_stock_metadata(
    setup, monkeypatch, missing_prior, suffix
):
    from alphasentry.move_explainer import MoveExplainerService

    setup.clock.now = datetime(2026, 11, 26, 16, tzinfo=IST)
    setup.history.frame = setup.history.frame.tail(3).copy()
    setup.history.frame["session"] = pd.to_datetime(["2026-11-23", "2026-11-24", "2026-11-25"])
    for column, offset in [("open", 0), ("close", 0), ("high", 2), ("low", -2)]:
        setup.history.frame[column] = np.array([100.0, 110.0, 121.0]) + offset
    original_envelope = setup.history.envelope

    def envelope(symbol):
        result = original_envelope(symbol)
        result.update(analysis_session="2026-11-25", data_as_of="2026-11-25T15:30:00+05:30")
        if symbol == "NSE:NIFTY 50" and missing_prior:
            result["bars"] = result["bars"].drop(result["bars"].index[-2])
        return result

    monkeypatch.setattr(setup.history, "envelope", envelope)
    setup.movers.last_close = "2026-11-25T15:30:00+05:30"
    setup.owner._explainer = MoveExplainerService(
        setup.history,
        setup.movers,
        news_fetcher=lambda url: pytest.fail(
            "No evidence cascade for an unavailable or market-driven move"
        ),
        clock=lambda: setup.clock.now,
    )
    response = setup.client.get("/api/analysis/NSE:ALPHA" + suffix)
    assert response.status_code == 200, response.text
    data = response.json()
    field = "move_pct" if suffix else "change_pct"
    if missing_prior:
        assert data[field] is None
        if suffix:
            assert data["model"] == "unavailable" and data["residual"] is None
            assert data["cause_type"] == "unexplained" and data["sources"] == []
            assert any(
                "reference session" in note.lower() and "2026-11-24" in note
                for note in data["notes"]
            )
        else:
            assert data["change_note"]["reason"] == "missing_previous_reference_session"
            assert data["change_note"]["missing_date"] == "2026-11-24"
    else:
        assert data[field] == pytest.approx(10)
    if suffix:
        assert data["session_date"] == "2026-11-25"
    else:
        assert data["price"] == 121
        assert [bar["close"] for bar in data["bars"]] == [100, 110, 121]
        assert data["analysis_session"] == "2026-11-25"
    assert data["data_as_of"] == "2026-11-25T15:30:00+05:30"
    assert data["data_sources"]
    assert data["disclaimer"] == DISCLAIMER
    json.dumps(data, allow_nan=False)


@pytest.mark.parametrize(
    "symbol,expected",
    [
        ("INFY", 422),
        ("BSE:ALPHA", 422),
        ("NSE:UNKNOWN", 404),
        ("NSE:INDEX", 422),
        ("NSE:bad", 422),
        ("NSE:A.B", 422),
    ],
)
@pytest.mark.parametrize("suffix", ["", "/why"])
def test_identity_before_upstream(setup, symbol, expected, suffix):
    response = setup.client.get("/api/analysis/" + symbol + suffix)
    assert response.status_code == expected
    assert set(response.json()) >= {"error"}
    assert set(response.json()["error"]) == {"code", "message"}
    assert setup.history.calls == setup.explainer.calls == setup.movers.calls == []


@pytest.mark.parametrize("symbol", ["M&M", "BAJAJ-AUTO"])
def test_special_symbols_preserved_at_service_boundary(setup, symbol):
    response = setup.client.get("/api/analysis/NSE:" + symbol)
    assert response.status_code == 200
    assert "NSE:" + symbol in setup.history.calls
    assert response.json()["symbol"] == "NSE:" + symbol


@pytest.mark.parametrize("limit", ["0", "51", "-1", "x", "1.5"])
@pytest.mark.parametrize("direction", ["gainers", "losers"])
def test_limits_rejected_without_io(setup, direction, limit):
    response = setup.client.get("/api/market/" + direction, params={"limit": limit})
    assert response.status_code == 422
    assert "error" in response.json()
    assert not setup.movers.calls


@pytest.mark.parametrize("limit", [1, 20, 50])
def test_limit_forwarded(setup, limit):
    assert setup.client.get("/api/market/gainers", params={"limit": limit}).status_code == 200
    assert setup.movers.calls == [("gainers", limit)]


def test_limiter_shared_cached_direct_host_and_exact_boundary(setup):
    for i in range(5):
        path = "/api/analysis/NSE:ALPHA" + ("/why" if i % 2 else "")
        assert setup.client.get(path, headers={"X-Forwarded-For": str(i)}).status_code == 200
    setup.clock.advance(0.2)
    response = setup.client.get("/api/analysis/NSE:ALPHA")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    setup.clock.advance(59.7)
    response = setup.client.get("/api/analysis/NSE:ALPHA/why")
    assert response.status_code == 429 and response.headers["Retry-After"] == "1"
    other = TestClient(setup.app, client=("192.0.2.11", 1))
    assert other.get("/api/analysis/NSE:ALPHA").status_code == 200
    setup.clock.advance(0.1)
    assert setup.client.get("/api/analysis/NSE:ALPHA").status_code == 200


def test_cache_five_minutes_and_timestamp(setup):
    first = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert first["price"] != 9999  # never use the raw LTP for adjusted price
    setup.clock.advance(299)
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["data_as_of"] == first["data_as_of"]
    assert setup.history.calls.count("NSE:ALPHA") == 1
    setup.clock.advance(1)
    assert setup.client.get("/api/analysis/NSE:ALPHA").status_code == 200
    assert setup.history.calls.count("NSE:ALPHA") == 2


@pytest.mark.parametrize(
    "path", ["/api/analysis/NSE:ALPHA", "/api/analysis/NSE:ALPHA/why", "/api/market/gainers"]
)
def test_cache_freshness_recalculated(setup, path):
    # Seed the daily analysis cache after its session is eligible. Reposition the
    # fake clock only to isolate its read-time freshness rule around 15 minutes.
    if path == "/api/analysis/NSE:ALPHA":
        assert setup.client.get(path).status_code == 200
    setup.clock.now = datetime(2026, 11, 24, 15, 44, tzinfo=IST)
    setup.movers.state = "live"
    assert setup.client.get(path).json()["stale"] is False
    setup.clock.advance(60)
    assert setup.client.get(path).json()["stale"] is False  # exactly 15 minutes
    setup.clock.advance(1)
    assert setup.client.get(path).json()["stale"] is True


def test_closed_freshness_and_calendar_uncertainty(setup):
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["stale"] is False
    setup.movers.last_close = "2026-11-25T15:30:00+05:30"
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["stale"] is True
    setup.movers.last_close = setup.movers.stamp
    setup.movers.uncertain = True
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["stale"] is True


def test_missing_benchmark_explicit_and_summary_null(setup):
    setup.history.missing_benchmark = True
    data = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert data["regime"]["state"] == "unavailable" and data["regime"]["warning"]
    summary = setup.client.get("/api/market/summary").json()
    assert summary["nifty_level"] is summary["nifty_change_pct"] is None
    assert summary["market_regime"]["state"] == "unavailable"
    assert summary["notes"] and summary["stale"]


@pytest.mark.parametrize("failure", ["exception", "empty"])
def test_missing_benchmark_stays_stale_on_first_response_and_cache_hit(setup, failure):
    if failure == "exception":
        setup.history.missing_benchmark = True
    else:
        original = setup.history.index_history

        def empty(index):
            value = original(index)
            value["bars"] = value["bars"].iloc[:0]
            return value

        setup.history.index_history = empty
    first = setup.client.get("/api/analysis/NSE:ALPHA")
    setup.clock.advance(10)
    cached = setup.client.get("/api/analysis/NSE:ALPHA")
    assert first.status_code == cached.status_code == 200
    values = [first.json(), cached.json()]
    assert setup.history.calls == ["NSE:ALPHA", "NIFTY 50"]
    for value in values:
        assert value["regime"]["state"] == "unavailable" and value["regime"]["warning"]
        assert value["regime"]["as_of"] is None
        assert value["price"] == pytest.approx(setup.history.frame.close.iloc[-1])
        assert value["data_sources"] == ["Synthetic adjusted history"]
        assert value["data_as_of"] == "2026-11-24T15:30:00+05:30"
    assert [value["stale"] for value in values] == [True, True]


def test_summary_conservative_time_and_adjusted_level(setup):
    setup.movers.stamp = "2026-11-25T10:00:00+05:30"
    data = setup.client.get("/api/market/summary").json()
    assert data["data_as_of"] == "2026-11-24T15:30:00+05:30"
    assert data["nifty_level"] == pytest.approx(setup.history.frame.close.iloc[-1])
    assert data["nifty_change_pct"] == pytest.approx(
        (setup.history.frame.close.iloc[-1] / setup.history.frame.close.iloc[-2] - 1) * 100
    )
    assert data["members"] == 3


def test_outage_sanitized_and_last_good(setup):
    setup.history.fail = True
    response = setup.client.get("/api/analysis/NSE:ALPHA")
    assert response.status_code == 503
    assert set(response.json()["error"]) == {"code", "message"}
    assert "secret" not in response.text and "C:/" not in response.text
    setup.history.fail = False
    original = setup.client.get("/api/analysis/NSE:ALPHA").json()
    setup.clock.advance(300)
    setup.history.fail = True
    cached = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert cached["stale"] and cached["data_as_of"] == original["data_as_of"]
    assert cached["price"] == original["price"]


def test_rejected_stock_null_risk(setup):
    setup.history.frame.loc[:, ["open", "high", "low", "close"]] = [100.0, 101.0, 99.0, 100.0]
    data = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert not data["is_investable"] and data["rejection_reasons"]
    assert data["targets"] is data["stop_loss"] is data["risk_reward"] is None


def test_clean_boundary_text(setup):
    # Escape sequences keep actual emoji out of production/test source text.
    setup.repo._catalog()
    from dataclasses import replace

    setup.repo._instruments[0] = replace(setup.repo._instruments[0], name="Alpha \U0001f4c8 \u00a9")
    original = setup.explainer.explain

    def explain(*args):
        value = original(*args)
        value["notes"].append("Unavailable \u26a0\ufe0f")
        return value

    setup.explainer.explain = explain
    assert not any(
        has_emoji(s) or "\u00a9" in s
        for s in strings(setup.client.get("/api/analysis/NSE:ALPHA").json())
    )
    assert not any(
        has_emoji(s) for s in strings(setup.client.get("/api/analysis/NSE:ALPHA/why").json())
    )


def test_files_mode_no_provider_creation_and_legacy_errors(setup, monkeypatch):
    import alphasentry.intelligence_api as module

    def forbidden(*args, **kwargs):
        raise AssertionError("files mode constructed provider")

    monkeypatch.setattr(module, "MarketMoversService", forbidden)
    monkeypatch.setattr(module, "IntelligenceHistoryService", forbidden)
    client = TestClient(create_app(setup.repo, run_scheduler=False))
    for path in [
        "/api/market/gainers",
        "/api/market/summary",
        "/api/analysis/NSE:ALPHA",
        "/api/analysis/NSE:ALPHA/why",
    ]:
        response = client.get(path)
        assert response.status_code == 503 and "error" in response.json()
    assert client.get("/api/market/status").status_code == 200
    assert client.get("/api/bars/NSE:UNKNOWN", params={"as_of": "2026-11-24"}).json() == {
        "detail": "Instrument not found."
    }


@pytest.mark.parametrize("missing_optional", [False, True])
@pytest.mark.parametrize("explicit_explainer", [False, True])
def test_files_mode_partial_injection_never_defaults_to_news_provider(
    setup, monkeypatch, missing_optional, explicit_explainer
):
    import builtins

    import alphasentry.move_explainer as module
    from alphasentry.intelligence_api import IntelligenceService

    if missing_optional:
        original_import = builtins.__import__

        def no_optional(name, *args, **kwargs):
            if name.split(".")[0] in ("nse", "yfinance", "feedparser"):
                raise ModuleNotFoundError("not installed")
            return original_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", no_optional)

    benchmark = setup.history.envelope("NSE:NIFTY 50")
    setup.history.index_history = lambda index: benchmark
    setup.history.frame.loc[279, ["open", "high", "low", "close"]] *= 1.08
    decomposition = module.calculate_decomposition(
        setup.history.frame,
        benchmark["bars"],
        None,
        session=setup.history.frame.session.iloc[-1].date(),
    )
    assert decomposition["residual_significant"] is True
    provider_calls = []

    def forbidden_feed(url):
        provider_calls.append(url)
        raise RuntimeError("Default provider boundary reached")

    monkeypatch.setattr(module, "_fetch_feed", forbidden_feed)

    def offline_feed(url):
        raise RuntimeError("Offline news unavailable")

    explainer = (
        module.MoveExplainerService(
            setup.history, setup.movers, news_fetcher=offline_feed, clock=lambda: setup.clock.now
        )
        if explicit_explainer
        else None
    )
    owner = IntelligenceService(
        setup.repo,
        movers=setup.movers,
        history=setup.history,
        explainer=explainer,
        clock=lambda: setup.clock.now,
    )
    with TestClient(
        create_app(setup.repo, intelligence_service=owner, run_scheduler=False)
    ) as client:
        response = client.get("/api/analysis/NSE:ALPHA/why")
    assert provider_calls == [], "Files mode reached the default RSS provider boundary"
    assert response.status_code == (200 if explicit_explainer else 503), response.text
    if explicit_explainer:
        data = response.json()
        assert data["residual_significant"] is True
        assert data["cause_type"] == "unexplained" and data["sources"] == []
        assert "No news data available. All sources unreachable." in data["notes"]
    else:
        assert response.json()["error"]["code"] == "upstream_unavailable"
    assert setup.history.closed == setup.movers.closed == 0


def test_caller_owned_injected_service_not_closed(setup):
    with TestClient(setup.app):
        pass
    assert setup.history.closed == setup.movers.closed == 0


def test_owner_closes_only_its_shared_graph(setup, monkeypatch):
    import alphasentry.intelligence_api as module

    setup.repo.public_history = True
    constructed = []

    def history_factory(**kwargs):
        constructed.append(kwargs["nse_service"])
        return setup.history

    monkeypatch.setattr(module, "MarketMoversService", lambda **kwargs: setup.movers)
    monkeypatch.setattr(module, "IntelligenceHistoryService", history_factory)
    app = create_app(setup.repo, run_scheduler=False)
    with TestClient(app) as client:
        assert setup.history.closed == setup.movers.closed == 0
        assert client.get("/api/analysis/NSE:ALPHA").status_code == 200
    assert constructed == [setup.movers]
    assert setup.history.closed == setup.movers.closed == 1


def test_schema_paths_and_concrete_analysis(setup):
    schema = setup.app.openapi()
    for path in [
        "/api/market/gainers",
        "/api/market/losers",
        "/api/market/summary",
        "/api/analysis/{symbol}",
        "/api/analysis/{symbol}/why",
    ]:
        assert path in schema["paths"]
        assert schema["paths"][path]["get"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["$ref"]
    analysis = schema["components"]["schemas"]["AnalysisResponse"]["properties"]
    assert analysis["technical_score"]["$ref"]
    assert analysis["regime"]["$ref"]


def test_movers_public_context_reuses_holiday_clock(tmp_path):
    from alphasentry.market_movers import MarketMoversService

    now = datetime(2026, 11, 28, 12, tzinfo=IST)  # Saturday
    service = MarketMoversService(state_dir=tmp_path, clock=lambda: now)
    service._holidays = {datetime(2026, 11, 27).date()}
    context = service.market_context()
    assert context["market_state"] == "closed"
    assert context["last_completed_session_close"] == "2026-11-26T15:30:00+05:30"
    assert context["calendar_uncertain"]


def test_shared_freshness_rejects_naive_timestamps():
    from alphasentry.intelligence_contracts import is_stale

    with pytest.raises(ValueError):
        is_stale(
            datetime(2026, 11, 24),
            now=datetime.now(IST),
            market_state="live",
            last_completed_session_close=datetime.now(IST),
        )


@pytest.mark.parametrize(
    "state,age_seconds,want_stale",
    [
        ("unknown", 60, True),
        ("unavailable", 60, True),
        (None, 60, True),
        ("live", 900, False),
        ("live", 901, True),
        ("closed", 1800, False),
        ("closed", 1801, True),
        ("pre_market", 1800, False),
        ("pre_market", 1801, True),
    ],
)
def test_shared_freshness_supported_states_only(state, age_seconds, want_stale):
    from alphasentry.intelligence_contracts import is_stale

    now = datetime(2026, 11, 25, 16, tzinfo=IST)
    assert (
        is_stale(
            now - timedelta(seconds=age_seconds),
            now=now,
            market_state=state,
            last_completed_session_close=datetime(2026, 11, 25, 15, 30, tzinfo=IST),
            calendar_uncertain=False,
            source_unavailable=False,
        )
        is want_stale
    )


def test_no_network_guard_blocks_both_methods():
    with socket.socket() as sock:
        for method in (sock.connect, sock.connect_ex):
            with pytest.raises(AssertionError, match="must not connect"):
                method(("127.0.0.1", 9))


def test_summary_today_is_excluded_and_prior_level_stale_live(setup):
    setup.clock.now = datetime(2026, 11, 24, 14, tzinfo=IST)
    setup.movers.state = "live"
    data = setup.client.get("/api/market/summary").json()
    assert data["nifty_level"] == pytest.approx(setup.history.frame.close.iloc[-2])
    assert data["data_as_of"] == "2026-11-23T15:30:00+05:30"
    assert data["stale"]


def test_analysis_excludes_today_and_does_not_mutate_history(setup):
    original = setup.history.frame.copy(deep=True)
    setup.clock.now = datetime(2026, 11, 24, 14, tzinfo=IST)
    data = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert data["analysis_session"] == "2026-11-23"
    assert data["price"] == pytest.approx(original.close.iloc[-2])
    pd.testing.assert_frame_equal(original, setup.history.frame)


def test_cautious_targets_preserved_with_exact_caution(setup, monkeypatch):
    import alphasentry.technical as technical

    profile = technical.score_profile

    def cautious(inputs):
        # Real scoring produces 43; no hard reject, and real target/stop engine runs.
        return profile(
            dict(
                close=100,
                volume=100,
                previous_volume_mean_20=100,
                rsi_14=55,
                atr_14=2,
                adx_14=26,
                plus_di_14=2,
                minus_di_14=1,
            )
        )

    assert cautious({})["technical_score"]["label"] == "Cautious"
    monkeypatch.setattr(technical, "score_profile", cautious)
    data = setup.client.get("/api/analysis/NSE:ALPHA").json()
    assert data["is_investable"] and data["technical_score"]["label"] == "Cautious"
    assert data["caution"] and data["targets"] is not None and data["stop_loss"] is not None
    assert data["disclaimer"] == DISCLAIMER


def test_real_explainer_output_fits_schema_without_optional_news(setup):
    from alphasentry.move_explainer import MoveExplainerService

    def no_news(*args):
        raise RuntimeError("offline")

    setup.owner._explainer = MoveExplainerService(
        setup.history, setup.movers, news_fetcher=no_news, clock=lambda: setup.clock.now
    )
    response = setup.client.get("/api/analysis/NSE:ALPHA/why")
    assert response.status_code == 200, response.text
    assert response.json()["model"] == "ols"


def test_missing_optional_extras_503_not_import_failure(setup, monkeypatch):
    import builtins

    original = builtins.__import__

    def no_optional(name, *args, **kwargs):
        if name.split(".")[0] in ("nse", "yfinance", "feedparser"):
            raise ModuleNotFoundError("not installed")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_optional)
    setup.repo.public_history = True
    client = TestClient(create_app(setup.repo, run_scheduler=False))
    for path in ("/api/market/gainers", "/api/analysis/NSE:ALPHA"):
        assert client.get(path).status_code == 503


def test_owner_close_finally_releases_nse_after_history_failure(setup):
    setup.owner._owned = [setup.history, setup.movers]

    def fail():
        raise OSError("shutdown failed")

    setup.history.close = fail
    with pytest.raises(OSError):
        setup.owner.close()
    assert setup.movers.closed == 1
    setup.owner.close()
    assert setup.movers.closed == 1


def test_lifespan_closes_owner_after_scheduler_await_failure(setup, monkeypatch):
    import asyncio

    import alphasentry.api as api

    class FailedTask:
        def __await__(self):
            async def fail():
                raise RuntimeError("scheduler shutdown failure")

            return fail().__await__()

    def create_task(coroutine):
        coroutine.close()
        return FailedTask()

    monkeypatch.setattr(api.asyncio, "create_task", create_task)
    app = create_app(setup.repo, run_scheduler=True)
    owner = app.state.intelligence_service

    async def run():
        async with app.router.lifespan_context(app):
            pass

    with pytest.raises(RuntimeError, match="scheduler shutdown failure"):
        asyncio.run(run())
    assert owner._closed


def test_why_missing_reference_is_safe_503(setup):
    setup.explainer.explain = lambda *args: dict(data_as_of=None)
    response = setup.client.get("/api/analysis/NSE:ALPHA/why")
    assert response.status_code == 503
    assert response.json()["disclaimer"] == DISCLAIMER


def test_cached_provider_error_remains_stale(setup):
    original = setup.history.history

    def stale(symbol):
        result = original(symbol)
        result["error"] = dict(code="unavailable", message="private path")
        return result

    setup.history.history = stale
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["stale"]
    setup.clock.advance(10)
    assert setup.client.get("/api/analysis/NSE:ALPHA").json()["stale"]


def test_serialized_files_contain_new_paths(setup):
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "backend/openapi.json").read_text(encoding="utf-8"))
    generated = (root / "frontend/src/api/schema.ts").read_text(encoding="utf-8")
    for path in (
        "/api/market/gainers",
        "/api/market/losers",
        "/api/market/summary",
        "/api/analysis/{symbol}",
        "/api/analysis/{symbol}/why",
    ):
        assert path in schema["paths"]
        assert path in generated
