# Real-data Prediction workflow

AlphaSentry now has a **Prediction** tab with Stocks, Futures and Options views, stored research forecasts, previous-session movers, outcome history and model-learning evidence. Forecasts are experimental research, not validated trading recommendations or promised returns.

## Run

```powershell
python -m uvicorn alphasentry.api:app --host 127.0.0.1 --port 8000
npm run dev --prefix frontend
```

Open `http://127.0.0.1:4175`. Production preview, when started separately, uses port 4176.

The default source is Yahoo's public historical endpoint for private research. Production does not generate prices or expose a Synthetic mode. Supported public mappings are NSE cash symbols and a small explicit NSE-index map. BSE and derivative identifiers are not guessed into Yahoo symbols. Unsupported/missing data is unavailable, not replaced with underlying bars.

Only days before the current IST calendar date are used. Today's partial daily bar is always excluded, including after market close; this is a deliberately conservative finality policy. The UI shows requested chart cutoff and actual last bar separately. The cache expires after six hours or an IST date change, so yesterday's cached partial row is never reclassified as final without a fresh request.

## Get research forecasts

1. Open **Prediction → Stocks → Refresh research**. Default universe: INFY, TCS, RELIANCE, HDFCBANK and ICICIBANK. This is a five-stock research sample, not the whole NSE market.
2. The service fetches sequentially, at most eight explicitly requested instruments, then uses observed NIFTY 50 dates as a labelled, uncertified reference calendar.
3. It builds causal returns, volume/volatility/range features and simple body/breakout geometry, evaluates a logistic baseline chronologically, then refits and calibrates a current research candidate.
4. Predictions are saved with source/model identity and original issue time. Rerunning identical inputs is idempotent; different model/input versions create new records.
5. **Analyze [selected symbol]** performs a separate selected-instrument study. Coverage and model context change visibly; old records remain in History.

The first real run found flat zero-volume equity placeholders on 2026-01-15, absent from the reference index. The pipeline now excludes only flat, zero-volume rows outside that reference and records the dates. Traded rows absent from the reference remain a hard data error. This reconciliation is not independent exchange-calendar certification.

## Interpret the result correctly

- Probability means positive **next reference session open-to-close return under declared research costs**, not expected profit or confidence.
- Default cost assumptions are round-trip 20 bps for stocks, 10 bps for futures and 100 bps for options. These are stress-test inputs, not claims about your broker's actual costs.
- A forecast issued after its target session opened is not a forward forecast. With an uncertified calendar, forward eligibility remains unverified. The first manually generated run may therefore be late-issued research.
- Chronological evaluation is separate from the serving refit. The UI shows training/calibration/test boundaries, no-skill and prior-return baselines, Brier score, precision, costs and reference drawdown where meaningful.
- Reference basket statistics are not account growth: integer lots, margin, market impact and a user-approved capital/risk policy are not modeled.
- No 2–10× return objective has been specified or validated. A premium multiple, R multiple and account multiple are different quantities.

## Learn from outcomes

**History** preserves original forecasts. On refresh, completed target sessions produce separate outcome records. Repeated identical observations do not duplicate them; corrected observations create new revisions. Missing prices, unfilled entries and pending outcomes are separate states.

**Learning** shows observed comparisons, false positives, missed winners, forward-eligible outcomes, model versions and validation evidence. The 50% threshold used to describe mistakes is a diagnostic convention, not a trading rule. Late-issued or uncertified-calendar comparisons are never counted as forward evidence.

The daily job retrains candidates on newly matured history, with chronological calibration and evaluation. It does not twitch parameters after one loss. Candidates remain research-only; the operational forward-evidence count is a review gate, not a confidence theorem. A reviewed risk budget, validated data/calendar and independent forward evidence are still needed before accepting a model for trading decisions. There is no automatic trade execution or automatic champion promotion.

## Optional daily learning

Enable **Daily learning while the local API runs** in Prediction. It starts disabled. Once enabled, the backend attempts one sequential refresh per IST date after 00:30. Configured asset studies run in sequence, not parallel. Failures wait until the next scheduled date or an explicit manual request; provider errors have a five-minute cooldown. Disabling stops future scheduled runs; a bounded run already in progress finishes.

The API process must remain running. No Windows scheduled task, cloud service or external account is installed. Manual/OS-scheduler-compatible command:

```powershell
python -m alphasentry.prediction_service --kind cash
python -m alphasentry.prediction_service --kind option --symbols NFO:YOUR_EXACT_CONTRACT
python -m alphasentry.prediction_service --kind future --symbols NFO:YOUR_EXACT_CONTRACT
```

The latter two require actual permitted contract data. Those identifiers are placeholders, not runnable market examples.

## Futures and options: actual activation requirements

A public equity feed does not supply equivalent Indian derivative history. Both views exist and enforce real-data gates. To activate them, provide:

- Actual per-contract daily OHLCV, not rolled futures disguised as fixed contracts or model-generated premiums.
- Full catalog metadata for current **and expired training contracts**, including exact exchange/symbol, underlying, expiry, option type/strike and contract-specific lot size.
- A matching historical manifest with SHA-256, source/use permission, coverage, adjustment and universe notes.
- Enough pooled history across expiries. The trainer pools imported contracts of the selected asset type instead of pretending one short-lived expiry supplies years of training. Only requested contracts with current eligible feature windows get forecasts.

Before configuration, run the read-only [contract-data preflight](contract-data-preflight.md) against your permitted catalog/CSV/manifest (and optional calendar). Shared validation now rejects duplicate catalog IDs, malformed derivative metadata, unknown bar symbols and post-expiry rows. A successful preflight is input validation, not forecast activation or rights certification.

Configuration (examples use a sibling `../permitted-data/` directory outside this repository; substitute your actual permitted files):

```powershell
$env:ALPHASENTRY_CATALOG_PATH = '../permitted-data/catalog.json'
$env:ALPHASENTRY_BARS_PATH = '../permitted-data/daily.csv'
$env:ALPHASENTRY_MANIFEST_PATH = '../permitted-data/daily.manifest.json'
$env:ALPHASENTRY_MARKET_SOURCE = 'files'
```

See `docs/local-market-data.md` for CSV/manifest fields. Catalog format matches the existing repository: `cash` rows `[exchange,symbol,name]`; `indices` rows of the same shape; `derivatives` rows `[exchange,symbol,underlying,expiry,strike,lot_size,type]`, where type is CE/PE/FUT. Dates are `YYYY-MM-DD`. Do not use today's lot sizes as unverified historical lot sizes.

Options can retain genuine zero prices; a zero closing premium becomes a terminal-loss label only on the matching recorded expiry. Zero/missing entries or zero traded volume are not executable paper entries. Futures use notional-return semantics, options premium-return semantics; neither is return on margin or whole-account growth.

No permitted real F&O dataset was supplied or downloaded during this implementation. Therefore live/real derivative forecasts are **not activated yet**. Their tests use clearly identified software fixtures, not market evidence.

## Calendar verification

Optional `ALPHASENTRY_CALENDAR_PATH` points to operator-verified JSON:

```json
{
  "source": "Actual authoritative source and verification notes",
  "verified": true,
  "sessions": ["2026-11-02", "2026-11-03", "2026-11-04"]
}
```

This is a shape example, not a supplied calendar. Include all training dates and the future session dates needed for target timing. The file must be ordered, unique, date-only and match the bars. The operator's `verified` declaration is not independently certified by the software. Without it, reference dates remain explicitly uncertified and do not establish forward-validation eligibility.

## Storage and privacy

`.local/market-cache/` stores bounded raw provider responses; `.local/predictions.sqlite3` stores forecasts, outcome revisions and model records. `.gitignore` excludes `.local/`. Nothing was committed, pushed, deployed or published. `ALPHASENTRY_STATE_DIR` can move local state to another operator-chosen folder. Do not share the database or raw data as though the provider granted redistribution rights.

The hypothetical option calculator remains available through a separate disclosure in the chart workspace, initialized from actual underlying history. Its model values are never used as the market-data fallback or as real option backtest evidence.

## Descriptive intelligence: separate from Prediction

**Offline engineering verified; provider acceptance remains pending.** Local backend indicator, Nifty 500 movers/history and move-explainer services are implemented alongside the connected Market Movers → Stock Analysis UI. Scoped independent reviews and fixture-backed desktop/phone, light/dark and keyboard checks passed; combined Python, frontend verification and full production/offline-demo Chromium gates passed on 2026-11-25. Automated checks are not accessibility certification or live-source validation. Existing real-history charts and stored Prediction research are not replaced by this layer.

### Intended interaction

1. Open **Market Movers**, inspect gainers/losers, market state, regime and the underlying `data_as_of` timestamp. The movers universe is Nifty 500, not the full discovery catalog or the prediction training universe.
2. Select a supported catalog-resolved NSE cash stock for **Stock Analysis**. Chart and Prediction navigation are explicit actions, not silent identity changes. Analysis uses its own two-year adjusted daily-history request; raw chart prices may differ. Do not mix the two price bases or treat descriptive T1/T2/T3 projections as frozen model forecast targets.
3. Read **Technical Score** with its component/missing-input disclosures and regime/caution warnings. It is a heuristic, not fundamental quality, a calibrated probability or a prediction. `is_investable` is a rule-gate field, not suitability advice. Rejected profiles have reasons and null targets, stop loss and risk/reward. `confluence` measures related-method agreement, not a probability of success.
4. Inspect server-computed indicator series; insufficient history stays null with a reason, not zero or an interpolated value. Centered swings use later bars; recent swings are unconfirmed and can change. They are descriptive only, never model features or backtest inputs. TA-Lib is disabled and the pattern list is empty; there is no candlestick-coverage or TA-Lib parity claim.
5. Read the completed-session **why** explanation alongside source dates and outage notes. `source_type` is `likely_catalyst`, `possible_catalyst`, `contributing_factor` or `none`: timing correlation, not causation or confidence. The evidence window runs from the previous trading session's 15:30 IST close through 09:45 IST on the explained session; later headlines may be reactions. Prior-only decomposition excludes the explained day. Missing references are disclosed; no eligible evidence means unexplained, not an invented catalyst.

Every analysis carries this disclaimer:

> Technical projections based on historical price patterns. Not investment advice, not a validated model. Past patterns do not guarantee future results. Not affiliated with any broker or exchange.

No descriptive indicator, score, news item or centered swing changes the frozen prediction features, model identities, thresholds, seeds, splits, calendar/target identities or stored forecasts.

### API and freshness contract

| GET route | Purpose |
|---|---|
| `/api/market/gainers?limit=20` | Nifty 500 gainers; limit 1–50 |
| `/api/market/losers?limit=20` | Nifty 500 losers; limit 1–50 |
| `/api/market/summary` | Market state, NIFTY context and heuristic regime |
| `/api/analysis/{symbol}` | Descriptive analysis, projections and disclaimer |
| `/api/analysis/{symbol}/why` | Timing-aware move explanation |

Analysis and why share **5 requests/minute per direct client address**, ignoring forwarded-address headers; excess returns 429 with `Retry-After`. This local in-memory guard is not production security. Analysis caches for five minutes per symbol. `data_as_of` is the underlying market timestamp, never cache-write time; freshness is reevaluated when cached results are read. While live, data older than 15 minutes is stale; while closed, data earlier than the last completed session's close is stale. Unknown market/calendar state, unavailable benchmark context or upstream failures are treated conservatively, not marked fresh merely because a request succeeded.

New-route errors use `{"error":{"code":"...","message":"..."}}`: 404 unknown symbol, 422 invalid/unsupported input, 429 local rate limit and 503 unavailable upstream/service result. Cached degraded results disclose staleness; total news outage remains unexplained with an outage note. Files/demo mode requires explicitly injected offline intelligence services and never constructs provider clients implicitly. There is no synthetic market-data fallback.

### Runtime and unresolved source checks

The optional `backend[intelligence]` extra adds yfinance, nse, feedparser, httpx, tzdata and Soup Sieve; it requires patched CPython **>=3.11.5**. The existing base environment is unchanged, NumPy remains **1.26.4**, numeric indicators are inline NumPy/pandas, and no npm indicator dependency is added. A working offline demo does not prove these providers are reachable.

Yahoo protection is implemented, not a guarantee of permission or availability; rate-limited requests must respect shared pacing/cooldown state. Mandatory **F9** Yahoo ticker identity and **F15** raw/adjusted corporate-action verification remain blocked/unverified after another guarded HTTP429. Exact **F3** NSE RSS feed URLs and live sector membership remain unverified; package documentation confirmed example sector identifiers, but default RSS and sector configurations remain empty. Arbitrary sector histories are not connected by the current three-index history whitelist. One bounded Google News fetch verified parsing, company matching and same-owner cache reuse, not an eligible historical catalyst or content-use permission.

**The 2026-11-25 terms review does not clear provider access.** NSE's published terms restrict automated collection and simulation/virtual-trading uses; Yahoo's terms restrict automated collection without prior permission. Package personal-use/research notices do not supply data-owner authorization. Google News publisher-content reuse needs permission or an applicable legal allowance; no RSS-specific redistribution grant was established. Further live acceptance is paused pending source-permission review. Independently generated synthetic fixtures are separate from those provider data.

See the [release gates](release-checklist.md#intelligence-acceptance-and-public-release-blockers). The SEBI consolidation amended October 10, 2026 includes targets/stop-loss targets within research services, but its operative research-analyst definition also considers business and consideration, including broad indirect/noncash benefits, with exclusions and provisos. This is not a registration or exemption determination: qualified counsel must assess the actual use and distribution before public release. A disclaimer alone does not resolve obligations. No public release or deployment is authorized.

## Upstox daily charts (optional, mock-verified)

Upstox chart mode is off by default. It supplies daily candles for explicitly mapped **NSE cash stocks** in Signal Room. It does not feed Prediction, Stock Analysis, movers, stock context, benchmarks or any order/account API. Prediction refresh, schedule changes and scheduled learning are off in this mode. Unavailable Upstox history never falls back to Yahoo, files or generated prices. Charts exclude today's IST session, show the last returned session and identify the split/bonus adjustment basis as unverified. This is not a live feed.

**Keep this mode off until your permitted use is confirmed.** Fixture tests do not verify account access, live API behavior or data rights. For approved local use, use the existing isolated Python environment with the intelligence extra. In a dedicated local PowerShell window, set:

- `ALPHASENTRY_MARKET_SOURCE=upstox` and `ALPHASENTRY_STATE_DIR` to a separate directory outside this checkout. Do not reuse the original `.local/`.
- `ALPHASENTRY_UPSTOX_INSTRUMENTS_JSON` to a JSON array of permitted, operator-verified instrument records with `segment`, `instrument_type`, `trading_symbol`, `isin`, and `instrument_key`. Use `NSE_EQ` for `segment`, `EQ` for `instrument_type`, and `NSE_EQ|<ISIN>` for the key. The trading symbol must exactly match the existing NSE cash catalog. Do not guess keys or copy a provider catalog into this repository.
- `ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN` to the **Analytics Token**, not an app key or secret. Use a masked prompt in that local terminal. Never paste the token into chat, a literal shell command, a config file or a `VITE_*` variable.

```powershell
try {
    $env:ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Upstox Analytics Token' -AsSecureString)).Password
    python -m uvicorn alphasentry.api:app --host 127.0.0.1 --port 8000 --workers 1
} finally {
    Remove-Item Env:ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN -ErrorAction SilentlyContinue
}
```

Each admitted chart read requests one bounded date range. Sparse history can return fewer candles than requested. Rapid reads may be refused by the one-second spacing guard; a 429 pauses further calls in the running process. Nothing retries automatically. A live-account smoke test requires separate approval and does not fulfill Yahoo F9/F15.

## Frozen targets and calendar revisions

New forecasts retain a calendar hash and the full calendar snapshot in the stored model evidence. When a future target date is present in that calendar, it is frozen at issue. If the reference calendar has no future date, the record explicitly says its target is unresolved; the first subsequently observed reference session is bound once in a separate target record. Such late-resolved records do not qualify as forward validation.

Later calendar corrections cannot move a forecast to another outcome date. Invalid calendar ordering, duplicates, time components, timezones or bar coverage are rejected before outcome writes. Provenance is sorted before hashing, and forward review gates count unique instrument/cutoff/target opportunities rather than duplicated model versions. Early development records without frozen calendar identity remain labelled **Legacy target unbound**, not silently backfilled.

This is a single-process local workstation, not a distributed job queue. Run one API worker; do not run the CLI concurrently with an active UI/daily refresh. Provider reads are serialized within the process. No cross-machine job coordination is implemented.
