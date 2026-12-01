"""Daily-bar data contracts and provenance metadata."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
import pandas as pd

DAILY_BAR_COLUMNS = ("symbol", "session", "open", "high", "low", "close", "volume")
_SYMBOL_PATTERN = re.compile(r"(?:NSE|BSE|NFO|BFO):[^:\s]+(?: +[^:\s]+)*\Z")
_SHA256_PATTERN = re.compile(r"[0-9a-fA-F]{64}\Z")


@dataclass(frozen=True)
class DatasetManifest:
    source: str
    data_mode: Literal["synthetic", "historical", "live"]
    retrieved_at: datetime
    licence_notes: str
    price_adjustment: str
    universe_policy: str
    sha256: str
    coverage_start: date
    coverage_end: date

    def __post_init__(self) -> None:
        if self.data_mode not in ("synthetic", "historical", "live"):
            raise ValueError("data_mode must be explicit: synthetic, historical, or live")
        for field_name in (
            "source",
            "licence_notes",
            "price_adjustment",
            "universe_policy",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must not be empty")
        if not isinstance(self.retrieved_at, datetime):
            raise ValueError("retrieved_at must be an ISO-8601 datetime")
        if self.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must include a UTC offset")
        if not isinstance(self.coverage_start, date) or not isinstance(self.coverage_end, date):
            raise ValueError("coverage dates must be ISO-8601 dates")
        if self.coverage_start > self.coverage_end:
            raise ValueError("coverage_start must not follow coverage_end")
        if not isinstance(self.sha256, str) or not _SHA256_PATTERN.fullmatch(self.sha256):
            raise ValueError("sha256 must contain 64 hexadecimal characters")


def load_daily_bars(path: Path) -> pd.DataFrame:
    """Load and validate a daily OHLCV panel from CSV."""
    return validate_daily_bars(pd.read_csv(path))


def validate_daily_bars(
    frame: pd.DataFrame, *, zero_price_symbols: set[str] | None = None
) -> pd.DataFrame:
    """Return a canonical daily-bar panel or reject invalid market data."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("daily bars must be a pandas DataFrame")
    if len(frame.columns) != len(DAILY_BAR_COLUMNS) or set(frame.columns) != set(DAILY_BAR_COLUMNS):
        raise ValueError(f"daily-bar columns must be exactly {DAILY_BAR_COLUMNS}")

    result = frame.loc[:, DAILY_BAR_COLUMNS].copy()

    symbols = result["symbol"].astype("string")
    if symbols.isna().any() or not symbols.str.fullmatch(_SYMBOL_PATTERN).all():
        raise ValueError("symbol must be exchange-qualified, for example NSE:INFY")
    result["symbol"] = symbols

    invalid_date_strings = (
        result["session"]
        .map(
            lambda value: (
                isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None
            )
        )
        .to_numpy(dtype=bool)
    )
    if invalid_date_strings.any():
        raise ValueError("session must contain date-only exchange-session dates")
    sessions = pd.to_datetime(result["session"], errors="coerce")
    if (
        not pd.api.types.is_datetime64_any_dtype(sessions)
        or sessions.dt.tz is not None
        or sessions.isna().any()
        or not sessions.dt.normalize().equals(sessions)
    ):
        raise ValueError("session must contain valid exchange-session dates without timezones")
    result["session"] = sessions

    ohlc = list(DAILY_BAR_COLUMNS[2:6])
    for column in (*ohlc, "volume"):
        result[column] = pd.to_numeric(result[column], errors="coerce")

    price_values = result[ohlc].to_numpy(dtype=float)
    zero_allowed = result["symbol"].isin(zero_price_symbols or set()).to_numpy()[:, None]
    invalid_prices = (price_values < 0) | ((price_values == 0) & ~zero_allowed)
    if not np.isfinite(price_values).all() or invalid_prices.any():
        raise ValueError("OHLC values must be finite and positive")
    if (
        result["high"].lt(result[["open", "low", "close"]].max(axis=1)).any()
        or result["low"].gt(result[["open", "high", "close"]].min(axis=1)).any()
    ):
        raise ValueError("OHLC high/low ranges are invalid")

    volume_values = result["volume"].to_numpy(dtype=float)
    if not np.isfinite(volume_values).all() or (volume_values < 0).any():
        raise ValueError("volume must be finite and nonnegative")

    if result.duplicated(["symbol", "session"]).any():
        raise ValueError("duplicate symbol/session rows are not allowed")

    return result.sort_values(["session", "symbol"], kind="stable").reset_index(drop=True)


def parse_manifest(raw: str | bytes) -> DatasetManifest:
    """Parse typed dataset provenance from one immutable JSON snapshot."""
    try:
        payload: Any = json.loads(raw)
        if not isinstance(payload, dict):
            raise TypeError("manifest root must be an object")
        return DatasetManifest(
            source=payload["source"],
            # DatasetManifest validates the mode after all fields are parsed.
            data_mode=cast(Literal["synthetic", "historical", "live"], payload.get("data_mode")),
            retrieved_at=datetime.fromisoformat(payload["retrieved_at"]),
            licence_notes=payload["licence_notes"],
            price_adjustment=payload["price_adjustment"],
            universe_policy=payload["universe_policy"],
            sha256=payload["sha256"],
            coverage_start=date.fromisoformat(payload["coverage_start"]),
            coverage_end=date.fromisoformat(payload["coverage_end"]),
        )
    except (KeyError, TypeError) as error:
        raise ValueError("invalid dataset manifest") from error


def load_manifest(path: Path) -> DatasetManifest:
    """Load typed dataset provenance from JSON."""
    return parse_manifest(path.read_bytes())


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a file's bytes."""
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()
