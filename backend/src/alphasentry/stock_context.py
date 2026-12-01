"""Broker-free observed company/news context, excluded from historical ML."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime

import pandas as pd

from alphasentry import market_data
from alphasentry.risk import build_risk_plan

METRICS = {
    "TotalRevenue": "Annual revenue",
    "NetIncome": "Annual net profit",
    "TotalDebt": "Total debt",
    "StockholdersEquity": "Shareholders equity",
    "OperatingCashFlow": "Operating cash flow",
    "DilutedEPS": "Annual diluted EPS",
}


def decode_fundamentals(raw: bytes, symbol: str, fetched_at: datetime) -> dict:
    try:
        root = json.loads(raw)["timeseries"]
        if root.get("error") or not isinstance(root.get("result"), list):
            raise ValueError("Financial statement source is unavailable.")
        series = {}
        for item in root["result"]:
            meta = item["meta"]
            types = meta["type"]
            if (
                not isinstance(types, list)
                or len(types) != 1
                or not isinstance(types[0], str)
                or not types[0]
            ):
                raise ValueError("Malformed financial statement response.")
            key = types[0]
            if meta["symbol"] != [symbol]:
                raise ValueError("Statement symbol does not match.")
            if not key.startswith("annual") or key[6:] not in METRICS:
                continue
            name = key[6:]
            points = []
            seen = set()
            for point in item.get(key, []) or []:
                period = date.fromisoformat(point["asOfDate"])
                value = point["reportedValue"]["raw"]
                currency = point["currencyCode"]
                if (
                    period in seen
                    or period > fetched_at.date()
                    or point["periodType"] != "12M"
                    or not re.fullmatch(r"[A-Z]{3}", currency)
                    or isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                ):
                    raise ValueError("Invalid, duplicate or future statement observation.")
                seen.add(period)
                points.append(
                    {
                        "key": name,
                        "label": METRICS[name],
                        "value": float(value),
                        "currency": currency,
                        "period_end": period.isoformat(),
                        "unit": "per_share" if name == "DilutedEPS" else "currency",
                    }
                )
            if points:
                series[name] = sorted(points, key=lambda row: row["period_end"])
        facts = [points[-1] for points in series.values()]
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as error:
        raise ValueError("Malformed financial statement response.") from error
    ratios = []
    for output, label, top, bottom in [
        ("profit_margin", "Net profit margin", "NetIncome", "TotalRevenue"),
        ("debt_equity", "Debt / equity", "TotalDebt", "StockholdersEquity"),
        ("cash_conversion", "Operating cash / net profit", "OperatingCashFlow", "NetIncome"),
    ]:
        a = series.get(top, [])
        b = series.get(bottom, [])
        value = None
        if (
            a
            and b
            and a[-1]["currency"] == b[-1]["currency"]
            and a[-1]["period_end"] == b[-1]["period_end"]
            and b[-1]["value"] > 0
        ):
            value = a[-1]["value"] / b[-1]["value"]
        ratios.append(
            {
                "key": output,
                "label": label,
                "value": value,
                "note": "Aligned annual periods/currency required; sector context matters."
                if value is None
                else "Latest aligned annual statements; not a price prediction.",
            }
        )
    for output, label, metric in [
        ("revenue_growth", "Annual revenue growth", "TotalRevenue"),
        ("profit_growth", "Annual net profit growth", "NetIncome"),
    ]:
        points = series.get(metric, [])
        value = None
        if len(points) >= 2:
            prior, current = points[-2:]
            gap = (
                date.fromisoformat(current["period_end"]) - date.fromisoformat(prior["period_end"])
            ).days
            if (
                prior["currency"] == current["currency"]
                and prior["value"] > 0
                and 330 <= gap <= 400
            ):
                value = current["value"] / prior["value"] - 1
        ratios.append(
            {
                "key": output,
                "label": label,
                "value": value,
                "note": "Comparable positive prior-year amount required."
                if value is None
                else "Reported annual change, not future share return.",
            }
        )
    return {
        "status": "available" if facts else "unavailable",
        "reason": None if facts else "No verified statement observations returned.",
        "source": "Yahoo Finance annual statement observations",
        "fetched_at": fetched_at.isoformat(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "facts": facts,
        "ratios": ratios,
        "publication_time_verified": False,
        "valuation": {
            "pe": None,
            "market_cap": None,
            "reason": (
                "Quote currency, per-share basis and valuation coverage are not verified; "
                "no INR/USD EPS ratio invented."
            ),
        },
        "note": "Latest observed statements, not a point-in-time archive or model input.",
    }


_NewsPayload = dict[str, str | bool | list[dict[str, str]] | None]


def decode_news(raw: bytes, *, cutoff: datetime, fetched_at: datetime) -> _NewsPayload:
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("XML entities and document types are not permitted.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as error:
        raise ValueError("Malformed news feed.") from error
    if root.tag != "rss":
        raise ValueError("Expected an RSS news feed.")
    if root.find("channel") is None:
        raise ValueError("Expected an RSS news feed with a channel.")
    items = []
    titles = set()
    links = set()
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        publisher = (item.findtext("source") or "").strip() or "Publisher not specified"
        headline = title.removesuffix(" - " + publisher)
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            address = urllib.parse.urlsplit(link)
        except (TypeError, ValueError):
            continue
        if (
            published.utcoffset() is None
            or not cutoff - timedelta(days=3) <= published <= min(cutoff, fetched_at)
            or address.scheme != "https"
            or address.hostname != "news.google.com"
            or address.username
            or address.password
            or re.search(
                r"stock price.*quote.*history|(?:stock|share) price predictions? for tomorrow"
                r"| - stock analysis(?: -|$)|tokenized stock.*price in",
                headline,
                re.I,
            )
            or not title
            or title.casefold() in titles
            or link in links
        ):
            continue
        titles.add(title.casefold())
        links.add(link)
        category = "Company news"
        for label, pattern in [
            ("Earnings", r"earnings|results|profit|revenue"),
            ("Corporate action", r"dividend|buyback|bonus|split"),
            (
                "Analyst commentary",
                r"analyst|rating|price target|upgrade|downgrade|brokerage"
                r"|(?:reiterate|maintain|initiate)\w*.*\b(?:hold|buy|sell)\b",
            ),
            ("Macro context", r"rbi|inflation|interest rate|rupee|crude"),
        ]:
            if re.search(pattern, headline, re.I):
                category = label
                break
        items.append(
            {
                "title": title[:300],
                "url": link,
                "publisher": publisher[:120],
                "published_at": published.astimezone(UTC).isoformat(),
                "category": category,
            }
        )
    items = sorted(items, key=lambda item: item["published_at"], reverse=True)[:8]
    return {
        "status": "available" if items else "unavailable",
        "reason": None if items else "No qualifying dated headlines before this market cutoff.",
        "source": "Google News RSS publisher headlines",
        "fetched_at": fetched_at.isoformat(),
        "cutoff": cutoff.isoformat(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "items": items,
        "cause_verified": False,
        "note": (
            "Feed publication times are not original-availability proof. "
            "Headlines are possible context, not proven causes or model inputs."
        ),
    }


class StockContextService:
    def __init__(self, repository):
        self.repository = repository
        self.cache = repository.artifacts_directory.parent / "context-cache"
        self._failures = {}

    def _source(
        self,
        key: str,
        url: str,
        max_bytes: int,
        ttl: int,
        *,
        now: datetime | None = None,
        validator: Callable[[bytes, datetime], object] | None = None,
    ) -> tuple[bytes, datetime]:
        now = now or datetime.now(UTC)
        filename = self.cache / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")
        with market_data._LOCK:
            if filename.is_file():
                try:
                    with filename.open("r", encoding="utf-8") as stream:
                        payload = json.loads(stream.read(max_bytes * 2 + 2048))
                    fetched = datetime.fromisoformat(payload["fetched_at"])
                    age = (now - fetched).total_seconds()
                    raw = payload["raw"].encode("utf-8")
                except (OSError, ValueError, TypeError, KeyError):
                    pass
                else:
                    if payload["key"] == key and 0 <= age < ttl and len(raw) <= max_bytes:
                        try:
                            if validator:
                                validator(raw, fetched)
                        except ValueError:
                            filename.unlink()
                            self._failures[key] = time.monotonic() + 300
                            raise
                        return raw, fetched
            if self._failures.get(key, 0) > time.monotonic():
                raise ValueError("Context source cooldown active; retry after five minutes.")
            try:
                raw = market_data._download_url(url, max_bytes)
                if validator:
                    validator(raw, now)
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                self._failures[key] = time.monotonic() + 300
                raise ValueError(f"Broker-free context source unavailable: {error}") from error
            self.cache.mkdir(parents=True, exist_ok=True)
            temporary = filename.with_suffix(".tmp")
            temporary.write_text(
                json.dumps({"key": key, "fetched_at": now.isoformat(), "raw": raw.decode("utf-8")}),
                encoding="utf-8",
            )
            temporary.replace(filename)
            return raw, now

    def inspect(self, symbol: str, as_of: date) -> dict:
        record = self.repository.get_instrument(symbol)
        if record is None or record.kind != "cash":
            raise ValueError(
                "Select an exact stock identity; no automatic underlying or venue substitute."
            )
        now = datetime.now(UTC)
        cutoff = min(as_of, now.astimezone(market_data.IST).date() - timedelta(days=1))
        history = self.repository.historical_bars(symbol, cutoff, 180)
        technical = {
            "status": "unavailable",
            "reason": history.get("unavailable_reason"),
            "source": history.get("source"),
            "as_of": None,
            "price": None,
            "previous_return": None,
            "volume_ratio": None,
            "candles": [],
        }
        if history["status"] == "available":
            frame = pd.DataFrame(history["bars"])
            frame["session"] = (
                pd.to_datetime(frame.pop("time"), unit="s", utc=True)
                .dt.tz_localize(None)
                .dt.normalize()
            )
            frame["symbol"] = symbol
            last = frame.iloc[-1]
            plan = build_risk_plan(frame, horizon_sessions=1, cost_bps=20, kind="cash")
            cutoff = last.session.date()
            technical.update(
                status="available",
                reason=None,
                as_of=cutoff.isoformat(),
                price=float(last.close),
                previous_return=float(last.close / frame.iloc[-2].close - 1)
                if len(frame) > 1
                else None,
                volume_ratio=plan["volume_ratio"] if plan else None,
                candles=plan["candles"] if plan else [],
                support=plan["support"] if plan else None,
                resistance=plan["resistance"] if plan else None,
                atr=plan["atr"] if plan else None,
                trend_20=plan["trend_20"] if plan else None,
            )
            benchmark: dict[str, str | float | None] = {
                "status": "unavailable",
                "reason": "Matching benchmark history not available.",
            }
            if self.repository.get_instrument("NSE:NIFTY 50"):
                reference = self.repository.historical_bars("NSE:NIFTY 50", cutoff, 180)
                if reference["status"] == "available":
                    market = pd.DataFrame(reference["bars"])
                    market["session"] = (
                        pd.to_datetime(market["time"], unit="s", utc=True)
                        .dt.tz_localize(None)
                        .dt.normalize()
                    )
                    joined = frame[["session", "close"]].merge(
                        market[["session", "close"]], on="session", suffixes=("_stock", "_index")
                    )
                    if len(joined) >= 21:
                        sample = joined.tail(21)
                        stock_return = float(
                            sample.close_stock.iloc[-1] / sample.close_stock.iloc[0] - 1
                        )
                        index_return = float(
                            sample.close_index.iloc[-1] / sample.close_index.iloc[0] - 1
                        )
                        benchmark = {
                            "status": "available",
                            "reason": None,
                            "index_return": index_return,
                            "relative_return": stock_return - index_return,
                            "period_start": sample.session.iloc[0].date().isoformat(),
                            "period_end": sample.session.iloc[-1].date().isoformat(),
                            "source": reference["source"],
                        }
            technical["benchmark"] = benchmark
        fundamental = {
            "status": "unavailable",
            "reason": "No exact statement-provider mapping for this venue.",
            "source": "Yahoo Finance annual statement observations",
            "facts": [],
            "ratios": [],
            "publication_time_verified": False,
            "valuation": {
                "pe": None,
                "market_cap": None,
                "reason": "Valuation currency and share basis not verified.",
            },
        }
        mapped = market_data.yahoo_symbol(symbol, "cash")
        if mapped:
            params = urllib.parse.urlencode(
                {
                    "symbol": mapped,
                    "type": ",".join("annual" + key for key in METRICS),
                    "period1": int((now - timedelta(days=5 * 366)).timestamp()),
                    "period2": int(now.timestamp()),
                }
            )
            url = (
                "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
                + urllib.parse.quote(mapped, safe="")
                + "?"
                + params
            )
            try:
                raw, fetched = self._source(
                    "annual-v1:" + mapped,
                    url,
                    4 * 1024 * 1024,
                    86400,
                    validator=lambda body, stamp: decode_fundamentals(body, mapped, stamp),
                )
                fundamental = decode_fundamentals(raw, mapped, fetched)
            except (ValueError, OSError) as error:
                fundamental["reason"] = (
                    "Local context cache unavailable." if isinstance(error, OSError) else str(error)
                )
        news_cutoff = datetime(
            cutoff.year, cutoff.month, cutoff.day, 15, 30, tzinfo=market_data.IST
        )
        name = (
            re.sub(r"\b(?:Limited|Ltd)\.?$", "", record.name, flags=re.I).strip() or record.symbol
        )
        query = (
            f'"{name}" stock after:{(cutoff - timedelta(days=3)).isoformat()} '
            f"before:{(cutoff + timedelta(days=1)).isoformat()}"
        )
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
        )
        news: _NewsPayload = {
            "status": "unavailable",
            "reason": None,
            "source": "Google News RSS publisher headlines",
            "items": [],
            "cause_verified": False,
        }
        try:
            raw, fetched = self._source(
                "news-v1:" + symbol + ":" + query,
                url,
                2 * 1024 * 1024,
                3600,
                validator=lambda body, stamp: decode_news(
                    body, cutoff=news_cutoff, fetched_at=stamp
                ),
            )
            news = decode_news(raw, cutoff=news_cutoff, fetched_at=fetched)
        except (ValueError, OSError) as error:
            news["reason"] = (
                "Local context cache unavailable." if isinstance(error, OSError) else str(error)
            )
        return {
            "symbol": symbol,
            "company": record.name,
            "requested_as_of": as_of.isoformat(),
            "price_as_of": technical["as_of"],
            "technical": technical,
            "fundamentals": fundamental,
            "news": news,
            "warnings": [
                "Company statements are latest observations, not historical model inputs.",
                "News timing is reported by the feed; it does not prove the cause of a price move.",
                "Sector peers, upcoming event dates and corporate-action adjustments "
                "are not independently verified.",
                "Company news may refer to overseas listings; verify exchange and currency "
                "before acting.",
            ],
        }
