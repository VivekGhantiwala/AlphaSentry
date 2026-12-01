"""Typed horizon/context/size routes, no external provider or account calls."""

import json

from alphasentry.api import create_app
from alphasentry.repository import LocalRepository
from fastapi.testclient import TestClient


def client(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}))
    app = create_app(LocalRepository(catalog, tmp_path / "experiments"))
    return TestClient(app), app


def test_refresh_accepts_horizon_and_rejects_boolean_or_unknown_horizon(tmp_path, monkeypatch):
    api, app = client(tmp_path)

    def refreshed(kind, symbols=None, **kwargs):
        return {
            "predictions": [],
            "outcomes": [],
            "models": [],
            "metadata": {"echo": {"horizon": kwargs["horizon_sessions"]}},
            "running": False,
        }

    monkeypatch.setattr(app.state.prediction_service, "refresh", refreshed)
    response = api.post("/api/predictions/refresh", json={"kind": "cash", "horizon_sessions": 5})
    assert response.status_code == 200
    assert response.json()["metadata"]["echo"]["horizon"] == 5
    for horizon in (True, 0, 7, 30, "5"):
        assert (
            api.post("/api/predictions/refresh", json={"horizon_sessions": horizon}).status_code
            == 422
        )


def test_size_uses_frozen_plan_and_does_not_persist_example_capital(tmp_path):
    from alphasentry.risk import build_risk_plan
    from test_risk import bars

    api, app = client(tmp_path)
    store = app.state.prediction_service.store
    plan = build_risk_plan(bars(), horizon_sessions=1, cost_bps=20, kind="cash")
    identifier = store.record(
        {
            "symbol": "NSE:ALPHA",
            "kind": "cash",
            "as_of": plan["as_of"],
            "model_id": "m",
            "source_hash": "s",
            "cost_bps": 20,
            "probability": 0.6,
            "risk_plan": plan,
        }
    )
    before = store.all_predictions()
    response = api.post(
        "/api/predictions/size",
        json={"forecast_id": identifier, "capital": 1000, "risk_percent": 1},
    )
    assert response.status_code == 200
    assert response.json()["quantity"] == 1
    assert store.all_predictions() == before
    assert (
        api.post(
            "/api/predictions/size",
            json={"forecast_id": identifier, "capital": True, "risk_percent": 1},
        ).status_code
        == 422
    )
    assert (
        api.post(
            "/api/predictions/size",
            json={"forecast_id": "f" * 32, "capital": 1000, "risk_percent": 1},
        ).status_code
        == 404
    )


def test_context_unsupported_identity_and_stock_kind_fail_closed(tmp_path):
    api, _ = client(tmp_path)
    assert api.get("/api/stocks/NSE:UNKNOWN/context?as_of=2026-11-12").status_code == 404
    assert api.get("/api/stocks/http:evil/context?as_of=2026-11-12").status_code == 422


def test_context_returns_statement_currency_and_historical_price_cutoff(tmp_path, monkeypatch):
    from test_risk import bars
    from test_stock_context import NOW, rss, statements

    api, app = client(tmp_path)
    frame = bars()
    history = {
        "status": "available",
        "source": "Software test bars",
        "bars": [
            {
                "time": int(row.session.timestamp()),
                "open": row.open,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "volume": row.volume,
            }
            for row in frame.itertuples()
        ],
    }
    monkeypatch.setattr(
        app.state.repository, "historical_bars", lambda symbol, as_of, limit: history
    )

    def source(key, url, limit, ttl, **kwargs):
        return (json.dumps(statements()).encode() if key.startswith("annual") else rss([])), NOW

    monkeypatch.setattr(app.state.stock_context_service, "_source", source)
    response = api.get("/api/stocks/NSE:ALPHA/context?as_of=2026-11-12")
    assert response.status_code == 200
    data = response.json()
    assert data["price_as_of"] == "2026-02-11"
    assert data["fundamentals"]["facts"][0]["currency"] == "USD"
    assert data["fundamentals"]["publication_time_verified"] is False
    assert data["news"]["cause_verified"] is False
