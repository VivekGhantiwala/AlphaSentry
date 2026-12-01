"""Opt-in, read-only Upstox daily candles for the local chart."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic as _monotonic
from time import sleep
from typing import Any, cast
from urllib.parse import quote

import pandas as pd

from .data import validate_daily_bars
from .intelligence_contracts import IST
from .repository import InstrumentRecord

_SOURCE = "Upstox V3 historical daily candles"
_FIRST_DATE = date(2000, 1, 1)
_MAX_BODY = 1024 * 1024
_TRANSFER_TIMEOUT = 10.0
_OHLCV = ("open", "high", "low", "close", "volume")
_RATE_LIMITED = "Upstox rate limit active. No automatic retry."
_REQUEST_LOCK = Lock()
_cooldown_until = 0.0
_next_transfer_at = 0.0


class _Unavailable(ValueError):
    pass


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _instrument_keys(raw: str) -> dict[str, str]:
    if not 0 < len(raw) <= 32767:
        return {}
    try:
        records = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(records, list):
        return {}
    keys: dict[str, str] = {}
    seen: set[str] = set()
    for record in records:
        if (
            not isinstance(record, dict)
            or record.get("segment") != "NSE_EQ"
            or record.get("instrument_type") != "EQ"
        ):
            return {}
        symbol, isin, key = (
            record.get(field) for field in ("trading_symbol", "isin", "instrument_key")
        )
        if (
            not isinstance(symbol, str)
            or not re.fullmatch(r"[A-Z0-9&._-]+", symbol)
            or not isinstance(isin, str)
            or not re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", isin)
            or key != f"NSE_EQ|{isin}"
            or symbol in keys
            or key in seen
        ):
            return {}
        keys[symbol] = key
        seen.add(key)
    return keys


def _retry_delay(header: str, now: datetime) -> float:
    delay = 300.0
    try:
        value = header.strip()
        if re.fullmatch(r"[0-9]+", value):
            seconds = float(value)
            return max(delay, seconds) if math.isfinite(seconds) else delay
        deadline = parsedate_to_datetime(value)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=UTC)
        return max(delay, (deadline - now).total_seconds())
    except (ValueError, OverflowError):
        return delay


def _decode(
    body: bytearray, symbol: str, start: date, end: date, limit: int
) -> list[dict[str, Any]]:
    payload = json.loads(body)
    if (
        not isinstance(payload, dict)
        or payload.get("status") != "success"
        or not isinstance(payload.get("data"), dict)
    ):
        raise ValueError("Invalid candle envelope")
    candles = payload["data"].get("candles")
    if not isinstance(candles, list) or len(candles) > (end - start).days + 1:
        raise ValueError("Invalid candle count")
    rows = []
    for candle in candles:
        if (
            not isinstance(candle, list)
            or len(candle) != 7
            or not isinstance(candle[0], str)
            or any(type(value) not in (int, float) for value in candle[1:6])
        ):
            raise ValueError("Invalid candle row")
        stamp = datetime.fromisoformat(candle[0])
        if stamp.utcoffset() is None:
            raise ValueError("Missing candle timezone")
        session = stamp.astimezone(IST).date()
        if not start <= session <= end:
            raise ValueError("Candle outside requested dates")
        rows.append(
            {"symbol": symbol, "session": session, **dict(zip(_OHLCV, candle[1:6], strict=False))}
        )
    if not rows:
        return []
    # Validation canonicalizes session dates to pandas Timestamps.
    frame = validate_daily_bars(pd.DataFrame(rows)).tail(limit)
    return [
        {
            "time": int(cast(pd.Timestamp, row.session).replace(tzinfo=UTC).timestamp()),
            **{field: float(getattr(row, field)) for field in _OHLCV},
        }
        for row in frame.itertuples(index=False)
    ]


class UpstoxHistory:
    def __init__(self, keys: dict[str, str] | None = None) -> None:
        self._keys = (
            keys
            if keys is not None
            else _instrument_keys(os.getenv("ALPHASENTRY_UPSTOX_INSTRUMENTS_JSON", ""))
        )
        self._token = os.getenv("ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN", "")
        self._httpx = None
        if (
            self._keys
            and len(self._token) <= 4096
            and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", self._token)
        ):
            try:
                import httpx
            except ImportError:
                return
            self._httpx = httpx

    @property
    def configured(self) -> bool:
        return self._httpx is not None

    async def _download(self, url: str) -> bytearray:
        global _cooldown_until
        assert self._httpx is not None
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "User-Agent": "market-research-client/1.0",
        }
        body = bytearray()
        async with asyncio.timeout(_TRANSFER_TIMEOUT):
            async with (
                self._httpx.AsyncClient(
                    timeout=_TRANSFER_TIMEOUT, trust_env=False, follow_redirects=False
                ) as client,
                client.stream("GET", url, headers=headers) as response,
            ):
                if response.status_code == 429:
                    _cooldown_until = _monotonic() + _retry_delay(
                        response.headers.get("Retry-After", ""), _utc_now()
                    )
                    raise _Unavailable(_RATE_LIMITED)
                if response.status_code in (401, 403):
                    raise _Unavailable(
                        "Upstox rejected the Analytics Token or historical-data permission."
                    )
                if response.status_code != 200:
                    raise _Unavailable("Upstox daily history could not be reached.")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise _Unavailable("Upstox returned an unsupported candle encoding.")
                async for chunk in response.aiter_bytes(16384):
                    if len(body) + len(chunk) > _MAX_BODY:
                        raise _Unavailable("Upstox candle response exceeded the local size limit.")
                    body.extend(chunk)
        return body

    def _transfer(self, url: str, *, sequenced: bool = False) -> bytearray:
        global _next_transfer_at
        if self._httpx is None:
            raise _Unavailable("Read-only market data is not configured.")
        if not _REQUEST_LOCK.acquire(blocking=False):
            raise _Unavailable("Another Upstox candle request is in progress.")
        try:
            tick = _monotonic()
            if tick < _cooldown_until:
                raise _Unavailable(_RATE_LIMITED)
            delay = _next_transfer_at - tick
            if delay > 0:
                if not sequenced or delay > 1.0:
                    raise _Unavailable("Upstox requests are paced. No automatic retry.")
                sleep(delay)
            _next_transfer_at = _monotonic() + 1.0
            return asyncio.run(self._download(url))
        except (TimeoutError, self._httpx.TimeoutException):
            raise _Unavailable("Upstox market data request timed out.") from None
        except self._httpx.HTTPError:
            raise _Unavailable("Upstox market data could not be reached.") from None
        finally:
            _REQUEST_LOCK.release()

    def _data(self, url: str, *, sequenced: bool = False) -> dict:
        try:
            obj = json.loads(self._transfer(url, sequenced=sequenced))
            if obj["status"] == "success" and isinstance(obj["data"], dict):
                return obj["data"]
        except _Unavailable:
            raise
        except (KeyError, ValueError, TypeError, RecursionError):
            pass
        raise _Unavailable("Invalid market-data response.")

    def daily_quotes(self, keys: list[str], *, sequenced: bool = False) -> dict:
        allowed = set(self._keys.values())
        if not 1 <= len(keys) <= 100 or len(keys) != len(set(keys)) or not set(keys) <= allowed:
            raise _Unavailable("Invalid cash quote batch.")
        encoded = quote(",".join(keys), safe="")
        return self._data(
            f"https://api.upstox.com/v3/market-quote/ohlc?instrument_key={encoded}&interval=1d",
            sequenced=sequenced,
        )

    def minute_snapshot(self, instrument: InstrumentRecord, session: date) -> dict:
        key = self._keys.get(instrument.symbol)
        start = _utc_now().astimezone(IST)
        if (
            not key
            or instrument.exchange != "NSE"
            or instrument.kind != "cash"
            or session != start.date()
        ):
            raise _Unavailable("Choose today in India and a mapped NSE cash stock.")
        status = self._data("https://api.upstox.com/v2/market/status/NSE")
        stamp = status.get("last_updated")
        if (
            status.get("exchange") != "NSE"
            or type(stamp) is not int
            or not 0 <= int(_utc_now().timestamp() * 1000) - stamp <= 300_000
        ):
            raise _Unavailable("Exchange status is undated or stale; following stopped.")
        if status.get("status") != "NORMAL_OPEN":
            raise _Unavailable(
                "NSE is not reporting normal trading. Showing completed daily history instead."
            )
        start = _utc_now().astimezone(IST)
        data = self._data(
            f"https://api.upstox.com/v3/historical-candle/intraday/{quote(key, safe='')}/minutes/1",
            sequenced=True,
        )
        received = _utc_now()
        rows = data.get("candles")
        if not isinstance(rows, list) or not 0 < len(rows) <= 1440:
            raise _Unavailable("No usable minute observations.")
        bars = {}
        try:
            for row in rows:
                stamp_iso, o, h, low, c, v, _oi = row
                t = datetime.fromisoformat(stamp_iso)
                if (
                    t.utcoffset() is None
                    or t.astimezone(IST).date() != session
                    or t.second
                    or t.microsecond
                    or t > received
                    or t in bars
                    or not all(
                        type(n) in (int, float) and math.isfinite(n) and n > 0
                        for n in (o, h, low, c)
                    )
                    or low > min(o, c)
                    or h < max(o, c)
                    or type(v) is not int
                    or v < 0
                ):
                    raise ValueError
                bars[t] = dict(
                    time=int(t.timestamp()),
                    open=o,
                    high=h,
                    low=low,
                    close=c,
                    volume=v,
                    forming=t + timedelta(minutes=1) > start,
                )
        except (ValueError, TypeError, OverflowError):
            raise _Unavailable("Invalid or misdated minute observations.") from None
        return dict(
            symbol=instrument.id,
            session=session,
            bars=[bars[t] for t in sorted(bars)],
            retrieved_at=received.isoformat(),
            source="Upstox V3 intraday candles",
            stale=(received - max(bars)).total_seconds() > 180,
        )

    def history(self, instrument: InstrumentRecord, as_of: date, limit: int) -> dict[str, Any]:
        result = {
            "status": "unavailable",
            "data_mode": "historical",
            "symbol": instrument.id,
            "as_of": as_of,
            "last_session": None,
            "bars": [],
            "source": None,
            "sha256": None,
            "licence_notes": None,
            "price_adjustment": None,
            "unavailable_reason": None,
        }

        def unavailable(reason: str) -> dict[str, Any]:
            return {**result, "unavailable_reason": reason}

        if self._httpx is None:
            return unavailable(
                "Upstox chart history is not configured. Check the local token, mapping, "
                "and optional dependencies."
            )
        key = (
            self._keys.get(instrument.symbol)
            if instrument.exchange == "NSE" and instrument.kind == "cash"
            else None
        )
        if key is None:
            return unavailable("No verified Upstox mapping for this NSE cash instrument.")
        end = min(as_of, _utc_now().astimezone(IST).date() - timedelta(days=1))
        if end < _FIRST_DATE:
            return unavailable("No Upstox daily history in this date range.")
        start = max(_FIRST_DATE, end - timedelta(days=min(3650, max(30, 2 * limit)) - 1))
        url = (
            f"https://api.upstox.com/v3/historical-candle/{quote(key, safe='')}"
            f"/days/1/{end}/{start}"
        )
        try:
            body = self._transfer(url)
        except _Unavailable as exc:
            return unavailable(str(exc))

        try:
            bars = _decode(body, instrument.id, start, end, limit)
        except (ValueError, TypeError, OverflowError, RecursionError):
            return unavailable("Upstox returned invalid daily candles.")
        if not bars:
            return unavailable("Upstox returned no finalized daily candles in the requested range.")
        return {
            **result,
            "status": "available",
            "bars": bars,
            "source": _SOURCE,
            "last_session": datetime.fromtimestamp(bars[-1]["time"], UTC).date(),
            "retrieved_at": _utc_now().isoformat(),
            "sha256": hashlib.sha256(body).hexdigest(),
            "price_adjustment": "Provider OHLC; split and bonus adjustment basis unverified",
            "licence_notes": "Provider terms apply; no redistribution permission implied",
            "warnings": ["Historical candles only; not a live feed. Today in India is excluded."],
        }
