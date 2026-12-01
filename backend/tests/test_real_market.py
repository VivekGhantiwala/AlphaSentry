import json
from datetime import UTC, date, datetime

import pytest
from alphasentry.market_data import decode_yahoo, fetch_history, yahoo_symbol

NOW = datetime(2026, 11, 4, 9, tzinfo=UTC)


def payload():
    return {
        "chart": {
            "error": None,
            "result": [
                {
                    "meta": {
                        "symbol": "INFY.NS",
                        "currency": "INR",
                        "exchangeTimezoneName": "Asia/Kolkata",
                    },
                    "timestamp": [1793663100, 1793749500],
                    "indicators": {
                        "quote": [
                            {
                                "open": [100, 110],
                                "high": [110, 120],
                                "low": [90, 100],
                                "close": [105, 115],
                                "volume": [1000, 2000],
                            }
                        ]
                    },
                }
            ],
        }
    }


def test_final_daily_rows_exclude_today_even_with_populated_ohlcv():
    result = decode_yahoo(json.dumps(payload()).encode(), "INFY.NS", NOW)
    assert len(result["bars"]) == 1
    assert result["bars"][0]["close"] == 105
    assert result["bars"][0]["session"] == "2026-11-03"
    assert result["data_mode"] == "historical"
    assert result["source"].startswith("Yahoo")


def test_mapping_never_guesses_derivative_or_bse_contracts():
    assert yahoo_symbol("NSE:INFY", "cash") == "INFY.NS"
    assert yahoo_symbol("NSE:NIFTY 50", "index") == "^NSEI"
    assert yahoo_symbol("NFO:INFY26NOVFUT", "future") is None
    assert yahoo_symbol("BSE:INFY", "cash") is None


@pytest.mark.parametrize("defect", ["identity", "currency", "range", "error"])
def test_rejects_wrong_or_invalid_provider_data(defect):
    data = payload()
    row = data["chart"]["result"][0]
    if defect == "identity":
        row["meta"]["symbol"] = "TCS.NS"
    if defect == "currency":
        row["meta"]["currency"] = "USD"
    if defect == "range":
        row["indicators"]["quote"][0]["high"][0] = 1
    if defect == "error":
        data["chart"]["error"] = {"description": "Not available"}
    with pytest.raises(ValueError):
        decode_yahoo(json.dumps(data).encode(), "INFY.NS", NOW)


def test_same_day_cache_reuses_actual_bytes_without_network(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "alphasentry.market_data._download",
        lambda symbol: calls.append(symbol) or json.dumps(payload()).encode(),
    )
    one = fetch_history("INFY.NS", tmp_path, now=NOW)
    two = fetch_history("INFY.NS", tmp_path, now=NOW)
    assert one["sha256"] == two["sha256"]
    assert calls == ["INFY.NS"]


def test_repository_public_source_is_explicit_and_has_no_contract_substitution(
    tmp_path, monkeypatch
):
    from alphasentry.repository import LocalRepository

    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "cash": [["NSE", "INFY", "Infosys"]],
                "derivatives": [["NFO", "INFY26NOVFUT", "INFY", "2026-11-26", 0, 400, "FUT"]],
            }
        )
    )
    monkeypatch.delenv("ALPHASENTRY_BARS_PATH", raising=False)
    monkeypatch.delenv("ALPHASENTRY_MANIFEST_PATH", raising=False)
    monkeypatch.setattr(
        "alphasentry.market_data._download", lambda symbol: json.dumps(payload()).encode()
    )
    repository = LocalRepository(catalog, tmp_path / "experiments", public_history=True)
    assert repository.historical_bars("NSE:INFY", date(2026, 11, 3), 180)["bars"]
    missing = repository.historical_bars("NFO:INFY26NOVFUT", date(2026, 11, 3), 180)
    assert missing["status"] == "unavailable"
    assert missing["bars"] == []
    assert "contract" in missing["unavailable_reason"].lower()


def test_permitted_option_history_retains_zero_settlement(tmp_path, monkeypatch):
    from alphasentry.data import sha256_file
    from alphasentry.repository import LocalRepository

    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {"derivatives": [["NFO", "ALPHA26NOV100CE", "ALPHA", "2026-11-03", 100, 50, "CE"]]}
        )
    )
    bars = tmp_path / "bars.csv"
    bars.write_text(
        "symbol,session,open,high,low,close,volume\nNFO:ALPHA26NOV100CE,2026-11-03,5,6,0,0,100\n"
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            dict(
                source="Authorized test settlement",
                data_mode="historical",
                retrieved_at="2026-11-04T00:00:00+00:00",
                licence_notes="test",
                price_adjustment="Official expiry settlement close",
                universe_policy="test",
                sha256=sha256_file(bars),
                coverage_start="2026-11-03",
                coverage_end="2026-11-03",
            )
        )
    )
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    result = LocalRepository(catalog, tmp_path / "experiments").historical_bars(
        "NFO:ALPHA26NOV100CE", date(2026, 11, 3), 180
    )
    assert result["status"] == "available"
    assert result["bars"][0]["close"] == 0
