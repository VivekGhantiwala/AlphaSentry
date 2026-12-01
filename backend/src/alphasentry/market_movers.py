"""Bounded, lazy NSE reads and a single cached Nifty 500 universe.

Provider cookies never belong in the repository. No provider is imported or
constructed until a read; one service owns one client and its shutdown.
"""

from __future__ import annotations

import math
import os
import threading
import time as clock_time
from copy import deepcopy
from datetime import datetime, time, timedelta
from pathlib import Path

from .intelligence_contracts import IST, as_ist, is_stale, validate_symbol

_REPO = Path(__file__).resolve().parents[3]


def private_state_dir(value=None) -> Path:
    """Reject repository paths lexically before resolving outside junctions."""
    value = value if value is not None else os.environ.get("ALPHASENTRY_INTELLIGENCE_STATE_DIR")
    if value is None:
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            raise ValueError("An outside-repository intelligence state directory is required")
        value = Path(base) / "alphasentry-intelligence"
    path = Path(os.path.abspath(value))
    if path.is_relative_to(_REPO):
        raise ValueError("Intelligence state must be outside the repository and original .local")
    path = path.resolve()
    if path.is_relative_to(_REPO):
        raise ValueError("Intelligence state cannot resolve into the repository")
    return path


def _stamp(value, now):
    if not isinstance(value, str):
        return None
    try:
        # NSE publishes these local wall times; a date alone is not an update time.
        parsed = datetime.strptime(value, "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.utcoffset() is None:
                return None
            parsed = parsed.astimezone(IST)
        except ValueError:
            return None
    return parsed if parsed <= now else None


def _number(value):
    if isinstance(value, bool):
        raise ValueError("Boolean is not a quote")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite quote")
    return number


class MarketMoversService:
    def __init__(self, *, client_factory=None, state_dir=None, clock=None, monotonic=None):
        self.state_dir = private_state_dir(state_dir)
        self._factory = client_factory
        self._clock = clock or (lambda: datetime.now(IST))
        self._monotonic = monotonic or clock_time.monotonic
        self._client = None
        self._client_retry_at = float("-inf")
        self._closed = False
        self._provider_lock = threading.RLock()
        # ponytail: one refresh lock for this bounded universe; per-key locks if universes expand.
        self._refresh_lock = threading.Lock()
        self._cache = None
        self._last_attempt = float("-inf")
        self._closed_attempts = set()
        self._error = None
        self._holidays = set()
        self._calendar_known = False
        self._status_state = None
        self._status_phase = None
        self._status_day = None

    def read(self, method: str, *args, **kwargs):
        """Shared serialized provider boundary, also usable by the move explainer.

        This lock includes construction (which itself fetches cookies). Movers'
        refresh budget is separate from future consumers' own operation budgets.
        An injected factory owns its provider retry policy and receives only
        download_folder and timeout; the default NSE adapter disables retries.
        """
        allowed = {
            "status",
            "holidays",
            "list_equity_stocks_by_index",
            "fetch_historical_index_data",
            "announcements",
            "actions",
            "board_meetings",
        }
        if method not in allowed:
            raise ValueError("Unsupported NSE read")
        with self._provider_lock:
            if self._closed:
                raise RuntimeError("Intelligence provider is closed")
            if self._client is None:
                if self._monotonic() < self._client_retry_at:
                    raise RuntimeError("NSE construction is cooling down")
                # Construction can request cookies; reserve before it, including failures.
                self._client_retry_at = self._monotonic() + 60
                options = dict(download_folder=self.state_dir / "nse", timeout=10)
                factory = self._factory
                if factory is None:
                    from nse import NSE, RetryConfig

                    factory = NSE
                    options["retry_config"] = RetryConfig(total=0)
                self._client = factory(**options)
            return getattr(self._client, method)(*args, **kwargs)

    def _clock_state(self, now):
        if now.weekday() >= 5 or now.date() in self._holidays:
            return "closed"
        if time(9) <= now.time() < time(9, 15):
            return "pre_market"
        if time(9, 15) <= now.time() < time(15, 30):
            return "live"
        return "closed"

    def _state(self, now):
        phase = self._clock_state(now)
        if (
            self._status_state is not None
            and phase == self._status_phase
            and self._status_day == now.date()
        ):
            return self._status_state, not self._calendar_known
        return phase, True

    def _last_close(self, now):
        day = now.date()
        if now.time() < time(15, 30):
            day -= timedelta(days=1)
        while day.weekday() >= 5 or day in self._holidays:
            day -= timedelta(days=1)
        return datetime.combine(day, time(15, 30), IST)

    def market_context(self) -> dict:
        """Current calendar/status context without a provider read or universe refresh."""
        with self._refresh_lock:
            now = as_ist(self._clock())
            state, uncertain = self._state(now)
            return dict(
                market_state=state,
                market_closed=state == "closed",
                calendar_uncertain=uncertain,
                last_completed_session_close=self._last_close(now).isoformat(),
            )

    def _refresh_calendar(self, now):
        self._status_state = None
        self._calendar_known = False
        try:
            payload = self.read("holidays")
            rows = payload["CM"]
            if not isinstance(rows, list):
                raise ValueError("Invalid holiday list")
            holidays = {datetime.strptime(r["tradingDate"], "%d-%b-%Y").date() for r in rows}
            self._holidays = holidays
            self._calendar_known = True
        except Exception:
            # Retained known holidays remain useful but are not newly certified.
            pass
        try:
            rows = self.read("status")
            if not isinstance(rows, list):
                raise ValueError("Invalid status list")
            candidates = [
                r for r in rows if isinstance(r, dict) and r.get("market") == "Capital Market"
            ]
            if len(candidates) != 1:
                raise ValueError("Missing or ambiguous capital-market state")
            row = candidates[0]
            date_value = row.get("tradeDate", "")
            reported = _stamp(date_value, now)
            day = reported.date() if reported else datetime.strptime(date_value, "%d-%b-%Y").date()
            states = {
                "Open": "live",
                "Closed": "closed",
                "Pre Open": "pre_market",
                "Pre-Open": "pre_market",
            }
            state = states[row["marketStatus"]]
            if day != now.date():
                raise ValueError("Status is not from this date")
            self._status_state = state
            self._status_phase = self._clock_state(now)
            self._status_day = now.date()
        except Exception:
            pass

    def _normalize(self, payload, now):
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Malformed universe")
        rows, invalid, aggregates = [], 0, 0
        seen, duplicates = set(), set()
        for raw in payload["data"]:
            if isinstance(raw, dict) and raw.get("symbol") == "NIFTY 500":
                aggregates += 1
                continue
            try:
                symbol = validate_symbol("NSE:" + raw["symbol"])
                price, change, volume = (
                    _number(raw[key]) for key in ("lastPrice", "pChange", "totalTradedVolume")
                )
                if price <= 0 or volume < 0 or not volume.is_integer():
                    raise ValueError("Invalid price or volume")
                stamp = _stamp(raw.get("lastUpdateTime", payload.get("timestamp")), now)
                if symbol in seen:
                    duplicates.add(symbol)
                seen.add(symbol)
                rows.append(
                    dict(
                        symbol=symbol,
                        ltp=price,
                        change_pct=change,
                        volume=int(volume),
                        data_as_of=stamp.isoformat() if stamp else None,
                    )
                )
            except (KeyError, TypeError, ValueError, OverflowError):
                invalid += 1
        if duplicates:
            invalid += sum(r["symbol"] in duplicates for r in rows)
            rows = [r for r in rows if r["symbol"] not in duplicates]
        if payload["data"] and not rows and invalid:
            raise ValueError("No valid members")
        times = [r["data_as_of"] for r in rows]
        stamp = min(times) if times and all(times) else None
        return dict(
            items=rows,
            data_as_of=stamp,
            retrieved_at=now.isoformat(),
            diagnostics=dict(invalid_rows=invalid, aggregate_rows=aggregates),
        )

    def _snapshot(self):
        with self._refresh_lock:
            now = as_ist(self._clock())
            state, uncertain = self._state(now)
            closed_key = self._last_close(now).date()
            should_refresh = not self._closed and self._monotonic() - self._last_attempt >= 60
            if state == "closed":
                should_refresh &= self._cache is None and closed_key not in self._closed_attempts
            if should_refresh:
                self._last_attempt = self._monotonic()
                if state == "closed":
                    self._closed_attempts = {closed_key}
                try:
                    self._refresh_calendar(now)
                    state, uncertain = self._state(now)
                    if state == "closed":
                        # Calendar/status can override a live clock; reserve before member I/O.
                        self._closed_attempts = {self._last_close(now).date()}
                    payload = self.read("list_equity_stocks_by_index", "nifty 500")
                    self._cache = self._normalize(payload, as_ist(self._clock()))
                    self._error = None
                except Exception:
                    self._error = dict(
                        code="provider_unavailable", message="NSE universe unavailable"
                    )
            result = (
                deepcopy(self._cache)
                if self._cache is not None
                else dict(
                    items=[],
                    data_as_of=None,
                    retrieved_at=None,
                    diagnostics=dict(invalid_rows=0, aggregate_rows=0),
                )
            )
            state, uncertain = self._state(now)
            stamp = datetime.fromisoformat(result["data_as_of"]) if result["data_as_of"] else None
            stale = is_stale(
                stamp,
                now=now,
                market_state=state,
                last_completed_session_close=self._last_close(now),
                calendar_uncertain=uncertain,
                source_unavailable=self._error is not None,
            )
            result.update(
                market_state=state,
                market_closed=state == "closed",
                last_completed_session_close=self._last_close(now).isoformat(),
                calendar_uncertain=uncertain,
                stale=stale,
                universe="nifty 500",
                data_sources=["NSE Nifty 500 constituents"],
                error=deepcopy(self._error),
            )
            if self._closed:
                result.update(
                    stale=True, error=dict(code="service_closed", message="Service is closed")
                )
            return result

    def snapshot(self, direction: str, limit: int = 20) -> dict:
        if direction not in ("gainers", "losers"):
            raise ValueError("direction must be gainers or losers")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("limit must be an integer between 1 and 50")
        result = self._snapshot()
        # Filter the same validated cached universe, not independently fetched lists.
        positive = direction == "gainers"
        rows = [
            r for r in result["items"] if (r["change_pct"] > 0 if positive else r["change_pct"] < 0)
        ]
        result["items"] = sorted(rows, key=lambda r: r["change_pct"], reverse=positive)[:limit]
        return result

    def summary(self) -> dict:
        result = self._snapshot()
        rows = result.pop("items")
        result.update(
            advances=sum(r["change_pct"] > 0 for r in rows),
            declines=sum(r["change_pct"] < 0 for r in rows),
            unchanged=sum(r["change_pct"] == 0 for r in rows),
            members=len(rows),
        )
        return result

    def close(self) -> None:
        with self._refresh_lock, self._provider_lock:
            if not self._closed:
                self._closed = True
                if self._client is not None:
                    self._client.exit()
