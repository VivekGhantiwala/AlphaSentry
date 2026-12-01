"""Synthetic Upstox chart contracts, with external sockets blocked."""

import asyncio
import json
import sys
from datetime import UTC, datetime

import pytest
from alphasentry.prediction_service import PredictionService
from alphasentry.repository import LocalRepository
from alphasentry.stock_context import StockContextService
from fastapi.testclient import TestClient

pytestmark = pytest.mark.strict_offline(asgi=True)


TOKEN = "fixture.token.not-real"
SYMBOL = "NSE:ALPHA&CO"
BARS = "/api/bars/NSE:ALPHA%26CO"
MAPPING = {
    "trading_symbol": "ALPHA&CO",
    "segment": "NSE_EQ",
    "instrument_type": "EQ",
    "isin": "INX000A01010",
    "instrument_key": "NSE_EQ|INX000A01010",
}
NOW = datetime(2026, 11, 25, 20, tzinfo=UTC)  # Nov 26 in India
CANDLES = [
    ["2026-11-25T00:00:00+05:30", 110, 115, 109, 112, 1510, 0],
    ["2026-11-24T00:00:00+05:30", 100, 113, 97, 109, 1000, 0],
]


@pytest.fixture
def configured(monkeypatch, tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "cash": [
                    ["NSE", "ALPHA&CO", "Fixture"],
                    ["NSE", "OTHER", "Other"],
                    ["BSE", "ALPHA&CO", "Different exchange"],
                ],
                "indices": [["NSE", "NIFTY 50", "Index"]],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ALPHASENTRY_CATALOG_PATH", str(catalog))
    monkeypatch.setenv("ALPHASENTRY_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "files")
    monkeypatch.delenv("ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN", raising=False)
    from alphasentry import upstox
    from alphasentry.api import create_app

    monkeypatch.setattr(upstox, "_cooldown_until", 0.0)
    monkeypatch.setattr(upstox, "_next_transfer_at", 0.0, raising=False)
    monkeypatch.setattr(upstox, "_utc_now", lambda: NOW)
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "upstox")
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN", TOKEN)
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_INSTRUMENTS_JSON", json.dumps([MAPPING]))
    # Even if files are configured, Upstox charts must not read them as fallback.
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(tmp_path / "unread.csv"))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(tmp_path / "unread.json"))

    def forbidden(*args, **kwargs):
        raise AssertionError("Upstox charts must not use legacy history or context")

    monkeypatch.setattr(LocalRepository, "historical_bars", forbidden)
    monkeypatch.setattr(StockContextService, "inspect", forbidden)
    return create_app


@pytest.fixture
def transport(monkeypatch):
    httpx = pytest.importorskip(
        "httpx", reason="mock HTTP transport uses the optional intelligence stack"
    )
    sync_client, async_client = httpx.Client, httpx.AsyncClient
    requests = []
    options = []

    def use(handler, async_handler=None):
        def dispatch(request):
            requests.append(request)
            return handler(request)

        async def dispatch_async(request):
            if async_handler is None:
                return dispatch(request)
            requests.append(request)
            return await async_handler(request)

        def sync_factory(**kwargs):
            options.append(kwargs)
            return sync_client(transport=httpx.MockTransport(dispatch), **kwargs)

        def async_factory(**kwargs):
            options.append(kwargs)
            return async_client(transport=httpx.MockTransport(dispatch_async), **kwargs)

        monkeypatch.setattr(httpx, "Client", sync_factory)
        monkeypatch.setattr(httpx, "AsyncClient", async_factory)
        return requests, options

    return httpx, use


def get(client, path=BARS, *, cutoff="2026-11-25", limit=180):
    return client.get(path, params={"as_of": cutoff, "limit": limit})


def test_missing_token_fails_closed(configured, monkeypatch):
    monkeypatch.delenv("ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN")
    with TestClient(configured(run_scheduler=False)) as client:
        result = get(client)
        status = client.get("/api/market/status").json()
    assert result.status_code == 200
    assert result.json()["status"] == "unavailable"
    assert result.json()["bars"] == []
    assert not status["history_configured"] and not status["live_connected"]


def test_daily_candles_use_exact_instrument_and_ist_cutoff(configured, transport, monkeypatch):
    from alphasentry import upstox

    monkeypatch.setattr(upstox, "_utc_now", lambda: NOW)
    httpx, use = transport
    requests, options = use(
        lambda _: httpx.Response(200, json={"status": "success", "data": {"candles": CANDLES}})
    )
    with TestClient(configured(run_scheduler=False)) as client:
        response = get(client, cutoff="2026-11-30", limit=2)
        status = client.get("/api/market/status").json()
        schema = client.get("/openapi.json").text
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "available" and result["data_mode"] == "historical"
    assert result["as_of"] == "2026-11-30" and result["last_session"] == "2026-11-25"
    assert result["symbol"] == SYMBOL
    assert result["bars"] == [
        {"time": 1795478400, "open": 100, "high": 113, "low": 97, "close": 109, "volume": 1000},
        {"time": 1795564800, "open": 110, "high": 115, "low": 109, "close": 112, "volume": 1510},
    ]
    assert "Upstox" in result["source"] and "unverified" in result["price_adjustment"].lower()
    assert result["retrieved_at"] == "2026-11-25T20:00:00+00:00"
    assert status["history_configured"] and not status["live_connected"]
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == (
        "https://api.upstox.com/v3/historical-candle/"
        "NSE_EQ%7CINX000A01010/days/1/2026-11-25/2026-10-27"
    )
    assert requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert options[0]["trust_env"] is False and options[0]["follow_redirects"] is False
    assert TOKEN not in schema and TOKEN not in response.text


@pytest.mark.parametrize(
    "path,code",
    [
        ("/api/bars/NSE:UNKNOWN", 404),
        ("/api/bars/NSE:OTHER", 200),
        ("/api/bars/BSE:ALPHA%26CO", 200),
        ("/api/bars/NSE:NIFTY%2050", 200),
    ],
)
def test_rejects_unmapped_or_unsupported_instruments_without_transfer(configured, path, code):
    with TestClient(configured(run_scheduler=False)) as client:
        response = get(client, path)
    assert response.status_code == code
    if code == 200:
        assert response.json()["status"] == "unavailable"
        assert response.json()["bars"] == []


@pytest.mark.parametrize(
    "change", ["wrong_segment", "wrong_type", "wrong_isin", "duplicate", "invalid_json"]
)
def test_rejects_invalid_identity_configuration(configured, monkeypatch, change):
    records = {
        "wrong_segment": [{**MAPPING, "segment": "BSE_EQ"}],
        "wrong_type": [{**MAPPING, "instrument_type": "BE"}],
        "wrong_isin": [{**MAPPING, "isin": "INX000A01011"}],
        "duplicate": [MAPPING, {**MAPPING, "trading_symbol": "OTHER"}],
        "invalid_json": None,
    }[change]
    monkeypatch.setenv(
        "ALPHASENTRY_UPSTOX_INSTRUMENTS_JSON", "invalid" if records is None else json.dumps(records)
    )
    with TestClient(configured(run_scheduler=False)) as client:
        assert get(client).json()["status"] == "unavailable"
        assert not client.get("/api/market/status").json()["history_configured"]


def test_optional_dependency_absence_is_safe(configured, monkeypatch):
    monkeypatch.setitem(sys.modules, "httpx", None)
    with TestClient(configured(run_scheduler=False)) as client:
        assert get(client).json()["status"] == "unavailable"
        assert not client.get("/api/market/status").json()["history_configured"]


@pytest.mark.parametrize(
    "failure",
    [
        "401",
        "403",
        "redirect",
        "timeout",
        "oversized",
        "bad_json",
        "empty",
        "duplicate",
        "future",
        "invalid_ohlc",
        "naive_timestamp",
    ],
)
def test_provider_rejection_is_sanitized_without_retry(configured, transport, failure):
    httpx, use = transport

    def reply(request):
        if failure == "timeout":
            raise httpx.ReadTimeout(TOKEN, request=request)
        if failure in ("401", "403"):
            return httpx.Response(int(failure), text=TOKEN)
        if failure == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid/other"})
        if failure == "oversized":
            return httpx.Response(200, stream=httpx.ByteStream(b" " * (2**21)))
        if failure == "bad_json":
            return httpx.Response(200, text=TOKEN)
        row = CANDLES[-1]
        candles = {
            "empty": [],
            "duplicate": [row, row],
            "future": [["2026-11-26T00:00:00+05:30", *row[1:]]],
            "invalid_ohlc": [[row[0], 100, 90, 97, 109, 1000, 0]],
            "naive_timestamp": [["2026-11-24T00:00:00", *row[1:]]],
        }[failure]
        return httpx.Response(200, json={"status": "success", "data": {"candles": candles}})

    requests, _ = use(reply)
    with TestClient(configured(run_scheduler=False)) as client:
        response = get(client, cutoff="2026-11-30" if failure == "future" else "2026-11-25")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "unavailable" and result["bars"] == []
    assert result["last_session"] is None and result["unavailable_reason"]
    assert TOKEN not in response.text and "example.invalid" not in response.text
    assert len(requests) == 1


@pytest.mark.parametrize(
    "header,delay",
    [
        ("900", 900),
        ("Wed, 25 Nov 2026 20:15:00 GMT", 900),
        ("9" * 310, 300),
    ],
)
def test_throttle_does_not_retry_and_honors_provider_deadline(
    configured, transport, monkeypatch, header, delay
):
    from alphasentry import upstox

    tick = [250.0]
    monkeypatch.setattr(upstox, "_monotonic", lambda: tick[0])
    httpx, use = transport
    requests, _ = use(lambda _: httpx.Response(429, headers={"Retry-After": header}, text=TOKEN))
    with TestClient(configured(run_scheduler=False)) as client:
        first = get(client)
        assert len(requests) == 1
        tick[0] += delay - 1
        second = get(client)
        assert len(requests) == 1
        tick[0] += 1
        assert get(client).json()["status"] == "unavailable"
    assert len(requests) == 2
    for response in (first, second):
        assert response.json()["status"] == "unavailable"
        assert "rate limit" in response.json()["unavailable_reason"].lower()
        assert TOKEN not in response.text


def test_chart_reads_are_paced_without_retry(configured, transport, monkeypatch):
    from alphasentry import upstox

    tick = [250.0]
    monkeypatch.setattr(upstox, "_monotonic", lambda: tick[0])
    httpx, use = transport
    requests, _ = use(
        lambda _: httpx.Response(200, json={"status": "success", "data": {"candles": CANDLES}})
    )
    with TestClient(configured(run_scheduler=False)) as client:
        assert get(client).json()["status"] == "available"
        assert get(client).json()["status"] == "unavailable"
        assert len(requests) == 1
        tick[0] += 1
        assert get(client).json()["status"] == "available"
    assert len(requests) == 2


@pytest.mark.parametrize("stage", ["headers", "body"])
def test_total_transfer_deadline(configured, transport, monkeypatch, stage):
    from alphasentry import upstox

    monkeypatch.setattr(upstox, "_TRANSFER_TIMEOUT", 0.05, raising=False)
    httpx, use = transport
    payload = {"status": "success", "data": {"candles": CANDLES}}

    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"{"
            await asyncio.Event().wait()

    async def stall(_):
        if stage == "headers":
            await asyncio.Event().wait()
        return httpx.Response(200, stream=SlowStream())

    requests, _ = use(lambda _: httpx.Response(200, json=payload), stall)
    with TestClient(configured(run_scheduler=False)) as client:
        result = get(client).json()
    assert result["status"] == "unavailable"
    assert "timed out" in result["unavailable_reason"]
    assert len(requests) == 1


def test_chart_mode_does_not_start_legacy_scheduler_or_context(configured, monkeypatch):
    calls = []
    monkeypatch.setattr(PredictionService, "run_scheduled", lambda _: calls.append("scheduler"))

    def legacy_write(*args, **kwargs):
        calls.append("legacy write")
        raise ValueError("fixture blocks legacy Prediction writes")

    monkeypatch.setattr(PredictionService, "configure_schedule", legacy_write)
    monkeypatch.setattr(PredictionService, "refresh", legacy_write)
    with TestClient(configured()) as client:
        assert not client.app.state.repository.public_history
        assert (
            client.get(
                "/api/stocks/NSE:ALPHA%26CO/context", params={"as_of": "2026-11-25"}
            ).status_code
            == 503
        )
        assert client.get("/api/market/gainers").status_code == 503
        assert client.post("/api/predictions/schedule", json={"enabled": True}).status_code == 503
        assert client.post("/api/predictions/refresh", json={"kind": "cash"}).status_code == 503
    assert calls == []


def test_files_mode_preserves_legacy_chart_routing(configured, monkeypatch):
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "files")
    calls = []

    def local(self, symbol, cutoff, limit):
        calls.append((symbol, cutoff.isoformat(), limit))
        return {
            "status": "unavailable",
            "data_mode": "historical",
            "symbol": symbol,
            "as_of": cutoff,
            "bars": [],
            "last_session": None,
            "source": "Local fixture",
            "licence_notes": None,
            "price_adjustment": None,
            "sha256": None,
            "unavailable_reason": "Fixture has no bars.",
        }

    monkeypatch.setattr(LocalRepository, "historical_bars", local)
    with TestClient(configured(run_scheduler=False)) as client:
        assert get(client).json()["source"] == "Local fixture"
    assert calls == [(SYMBOL, "2026-11-25", 180)]


@pytest.mark.parametrize("starts", [(15, 12), (16, 15, 12)])
def test_minute_snapshot_uses_market_status_and_request_start(
    configured, transport, monkeypatch, starts
):
    from types import SimpleNamespace

    from alphasentry import upstox

    now = datetime.fromisoformat("2026-11-25T10:15:59+05:30")
    clock = [now]
    monkeypatch.setattr(upstox, "_utc_now", lambda: clock[0])
    httpx, use = transport

    def respond(req):
        if req.url.path == "/v2/market/status/NSE":
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "exchange": "NSE",
                        "status": "NORMAL_OPEN",
                        "last_updated": int(now.timestamp() * 1000),
                    },
                },
            )
        assert req.url.path.endswith("/intraday/NSE_EQ|INX000A01010/minutes/1")
        clock[0] = datetime.fromisoformat("2026-11-25T10:16:05+05:30")
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "candles": [
                        [f"2026-11-25T10:{m}:00+05:30", 101, 104, 99, 102, 200, 0] for m in starts
                    ]
                },
            },
        )

    requests, _ = use(respond)
    adapter = upstox.UpstoxHistory()
    item = SimpleNamespace(id=SYMBOL, symbol="ALPHA&CO", exchange="NSE", kind="cash")
    data = adapter.minute_snapshot(item, now.date())
    assert len(requests) == 2 and data["symbol"] == SYMBOL and data["bars"][-1]["forming"]
    assert not data["bars"][0]["forming"] and len(data["bars"]) == len(starts)
    assert next(
        b for b in data["bars"] if datetime.fromtimestamp(b["time"], upstox.IST).minute == 15
    )["forming"]
    assert data["bars"][1]["time"] - data["bars"][0]["time"] == 180


def test_status_refusal_stops_minutes_and_daily_history(configured, transport, monkeypatch):
    from types import SimpleNamespace

    from alphasentry import upstox

    item = SimpleNamespace(id=SYMBOL, symbol="ALPHA&CO", exchange="NSE", kind="cash")
    httpx, use = transport
    requests, _ = use(lambda _: httpx.Response(429))
    adapter = upstox.UpstoxHistory()
    with pytest.raises(ValueError, match="rate limit"):
        adapter.minute_snapshot(item, NOW.astimezone(upstox.IST).date())
    assert "rate limit" in adapter.history(item, NOW.date(), 5)["unavailable_reason"]
    assert len(requests) == 1


@pytest.mark.parametrize("status_value", ["huge", "closed", "negative", "old"])
def test_invalid_market_status_never_starts_a_candle_read(configured, transport, status_value):
    from types import SimpleNamespace

    from alphasentry import upstox

    httpx, use = transport
    t = int(NOW.timestamp() * 1000)
    stamp = {"huge": 10**400, "negative": -1, "old": t - 600000, "closed": t}[status_value]
    requests, _ = use(
        lambda _: httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "exchange": "NSE",
                    "status": "CLOSED" if status_value == "closed" else "NORMAL_OPEN",
                    "last_updated": stamp,
                },
            },
        )
    )
    item = SimpleNamespace(id=SYMBOL, symbol="ALPHA&CO", exchange="NSE", kind="cash")
    with pytest.raises(ValueError):
        upstox.UpstoxHistory().minute_snapshot(item, NOW.astimezone(upstox.IST).date())
    assert len(requests) == 1
