"""Bounded real-data access for private historical research; never a live feed."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
_LOCK = threading.Lock()
_LAST_REQUEST = 0.0
_FAILURES: dict[str, float] = {}
_THROTTLE_RETRY_DELAY = 2.0
_INDEX = {"NSE:NIFTY 50": "^NSEI", "NSE:NIFTY BANK": "^NSEBANK", "NSE:INDIA VIX": "^INDIAVIX"}


def yahoo_symbol(identifier: str, kind: str) -> str | None:
    if kind == "index":
        return _INDEX.get(identifier)
    exchange, _, symbol = identifier.partition(":")
    if kind == "cash" and exchange == "NSE" and re.fullmatch(r"[A-Z0-9&._-]+", symbol):
        return f"{symbol}.NS"
    return None


def decode_yahoo(raw: bytes, symbol: str, now: datetime) -> dict:
    try:
        payload = json.loads(raw)
        chart = payload["chart"]
        if chart.get("error"):
            raise ValueError("Provider reports no historical data for this identity.")
        result = chart["result"][0]
        meta = result["meta"]
        if (
            meta["symbol"] != symbol
            or meta.get("currency") != "INR"
            or meta.get("exchangeTimezoneName") != "Asia/Kolkata"
        ):
            raise ValueError("Provider identity, currency or exchange timezone does not match.")
        quote = result["indicators"]["quote"][0]
        bars = []
        missing = 0
        today = now.astimezone(IST).date()
        for index, timestamp in enumerate(result.get("timestamp", [])):
            session = datetime.fromtimestamp(timestamp, IST).date()
            # Conservative finality: today's row is never used, even after the close.
            if session >= today:
                continue
            values = {
                field: quote[field][index] for field in ("open", "high", "low", "close", "volume")
            }
            if any(value is None for value in values.values()):
                missing += 1
                continue
            if any(not math.isfinite(value) for value in values.values()):
                raise ValueError("Provider returned non-finite OHLCV.")
            if (
                min(values[field] for field in ("open", "high", "low", "close")) <= 0
                or values["volume"] < 0
            ):
                raise ValueError("Provider returned invalid prices or volume.")
            if values["high"] < max(values["open"], values["close"], values["low"]) or values[
                "low"
            ] > min(values["open"], values["close"]):
                raise ValueError("Provider OHLC range is invalid.")
            bars.append({"session": session.isoformat(), **values})
        bars.sort(key=lambda row: row["session"])
        if not bars or len({row["session"] for row in bars}) != len(bars):
            raise ValueError("No unique finalized daily history returned.")
        return {
            "bars": bars,
            "source": "Yahoo Finance public historical data",
            "data_mode": "historical",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "retrieved_at": now.isoformat(),
            "missing_rows": missing,
            "price_adjustment": (
                "Provider OHLC; adjustment policy not independently certified. "
                "AdjClose is not mixed into OHLC."
            ),
            "licence_notes": (
                "Personal historical research only; provider terms apply. "
                "No redistribution permission implied."
            ),
        }
    except (KeyError, IndexError, TypeError, OverflowError) as error:
        raise ValueError("Malformed historical provider response.") from error


def _download_url(url: str, max_bytes: int) -> bytes:
    """Bounded fixed-provider read; callers hold _LOCK for serialized spacing."""
    global _LAST_REQUEST
    wait = 1.0 - (time.monotonic() - _LAST_REQUEST)
    if wait > 0:
        time.sleep(wait)
    _LAST_REQUEST = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": "AlphaSentry-local-research/0.1"})
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("Public response exceeds the local size limit.")
    return raw


def _download(symbol: str) -> bytes:
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol, safe='')}"
        "?range=5y&interval=1d&events=div%2Csplits"
    )
    return _download_url(url, 8 * 1024 * 1024)


def _download_with_throttle_retry(symbol: str) -> bytes:
    """One bounded retry for provider throttling; never substitutes generated prices."""
    for attempt in range(2):
        try:
            return _download(symbol)
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt == 0:
                time.sleep(_THROTTLE_RETRY_DELAY)
                continue
            raise
    raise ValueError("Historical provider unavailable. No generated data substituted.")


def fetch_history(symbol: str, cache_directory: Path, *, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    filename = hashlib.sha256(symbol.encode()).hexdigest()[:24] + ".json"
    cache = cache_directory / filename
    # ponytail: one local network reader; use a rate-limited queue for multi-user service.
    with _LOCK:
        raw = None
        fetched_at = now
        if cache.is_file():
            try:
                cached = json.loads(cache.read_text(encoding="utf-8"))
                fetched_at = datetime.fromisoformat(cached["fetched_at"])
                age = (now - fetched_at).total_seconds()
                if (
                    fetched_at.astimezone(IST).date() == now.astimezone(IST).date()
                    and 0 <= age < 21600
                ):
                    raw = cached["raw"].encode("utf-8")
            except (OSError, ValueError, KeyError, TypeError):
                raw = None
        if raw is None:
            if _FAILURES.get(symbol, 0) > time.monotonic():
                raise ValueError(
                    "Provider cooldown active. Retry after five minutes; "
                    "no generated data substituted."
                )
            try:
                raw = _download_with_throttle_retry(symbol)
                decoded = decode_yahoo(raw, symbol, now)
            except (OSError, ValueError) as error:
                _FAILURES[symbol] = time.monotonic() + 300
                raise ValueError(
                    "Historical provider unavailable or invalid. No generated data substituted."
                ) from error
            cache_directory.mkdir(parents=True, exist_ok=True)
            temporary = cache.with_suffix(".tmp")
            temporary.write_text(
                json.dumps({"fetched_at": now.isoformat(), "raw": raw.decode("utf-8")}),
                encoding="utf-8",
            )
            os.replace(temporary, cache)
            return decoded
        decoded = decode_yahoo(raw, symbol, now)
        decoded["retrieved_at"] = fetched_at.isoformat()
        return decoded
