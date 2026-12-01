"""Statement and news context are observations, never causal/ML proof."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta

import pytest

NOW = datetime(2026, 11, 13, 12, tzinfo=UTC)


def statements():
    result = []
    for key, values in [
        ("TotalRevenue", [100, 120]),
        ("NetIncome", [10, 12]),
        ("TotalDebt", [0, 0]),
        ("StockholdersEquity", [40, 50]),
        ("OperatingCashFlow", [11, 14]),
        ("DilutedEPS", [1, 1.2]),
    ]:
        name = "annual" + key
        result.append(
            {
                "meta": {"symbol": ["ALPHA.NS"], "type": [name]},
                name: [
                    {
                        "asOfDate": f"{year}-03-31",
                        "periodType": "12M",
                        "currencyCode": "USD",
                        "reportedValue": {"raw": value},
                    }
                    for year, value in zip([2025, 2026], values, strict=True)
                ],
            }
        )
    return {"timeseries": {"error": None, "result": result}}


def decode(payload):
    from alphasentry.stock_context import decode_fundamentals

    return decode_fundamentals(json.dumps(payload).encode(), "ALPHA.NS", NOW)


def test_real_statement_units_and_zero_debt_are_preserved():
    data = decode(statements())
    facts = {row["key"]: row for row in data["facts"]}
    ratios = {row["key"]: row for row in data["ratios"]}
    assert facts["TotalRevenue"]["value"] == 120 and facts["TotalRevenue"]["currency"] == "USD"
    assert facts["TotalDebt"]["value"] == 0
    assert ratios["revenue_growth"]["value"] == pytest.approx(0.2)
    assert ratios["profit_margin"]["value"] == pytest.approx(0.1)
    assert ratios["debt_equity"]["value"] == 0
    assert data["publication_time_verified"] is False
    assert data["valuation"]["pe"] is None
    assert data["valuation"]["market_cap"] is None


@pytest.mark.parametrize("defect", ["currency", "period"])
def test_ratios_never_mix_reporting_currency_or_period(defect):
    payload = statements()
    point = payload["timeseries"]["result"][1]["annualNetIncome"][-1]
    point["currencyCode" if defect == "currency" else "asOfDate"] = (
        "INR" if defect == "currency" else "2026-06-30"
    )
    data = decode(payload)
    margin = next(row for row in data["ratios"] if row["key"] == "profit_margin")
    assert margin["value"] is None
    assert margin["note"]


@pytest.mark.parametrize("defect", ["symbol", "boolean", "duplicate", "future"])
def test_malformed_statement_payload_fails_closed(defect):
    payload = statements()
    series = payload["timeseries"]["result"][0]
    if defect == "symbol":
        series["meta"]["symbol"] = ["OTHER.NS"]
    if defect == "boolean":
        series["annualTotalRevenue"][0]["reportedValue"]["raw"] = True
    if defect == "duplicate":
        series["annualTotalRevenue"].append(series["annualTotalRevenue"][0].copy())
    if defect == "future":
        series["annualTotalRevenue"][0]["asOfDate"] = "2028-03-31"
    with pytest.raises(ValueError):
        decode(payload)


def rss(items):
    from xml.sax.saxutils import escape

    return (
        "<rss><channel>"
        + "".join(
            "<item><title>"
            + escape(title)
            + "</title><link>"
            + escape(url)
            + "</link><pubDate>"
            + date
            + "</pubDate><source>Publisher</source></item>"
            for title, url, date in items
        )
        + "</channel></rss>"
    ).encode()


def test_news_excludes_quotes_duplicates_future_and_after_close_items():
    from alphasentry.stock_context import decode_news

    data = decode_news(
        rss(
            [
                (
                    "Company reports earnings",
                    "https://news.google.com/a",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
                (
                    "Company reports earnings",
                    "https://news.google.com/a",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
                (
                    "Stock Price, News, Quote & History",
                    "https://news.google.com/q",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
                (
                    "Late commentary",
                    "https://news.google.com/late",
                    "Thu, 12 Nov 2026 12:00:00 GMT",
                ),
                (
                    "Tomorrow event",
                    "https://news.google.com/future",
                    "Fri, 13 Nov 2026 08:00:00 GMT",
                ),
                ("Bad link", "javascript:alert(1)", "Thu, 12 Nov 2026 08:00:00 GMT"),
            ]
        ),
        cutoff=datetime(2026, 11, 12, 10, tzinfo=UTC),
        fetched_at=NOW,
    )
    assert len(data["items"]) == 1
    assert data["items"][0]["category"] == "Earnings"
    assert data["cause_verified"] is False


@pytest.mark.parametrize(
    "title,publisher",
    [
        ("Stock Picks Today: Infosys On Brokerage Radar - NDTV Profit", "NDTV Profit"),
        (
            "Jefferies reiterates Hold on Infosys stock, INR1,140 target - Investing.com India",
            "Investing.com India",
        ),
    ],
)
def test_news_topics_use_headline_not_publisher_name(title, publisher):
    from alphasentry.stock_context import decode_news

    raw = rss([(title, "https://news.google.com/article", "Thu, 12 Nov 2026 08:00:00 GMT")])
    raw = raw.replace(b"<source>Publisher</source>", f"<source>{publisher}</source>".encode())
    data = decode_news(raw, cutoff=NOW, fetched_at=NOW)
    assert data["items"][0]["category"] == "Analyst commentary"
    assert data["items"][0]["publisher"] == publisher


@pytest.mark.parametrize(
    "title",
    [
        "Infosys Share Price Prediction for Tomorrow: 13 Nov 2026 - Univest",
        "Infosys (NSEI:INFY) - Stock Analysis - Simply Wall St",
        (
            "INFYC to BDT: Infosys Limited (Coinbase Tokenized Stock) Price in "
            "Bangladeshi Taka - CoinGecko"
        ),
        "INFYC to EUR: Infosys Limited (Coinbase Tokenized Stock) Price in Euro - CoinGecko",
    ],
)
def test_news_excludes_price_prediction_and_stock_profile_templates(title):
    from alphasentry.stock_context import decode_news

    data = decode_news(
        rss(
            [
                (title, "https://news.google.com/template", "Thu, 12 Nov 2026 08:00:00 GMT"),
                (
                    "Company reports earnings",
                    "https://news.google.com/event",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
            ]
        ),
        cutoff=NOW,
        fetched_at=NOW,
    )
    assert [item["title"] for item in data["items"]] == ["Company reports earnings"]


def test_xml_entities_are_rejected_not_expanded():
    from alphasentry.stock_context import decode_news

    with pytest.raises(ValueError):
        decode_news(
            b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss><channel>&x;</channel></rss>',
            cutoff=NOW,
            fetched_at=NOW,
        )


def test_context_sources_cache_and_fail_without_stale_fallback(tmp_path, monkeypatch):
    import urllib.error

    import alphasentry.stock_context as module
    from alphasentry.repository import LocalRepository

    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"cash":[["NSE","ALPHA","Alpha"]]}')
    service = module.StockContextService(LocalRepository(catalog, tmp_path / "experiments"))
    calls = []

    def download(url, max_bytes):
        calls.append(url)
        if len(calls) > 1:
            raise urllib.error.URLError("offline")
        return b"fixture"

    monkeypatch.setattr(module.market_data, "_download_url", download)
    a = service._source("test", "https://public.example/data", 1024, 3600, now=NOW)
    b = service._source("test", "https://public.example/data", 1024, 3600, now=NOW)
    assert a == b and len(calls) == 1
    later = datetime(2026, 11, 14, 12, tzinfo=UTC)
    with pytest.raises(ValueError):
        service._source("test", "https://public.example/data", 1024, 3600, now=later)
    with pytest.raises(ValueError, match="cooldown"):
        service._source("test", "https://public.example/data", 1024, 3600, now=later)
    assert len(calls) == 2


def test_news_links_cannot_point_to_local_or_unrelated_services():
    from alphasentry.stock_context import decode_news

    data = decode_news(
        rss(
            [
                ("Unsafe destination", "https://127.0.0.1/admin", "Thu, 12 Nov 2026 08:00:00 GMT"),
                (
                    "Unrelated destination",
                    "https://private.example/admin",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
                (
                    "Valid publisher headline",
                    "https://news.google.com/a",
                    "Thu, 12 Nov 2026 08:00:00 GMT",
                ),
            ]
        ),
        cutoff=datetime(2026, 11, 12, 10, tzinfo=UTC),
        fetched_at=NOW,
    )
    assert len(data["items"]) == 1
    assert data["items"][0]["title"] == "Valid publisher headline"


def test_statement_structure_is_normalized_to_value_error():
    with pytest.raises(ValueError, match="Malformed financial statement response"):
        decode({"timeseries": []})


@pytest.mark.parametrize(
    "types", ["annualTotalRevenue", ["annualTotalRevenue", "annualNetIncome"], [""]]
)
def test_statement_type_metadata_requires_single_nonempty_string(types):
    payload = statements()
    payload["timeseries"]["result"][0]["meta"]["type"] = types
    with pytest.raises(ValueError, match="Malformed financial statement response"):
        decode(payload)


@pytest.mark.parametrize("raw", [b"<rss/>", b"<rss><item/></rss>"])
def test_news_requires_channel(raw):
    from alphasentry.stock_context import decode_news

    with pytest.raises(ValueError, match="RSS news feed"):
        decode_news(raw, cutoff=NOW, fetched_at=NOW)


def test_valid_empty_sources_remain_unavailable():
    from alphasentry.stock_context import decode_news

    fundamentals = decode({"timeseries": {"error": None, "result": []}})
    news = decode_news(rss([]), cutoff=NOW, fetched_at=NOW)
    assert fundamentals["status"] == "unavailable" and fundamentals["facts"] == []
    assert news["status"] == "unavailable" and news["items"] == []


def context_service(tmp_path):
    from alphasentry.repository import LocalRepository
    from alphasentry.stock_context import StockContextService

    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"cash":[["NSE","ALPHA","Alpha"]]}', encoding="utf-8")
    return StockContextService(LocalRepository(catalog, tmp_path / "experiments"))


def valid_news():
    return rss(
        [
            (
                "Alpha reports earnings",
                "https://news.google.com/articles/alpha",
                "Thu, 12 Nov 2026 08:00:00 GMT",
            )
        ]
    )


@pytest.mark.parametrize(
    "source,malformed,reason",
    [
        ("fundamentals-timeseries", b'{"timeseries":[]}', "Malformed financial statement response"),
        (
            "fundamentals-timeseries",
            b'{"timeseries":{"error":null,"result":[{"meta":{"symbol":["ALPHA.NS"],"type":"annualTotalRevenue"}}]}}',
            "Malformed financial statement response",
        ),
        ("news.google.com", b"<rss/>", "RSS news feed"),
    ],
)
def test_malformed_download_is_unavailable_without_poisoning_cache(
    tmp_path, monkeypatch, source, malformed, reason
):
    import alphasentry.stock_context as module

    service = context_service(tmp_path)
    affected = "fundamentals" if source == "fundamentals-timeseries" else "news"
    other = "news" if affected == "fundamentals" else "fundamentals"
    clock = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    calls = []

    def download(url, max_bytes):
        calls.append(url)
        if source in url and sum(source in call for call in calls) == 1:
            return malformed
        return (
            json.dumps(statements()).encode() if "fundamentals-timeseries" in url else valid_news()
        )

    monkeypatch.setattr(module.market_data, "_download_url", download)

    first = service.inspect("NSE:ALPHA", date(2026, 11, 12))
    assert first[affected]["status"] == "unavailable"
    assert reason in first[affected]["reason"]
    assert first[other]["status"] == "available"
    assert len(list(service.cache.glob("*.json"))) == 1

    second = service.inspect("NSE:ALPHA", date(2026, 11, 12))
    assert "cooldown" in second[affected]["reason"]
    assert len(calls) == 2

    clock[0] += 301
    recovered = service.inspect("NSE:ALPHA", date(2026, 11, 12))
    assert recovered["fundamentals"]["status"] == "available"
    assert recovered["news"]["status"] == "available"
    assert len(calls) == 3
    assert service.inspect("NSE:ALPHA", date(2026, 11, 12))[affected]["status"] == "available"
    assert len(calls) == 3


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("<not-rss/>", "Expected an RSS news feed."),
        ("<rss/>", "Expected an RSS news feed with a channel."),
    ],
)
def test_malformed_legacy_cache_is_evicted_then_recovers(tmp_path, monkeypatch, raw, reason):
    import alphasentry.stock_context as module

    service = context_service(tmp_path)
    cutoff = date(2026, 11, 12)
    query = (
        f'"Alpha" stock after:{(cutoff - timedelta(days=3)).isoformat()} '
        f"before:{(cutoff + timedelta(days=1)).isoformat()}"
    )
    key = "news-v1:NSE:ALPHA:" + query
    cached = service.cache / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")
    service.cache.mkdir(parents=True)
    cached.write_text(
        json.dumps({"key": key, "fetched_at": datetime.now(UTC).isoformat(), "raw": raw}),
        encoding="utf-8",
    )
    clock = [2000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    calls = []

    def download(url, max_bytes):
        calls.append(url)
        return (
            json.dumps(statements()).encode() if "fundamentals-timeseries" in url else valid_news()
        )

    monkeypatch.setattr(module.market_data, "_download_url", download)

    first = service.inspect("NSE:ALPHA", cutoff)
    assert first["fundamentals"]["status"] == "available"
    assert first["news"]["status"] == "unavailable"
    assert first["news"]["reason"] == reason
    assert not cached.exists()
    assert len(calls) == 1

    second = service.inspect("NSE:ALPHA", cutoff)
    assert "cooldown" in second["news"]["reason"]
    assert len(calls) == 1

    clock[0] += 301
    assert service.inspect("NSE:ALPHA", cutoff)["news"]["status"] == "available"
    assert len(calls) == 2
    assert service.inspect("NSE:ALPHA", cutoff)["news"]["status"] == "available"
    assert len(calls) == 2
