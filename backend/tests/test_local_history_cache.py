"""Local-history caching and configurable-universe contract checks."""

import json
import os
import urllib.error

import pytest
from alphasentry.data import sha256_file
from alphasentry.market_data import fetch_history
from alphasentry.prediction_service import DEFAULT_UNIVERSE, prediction_universe
from alphasentry.repository import LocalRepository


def bundle(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}), encoding="utf-8"
    )
    bars = tmp_path / "daily.csv"
    bars.write_text(
        "symbol,session,open,high,low,close,volume\n"
        "NSE:ALPHA,2026-11-19,100,110,90,105,1000\n"
        "NSE:ALPHA,2026-11-20,105,115,100,112,1200\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    payload = {
        "source": "Fixture",
        "data_mode": "historical",
        "retrieved_at": "2026-11-23T00:00:00+00:00",
        "licence_notes": "Test only",
        "price_adjustment": "Fixture",
        "universe_policy": "Fixture",
        "sha256": sha256_file(bars),
        "coverage_start": "2026-11-19",
        "coverage_end": "2026-11-20",
    }
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    return LocalRepository(catalog, tmp_path / "never-created"), bars, manifest, payload


def test_repeated_reads_reuse_the_validated_panel(tmp_path, monkeypatch):
    repo, bars, manifest, _ = bundle(tmp_path)
    calls = []
    original = repo._load_local_history_uncached
    monkeypatch.setattr(
        repo, "_load_local_history_uncached", lambda *args: calls.append(args) or original(*args)
    )
    first = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    second = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert len(calls) == 1
    assert first[1].equals(second[1])


def test_changed_bytes_are_revalidated_instead_of_served_from_cache(tmp_path):
    repo, bars, manifest, payload = bundle(tmp_path)
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    bars.write_text(
        bars.read_text(encoding="utf-8") + "NSE:ALPHA,2026-11-23,112,120,110,118,900\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="SHA-256"):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)
    payload["sha256"] = sha256_file(bars)
    payload["coverage_end"] = "2026-11-23"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    _, frame = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert frame["session"].max().date().isoformat() == "2026-11-23"


def test_same_size_same_mtime_byte_change_is_revalidated(tmp_path):
    repo, bars, manifest, _ = bundle(tmp_path)
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    original = bars.stat()
    bars.write_bytes(bars.read_bytes().replace(b",105,1000", b",106,1000"))
    os.utime(bars, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert bars.stat().st_size == original.st_size
    assert bars.stat().st_mtime_ns == original.st_mtime_ns
    with pytest.raises(ValueError, match="SHA-256"):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)


def test_catalog_edits_invalidate_the_cached_panel(tmp_path):
    repo, bars, manifest, _ = bundle(tmp_path)
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    repo.catalog_path.write_text(json.dumps({"cash": [["NSE", "BETA", "Beta"]]}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing from the catalog"):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)


def test_validation_uses_one_immutable_input_snapshot(tmp_path, monkeypatch):
    repo, bars, manifest, payload = bundle(tmp_path)
    original = repo._load_local_history_uncached

    def replace_then_load(*args):
        bars.write_text(
            bars.read_text(encoding="utf-8") + "NSE:ALPHA,2026-11-23,112,120,110,118,900\n",
            encoding="utf-8",
        )
        payload["sha256"] = sha256_file(bars)
        payload["coverage_end"] = "2026-11-23"
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        return original(*args)

    monkeypatch.setattr(repo, "_load_local_history_uncached", replace_then_load)
    _, first = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert first["session"].max().date().isoformat() == "2026-11-20"
    monkeypatch.setattr(repo, "_load_local_history_uncached", original)
    _, second = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert second["session"].max().date().isoformat() == "2026-11-23"


def test_rollback_cannot_cache_transient_bundle_under_restored_identity(tmp_path, monkeypatch):
    repo, bars, manifest, payload = bundle(tmp_path)
    original = repo._load_local_history_uncached
    bars_a = bars.read_bytes()
    manifest_a = manifest.read_bytes()

    def transient_bundle(*args):
        bars.write_text(
            bars.read_text(encoding="utf-8") + "NSE:ALPHA,2026-11-23,112,120,110,118,900\n",
            encoding="utf-8",
        )
        payload["sha256"] = sha256_file(bars)
        payload["coverage_end"] = "2026-11-23"
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        loaded = original(*args)
        bars.write_bytes(bars_a)
        manifest.write_bytes(manifest_a)
        return loaded

    monkeypatch.setattr(repo, "_load_local_history_uncached", transient_bundle)
    _, first = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert first["session"].max().date().isoformat() == "2026-11-20"
    monkeypatch.setattr(repo, "_load_local_history_uncached", original)
    _, second = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert second["session"].max().date().isoformat() == "2026-11-20"


def test_null_catalog_snapshot_cannot_fall_through_to_live_file(tmp_path, monkeypatch):
    repo, bars, manifest, _ = bundle(tmp_path)
    valid_catalog = repo.catalog_path.read_bytes()
    repo.catalog_path.write_text("null", encoding="utf-8")
    original = repo._load_local_history_uncached

    def restore_then_load(*args):
        repo.catalog_path.write_bytes(valid_catalog)
        return original(*args)

    monkeypatch.setattr(repo, "_load_local_history_uncached", restore_then_load)
    with pytest.raises(ValueError, match="Catalog must be a JSON object"):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)


def test_failed_revalidation_cannot_leave_instrument_cache_stale(tmp_path):
    repo, bars, manifest, _ = bundle(tmp_path)
    original_catalog = repo.catalog_path.read_bytes()
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    repo.catalog_path.write_text(json.dumps({"cash": [["NSE", "BETA", "Beta"]]}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing from the catalog"):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)
    repo.catalog_path.write_bytes(original_catalog)
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert repo.get_instrument("NSE:ALPHA") is not None


def test_cached_panel_never_bypasses_a_missing_file(tmp_path):
    repo, bars, manifest, _ = bundle(tmp_path)
    repo.load_local_history(bars_path=bars, manifest_path=manifest)
    os.replace(bars, tmp_path / "moved.csv")
    with pytest.raises(OSError):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)


def test_universe_defaults_and_accepts_an_explicit_imported_list(monkeypatch):
    monkeypatch.delenv("ALPHASENTRY_UNIVERSE", raising=False)
    assert prediction_universe() == DEFAULT_UNIVERSE
    monkeypatch.setenv("ALPHASENTRY_UNIVERSE", " nse:suzlon , NSE:INFY,nse:suzlon ")
    assert prediction_universe() == ["NSE:SUZLON", "NSE:INFY"]


@pytest.mark.parametrize(
    "value,message",
    [
        ("BSE:INFY", "Unsupported"),
        ("NSE:INFY, INFY", "Unsupported"),
        (" , ", "no usable"),
        (",".join(f"NSE:S{index}" for index in range(9)), "eight"),
    ],
)
def test_universe_rejects_values_the_refresh_cannot_honour(monkeypatch, value, message):
    monkeypatch.setenv("ALPHASENTRY_UNIVERSE", value)
    with pytest.raises(ValueError, match=message):
        prediction_universe()


def test_provider_throttling_is_retried_once_then_reported(tmp_path, monkeypatch):
    attempts = []

    def throttled(symbol):
        attempts.append(symbol)
        raise urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, None)

    monkeypatch.setattr("alphasentry.market_data._download", throttled)
    monkeypatch.setattr("alphasentry.market_data._THROTTLE_RETRY_DELAY", 0)
    monkeypatch.setattr("alphasentry.market_data._FAILURES", {})
    with pytest.raises(ValueError, match="unavailable or invalid"):
        fetch_history("INFY.NS", tmp_path)
    assert len(attempts) == 2


def test_a_throttled_first_attempt_still_succeeds(tmp_path, monkeypatch):
    payload = {
        "chart": {
            "error": None,
            "result": [
                {
                    "meta": {
                        "symbol": "INFY.NS",
                        "currency": "INR",
                        "exchangeTimezoneName": "Asia/Kolkata",
                    },
                    "timestamp": [1793663100],
                    "indicators": {
                        "quote": [
                            {
                                "open": [100.0],
                                "high": [110.0],
                                "low": [90.0],
                                "close": [105.0],
                                "volume": [1000],
                            }
                        ]
                    },
                }
            ],
        }
    }
    calls = []

    def flaky(symbol):
        calls.append(symbol)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                "https://example.invalid", 429, "Too Many Requests", {}, None
            )
        return json.dumps(payload).encode()

    monkeypatch.setattr("alphasentry.market_data._download", flaky)
    monkeypatch.setattr("alphasentry.market_data._THROTTLE_RETRY_DELAY", 0)
    monkeypatch.setattr("alphasentry.market_data._FAILURES", {})
    history = fetch_history("INFY.NS", tmp_path)
    assert len(calls) == 2 and len(history["bars"]) == 1
