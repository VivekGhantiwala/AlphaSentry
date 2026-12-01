# Connect permitted daily market data

The workstation defaults to a bounded public Yahoo historical-research adapter for supported NSE equities/indices. Permitted local files override it through FastAPI. No broker account, real-time feed or licensed F&O dataset is bundled. See `docs/prediction-workflow.md` for forecasts and daily learning. Supply data you are allowed to use; do not relabel synthetic test fixtures as historical.

## 1. Prepare an export

CSV must have exactly these columns:

```text
symbol,session,open,high,low,close,volume
```

- `symbol`: exchange-qualified identity present in the catalog, e.g. `NSE:INFY`.
- `session`: `YYYY-MM-DD`, without a timezone or time component.
- OHLC: finite and positive for cash/futures; high/low contain open and close. Catalog-identified options may contain zero prices; zero terminal labels require matching expiry.
- Volume: finite and nonnegative.
- No duplicate symbol/session rows. Maximum CSV size: 64 MiB.
- Daily data only. Intraday controls remain disabled in Historical mode.

Keep the export outside publishable source, e.g. in your private data folder. Current catalog is an older metadata snapshot; symbols absent from it cannot be routed by this API.

## 2. Create a provenance manifest

JSON template below is documentation, not a valid supplied dataset. Replace every placeholder with the export's actual provenance. `coverage_start` and `coverage_end` must exactly match the earliest/latest session across the whole CSV.

```json
{
  "source": "Your permitted provider/export name",
  "data_mode": "historical",
  "retrieved_at": "2026-11-04T12:00:00+05:30",
  "licence_notes": "Your actual permission and use restrictions",
  "price_adjustment": "Actual split/dividend adjustment policy",
  "universe_policy": "Actual instrument selection and survivorship limitations",
  "sha256": "REPLACE_WITH_64_HEXADECIMAL_CHARACTERS",
  "coverage_start": "2026-01-01",
  "coverage_end": "2026-10-30"
}
```

Examples below use a sibling `../permitted-data/` directory, outside this repository. Substitute your actual permitted files; do not commit vendor data.

PowerShell computes the SHA-256 without uploading your file:

```powershell
(Get-FileHash "../permitted-data/daily.csv" -Algorithm SHA256).Hash.ToLower()
```

The application validates declared provenance, byte digest and OHLCV integrity. It cannot verify that a declared licence is legally sufficient. It also does not independently certify a trading calendar, point-in-time universe, corporate-action adjustment or future ML experiment.

## 3. Check the bundle offline

Before starting the API, use the [contract-data preflight](contract-data-preflight.md):

```powershell
python -m alphasentry.data_check --catalog "../permitted-data/catalog.json" --bars "../permitted-data/daily.csv" --manifest "../permitted-data/daily.manifest.json"
```

Supply an actual permitted bundle. The checker validates shared catalog/history rules, unknown symbols, derivative metadata, post-expiry rows, hashes and coverage. Counts exclude today's/future rows in IST. It writes no files or forecasts and cannot certify use rights or model performance.

## 4. Start the API with local paths

From the project root, in PowerShell:

```powershell
$env:ALPHASENTRY_BARS_PATH = '../permitted-data/daily.csv'
$env:ALPHASENTRY_MANIFEST_PATH = '../permitted-data/daily.manifest.json'
python -m uvicorn alphasentry.api:app --host 127.0.0.1 --port 8000
```

Restart an already-running API to pick up changed environment settings. The browser never sends file paths. The read-only endpoint accepts only instrument, cutoff date and bounded row count. File contents are reread per request; update the CSV and matching manifest together, then choose **Refresh data**. A transient mismatch fails closed, without displaying the prior file as new data.

Start the UI in a second terminal:

```powershell
npm run dev --prefix frontend
```

Open `http://127.0.0.1:4175`, then choose an instrument and **Analysis as of** date. Production is real-history only; there is no Synthetic/History source switch. Quote, OHLC, volume, range and relative volume derive from returned bars. **Chart cutoff** is the requested cutoff; **Last bar** is the actual final returned session. No next/future-session data is substituted.

## API checks

```text
GET /api/market/status
GET /api/bars/NSE:INFY?as_of=2026-10-30&limit=180
```

Market status returns actual catalog counts and snapshot timestamp. `history_configured` means a historical route is enabled (public source or both local paths), not that a current request has passed validation. `live_connected` remains false.

Historical responses include status, exact bars, source, licence notes, adjustment policy, SHA-256, requested cutoff and last returned session. Missing or rejected data returns an explicit unavailable result, never generated prices. Unknown catalog identities return 404; invalid date/limit returns 422.

## What remains separate

- Production chart replay slices the returned actual historical bars; it does not generate candles or establish backtest performance. Synthetic generators remain test/prototype fixtures only.
- Option premiums, Greeks and payoff recalculate in Python from explicit hypothetical inputs. Historical contract data remains unavailable; no model chain replaces it.
- The Prediction tab can explicitly train research candidates on supplied history. Adding chart files or passing preflight alone does not train a model or establish predictive performance. Saved-experiment research remains separate.
- Watchlist and strategy are session-only. Refreshing the browser resets them.
- Real-time market data needs a permitted provider account/feed and an explicit integration choice. None is connected by this change.
