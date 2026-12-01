"""Descriptive move attribution, never causal proof or a prediction.

Returns use percentage points. The reference market calendar defines one-session
returns and the 60-session prior-only fit; missing stock dates are never bridged.
Provider dependencies are imported only at the real RSS boundary. Services are
injected and owned by the caller; this module constructs no history/NSE clients.
"""

from __future__ import annotations

import html
import re
import threading
import time as clock_time
from copy import deepcopy
from datetime import date, datetime, time
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit

import numpy as np
import pandas as pd

from .intelligence_contracts import DISCLAIMER, IST, as_ist, at_least, validate_symbol
from .technical import calculate_indicators

_EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿⭐⭕️©®™]")
_MATERIAL = re.compile(
    r"\b(results?|dividends?|splits?|bonus|buy\s*backs?|restructur\w*|mergers?|"
    r"acquisitions?|ratings?|order\s+(?:wins?|awards?)|fund\s*rais\w*|funding)\b",
    re.I,
)
_ROUTINE = re.compile(r"\b(compliance|trading window|demateriali[sz]ation|regulation\s*74)\b", re.I)
_FEED_HOSTS = {"news.google.com", "nsearchives.nseindia.com"}


def _text(value) -> str:
    text = html.unescape(str(value)) if value is not None else ""
    text = re.sub(r"<[^>]*>", "", text)
    text = _EMOJI.sub("", text)
    return " ".join(text.split())[:1000]


def _safe_url(value) -> str | None:
    if not isinstance(value, str) or any(
        not c.isprintable() or c.isspace() or c in "<>\"'" for c in value
    ):
        return None
    try:
        parts = urlsplit(value)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, 80, 443)
            or _EMOJI.search(value)
        ):
            return None
    except ValueError:
        return None
    return value


def _feed_url(value) -> str:
    if not _safe_url(value):
        raise ValueError("Invalid configured feed URL")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or parts.hostname not in _FEED_HOSTS
        or parts.port not in (None, 443)
    ):
        raise ValueError("Feed host is not allowed")
    return value


def _fetch_feed(url: str) -> list:
    """Bounded byte fetch; feedparser must never fetch URLs or follow redirects."""
    _feed_url(url)
    import feedparser
    import httpx

    with httpx.stream(
        "GET",
        url,
        timeout=10,
        follow_redirects=False,
        headers={"User-Agent": "market-research-client/1.0"},
    ) as response:
        if 300 <= response.status_code < 400:
            raise ValueError("Feed redirect rejected")
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes():
            if len(content) + len(chunk) > 1024 * 1024:
                raise ValueError("Feed exceeds size limit")
            content.extend(chunk)
    feed = feedparser.parse(bytes(content))
    if getattr(feed, "bozo", False):
        raise ValueError("Malformed feed")
    return list(feed.entries)


def _unavailable(reason: str) -> dict:
    return dict(
        betas={"market": None, "sector": None},
        market_contribution=None,
        sector_contribution=None,
        residual=None,
        z_score=None,
        residual_significant=None,
        model="unavailable",
        n_observations=0,
        notes=[reason],
    )


def _dated(series: pd.Series) -> pd.Series:
    result = pd.Series(
        pd.to_numeric(series, errors="coerce").to_numpy(dtype=float),
        index=pd.to_datetime(series.index, errors="raise").date,
    )
    if result.index.has_duplicates:
        raise ValueError("Duplicate reference dates")
    return result.sort_index()


def fit_decomposition(
    stock_returns: pd.Series,
    market_returns: pd.Series,
    sector_returns: pd.Series | None,
    *,
    session: date,
) -> dict:
    """Fit no-intercept OLS on at most 60 prior reference dates, in percent points."""
    try:
        stock, market = _dated(stock_returns), _dated(market_returns)
        data = pd.DataFrame({"stock": stock.reindex(market.index), "market": market})
        if sector_returns is not None:
            data["sector"] = _dated(sector_returns).reindex(market.index) - market
        if session not in data.index or not np.isfinite(data.loc[session].to_numpy()).all():
            return _unavailable("Current session return unavailable on the reference calendar")
        # Choose reference dates BEFORE dropping missing aligned observations.
        prior = data.loc[data.index < session].tail(60)
        prior = prior.loc[np.isfinite(prior.to_numpy()).all(axis=1)]
        columns = ["market", "sector"] if sector_returns is not None else ["market"]
        x, y = prior[columns].to_numpy(), prior["stock"].to_numpy()
        beta = np.array([1.0, 0.0] if len(columns) == 2 else [1.0])
        model = "market_only_default"
        if len(prior) >= 30:
            beta = np.linalg.lstsq(x, y, rcond=None)[0]
            model = "ols"
        bm, bs = float(beta[0]), float(beta[1]) if len(beta) == 2 else 0.0
        current = data.loc[session]
        cm = bm * float(current["market"])
        cs = bs * float(current["sector"]) if sector_returns is not None else 0.0
        residual = float(current["stock"]) - cm - cs
        sigma = float(np.std(y - x @ beta, ddof=0)) if len(prior) else 0.0
        z = residual / max(sigma, 0.5)
        if not np.isfinite([bm, bs, cm, cs, residual, z]).all():
            return _unavailable("Non-finite decomposition unavailable")
        return dict(
            betas={"market": bm, "sector": bs},
            market_contribution=cm,
            sector_contribution=cs,
            residual=residual,
            z_score=z,
            residual_significant=bool(at_least(abs(residual), 2) or at_least(abs(z), 2)),
            model=model,
            n_observations=len(prior),
            notes=[],
        )
    except (ValueError, TypeError, KeyError, np.linalg.LinAlgError, OverflowError):
        return _unavailable("Invalid or missing aligned return history")


def _closes(frame: pd.DataFrame) -> pd.Series:
    result = _dated(pd.Series(frame["close"].to_numpy(), index=frame["session"]))
    return result.where((result > 0) & np.isfinite(result))


def calculate_decomposition(
    stock_bars: pd.DataFrame,
    market_bars: pd.DataFrame,
    sector_bars: pd.DataFrame | None,
    *,
    session: date,
) -> dict:
    """Reindex CLOSES before differencing, so gaps cannot become one-day returns."""
    try:
        market = _closes(market_bars)
        calendar = market.index[market.index <= session]
        stock_close = _closes(stock_bars)
        stock_prior = stock_close.index[stock_close.index < session]
        if (
            len(calendar) < 2
            or calendar[-1] != session
            or not len(stock_prior)
            or stock_prior[-1] != calendar[-2]
        ):
            return _unavailable("Current or prior benchmark session unavailable or unaligned")
        # Observed stock dates expose missing benchmark bars without guessing holidays.
        observed = calendar.union(stock_close.index[stock_close.index <= session])
        stock = stock_close.reindex(observed).pct_change(fill_method=None).reindex(calendar) * 100
        market = market.reindex(observed).pct_change(fill_method=None).reindex(calendar) * 100
        sector = (
            _closes(sector_bars).reindex(observed).pct_change(fill_method=None).reindex(calendar)
            * 100
            if sector_bars is not None
            else None
        )
        return fit_decomposition(stock, market, sector, session=session)
    except (ValueError, TypeError, KeyError, AttributeError):
        return _unavailable("Invalid or missing reference close history")


def _timestamp(value, *, nse=False) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is not None:
            return stamp.astimezone(IST)
    except ValueError:
        pass
    if nse:
        # Exchange's documented local timestamps, not date-only ex/meeting dates.
        for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt).replace(tzinfo=IST)
            except ValueError:
                pass
    else:
        try:
            stamp = parsedate_to_datetime(value)
            if stamp.utcoffset() is not None:
                return stamp.astimezone(IST)
        except (ValueError, TypeError, OverflowError):
            pass
    return None


def _identity(row, title: str, symbol: str, name: str | None) -> bool:
    # An explicit wrong provider identity must not be rescued by headline text.
    explicit = row.get("symbol", row.get("bm_symbol"))
    if explicit is not None:
        return explicit in (symbol, symbol[4:])
    candidates = [symbol[4:]]
    if name:
        phrase = re.sub(r"\b(limited|ltd|inc|corporation|corp|plc)\b\.?", "", name, flags=re.I)
        phrase = " ".join(phrase.split()).strip()
        generic = {"company", "industries", "industry", "group", "services", "bank", "the", "india"}
        if any(len(word) >= 3 and word.casefold() not in generic for word in phrase.split()):
            candidates.append(phrase)
    return any(
        re.search(r"(?<![\w&-])" + re.escape(term) + r"(?![\w&-])", title, re.I)
        for term in candidates
    )


class MoveExplainerService:
    def __init__(
        self,
        history_service,
        nse_service,
        *,
        news_fetcher=None,
        sector_indices=(),
        nse_rss_urls=(),
        clock=None,
        monotonic=None,
    ):
        self._history, self._nse = history_service, nse_service
        self._fetcher = news_fetcher or _fetch_feed
        self._sector_indices = tuple(sector_indices)
        if any(not isinstance(index, str) or not index.strip() for index in self._sector_indices):
            raise ValueError("Explicit documented sector index names are required")
        self._rss_urls = tuple(_feed_url(url) for url in nse_rss_urls)
        if any(urlsplit(url).hostname != "nsearchives.nseindia.com" for url in self._rss_urls):
            raise ValueError("NSE fallback must be an explicitly verified NSE archive feed")
        self._clock = clock or (lambda: datetime.now(IST))
        self._timer = monotonic or clock_time.monotonic
        self._sector_cache = {}
        self._source_cache = {}
        # ponytail: serialize one research service; per-symbol single-flight if throughput matters.
        self._lock = threading.RLock()

    def _read_source(self, key, load, note):
        cached = self._source_cache.get(key)
        if cached and self._timer() < cached[0]:
            return deepcopy(cached[1]), cached[2]
        # Reserve BEFORE I/O, including dependency, timeout and HTTP 429 failures.
        self._source_cache[key] = (self._timer() + 300, None, note)
        try:
            rows = load()
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ValueError("Invalid source payload")
            error = None
        except Exception:
            rows, error = None, note
        self._source_cache[key] = (self._source_cache[key][0], deepcopy(rows), error)
        return rows, error

    def _sector(self, symbol, now, notes):
        for index in self._sector_indices:
            cached = self._sector_cache.get(index)
            if cached is None or self._timer() >= cached[0]:
                try:
                    payload = self._nse.read("list_equity_stocks_by_index", index)
                    rows = payload["data"]
                    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                        raise ValueError("Invalid constituents")
                    members = {row["symbol"] for row in rows if isinstance(row.get("symbol"), str)}
                    cached = (self._timer() + 7 * 86400, members, now.date().isoformat(), None)
                except Exception:
                    # Failure is not a verified mapping; cool down, never invent membership.
                    cached = (
                        self._timer() + 300,
                        set(),
                        None,
                        "sector constituents source unreachable",
                    )
                self._sector_cache[index] = cached
            if cached[3]:
                notes.append(cached[3])
            if symbol[4:] in cached[1]:
                return {"index": index, "last_verified": cached[2]}
        notes.append(
            "Unknown sector; sector term omitted"
            if self._sector_indices
            else "Sector index configuration unverified; sector term omitted"
        )
        return None

    @staticmethod
    def _match(rows, kind, symbol, name, start, end):
        for row in rows or []:
            if kind == "filing":
                title = _text(row.get("desc")) + " " + _text(row.get("attchmntText"))
                stamp = _timestamp(row.get("an_dt") or row.get("sort_date"), nse=True)
                url = row.get("attchmntFile")
                identity_text = _text(row.get("sm_name")) + " " + title
            elif kind == "event":
                title = (
                    _text(row.get("bm_desc") or row.get("subject"))
                    + " "
                    + _text(row.get("bm_purpose"))
                )
                stamp = _timestamp(row.get("bm_timestamp"), nse=True)
                url = row.get("attachment")
                identity_text = _text(row.get("sm_name") or row.get("comp")) + " " + title
            else:
                title = _text(row.get("title"))
                stamp = _timestamp(row.get("published") or row.get("pub_date"))
                url = row.get("link") or row.get("url")
                identity_text = title
            if (
                not stamp
                or not start <= stamp <= end
                or not _identity(row, identity_text, symbol, name)
                or not _safe_url(url)
                or not title.strip()
            ):
                continue
            if kind != "news" and (not _MATERIAL.search(title) or _ROUTINE.search(title)):
                continue
            source_type = (
                "possible_catalyst"
                if kind == "news"
                or (kind == "event" and not re.search(r"\b(results?|outcomes?)\b", title, re.I))
                else "likely_catalyst"
            )
            return dict(
                title=title.strip(),
                url=url,
                source="Google News RSS" if kind == "news" else "NSE",
                pub_date=stamp.isoformat(),
            ), source_type
        return None

    def _cascade(self, result, frame, symbol, name, start, end):
        success = False
        requests = [("announcements", "filing"), ("board_meetings", "event"), ("actions", "event")]
        for method, kind in requests:
            rows, error = self._read_source(
                (method, symbol, start.date(), end.date()),
                lambda method=method: self._nse.read(
                    method, symbol=symbol[4:], from_date=start.date(), to_date=end.date()
                ),
                method + " source unreachable",
            )
            success |= rows is not None
            if error:
                result["notes"].append(error)
            match = self._match(rows, kind, symbol, name, start, end)
            if not match and method == "announcements" and error:
                if not self._rss_urls:
                    result["notes"].append(
                        "NSE RSS fallback verification pending; no feed URLs configured"
                    )
                for url in self._rss_urls:
                    fallback, error = self._read_source(
                        ("rss", url),
                        lambda url=url: self._fetcher(url),
                        "NSE RSS source unreachable",
                    )
                    success |= fallback is not None
                    if error:
                        result["notes"].append(error)
                    match = self._match(fallback, "rss", symbol, name, start, end)
                    if match:
                        match = (dict(match[0], source="NSE RSS"), "likely_catalyst")
                        break
            if match:
                self._apply_match(result, kind, match)
                return
        query = '"' + (name or symbol[4:]).replace('"', "") + '" NSE'
        url = "https://news.google.com/rss/search?" + urlencode(
            {"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
        )
        rows, error = self._read_source(
            ("news", symbol), lambda: self._fetcher(url), "news source temporarily unavailable"
        )
        success |= rows is not None
        if error:
            result["notes"].append(error)
        match = self._match(rows, "news", symbol, name, start, end)
        if match:
            self._apply_match(result, "news", match)
            return
        if not success:
            result["notes"].append("No news data available. All sources unreachable.")
            return
        try:
            technical = self._technical(frame)
        except (ValueError, TypeError, KeyError, IndexError):
            technical = None
            result["notes"].append("Technical setup unavailable from prior session data")
        if technical:
            result.update(
                cause_type="technical", source_type="contributing_factor", primary_cause=technical
            )

    @staticmethod
    def _apply_match(result, kind, match):
        source, source_type = match
        result.update(
            cause_type=kind,
            source_type=source_type,
            primary_cause=(
                "Likely catalyst: " if source_type == "likely_catalyst" else "Possible catalyst: "
            )
            + source["title"],
        )
        result["sources"].append(source)
        if source["source"] not in result["data_sources"]:
            result["data_sources"].append(source["source"])
        result["notes"].append("Publication timing is correlation, not proof of causation")

    @staticmethod
    def _technical(frame):
        if len(frame) < 2:
            return None
        prior = frame.iloc[:-1]
        indicators = calculate_indicators(prior)["indicators"]
        rsi = indicators["rsi_14"][-1]["value"]
        if rsi is not None and (rsi < 30 or rsi > 70):
            return f"RSI(14) {rsi:.1f} entering the session; a possible contributing setup"
        if len(prior) >= 20:
            upper, lower = (indicators[key][-1]["value"] for key in ("bb_upper", "bb_lower"))
            current, previous = frame.iloc[-1], prior.iloc[-1]
            if (
                upper is not None
                and lower is not None
                and current["volume"] > prior["volume"].tail(20).mean()
                and (
                    previous["close"] <= upper < current["close"]
                    or current["close"] < lower <= previous["close"]
                )
            ):
                return (
                    "Bollinger band break relative to prior-session bands on above-average volume"
                )
        return None

    def explain(self, symbol: str, name: str | None = None) -> dict:
        validate_symbol(symbol)
        name = _text(name) if name else None
        with self._lock:
            now = as_ist(self._clock())
            result = dict(
                symbol=symbol,
                session_date=None,
                move_pct=None,
                primary_cause="No published catalyst identified before this move.",
                cause_type="unexplained",
                source_type="none",
                supporting_factors=[],
                sources=[],
                disclaimer=DISCLAIMER,
                data_as_of=None,
                data_sources=[],
                stale=True,
                sector_mapping=None,
                **_unavailable("History unavailable"),
            )
            try:
                stock = self._history.history(symbol)
                market = self._history.index_history("NIFTY 50")
                notes = []
                for label, envelope in [("stock", stock), ("market", market)]:
                    if envelope.get("error"):
                        notes.append(
                            label + " history source unavailable; cached data may be stale"
                        )
                session = date.fromisoformat(stock["analysis_session"])
                if datetime.combine(session, time(15, 30), IST) > now:
                    raise ValueError("Session is not completed")
                frame = stock["bars"].copy()
                frame = frame[pd.to_datetime(frame["session"]).dt.date <= session].sort_values(
                    "session"
                )
                market_close = _closes(market["bars"])
                calendar = market_close.index[market_close.index <= session]
                if len(calendar) < 2 or calendar[-1] != session:
                    raise ValueError("Current benchmark session missing")
                previous = calendar[-2]
                stock_close = _closes(frame)
                current = stock_close.reindex([previous, session])
                if not np.isfinite(current.to_numpy()).all():
                    raise ValueError("Current or prior stock close missing")
                result.update(
                    session_date=session.isoformat(),
                    data_as_of=stock.get("data_as_of"),
                    data_sources=list(
                        dict.fromkeys(
                            _text(value)
                            for value in stock.get("data_sources", [])
                            + market.get("data_sources", [])
                        )
                    ),
                    stale=bool(stock.get("stale", True) or market.get("stale", True)),
                )
                stock_prior = stock_close.index[stock_close.index < session][-1]
                if stock_prior != previous:
                    result.update(
                        _unavailable(
                            "Previous reference session unavailable: "
                            f"benchmark missing {stock_prior.isoformat()}"
                        ),
                        stale=True,
                    )
                    result["notes"] = notes + result["notes"]
                    return result
                result["move_pct"] = float((current.iloc[-1] / current.iloc[0] - 1) * 100)
                mapping = self._sector(symbol, now, notes)
                sector = None
                if mapping:
                    try:
                        sector_envelope = self._history.index_history(mapping["index"].upper())
                        candidate = sector_envelope["bars"]
                        aligned = _closes(candidate).reindex([previous, session])
                        if not np.isfinite(aligned.to_numpy()).all():
                            raise ValueError("Missing current sector return")
                        sector = candidate
                        result["stale"] |= bool(sector_envelope.get("stale", True))
                        result["data_sources"] = list(
                            dict.fromkeys(
                                result["data_sources"]
                                + [
                                    _text(value)
                                    for value in sector_envelope.get("data_sources", [])
                                ]
                            )
                        )
                        if sector_envelope.get("error"):
                            notes.append(
                                "sector history source unavailable; cached data may be stale"
                            )
                    except Exception:
                        notes.append("Sector history unavailable; sector term omitted")
                result["sector_mapping"] = mapping
                decomposition = calculate_decomposition(
                    frame, market["bars"], sector, session=session
                )
                result.update(decomposition)
                result["notes"] = notes + result["notes"]
                if decomposition["model"] == "unavailable":
                    result["stale"] = True
                    return result
                if result["residual_significant"]:
                    self._cascade(
                        result,
                        frame,
                        symbol,
                        name,
                        datetime.combine(previous, time(15, 30), IST),
                        datetime.combine(session, time(9, 45), IST),
                    )
                elif at_least(abs(result["move_pct"]), 3):
                    sector_driver = abs(result["sector_contribution"]) > abs(
                        result["market_contribution"]
                    )
                    driver = "sector" if sector_driver else "market"
                    driver_bars = sector if sector_driver else market["bars"]
                    assert driver_bars is not None  # An omitted sector contributes zero.
                    closes = _closes(driver_bars).reindex([previous, session])
                    driver_return = (closes.iloc[-1] / closes.iloc[0] - 1) * 100
                    result.update(
                        cause_type=driver + "_driven",
                        primary_cause=(
                            f"Move mostly explained by {driver} movement; "
                            f"{driver} return {driver_return:.2f}%"
                        ),
                    )
                else:
                    result.update(
                        cause_type="normal_range",
                        primary_cause="Move is within normal daily variation",
                    )
                return result
            except Exception:
                result.update(
                    _unavailable("Current or prior reference history unavailable"), stale=True
                )
                return result
