# NSE cash research with Upstox

Use **`upstox-research`** for stock discovery, charts, last-session Stock Analysis and explicitly requested cash-stock research. The original `upstox` mode remains chart-only. Sunday is not a data outage: the study displays the actual date of the last returned completed candle. Today's IST candle is always excluded from daily history, even after the close. Intraday monitoring is a separate opt-in view. No forecasts, candles or prices are generated to fill missing market observations.

## Double-click startup (Windows)

Desktop startup expects this checkout's installed `.venv` (an activation in a closed PowerShell window is not visible to Explorer). If you use an external environment instead, activate it and run `scripts/start_upstox_research.ps1 -OneClick` manually.

In File Explorer, double-click **[Start-SignalRoom.cmd](../Start-SignalRoom.cmd)** in this checkout. It runs both the production interface and API in one local window and opens `http://127.0.0.1:8000/`. No separate frontend terminal is needed. Press **Ctrl+C** in the launcher window to stop. It never stops an existing listener, starts at login or installs a background service.

- **First launch:** installed dependencies and the built UI are reused. If the UI has not been built, the launcher uses the installed frontend dependencies to build it offline. If the private stock catalog is missing, it asks before downloading the public NSE master. Closing PowerShell does not delete the catalog.
- **Remembering the token is optional.** Enter the Analytics Token only at the hidden local prompt. Answer **Y** to remember it for this Windows sign-in; Enter or **N** keeps it session-only. The encrypted file is `%LOCALAPPDATA%\AlphaSentry\credentials\upstox-analytics.dpapi`, outside Git. An existing session token takes precedence for that run and does not overwrite a saved token. No token is placed in the frontend, browser URL, permanent environment or command line.
- **Later:** double-click the same file. If you opted in, the token and catalog are reused. For a desktop shortcut, right-click the file → **Show more options** (if needed) → **Send to → Desktop (create shortcut)**. Use a shortcut; do not move the launcher out of the checkout.
- **Replace or forget:** from the checkout run `.\Start-SignalRoom.cmd replace` for a hidden replacement prompt, or `.\Start-SignalRoom.cmd forget` to delete only the encrypted local copy. Stop the old backend after replacing a token, then double-click from Explorer or use a new shell without the old session token set. Forgetting the saved copy does not clear an existing shell variable or the running backend, and does not revoke anything at Upstox; saving does not extend expiry or renew a rejected token. Windows DPAPI is not protection from someone already running software as your Windows user. On a shared login choose **N**.

After frontend source changes, rebuild with `npm.cmd --offline --prefix frontend run build` to refresh the desktop UI. The manual two-terminal workflow below remains available for development or an explicit local master file.

## Start in Windows PowerShell

The launcher uses the checkout's `.venv` when present; otherwise activate the installed project environment so `python` on PATH has the backend and intelligence dependencies.

1. In the backend window, press **Ctrl+C** to stop your old server. Keep that PowerShell window open so the process-only Analytics Token remains available. Never put it in `VITE_` variables, command history, a catalog, or source control.
2. From the feature checkout, run once:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_upstox_research.ps1 -DownloadMaster
   ```

   This explicitly downloads **one public NSE instrument master**, not historical prices for the exchange. The importer filters `segment=NSE_EQ`, `instrument_type=EQ`, validates exact symbol/ISIN/key pairs, rejects duplicates and reports imported/excluded counts. A cash EQ listing alone does not prove it has usable candles, is a Nifty 500 member, or has sufficient forecast history. Use only data you may use locally. To avoid the download, use `-MasterFile 'C:\permitted\NSE.json.gz'`. The import timestamp is not a market session or independently certified master date.
3. Keep the frontend running or start `npm.cmd --offline --prefix frontend run dev -- --host 127.0.0.1 --port 4175 --strictPort` in another window. Open `http://127.0.0.1:4175/` (not `/demo.html`). Refresh the page after changing profiles. On later starts, omit `-DownloadMaster` to reuse the saved catalog.
4. Check `http://127.0.0.1:8000/api/market/status?symbol=NSE:INFY`. Expect `source_profile: upstox-research`, `mapped_cash` and `catalog_count` from the import, and `live_connected: false`. `mapped_not_checked` is not a token validation. A chart or study read can produce `available_on_last_read` plus `selected_last_session`. Status itself does not contact a provider.
5. In **Discover**, search by name or symbol or choose **Load more instruments**. Select a stock, then **Technical analysis** or **Stock Analysis**. A selected stock shares a bounded recent window between chart and study. No raw provider payloads are written to disk. Pacing, authorization failures and cooldowns are shown without automatic retries.

## What each screen needs

| Screen | With the master and a valid history entitlement | Optional stronger evidence |
|---|---|---|
| Signal Room / Stock Analysis | Daily OHLC, volume, session range, date and server-calculated indicators on **provider-reported** prices. Warmups stay missing. | An explicitly verified adjusted local bundle enables the canonical adjusted Technical Score and projections; hard rejections still have no targets. |
| Why this move? | Open-to-close observation is not a causal explanation. No background news requests. | Comparable prior reference close, aligned benchmark history, optional dated sector series and identity-matched archived filings/news. |
| Prediction | Opening the tab reads saved records only. **Run research for NSE:…** requests exactly the selected stock/horizon. | Permitted and consistent price basis plus reference calendar (below), 180 usable session dates **after warmup**, adequate training/calibration classes, and an eligible last reference candle. Otherwise a reason, not an invented probability. |
| Market Movers | Reads a permitted local snapshot or a confirmed capture with two comparable final closes. Never scans every listed stock for candles. | Private Nifty 500 membership and same-session close pairs; the UI says how many members actually contributed. |

`-Basis provider_reported` is the default. It never treats Yahoo, the one-stock inline mapping, ambient `ALPHASENTRY_BARS_PATH`, or the synthetic demo as fallback sources. No scheduling, orders, account calls, automatic promotion or live-stream claims. A successful user-local INFY read is evidence about that request only.

## Optional private inputs

For repeat launches from Explorer use the default, or persist **only the non-secret directory setting** `ALPHASENTRY_UPSTOX_HOME` for your Windows user. A temporary directory override in a closed shell cannot be recovered. Never persist the token as a user environment variable. Default directory: `%LOCALAPPDATA%\alphasentry-cash`; to choose another directory **outside the repository**, set `ALPHASENTRY_UPSTOX_HOME` before starting the launcher. The master importer writes only `catalog.json`; generated forecasts/outcomes go under `forecasts/` separated by source basis, symbol and instrument key. Changes to the master or selected basis require an API restart. Never commit these local inputs or a token. Company fundamentals are not supplied by the candle connector.

- **`reference.json`**: object with nonempty `source`, `verified: true` and ordered, unique, date-only `sessions`. Supply a legitimate reference calendar, not generated weekdays. To issue a forecast the calendar must cover the cutoff and the selected symbol must have the latest expected candle. Optionally supply `basis_id` and `nifty50_closes` (mapping ISO session to comparable close); optional `sectors` entries by qualified symbol have `effective_session`, `source` and `closes`. Market/sector contributions use at most 60 prior aligned observations and require at least 30 for a fit. A gap is not bridged, and timing/correlation is not proof of a cause.
- **`research-policy.json`**: records an operator's **actual evidence**, not a switch to invent verification. Fields: `private_use_permitted`, `source_kind` (`provider_reported` or `adjusted_bundle`), stable `basis_id`, and `checks` keyed by qualified symbol. Each check has exact `instrument_key`, inclusive ISO `from` / `through`, `consistent_ohlc: true`, and a nonempty `split_bonus_evidence` reference covering the entire input window. Study history can still be viewed without this file. Do **not** set attestations just to produce a forecast. The chosen chart cutoff also bounds the forecast inputs. A historical study is issued now, never backdated. Unchanged inputs reuse the frozen forecast/issue time; another symbol's outcomes are not settled. A single-stock study is not a cross-sectional ranking or validated market edge.
- **Adjusted source**: explicitly start with `-Basis adjusted_bundle`. Put permitted `adjusted.csv` (standard `symbol,session,open,high,low,close,volume`) and `adjusted-manifest.json` in the same private directory. Use the [daily-data contract](../data/README.md); the manifest must declare `historical`, matching SHA-256 and date coverage, and `price_adjustment: split_bonus_adjusted_ohlc`. The symbol's policy check must also contain the identical `bundle_sha256`. Missing or contradictory evidence fails closed; the app does not silently switch to provider prices. Operator declarations are not independent certification.
- **`movers.json`**: one snapshot with `universe: Nifty 500`, `currency: INR`, `source`, `basis_id`, `membership_source`, `membership_as_of` equal to `session`, `previous_session`, all 500 unique qualified `members`, and `rows`. Each row carries `symbol`, both ISO session dates, positive comparable `previous_close` / `close`, and nonnegative integer `volume`. Supply a reference calendar to check the exact adjacent sessions. Duplicate/nonmember rows invalidate the snapshot; missing, mismatched or unusable observations are not ranked. The top positive and negative moves are sorted independently, ties by identity. Displayed window is the snapshot's date, not necessarily today's latest market session.
- **`catalysts.json`** (optional): `items` with exact `symbol`, ISO explained `session`, `category` (`filing` or `news`), printable `source` and `title`, and timezone-aware ISO `published_at`. Only matching records from the prior reference close at 15:30 IST through 09:45 IST on the explained day qualify. No record is treated as a verified causal explanation.

See [backend fixtures](../backend/tests/test_cash_workspace.py) for complete **fictional** examples, including an eligible frozen forecast and a rejected stale/misaligned input. Do not reuse their fake rights attestations, symbols, calendar or prices for a real stock.


## Inspect and follow a stock

Double-click `Start-SignalRoom.cmd`. Select a stock in Discover. **Signal Room** shows price above volume; **Visible range** zooms the chart without changing bar width. Choose **Close line**, **Expand chart**, or **Show candle table** for newest-first rows. Move the crosshair, touch a candle, or focus the inspection strip and use the left/right arrows. Daily drawings and replay remain under **Drawing tools and daily replay**. Stock Analysis shows observed history and warm-up progress. **Request deeper history** requests up to 1,000 completed bars once, without promising the provider has them. A verified adjusted score remains separate from descriptive indicators.

On today's IST cutoff in provider-reported research mode, click **Follow today · 1 minute**. Each successful cycle checks exchange status and reads only the selected stock's current-day candles. Another cycle starts at least 60 seconds later. A forming bar can change. Bar time is not retrieval time. Refusal, rate limits, stale/unknown status, stale last bar, closing the page, hiding it, or leaving the stock stop following. No background service, retries, tick streaming or token validation on startup. Account-specific minute entitlement must be checked by the owner locally. No need to share credentials. On weekends use the dated completed chart.

## Capture or review previous sessions

Opening **Market Movers** reads saved rankings only. Selecting a stock opens Stock Analysis at the ranked date. **Review [symbol]** reads local filing context and existing one-session journal records. Coverage uses matching journal opportunities through the selected session, not all Nifty 500 stocks. It reports frozen after-cost open-to-close outcomes, not the close-to-close gainer ranking. **Run research** on the Prediction tab is still the only training action. A growing journal does not show improvement on its own.

**Capture closes → Preview capture** reads local configuration only. Review both dates, mapped coverage, retained fields and maximum requests before choosing **Confirm capture**. Up to 100 keys per serial batch, five batches maximum. Never use this option without rights to the dated membership, private retention of prices and derived local rankings. The existing `movers.json` import remains available and is never replaced by capture.

For a manually supplied `movers.json`, add `source_kind` (`provider_reported` or `adjusted_bundle`) and the exact dated `instrument_key` on each ranked row to look up frozen forecasts. Captures record these automatically. A changed snapshot requires reopening the list. Missing historical identity does not fall back to today's ticker or basis. Optional `reference.json` field `closes` maps dates to verified timezone-aware closing timestamps; only then is a later filing explicitly labeled post-close.

Optional `close-capture.json`, alongside `reference.json` in the private cash directory:

- `session`, `previous_session`: ISO dates of the exact adjacent equity sessions; the calendar spans the cutoff. `members`: 500 dated qualified symbols mapping to their exact `NSE_EQ|ISIN` instrument keys. `membership_source`: evidence for that roster and effective date.
- `basis_id` and `comparable_basis_evidence`: identify the comparable close basis across both sessions, including corporate actions and the price-return dividend convention. Do not assume a raw quote is split-adjusted.
- `membership_use_permitted`, `private_retention_permitted`, `derived_use_permitted`: record actual permission, not settings to flip for a result. If rights are unclear, do not capture.
- `final_close_evidence`: object keyed by ISO session, then exact instrument key, with `{ "close": <positive price>, "source": <permitted final-close reference> }`. A quote must match this evidence on both dates. An empty object records observations only and generates no ranking. A cold start can lack the prior leg; no bulk backfill or per-stock crawl is attempted.
- `close-archive/` retains normalized dated observations and versions outside Git. Replacing the private catalog does not make today's mappings evidence of past identity. Keep these inputs, archives, screenshots of real data and journal files private.
- For forward journal credit, add `openings` to the verified `reference.json`: map each eligible session date to its actual timezone-aware cash-session opening timestamp. Never assume 09:15 for special sessions. A late or unverified call earns no forward credit.

Research rationale and source links: `docs/indian-market-chart-research.md`.
