"""Adjusted two-year intelligence history, independent of frozen predictions.

Budgets belong to this service owner, not legacy market_data's private globals.
Only completed daily bars are returned; no resampling, repair or synthetic data.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time as clock_time
from collections.abc import Mapping
from contextlib import suppress
from copy import deepcopy
from datetime import UTC, date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .data import DAILY_BAR_COLUMNS, validate_daily_bars
from .intelligence_contracts import IST, as_ist, validate_symbol
from .market_movers import MarketMoversService, private_state_dir

# Existing documented Yahoo identities only; availability requires Phase 2 F9 probes.
_INDEX_TICKERS = {"NIFTY 50": "^NSEI", "NIFTY BANK": "^NSEBANK", "INDIA VIX": "^INDIAVIX"}
# ponytail: one process owns Yahoo; RLock lets serialized history call guarded transfers.
_YAHOO_LOCK = threading.RLock()
# The budget owner is constant, independent of per-service/probe cache paths or overrides.
_YAHOO_BUDGET_PATH = (
    private_state_dir(
        Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "alphasentry-intelligence"
    )
    / "yahoo-budget.json"
)
_YAHOO_STATE_ERROR = False
_YAHOO_LAST_START = float("-inf")
_YAHOO_COOLDOWN = None  # (persisted UTC deadline, process-monotonic deadline)


def _utc_now():
    return datetime.now(UTC)


class _TransferFailure(RuntimeError):
    def __init__(self, code, retry_at=None):
        super().__init__("Yahoo transfer unavailable; research cooldown active")
        self.code = code
        self.retry_at = retry_at


def _read_yahoo_budget():
    """Called under _YAHOO_LOCK; invalid/incomplete state never grants admission."""
    global _YAHOO_STATE_ERROR
    try:
        if _YAHOO_STATE_ERROR:
            raise ValueError("Budget persistence failed")
        try:
            with _YAHOO_BUDGET_PATH.open(encoding="utf-8") as source:
                raw = source.read(2049)
        except FileNotFoundError:
            return dict(
                retry_at=None, last_transfer_at=None, failure_count=0, code=None, pending=False
            )
        state = json.loads(raw)
        if (
            len(raw) > 2048
            or not isinstance(state, dict)
            or set(state) != {"retry_at", "last_transfer_at", "failure_count", "code", "pending"}
            or type(state["failure_count"]) is not int
            or not 0 <= state["failure_count"] <= 5
            or state["code"] not in (None, "provider_rate_limited", "provider_unavailable")
            or state["pending"] is not False
        ):
            raise ValueError("Invalid or unfinished budget")
        for key in ("retry_at", "last_transfer_at"):
            if state[key] is not None:
                stamp = datetime.fromisoformat(state[key])
                if stamp.utcoffset() != timedelta(0):
                    raise ValueError("UTC budget timestamp required")
        if (state["code"] is None) != (state["retry_at"] is None):
            raise ValueError("Inconsistent budget")
        return state
    except (OSError, ValueError, TypeError):
        _YAHOO_STATE_ERROR = True
        raise _TransferFailure("provider_budget_unavailable") from None


def _write_yahoo_budget(state):
    global _YAHOO_STATE_ERROR
    temporary = None
    try:
        _YAHOO_BUDGET_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=_YAHOO_BUDGET_PATH.parent, delete=False
        ) as target:
            temporary = Path(target.name)
            json.dump(state, target)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, _YAHOO_BUDGET_PATH)
    except OSError:
        _YAHOO_STATE_ERROR = True
        raise _TransferFailure("provider_budget_unavailable") from None
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)


def _yahoo_ready(monotonic=None):
    global _YAHOO_COOLDOWN
    # All guarded clients use the process timer domain; injected clocks must share it.
    timer = monotonic or clock_time.monotonic
    state = _read_yahoo_budget()
    if state["retry_at"] is not None:
        deadline = datetime.fromisoformat(state["retry_at"])
        now = _utc_now()
        if _YAHOO_COOLDOWN is None or _YAHOO_COOLDOWN[0] != deadline:
            # Restore once after restart, not on every check (wall time may jump).
            _YAHOO_COOLDOWN = deadline, timer() + max(0, (deadline - now).total_seconds())
        if now < deadline or timer() < _YAHOO_COOLDOWN[1]:
            raise _TransferFailure(state["code"], deadline)
    return state


def _retry_after_deadline(value, now):
    if not isinstance(value, str):
        return now
    try:
        value = value.strip()
        if re.fullmatch(r"[0-9]+", value):
            return now + timedelta(seconds=int(value))
        deadline = parsedate_to_datetime(value)
        if deadline.utcoffset() is None and re.fullmatch(
            r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) "
            r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
            r"[ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4}",
            value,
        ):
            # HTTP's obsolete asctime date has no zone but is defined as UTC.
            deadline = deadline.replace(tzinfo=UTC)
        if deadline.utcoffset() is not None:
            return deadline.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        pass
    return now


def _new_yahoo_session(state_dir, *, monotonic=None, sleep=None):
    import yfinance
    from curl_cffi import CurlOpt
    from curl_cffi.requests import Session
    from curl_cffi.requests.exceptions import RequestException

    timer = monotonic or clock_time.monotonic
    pause = sleep or clock_time.sleep

    class GuardedSession(Session):
        # Public session injection/subclass API; no package methods/globals are patched.
        def check_ready(self):
            with _YAHOO_LOCK:
                _yahoo_ready(timer)

        def request(self, method, url, *args, **kwargs):
            global _YAHOO_LAST_START, _YAHOO_COOLDOWN
            with _YAHOO_LOCK:
                state = _yahoo_ready(timer)
                wait = 1 - (timer() - _YAHOO_LAST_START)
                if state["last_transfer_at"] is not None:
                    last = datetime.fromisoformat(state["last_transfer_at"])
                    wait = max(wait, 1 - (_utc_now() - last).total_seconds())
                if wait > 0:
                    pause(wait)
                _YAHOO_LAST_START = timer()
                state.update(last_transfer_at=_utc_now().isoformat(), pending=True)
                # Reserve durably BEFORE transfer. Crash/write failure leaves pending state
                # unavailable across restarts, rather than forgetting an unknown response.
                _write_yahoo_budget(state)
                try:
                    response = super().request(method, url, *args, **kwargs)
                except (RequestException, OSError, TimeoutError):
                    response = None
                now = _utc_now()
                code = None
                if response is None or response.status_code >= 500:
                    code, deadline = "provider_unavailable", now + timedelta(seconds=300)
                    state["failure_count"] = 0
                elif response.status_code == 429:
                    code = "provider_rate_limited"
                    state["failure_count"] = min(5, state["failure_count"] + 1)
                    delay = min(3600, 300 * 2 ** (state["failure_count"] - 1))
                    deadline = max(
                        now + timedelta(seconds=delay),
                        _retry_after_deadline(
                            getattr(response, "headers", {}).get("Retry-After"), now
                        ),
                    )
                else:
                    state["failure_count"] = 0
                state.update(
                    code=code, retry_at=deadline.isoformat() if code else None, pending=False
                )
                _YAHOO_COOLDOWN = (
                    (deadline, timer() + (deadline - now).total_seconds()) if code else None
                )
                _write_yahoo_budget(state)
                if code:
                    raise _TransferFailure(code, deadline)
                return response

    path = private_state_dir(state_dir) / "yfinance"
    # Supported setter covers timezone, cookie AND ISIN caches; env var alone does not.
    yfinance.set_tz_cache_location(str(path))
    # Some cookie/crumb paths internally request timeout=30. Supported transport
    # options apply last and cap those too, without changing yfinance internals.
    # Per transfer only: several transfers can exceed ten seconds overall.
    return GuardedSession(
        timeout=10,
        retry=0,
        headers={"User-Agent": "market-research-client/1.0"},
        curl_options={CurlOpt.TIMEOUT_MS: 10000, CurlOpt.CONNECTTIMEOUT_MS: 10000},
    )


def _empty():
    return pd.DataFrame(columns=DAILY_BAR_COLUMNS)


class IntelligenceHistoryService:
    def __init__(
        self,
        *,
        ticker_factory=None,
        nse_service=None,
        state_dir=None,
        clock=None,
        monotonic=None,
        sleep=None,
    ):
        self.state_dir = private_state_dir(state_dir)
        self._ticker_factory = ticker_factory
        self._nse = nse_service
        self._owns_nse = nse_service is None
        self._clock = clock or (lambda: datetime.now(IST))
        self._monotonic = monotonic or clock_time.monotonic
        self._sleep = sleep or clock_time.sleep
        # ponytail: serialize research reads; per-symbol single-flight if throughput matters.
        self._lock = threading.Lock()
        self._session = None
        self._rate_limit_error = ()
        self._closed = False
        self._cache = {}
        self._last_start = float("-inf")
        self._failure_until = float("-inf")
        self._last_error = None
        self._last_retry_at = None

    def _ticker(self, identity):
        if self._ticker_factory is not None:
            return self._ticker_factory(identity)
        import yfinance
        from yfinance.exceptions import YFRateLimitError

        self._rate_limit_error = YFRateLimitError
        if self._session is None:
            self._session = _new_yahoo_session(
                self.state_dir, monotonic=self._monotonic, sleep=self._sleep
            )
        return yfinance.Ticker(identity, session=self._session)

    def _yahoo(self, symbol, identity, now, is_index):
        with _YAHOO_LOCK:
            if self._session is not None:
                self._session.check_ready()
            client = self._ticker(identity)
            frame = client.history(
                period="2y",
                interval="1d",
                auto_adjust=True,
                timeout=10,
                actions=False,
                repair=False,
            )
            if self._session is not None:
                # Do not publish if yfinance swallowed an auxiliary failure.
                self._session.check_ready()
            if not isinstance(frame, pd.DataFrame) or frame.empty:
                raise ValueError("Empty history")
            meta = client.get_history_metadata()
            if self._session is not None:
                self._session.check_ready()
            if (
                not isinstance(meta, Mapping)
                or meta.get("symbol") != identity
                or meta.get("currency") != "INR"
                or meta.get("exchangeTimezoneName") != "Asia/Kolkata"
                or meta.get("exchangeName") not in ("NSI", "NSE")
                or meta.get("instrumentType") != ("INDEX" if is_index else "EQUITY")
            ):
                raise ValueError("Provider identity, currency, exchange or timezone mismatch")
            bars = self._normalize_yahoo(frame, symbol, identity, now)
        return self._envelope(
            bars,
            identity,
            now,
            "Yahoo Finance via yfinance",
            "index_level_not_equity_adjusted" if is_index else "yahoo_auto_adjust",
        )

    @staticmethod
    def _normalize_yahoo(frame, symbol, identity, now):
        frame = frame.copy()
        required = ["Open", "High", "Low", "Close", "Volume"]
        if isinstance(frame.columns, pd.MultiIndex):
            if frame.columns.nlevels != 2:
                raise ValueError("Invalid column levels")
            levels = [list(frame.columns.get_level_values(i).unique()) for i in (0, 1)]
            ticker_level = next((i for i in (0, 1) if levels[i] == [identity]), None)
            if ticker_level is None:
                raise ValueError("Ambiguous or mismatched history ticker")
            frame = frame.xs(identity, level=ticker_level, axis=1)
        if frame.columns.duplicated().any() or any(col not in frame for col in required):
            raise ValueError("Invalid OHLCV columns")
        index = frame.index
        if (
            not isinstance(index, pd.DatetimeIndex)
            or index.tz is None
            or index.hasnans
            or str(index.tz) != "Asia/Kolkata"
            or not index.normalize().equals(index)
        ):
            raise ValueError("Daily index must be midnight Asia/Kolkata dates")
        if index.duplicated().any() or any(day > now.date() for day in index.date):
            raise ValueError("Duplicate or future history date")
        if frame[required].map(lambda value: isinstance(value, (bool, np.bool_))).any().any():
            raise ValueError("Boolean OHLCV")
        # Validate even excluded current-day rows; never silently drop malformed bars.
        canonical = pd.DataFrame(
            {"symbol": symbol, "session": index.tz_localize(None)}, index=frame.index
        )
        for source, target in zip(required, DAILY_BAR_COLUMNS[2:], strict=False):
            canonical[target] = frame[source].to_numpy()
        canonical = validate_daily_bars(canonical.reset_index(drop=True))
        canonical = canonical.loc[canonical["session"].dt.date < now.date()].reset_index(drop=True)
        if canonical.empty:
            raise ValueError("No completed history sessions")
        return canonical

    def _index_primary(self, index, now):
        if self._nse is None:
            self._nse = MarketMoversService(
                state_dir=self.state_dir, clock=self._clock, monotonic=self._monotonic
            )
        end = now.date() - timedelta(days=1)
        start = (
            end.replace(year=end.year - 2)
            if (end.month, end.day) != (2, 29)
            else date(end.year - 2, 2, 28)
        )
        rows = self._nse.read(
            "fetch_historical_index_data", index=index, from_date=start, to_date=end
        )
        if not isinstance(rows, list) or not rows:
            raise ValueError("Empty index history")
        records = []
        for row in rows:
            if row["EOD_INDEX_NAME"] != index:
                raise ValueError("Wrong index identity")
            day = datetime.strptime(row["EOD_TIMESTAMP"], "%d-%b-%Y").date()
            if not start <= day <= end:
                raise ValueError("Out-of-range index session")
            values = [
                row[key]
                for key in (
                    "EOD_OPEN_INDEX_VAL",
                    "EOD_HIGH_INDEX_VAL",
                    "EOD_LOW_INDEX_VAL",
                    "EOD_CLOSE_INDEX_VAL",
                    "HIT_TRADED_QTY",
                )
            ]
            if any(isinstance(v, (bool, np.bool_)) for v in values):
                raise ValueError("Boolean index OHLCV")
            records.append(
                dict(zip(DAILY_BAR_COLUMNS, ["NSE:" + index, day, *values], strict=False))
            )
        bars = validate_daily_bars(pd.DataFrame(records))
        return self._envelope(
            bars, index, now, "NSE index history", "index_level_not_equity_adjusted"
        )

    @staticmethod
    def _envelope(bars, identity, now, source, adjustment):
        session = bars["session"].iloc[-1].date()
        return dict(
            bars=bars,
            provider_symbol=identity,
            data_sources=[source],
            analysis_session=session.isoformat(),
            data_as_of=datetime.combine(session, time(15, 30), IST).isoformat(),
            retrieved_at=now.isoformat(),
            price_adjustment=adjustment,
            currency="INR",
            timezone="Asia/Kolkata",
            # Public dates do not certify an exchange calendar or adjustments.
            calendar_uncertain=True,
            stale=True,
            error=None,
        )

    def _load(self, symbol, identity, is_index=False):
        with self._lock:
            now = as_ist(self._clock())
            cached = self._cache.get(symbol)
            if self._closed:
                return self._unavailable(cached, "service_closed")
            if self._monotonic() < self._failure_until:
                return self._unavailable(cached, self._last_error, self._last_retry_at)
            if cached and self._monotonic() - cached[0] < 300:
                return deepcopy(cached[1])
            wait = 1 - (self._monotonic() - self._last_start)
            if wait > 0:
                self._sleep(wait)
            self._last_start = self._monotonic()
            now = as_ist(self._clock())
            try:
                if is_index:
                    try:
                        result = self._index_primary(identity, now)
                    except Exception:
                        result = self._yahoo(symbol, _INDEX_TICKERS[identity], now, True)
                        result["fallback_reason"] = "nse_index_history_unavailable"
                else:
                    result = self._yahoo(symbol, identity, now, False)
                # Keep actual retrieval completion separate from the underlying close.
                result["retrieved_at"] = as_ist(self._clock()).isoformat()
                self._cache[symbol] = (self._monotonic(), result)
                self._last_error = None
                return deepcopy(result)
            except Exception as exc:
                self._last_error = (
                    "provider_rate_limited"
                    if isinstance(exc, self._rate_limit_error)
                    else exc.code
                    if isinstance(exc, _TransferFailure)
                    else "provider_unavailable"
                )
                self._last_retry_at = exc.retry_at if isinstance(exc, _TransferFailure) else None
                delay = (
                    max(300, (self._last_retry_at - _utc_now()).total_seconds())
                    if self._last_retry_at
                    else 300
                )
                self._failure_until = self._monotonic() + delay
                return self._unavailable(cached, self._last_error, self._last_retry_at)

    @staticmethod
    def _unavailable(cached, code, retry_at=None):
        result = (
            deepcopy(cached[1])
            if cached
            else dict(
                bars=_empty(),
                provider_symbol=None,
                data_sources=[],
                analysis_session=None,
                data_as_of=None,
                retrieved_at=None,
                price_adjustment=None,
                currency=None,
                timezone=None,
                calendar_uncertain=True,
            )
        )
        result.update(stale=True, error=dict(code=code, message="Intelligence history unavailable"))
        if retry_at is not None:
            result["error"]["retry_at"] = retry_at.astimezone(UTC).isoformat()
        return result

    def history(self, symbol: str) -> dict:
        validate_symbol(symbol)
        return self._load(symbol, symbol[4:] + ".NS")

    def index_history(self, index: str) -> dict:
        if index not in _INDEX_TICKERS:
            raise ValueError("Index identity is not supported")
        return self._load("NSE:" + index, index, True)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                if self._session is not None:
                    with _YAHOO_LOCK:
                        self._session.close()
                if self._owns_nse and self._nse is not None:
                    self._nse.close()
