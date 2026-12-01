"""Local market data must never silently turn fixtures into historical evidence."""

import json
from pathlib import Path

import pytest
from alphasentry.api import create_app
from alphasentry.data import sha256_file
from alphasentry.repository import LocalRepository
from fastapi.testclient import TestClient


def market(tmp_path: Path, monkeypatch, mode="historical"):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "meta": {"retrievedAt": "2026-10-30T12:00:00+00:00"},
                "cash": [["NSE", "INFY", "Infosys"]],
                "indices": [["NSE", "NIFTY 50", "Nifty"]],
                "derivatives": [],
            }
        ),
        encoding="utf-8",
    )
    bars = tmp_path / "bars.csv"
    bars.write_text(
        "symbol,session,open,high,low,close,volume\n"
        "NSE:INFY,2026-10-28,10,13,9,12,100\n"
        "NSE:INFY,2026-10-29,12,15,11,14,200\n"
        "NSE:INFY,2026-10-30,14,17,13,16,300\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    metadata = dict(
        source="User-authorized test export",
        data_mode=mode,
        retrieved_at="2026-10-30T12:00:00+00:00",
        licence_notes="Local test only",
        price_adjustment="Unadjusted",
        universe_policy="One test instrument",
        sha256=sha256_file(bars),
        coverage_start="2026-10-28",
        coverage_end="2026-10-30",
    )
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    repository = LocalRepository(catalog, tmp_path / "experiments")
    return TestClient(create_app(repository)), bars, manifest, metadata


def test_public_reference_history_does_not_require_catalog_index(tmp_path, monkeypatch):
    from datetime import date

    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "INFY", "Infosys"]]}), encoding="utf-8")
    repository = LocalRepository(catalog, tmp_path / "experiments", public_history=True)
    calls = []

    def history(mapped, cache_directory):
        calls.append(mapped)
        return {
            "bars": [
                {
                    "session": "2026-11-20",
                    "open": 100,
                    "high": 110,
                    "low": 90,
                    "close": 105,
                    "volume": 1000,
                }
            ],
            "source": "Fixture",
            "sha256": "a" * 64,
            "price_adjustment": "Fixture",
            "licence_notes": "Test only",
            "retrieved_at": "2026-11-21T00:00:00+00:00",
        }

    monkeypatch.setattr("alphasentry.repository.fetch_history", history)
    result = repository.public_reference_bars(date(2026, 11, 20), 10)
    assert calls == ["^NSEI"]
    assert result["status"] == "available"
    assert result["last_session"] == "2026-11-20"


def test_status_is_derived_from_catalog(tmp_path, monkeypatch):
    client, *_ = market(tmp_path, monkeypatch)
    result = client.get("/api/market/status")
    assert result.status_code == 200
    assert result.json()["catalog_count"] == 2
    assert result.json()["counts"] == {"cash": 1, "index": 1, "option": 0, "future": 0}
    assert result.json()["catalog_as_of"].startswith("2026-10-30")


def test_history_is_exact_bounded_and_has_provenance(tmp_path, monkeypatch):
    client, *_ = market(tmp_path, monkeypatch)
    result = client.get("/api/bars/NSE:INFY?as_of=2026-10-29&limit=1")
    assert result.status_code == 200
    payload = result.json()
    assert payload["status"] == "available"
    assert payload["bars"] == [
        {"time": 1793232000, "open": 12, "high": 15, "low": 11, "close": 14, "volume": 200}
    ]
    assert payload["source"] == "User-authorized test export"
    assert payload["data_mode"] == "historical"
    assert payload["last_session"] == "2026-10-29"
    assert client.get("/api/bars/NSE:UNKNOWN?as_of=2026-10-29").status_code == 404
    assert client.get("/api/bars/NSE:INFY?as_of=2026-10-29&limit=0").status_code == 422


@pytest.mark.parametrize("defect", ["missing", "hash", "synthetic", "coverage", "prices", "empty"])
def test_invalid_or_missing_history_fails_closed(tmp_path, monkeypatch, defect):
    client, bars, manifest, metadata = market(tmp_path, monkeypatch)
    if defect == "missing":
        monkeypatch.delenv("ALPHASENTRY_BARS_PATH")
    elif defect == "hash":
        metadata["sha256"] = "0" * 64
    elif defect == "synthetic":
        metadata["data_mode"] = "synthetic"
    elif defect == "coverage":
        metadata["coverage_end"] = "2026-11-01"
    elif defect == "prices":
        bars.write_text(bars.read_text().replace(",10,13,9,12,", ",10,8,9,12,"), encoding="utf-8")
        metadata["sha256"] = sha256_file(bars)
    elif defect == "empty":
        bars.write_text("symbol,session,open,high,low,close,volume\n", encoding="utf-8")
        metadata["sha256"] = sha256_file(bars)
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    result = client.get("/api/bars/NSE:INFY?as_of=2026-10-30")
    assert result.status_code == 200
    payload = result.json()
    assert payload["status"] == "unavailable"
    assert payload["bars"] == []
    assert payload["unavailable_reason"]


def test_no_future_or_other_instrument_substitution(tmp_path, monkeypatch):
    client, *_ = market(tmp_path, monkeypatch)
    for query in ["NSE:INFY?as_of=2026-10-27", "NSE:NIFTY%2050?as_of=2026-10-30"]:
        payload = client.get(f"/api/bars/{query}").json()
        assert payload["status"] == "unavailable"
        assert payload["bars"] == []
