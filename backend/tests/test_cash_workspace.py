"""Offline contracts for the opt-in cash workspace; all identities/prices are fictional."""

import gzip
import json
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.strict_offline(asgi=True)


def test_cash_window_reports_observed_not_requested(configured):
    client, calls, _ = configured
    data = client.get("/api/cash/study/NSE:EQ4?as_of=2026-11-29&depth=extended").json()
    assert calls[-1][2] == 1000
    assert data["coverage"]["sma_200"] == {"observed": 5, "minimum": 200, "state": "warming_up"}
    assert data["first_session"] == "2026-11-23"


@pytest.mark.parametrize("count", [199, 200])
def test_flat_window_coverage_has_exact_sma_boundary(count):
    import pandas as pd
    from alphasentry.technical import calculate_indicators, indicator_coverage

    frame = pd.DataFrame(
        {
            "session": pd.bdate_range("2023-01-02", periods=count),
            "symbol": "NSE:EQ4",
            "open": 10.0,
            "high": 10.0,
            "low": 10.0,
            "close": 10.0,
            "volume": 100,
        }
    )
    series = calculate_indicators(frame, catalog_cash=True)["indicators"]
    coverage = indicator_coverage(series)
    assert coverage["sma_200"]["state"] == ("ready" if count == 200 else "warming_up")
    assert series["rsi_14"][-1]["value"] == 50
    series["sma_50"][-1]["value"] = None
    assert indicator_coverage(series)["sma_50"]["state"] == "missing_after_warmup"


def listing(i):
    isin = f"INX{i:09d}"
    return dict(
        segment="NSE_EQ",
        instrument_type="EQ",
        trading_symbol=f"EQ{i}",
        name=f"Fixture {i}",
        isin=isin,
        instrument_key=f"NSE_EQ|{isin}",
    )


def install(home, records):
    from alphasentry.cash_inputs import install_master

    return install_master(
        gzip.compress(json.dumps(records).encode()), home, now=datetime(2026, 11, 29, tzinfo=UTC)
    )


def test_master_filters_and_updates_atomically(tmp_path):
    records = [listing(i) for i in range(45)]
    result = install(tmp_path, [*records, {**records[0], "segment": "BSE_EQ"}])
    assert (result["accepted"], result["excluded"]) == (45, 1)
    before = (tmp_path / "catalog.json").read_bytes()
    for invalid in (
        records[0],
        {**records[0], "isin": "bad"},
        {**records[0], "trading_symbol": "X"},
    ):
        with pytest.raises(ValueError):
            install(tmp_path, [*records, invalid])
        assert (tmp_path / "catalog.json").read_bytes() == before


@pytest.fixture
def configured(tmp_path, monkeypatch):
    from alphasentry.api import create_app

    install(tmp_path, [listing(i) for i in range(45)])
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "upstox-research")
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_HOME", str(tmp_path))
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN", "offline.fixture")
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(tmp_path / "forbidden-ambient"))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(tmp_path / "forbidden-manifest"))
    from alphasentry.upstox import UpstoxHistory

    calls = []

    def read(self, record, cutoff, limit):
        calls.append((record.id, cutoff, limit))
        rows = [
            {
                "time": int(datetime(2026, 11, d, tzinfo=UTC).timestamp()),
                "open": 10.0,
                "close": 11.0,
                "low": 9.0,
                "high": 12.0,
                "volume": 1000,
            }
            for d in (23, 24, 25, 26, 27)
        ]
        return dict(
            symbol=record.id,
            status="available",
            bars=rows,
            source="Synthetic HTTP fixture",
            price_adjustment="Provider OHLC; adjustment unverified",
            last_session=date(2026, 11, 27),
            as_of=cutoff,
            data_mode="historical",
            retrieved_at="2026-11-29T12:00:00Z",
            sha256="a" * 64,
            licence_notes="fixture",
            unavailable_reason=None,
        )

    monkeypatch.setattr(UpstoxHistory, "history", read)
    with TestClient(create_app()) as client:
        yield client, calls, tmp_path


def test_discover_and_study_completed_session(configured):
    client, calls, _ = configured
    status = client.get("/api/market/status").json()
    assert status["catalog_count"] == 45 and status["source_profile"] == "upstox-research"
    first = client.get("/api/instruments", params={"limit": 30}).json()
    assert (
        len(
            client.get(
                "/api/instruments", params={"limit": 30, "cursor": first["next_cursor"]}
            ).json()["items"]
        )
        == 15
    )
    assert (
        client.get("/api/instruments", params={"query": "NSE:EQ4", "exact": True}).json()["items"][
            0
        ]["id"]
        == "NSE:EQ4"
    )
    assert not calls
    study = client.get("/api/cash/study/NSE:EQ4", params={"as_of": "2026-11-29"}).json()
    assert study["last_session"] == "2026-11-27" and len(study["bars"]) == 5
    assert study["basis"] == "provider_reported" and study["adjusted_analysis"] is None
    assert study["indicator_notes"]["sma_200"]["reason"] == "insufficient_data"
    assert study["why"]["market_contribution"] is None
    assert "not checked" in study["why"]["catalysts"].lower()
    chart = client.get("/api/bars/NSE:EQ4", params={"as_of": "2026-11-29", "limit": 2}).json()
    assert chart["bars"] == study["bars"][-2:] and len(calls) == 1


def test_research_is_manual_and_scoped(configured):
    client, calls, home = configured
    assert client.get("/api/predictions", params={"symbol": "NSE:EQ4"}).json()["predictions"] == []
    assert client.post("/api/predictions/schedule", json={"enabled": True}).status_code == 503
    for symbols in (None, ["NSE:EQ4", "NSE:EQ5"]):
        assert (
            client.post(
                "/api/predictions/refresh", json={"kind": "cash", "symbols": symbols}
            ).status_code
            == 422
        )
    response = client.post(
        "/api/predictions/refresh", json={"kind": "cash", "symbols": ["NSE:EQ4"]}
    )
    assert response.status_code == 422 and "policy" in response.text.lower()
    assert not calls and not list(home.rglob("*.sqlite3"))


def test_missing_catalog_reports_setup_without_paths(tmp_path, monkeypatch):
    from alphasentry.api import create_app

    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "upstox-research")
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_HOME", str(tmp_path))
    with TestClient(create_app()) as client:
        r = client.get("/api/market/status")
        assert r.status_code == 503 and "catalog" in r.text.lower() and str(tmp_path) not in r.text


def test_movers_require_dated_snapshot(configured):
    client, calls, _ = configured
    r = client.get("/api/cash/movers")
    assert r.status_code == 503 and "snapshot" in r.text.lower()
    assert not calls


def policy(home, kind, records, start, end, bundle_hash=None):
    checks = {
        f"NSE:{r['trading_symbol']}": {
            "instrument_key": r["instrument_key"],
            "consistent_ohlc": True,
            "split_bonus_evidence": "Synthetic fixture reconciliation only",
            "from": start,
            "through": end,
            "bundle_sha256": bundle_hash,
        }
        for r in records
    }
    (home / "research-policy.json").write_text(
        json.dumps(
            {
                "source_kind": kind,
                "private_use_permitted": True,
                "basis_id": "fixture_basis",
                "checks": checks,
            }
        ),
        encoding="utf8",
    )


def test_snapshot_covers_actual_members_and_session_pair(configured):
    client, calls, home = configured
    dates = ["2026-11-26", "2026-11-27"]
    (home / "reference.json").write_text(
        json.dumps({"verified": True, "source": "fixture sessions", "sessions": dates}),
        encoding="utf8",
    )
    members = [f"NSE:EQ{i}" for i in range(500)]

    def row(i, close, previous_session=dates[0]):
        return dict(
            symbol=members[i],
            session=dates[1],
            previous_session=previous_session,
            close=close,
            previous_close=100,
            volume=500,
        )

    data = dict(
        universe="Nifty 500",
        membership_source="fixture constituents",
        membership_as_of=dates[1],
        members=members,
        currency="INR",
        source="fixture closes",
        basis_id="fixture_basis",
        session=dates[1],
        previous_session=dates[0],
        rows=[row(4, 101), row(2, 101), row(1, 95), row(3, 150, "2026-11-25")],
    )
    path = home / "movers.json"
    path.write_text(json.dumps(data))
    r = client.get("/api/cash/movers")
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["covered"] == 3 and result["members"] == 500
    assert [x["symbol"] for x in result["gainers"]] == ["NSE:EQ2", "NSE:EQ4"]
    assert result["losers"][0]["previous_close"] == 100
    data["rows"].append(data["rows"][0])
    path.write_text(json.dumps(data))
    assert client.get("/api/cash/movers").status_code == 503
    assert not calls


def test_verified_adjusted_study_and_frozen_selected_forecast(tmp_path, monkeypatch):
    import hashlib
    from datetime import timedelta

    import numpy as np
    import pandas as pd
    from alphasentry.api import create_app
    from alphasentry.intelligence_contracts import IST
    from alphasentry.upstox import UpstoxHistory

    records = [listing(4), listing(5)]
    install(tmp_path, records)
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_HOME", str(tmp_path))
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "upstox-research")
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_BASIS", "adjusted_bundle")
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(tmp_path / "wrong"))
    monkeypatch.setenv("ALPHASENTRY_CALENDAR_PATH", str(tmp_path / "wrong"))
    monkeypatch.setattr(
        UpstoxHistory,
        "history",
        lambda *args: pytest.fail("Local bundle must not request provider candles"),
    )
    today = datetime.now(IST).date()
    dates = pd.bdate_range(end=today - timedelta(days=1), periods=320)
    sessions = [d.date().isoformat() for d in dates]
    future = [d.date().isoformat() for d in pd.bdate_range(start=today, periods=24)]
    rng = np.random.default_rng(9)
    rows = []
    price = 100.0
    for d in sessions:
        opened = price
        price = opened * (1 + rng.normal(0, 0.015))
        rows.append(
            dict(
                symbol="NSE:EQ4",
                session=d,
                open=opened,
                high=max(price, opened) * 1.01,
                low=min(price, opened) * 0.99,
                close=price,
                volume=10000 + int(rng.integers(5000)),
            )
        )
    csv = tmp_path / "adjusted.csv"
    pd.DataFrame(rows).to_csv(csv, index=False)
    sha = hashlib.sha256(csv.read_bytes()).hexdigest()
    manifest = dict(
        source="independent fixture",
        data_mode="historical",
        retrieved_at=datetime.now(UTC).isoformat(),
        licence_notes="fixture only",
        price_adjustment="split_bonus_adjusted_ohlc",
        universe_policy="fictional",
        sha256=sha,
        coverage_start=sessions[0],
        coverage_end=sessions[-1],
    )
    (tmp_path / "adjusted-manifest.json").write_text(json.dumps(manifest))
    reference = dict(
        source="fixture calendar",
        verified=True,
        sessions=sessions + future,
        basis_id="fixture_basis",
        nifty50_closes={row["session"]: row["close"] for row in rows},
    )
    (tmp_path / "reference.json").write_text(json.dumps(reference))
    policy(tmp_path, "adjusted_bundle", records, sessions[0], sessions[-1], sha)
    with TestClient(create_app()) as client:
        r = client.get("/api/cash/study/NSE:EQ4", params={"as_of": today.isoformat()})
        assert r.status_code == 200, r.text
        study = r.json()
        assert study["adjusted_analysis"]["technical_score"]["heuristic"]
        assert (
            study["why"]["n_observations"] == 60 and study["why"]["market_contribution"] is not None
        )
        request = dict(kind="cash", symbols=["NSE:EQ4"], horizon_sessions=5)
        response = client.post("/api/predictions/refresh", json=request)
        assert response.status_code == 200, response.text
        [forecast] = response.json()["predictions"]
        assert (
            forecast["symbol"] == "NSE:EQ4"
            and forecast["basis_id"] == "fixture_basis"
            and forecast["status"] == "research_only"
        )
        assert client.post("/api/predictions/refresh", json=request).json()["predictions"] == [
            forecast
        ]
        assert (
            client.get("/api/predictions", params={"symbol": "NSE:EQ5"}).json()["predictions"] == []
        )
        assert client.get("/api/predictions").json()["predictions"] == []
        assert client.get("/api/predictions", params={"symbol": "NSE:EQ4"}).json()[
            "predictions"
        ] == [forecast]
        # A master refresh on disk must not silently change this running session's identities.
        install(tmp_path, [listing(7)])
        assert (
            client.get("/api/bars/NSE:EQ4", params={"as_of": today.isoformat()}).json()["status"]
            == "available"
        )
        assert (
            client.get("/api/instruments", params={"query": "NSE:EQ7", "exact": True}).json()[
                "items"
            ]
            == []
        )
        older = sessions[-8]
        retro = client.post("/api/predictions/refresh", json={**request, "as_of": older})
        assert retro.status_code == 200, retro.text
        assert retro.json()["metadata"]["cash:5"]["as_of"] == older
        assert any(f["id"] == forecast["id"] and f == forecast for f in retro.json()["predictions"])
        manifest["price_adjustment"] = "unadjusted"
        (tmp_path / "adjusted-manifest.json").write_text(json.dumps(manifest))
        assert (
            client.get("/api/cash/study/NSE:EQ4", params={"as_of": today.isoformat()}).status_code
            == 503
        )


def test_simultaneous_identical_studies_share_one_read(tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from alphasentry.cash_workspace import CashWorkspace

    install(tmp_path, [listing(4)])
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_HOME", str(tmp_path))
    service = CashWorkspace()
    item = service.record("NSE:EQ4")
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def read(*args):
        calls.append(args)
        entered.set()
        assert release.wait(4)
        return {"status": "available", "bars": [{"time": 1}]}

    monkeypatch.setattr(service.adapter, "history", read)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.history, item, date(2026, 11, 29), 1)
        assert entered.wait(4)
        second = pool.submit(service.history, item, date(2026, 11, 29), 2)
        release.set()
        assert first.result()["bars"] == second.result()["bars"]
    assert len(calls) == 1


def test_readiness_distinguishes_mapping_from_last_observation(configured):
    client, calls, _ = configured

    def status():
        return client.get("/api/market/status", params={"symbol": "NSE:EQ4"}).json()

    assert status()["selected_history_state"] == "mapped_not_checked" and not calls
    assert client.get("/api/cash/study/NSE:EQ4", params={"as_of": "2026-11-29"}).status_code == 200
    assert (
        status()["selected_last_session"] == "2026-11-27"
        and status()["selected_history_state"] == "available_on_last_read"
    )
    assert len(calls) == 1


def test_archived_context_has_identity_and_time_bounds(tmp_path):
    from alphasentry.cash_inputs import local_catalyst

    before = date(2026, 11, 27)
    session = date(2026, 11, 30)
    symbol = "NSE:EQ4"
    assert "not checked" in local_catalyst(tmp_path, symbol, before, session)
    record = {
        "symbol": symbol,
        "session": str(session),
        "category": "filing",
        "title": "Fixture disclosure",
        "source": "Fixture publisher",
        "published_at": "2026-11-30T04:15:00+00:00",
    }
    path = tmp_path / "catalysts.json"
    for other in (
        {"symbol": "NSE:EQ5"},
        {"published_at": "2026-11-30T09:45:01+05:30"},
        {"published_at": "2026-11-30"},
        {"published_at": "2026-11-27T15:29:59+05:30"},
    ):
        path.write_text(json.dumps({"items": [{**record, **other}]}))
        assert record["title"] not in local_catalyst(tmp_path, symbol, before, session)
    path.write_text(json.dumps({"items": [record]}))
    assert "Fixture disclosure" in local_catalyst(tmp_path, symbol, before, session)


@pytest.mark.parametrize("raw_sessions,expected", [(200, 422), (201, 200)])
def test_provider_research_retains_maturity_boundary(
    configured, monkeypatch, raw_sessions, expected
):
    from datetime import timedelta

    import numpy as np
    import pandas as pd
    from alphasentry.intelligence_contracts import IST
    from alphasentry.upstox import UpstoxHistory

    client, _, home = configured
    today = datetime.now(IST).date()
    ds = pd.bdate_range(end=today - timedelta(days=1), periods=raw_sessions)
    dates = [d.date().isoformat() for d in ds]
    future = [d.date().isoformat() for d in pd.bdate_range(start=today, periods=25)]
    (home / "reference.json").write_text(
        json.dumps({"verified": True, "source": "generated test dates", "sessions": dates + future})
    )
    policy(home, "provider_reported", [listing(4)], dates[0], dates[-1])
    rows = []
    price = 100.0
    rng = np.random.default_rng(7)
    for day in ds:
        opened = price
        price *= 1 + rng.normal(0, 0.014)
        rows.append(
            dict(
                time=int(day.tz_localize("UTC").timestamp()),
                open=opened,
                high=max(price, opened) * 1.01,
                low=min(price, opened) * 0.99,
                close=price,
                volume=10000 + int(rng.integers(1000)),
            )
        )
    monkeypatch.setattr(
        UpstoxHistory,
        "history",
        lambda self, item, cutoff, limit: dict(
            status="available",
            bars=rows,
            source="Synthetic reported candles",
            last_session=ds[-1].date(),
            sha256="b" * 64,
        ),
    )
    r = client.post("/api/predictions/refresh", json={"kind": "cash", "symbols": ["NSE:EQ4"]})
    assert r.status_code == expected, r.text
    if expected == 422:
        assert "180 usable session" in r.text
    else:
        assert r.json()["predictions"][0]["basis"] == "provider_reported"


def test_reference_disallows_closed_day_bars_and_incomplete_sector_preserves_market(configured):

    client, _, home = configured
    (home / "reference.json").write_text(
        json.dumps(
            {
                "verified": True,
                "source": "fixture",
                "sessions": ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-30"],
            }
        )
    )
    r = client.get("/api/bars/NSE:EQ4", params={"as_of": "2026-11-29"}).json()
    assert r["status"] == "unavailable" and not r["bars"]


def test_optional_incomplete_sector_does_not_hide_market_fit(configured):
    import pandas as pd

    client, _, _ = configured
    workspace = client.app.state.prediction_service
    dates = pd.bdate_range("2025-01-01", periods=42)
    sessions = [d.date().isoformat() for d in dates]
    frame = pd.DataFrame(
        {
            "symbol": "NSE:EQ4",
            "session": dates,
            "open": 100.0,
            "close": [100 + i * 0.5 for i in range(42)],
        }
    )
    closes = dict(zip(sessions, frame.close, strict=True))
    ref = {
        "sessions": sessions,
        "basis_id": "fixture",
        "nifty50_closes": closes,
        "sectors": {
            "NSE:EQ4": {
                "source": "fixture",
                "effective_session": sessions[-1],
                "closes": {sessions[0]: 100},
            }
        },
    }
    result = workspace.observed(frame, ref, "fixture")
    assert (
        result.n_observations >= 30
        and result.market_contribution is not None
        and result.sector_contribution is None
    )


def test_stale_candle_settles_observed_older_outcome_without_new_forecast(configured, monkeypatch):
    from datetime import timedelta

    import pandas as pd
    from alphasentry.intelligence_contracts import IST
    from alphasentry.upstox import UpstoxHistory

    client, _, home = configured
    workspace = client.app.state.prediction_service
    today = datetime.now(IST).date()
    sessions = pd.bdate_range(end=today - timedelta(days=1), periods=5)
    dates = [d.date().isoformat() for d in sessions]
    (home / "reference.json").write_text(
        json.dumps(
            {
                "source": "fixture",
                "verified": True,
                "sessions": [*dates, (today + timedelta(days=5)).isoformat()],
            }
        )
    )
    policy(home, "provider_reported", [listing(4)], dates[0], dates[-1])
    service = workspace._service("NSE:EQ4")
    f = service.store.record(
        {
            "kind": "cash",
            "symbol": "NSE:EQ4",
            "as_of": dates[0],
            "model_id": "m",
            "source_hash": "fixture",
            "calendar_id": "fixture",
            "calendar_verified": True,
            "target_session": dates[1],
            "entry_session": dates[1],
            "probability": 0.5,
            "cost_bps": 20.0,
        },
        issued_at=dates[0] + "T12:00:00+00:00",
    )
    bars = [
        dict(
            time=int(d.tz_localize("UTC").timestamp()),
            open=10,
            high=12,
            low=9,
            close=11,
            volume=100,
        )
        for d in sessions[:-1]
    ]
    monkeypatch.setattr(
        UpstoxHistory,
        "history",
        lambda *a: dict(
            status="available", bars=bars, source="fixture", last_session=dates[-2], sha256="b" * 64
        ),
    )
    with pytest.raises(ValueError, match="reference candle"):
        workspace.refresh("cash", ["NSE:EQ4"])
    snapshot = service.store.snapshot()
    assert len(snapshot["predictions"]) == 1
    assert any(
        row["prediction_id"] == f and row["status"] == "observed" for row in snapshot["outcomes"]
    )


def test_unreadably_large_generated_catalog_never_replaces_previous(tmp_path):
    install(tmp_path, [listing(1)])
    before = (tmp_path / "catalog.json").read_bytes()
    with pytest.raises(ValueError, match="size limit"):
        install(tmp_path, [{**listing(2), "name": "A" * (16 * 1024 * 1024)}])
    assert (tmp_path / "catalog.json").read_bytes() == before


def test_adjusted_status_requires_companion_inputs(tmp_path, monkeypatch):
    from alphasentry.cash_workspace import CashWorkspace

    install(tmp_path, [listing(1)])
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_HOME", str(tmp_path))
    monkeypatch.setenv("ALPHASENTRY_UPSTOX_BASIS", "adjusted_bundle")
    (tmp_path / "adjusted.csv").touch()
    assert CashWorkspace().status()["history_configured"] is False


def test_close_capture_requires_rights_and_two_final_dates(configured, monkeypatch):
    from alphasentry.upstox import UpstoxHistory

    client, calls, home = configured
    cutoff = "2026-11-27"
    route = "/api/cash/close-capture"
    assert client.get(route, params={"as_of": cutoff}).status_code == 503
    dates = ["2026-11-26", cutoff, "2026-11-30"]
    (home / "reference.json").write_text(
        json.dumps(dict(verified=True, source="Fixture calendar", sessions=dates))
    )
    members = {f"NSE:EQ{i}": listing(i)["instrument_key"] for i in range(500)}
    policy = dict(
        session=cutoff,
        previous_session=dates[0],
        membership_source="Fictional roster",
        members=members,
        basis_id="fixture_basis",
        private_retention_permitted=True,
        derived_use_permitted=True,
        membership_use_permitted=True,
        comparable_basis_evidence="Fixture reconciliation",
        final_close_evidence={},
    )
    (home / "close-capture.json").write_text(json.dumps(policy))
    preview = client.get(route, params={"as_of": cutoff}).json()
    assert preview["mapped"] == 45 and preview["max_requests"] == 1 and not calls
    key = listing(1)["instrument_key"]
    stamps = [int(datetime.fromisoformat(d + "T00:00:00+05:30").timestamp() * 1000) for d in dates]

    def quotes(self, keys, *, sequenced=False):
        calls.append(tuple(keys))
        return {
            "NSE_EQ:EQ1": dict(
                instrument_token=key,
                live_ohlc=dict(ts=stamps[2], open=14, close=14, high=15, low=13, volume=100),
                prev_ohlc=dict(ts=stamps[1], open=13, close=13, high=14, low=12, volume=100),
            )
        }

    monkeypatch.setattr(UpstoxHistory, "daily_quotes", quotes)
    res = client.post(route, json=dict(as_of=cutoff, preview_id=preview["preview_id"]))
    assert res.status_code == 200 and res.json()["ranked"] == 0 and len(calls) == 1
    assert not (home / "movers.json").exists()

    # Only evidence for both exact dated legs can make an archived ranking.
    key = listing(1)["instrument_key"]
    policy["final_close_evidence"] = {
        dates[0]: {key: {"source": "Fixture final", "close": 12}},
        cutoff: {key: {"source": "Fixture final", "close": 13}},
    }
    (home / "close-capture.json").write_text(json.dumps(policy))
    assert (
        client.post(route, json=dict(as_of=cutoff, preview_id=preview["preview_id"])).status_code
        == 503
    )

    def complete(self, keys, *, sequenced=False):
        return {
            "NSE_EQ:EQ1": dict(
                instrument_token=key,
                live_ohlc=dict(ts=stamps[1], close=13, volume=12),
                prev_ohlc=dict(ts=stamps[0], close=12, volume=13),
            )
        }

    monkeypatch.setattr(UpstoxHistory, "daily_quotes", complete)
    fresh = client.get(route, params={"as_of": cutoff}).json()["preview_id"]
    assert client.post(route, json=dict(as_of=cutoff, preview_id=fresh)).json()["ranked"] == 1
    ranking = client.get("/api/cash/movers").json()
    assert ranking["gainers"][0]["symbol"] == "NSE:EQ1" and ranking["covered"] == 1

    def conflicting(self, keys, *, sequenced=False):
        quote = complete(self, keys)
        quote["NSE_EQ:EQ1"]["live_ohlc"]["close"] = 99
        return quote

    monkeypatch.setattr(UpstoxHistory, "daily_quotes", conflicting)
    assert client.post(route, json=dict(as_of=cutoff, preview_id=fresh)).json()["ranked"] == 1
    saved = home / "close-archive" / (cutoff + "-ranking.json")
    original = saved.read_bytes()
    monkeypatch.setattr(
        UpstoxHistory,
        "daily_quotes",
        lambda *args, **kwargs: {"unexpected": dict(instrument_token="unknown")},
    )
    assert client.post(route, json=dict(as_of=cutoff, preview_id=fresh)).status_code == 503
    assert saved.read_bytes() == original


def test_review_uses_latest_known_revision_and_never_creates_store(tmp_path):
    from sqlite3 import connect

    from alphasentry.cash_review import review_journal
    from alphasentry.predictions import PredictionStore

    path = tmp_path / "journal.sqlite3"
    key = listing(1)["instrument_key"]
    symbol = "NSE:EQ1"
    day = "2026-11-27"
    prev = "2026-11-26"
    opening = day + "T09:15:00+05:30"
    ref = dict(sessions=[prev, day], openings={day: opening})
    args = (path, symbol, key, "provider_reported", "basis", day, ref)
    after = datetime.fromisoformat(day + "T20:00:00+05:30")
    assert review_journal(*args, known_at=after)["status"] == "no_forecast" and not path.exists()
    store = PredictionStore(path)
    row = dict(
        symbol=symbol,
        kind="cash",
        source_hash="fixture",
        source_profile="upstox-research",
        instrument_key=key,
        basis="provider_reported",
        basis_id="basis",
        as_of=prev,
        calendar_verified=True,
        entry_session=day,
        target_session=day,
        horizon_sessions=1,
        model_id="fixture",
        cost_bps=20.0,
        probability=0.8,
    )
    fid = store.record(row, issued_at=prev + "T22:00:00+05:30")
    outcome = dict(
        session=day,
        entry_session=day,
        horizon_sessions=1,
        forward=True,
        status="observed",
        net_return=-0.03,
    )
    store.settle(fid, outcome)
    with connect(path) as db:
        db.execute("UPDATE outcomes SET observed_at=?", (day + "T18:00:00+05:30",))
    first = review_journal(*args, known_at=after)
    assert (
        first["status"] == "observed"
        and first["net_return"] == -0.03
        and first["forward_scored"] == 1
    )
    store.settle(fid, {**outcome, "status": "missing", "net_return": None})
    with connect(path) as db:
        db.execute(
            "UPDATE outcomes SET observed_at=? WHERE json_extract(payload,'$.status')='missing'",
            (day + "T19:00:00+05:30",),
        )
    last = review_journal(*args, known_at=after)
    assert last["status"] == "missing" and last["forward_scored"] == 0

    # A late call cannot displace the earlier forecast or earn forward credit.
    late = {**row, "model_id": "late-only"}
    store.record(late, issued_at=day + "T10:00:00+05:30")
    assert review_journal(*args, known_at=after)["opportunities"] == 1
    second = tmp_path / "late.sqlite3"
    late_store = PredictionStore(second)
    identifier = late_store.record(late, issued_at=day + "T10:00:00+05:30")
    late_store.settle(identifier, outcome)
    late_result = review_journal(second, *args[1:], known_at=after)
    assert late_result["status"] == "late" and late_result["forward_scored"] == 0
    # Two revisions can land inside one SQLite julianday millisecond.
    with connect(path) as db:
        db.execute(
            "UPDATE outcomes SET observed_at=? WHERE json_extract(payload,'$.status')='missing'",
            (day + "T18:00:00.000200+05:30",),
        )
    assert (
        review_journal(*args, known_at=datetime.fromisoformat(day + "T18:00:00.000100+05:30"))[
            "status"
        ]
        == "observed"
    )


def test_after_close_publication_label_requires_verified_close(tmp_path):
    from alphasentry.cash_inputs import local_catalyst

    d = date(2026, 11, 27)
    previous = date(2026, 11, 26)
    ref = dict(
        verified=True,
        source="Fixture session notice",
        sessions=[previous.isoformat(), d.isoformat()],
        closes={d.isoformat(): "2026-11-27T15:30:00+05:30"},
    )
    (tmp_path / "reference.json").write_text(json.dumps(ref))
    (tmp_path / "catalysts.json").write_text(
        json.dumps(
            dict(
                items=[
                    dict(
                        symbol="NSE:EQ1",
                        session=d.isoformat(),
                        category="filing",
                        source="Fixture",
                        title="Synthetic notice",
                        published_at="2026-11-27T16:00:00+05:30",
                    )
                ]
            )
        )
    )
    assert "after the verified close" in local_catalyst(tmp_path, "NSE:EQ1", previous, d)


def test_journal_context_without_policy_does_not_disappear(configured):
    client, calls, home = configured
    (home / "reference.json").write_text(
        json.dumps(dict(verified=True, source="fixture", sessions=["2026-11-26", "2026-11-27"]))
    )
    r = client.get("/api/cash/review/NSE:EQ1?session=2026-11-27")
    assert (
        r.status_code == 200
        and r.json()["status"] == "unverified_basis"
        and "not checked" in r.json()["context"]
    )
    assert not calls and not (home / "forecasts").exists()


def test_snapshot_selects_frozen_identity_not_current_policy(configured):
    import hashlib

    from alphasentry.predictions import PredictionStore

    client, calls, home = configured
    symbol = "NSE:EQ1"
    p = "2026-11-26"
    d = "2026-11-27"
    key = listing(99)["instrument_key"]
    snap = dict(
        universe="Nifty 500",
        currency="INR",
        basis_id="old-basis",
        source="Fixture EOD",
        source_kind="provider_reported",
        membership_source="Dated fixture",
        membership_as_of=d,
        session=d,
        previous_session=p,
        members=[f"NSE:EQ{i}" for i in range(500)],
        rows=[
            dict(
                symbol=symbol,
                instrument_key=key,
                session=d,
                previous_session=p,
                close=105,
                previous_close=100,
                volume=30,
            )
        ],
    )
    (home / "reference.json").write_text(
        json.dumps(
            dict(
                verified=True,
                source="fixture",
                sessions=[p, d],
                openings={d: d + "T09:15:00+05:30"},
            )
        )
    )
    (home / "movers.json").write_text(json.dumps(snap))
    identity = hashlib.sha256(f"provider_reported|old-basis|{symbol}|{key}".encode()).hexdigest()
    store = PredictionStore(home / "forecasts" / identity / "predictions.sqlite3")
    store.record(
        dict(
            kind="cash",
            symbol=symbol,
            basis="provider_reported",
            basis_id="old-basis",
            source_profile="upstox-research",
            instrument_key=key,
            calendar_verified=True,
            as_of=p,
            entry_session=d,
            target_session=d,
            model_id="dated-model",
            cost_bps=20,
            probability=0.55,
        ),
        issued_at=p + "T18:00:00+05:30",
    )
    policy(home, "provider_reported", [listing(1)], p, d)
    sid = client.get("/api/cash/movers").json()["snapshot_id"]
    params = dict(session=d, snapshot_id=sid)
    reviewed = client.get("/api/cash/review/" + symbol, params=params).json()
    assert reviewed["model_id"] == "dated-model" and reviewed["status"] == "pending"
    snap["rows"][0].pop("instrument_key")
    (home / "movers.json").write_text(json.dumps(snap))
    assert client.get("/api/cash/review/" + symbol, params=params).status_code == 409
    params["snapshot_id"] = client.get("/api/cash/movers").json()["snapshot_id"]
    assert (
        client.get("/api/cash/review/" + symbol, params=params).json()["status"]
        == "unverified_snapshot_identity"
    )
    assert not calls


def test_cash_settlement_uses_verified_special_opening(configured):
    import pandas as pd

    client, _, home = configured
    ws = client.app.state.prediction_service
    prev, d = "2026-11-26", "2026-11-27"
    symbol = "NSE:EQ4"
    policy(home, "provider_reported", [listing(4)], prev, d)
    (home / "reference.json").write_text(
        json.dumps(
            dict(
                source="Fixture session notice",
                verified=True,
                sessions=[prev, d],
                openings={d: d + "T18:00:00+05:30"},
            )
        )
    )
    service = ws._service(symbol)
    row = dict(
        kind="cash",
        symbol=symbol,
        as_of=prev,
        source_hash="fixture",
        calendar_id="fixture",
        calendar_verified=True,
        entry_session=d,
        target_session=d,
        probability=0.6,
        cost_bps=20,
    )
    early = service.store.record({**row, "model_id": "pre"}, issued_at=d + "T16:00:00+05:30")
    late = service.store.record({**row, "model_id": "late"}, issued_at=d + "T18:01:00+05:30")
    bars = pd.DataFrame(
        dict(
            session=pd.to_datetime([prev, d]),
            symbol=symbol,
            open=99.0,
            high=103.0,
            low=98.0,
            close=100.0,
            volume=500.0,
        )
    )
    service._settle(bars, [prev, d], "cash", True)
    observed = {o["prediction_id"]: o for o in service.store.snapshot()["outcomes"]}
    assert observed[early]["forward"] and not observed[late]["forward"]
