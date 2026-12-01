from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from alphasentry import data

FIXTURE = Path(__file__).parent / "fixtures" / "daily_bars.csv"


def valid_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "NSE:INFY",
                "session": "2024-01-02",
                "open": 100.0,
                "high": 103.0,
                "low": 99.0,
                "close": 102.0,
                "volume": 1_000,
            },
            {
                "symbol": "NSE:INFY",
                "session": "2024-01-03",
                "open": 102.0,
                "high": 105.0,
                "low": 101.0,
                "close": 104.0,
                "volume": 1_100,
            },
        ]
    )


def valid_manifest() -> dict[str, str]:
    return {
        "source": "synthetic-test-fixture",
        "data_mode": "synthetic",
        "retrieved_at": "2026-10-31T12:00:00+00:00",
        "licence_notes": "Generated synthetic values; safe to redistribute.",
        "price_adjustment": "unadjusted synthetic OHLC",
        "universe_policy": "Two fixed synthetic NSE symbols",
        "sha256": "a" * 64,
        "coverage_start": "2024-01-02",
        "coverage_end": "2024-01-03",
    }


def test_sorts_shuffled_panel() -> None:
    result = data.load_daily_bars(FIXTURE)

    observed = list(zip(result["session"].dt.strftime("%Y-%m-%d"), result["symbol"], strict=True))
    assert observed == [
        ("2024-01-02", "NSE:INFY"),
        ("2024-01-02", "NSE:TCS"),
        ("2024-01-03", "NSE:INFY"),
        ("2024-01-03", "NSE:TCS"),
    ]


def test_rejects_duplicate_symbol_session() -> None:
    frame = pd.concat([valid_frame(), valid_frame().iloc[[0]]], ignore_index=True)

    with pytest.raises(ValueError, match="duplicate"):
        data.validate_daily_bars(frame)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("open", 0.0),
        ("close", np.inf),
        ("high", 101.0),
        ("low", 103.0),
    ],
)
def test_rejects_invalid_ohlc(column: str, value: float) -> None:
    frame = valid_frame()
    frame.loc[0, column] = value

    with pytest.raises(ValueError, match="OHLC"):
        data.validate_daily_bars(frame)


def test_rejects_missing_close() -> None:
    frame = valid_frame()
    frame.loc[0, "close"] = np.nan

    with pytest.raises(ValueError, match="OHLC"):
        data.validate_daily_bars(frame)


def test_requires_exchange_qualified_symbol() -> None:
    frame = valid_frame()
    frame.loc[0, "symbol"] = "INFY"

    with pytest.raises(ValueError, match="exchange-qualified"):
        data.validate_daily_bars(frame)


def test_rejects_negative_volume() -> None:
    frame = valid_frame()
    frame.loc[0, "volume"] = -1

    with pytest.raises(ValueError, match="volume"):
        data.validate_daily_bars(frame)


def test_rejects_unexpected_columns() -> None:
    frame = valid_frame().assign(adjusted_close=102.0)

    with pytest.raises(ValueError, match="columns"):
        data.validate_daily_bars(frame)


def test_manifest_requires_licence_notes(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest["licence_notes"] = ""
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="licence_notes"):
        data.load_manifest(path)


def test_manifest_requires_adjustment_policy(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest["price_adjustment"] = ""
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="price_adjustment"):
        data.load_manifest(path)


def test_manifest_loads_typed_dates(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(valid_manifest()), encoding="utf-8")

    manifest = data.load_manifest(path)

    assert manifest.retrieved_at == datetime(2026, 10, 31, 12, tzinfo=UTC)
    assert manifest.coverage_start == date(2024, 1, 2)
    assert manifest.coverage_end == date(2024, 1, 3)


def test_sha256_file_hashes_bytes(tmp_path: Path) -> None:
    path = tmp_path / "payload.bin"
    path.write_bytes(b"abc")

    assert data.sha256_file(path) == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_manifest_requires_explicit_data_mode(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest.pop("data_mode", None)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="data_mode"):
        data.load_manifest(path)


def test_index_symbol_with_spaces_is_exchange_qualified() -> None:
    frame = valid_frame()
    frame["symbol"] = "NSE:NIFTY 50"
    assert data.validate_daily_bars(frame).symbol.iloc[0] == "NSE:NIFTY 50"


@pytest.mark.filterwarnings("error::FutureWarning")
def test_datetime_sessions_preserve_empty_single_and_missing_cases():
    one = valid_frame().iloc[:1].copy()
    one["session"] = pd.to_datetime(one["session"])
    assert data.validate_daily_bars(one.iloc[:0]).empty
    assert data.validate_daily_bars(one)["session"].tolist() == [pd.Timestamp("2024-01-02")]
    with pytest.raises(ValueError, match="valid exchange-session dates"):
        data.validate_daily_bars(one.assign(session=pd.NaT))
    with pytest.raises(ValueError, match="date-only"):
        data.validate_daily_bars(one.assign(session="2024-01-02 00:00:00"))
