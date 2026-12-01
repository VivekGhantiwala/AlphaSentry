# Check a permitted contract-data bundle

AlphaSentry can now inspect an actual local stocks/futures/options dataset **before starting servers or training**. This command is offline and read-only. It does not obtain data, grant use rights, fabricate missing contracts, generate forecasts, or update the research database.

## Inputs

Supply three files you are permitted to use:

1. **Catalog JSON** with current and expired instruments. `cash` and `indices` rows use `[exchange,symbol,name]`; `derivatives` use `[exchange,symbol,underlying,expiry,strike,lot_size,type]`. Exchange is NSE/BSE for cash/index, NFO/BFO for derivatives. Derivative type is exactly CE, PE, or FUT. Expiry is `YYYY-MM-DD`; lot/strike fields are JSON numbers, not strings or booleans. Lots are positive integers; option strikes are finite and positive; futures use strike zero. Cash/index display names are strings. Do not derive missing metadata from today's contract list.
2. **Daily CSV** with exactly `symbol,session,open,high,low,close,volume`. Symbols must exist in the catalog. No duplicate symbol/session rows, post-expiry contract rows, invented premiums, or rolled series labelled as fixed contracts. Sessions are strictly date-only, without time components or offsets. The existing 64 MiB limit applies.
3. **Manifest JSON** with source, historical mode, timezone-aware retrieval timestamp, actual permission/adjustment/universe notes, SHA-256, and exact whole-file date coverage. See [local market data](local-market-data.md).

An optional fourth file is the **operator-verified trading calendar**. It must include a nonempty source, `verified: true`, and ordered, unique date-only sessions covering every input bar. Future calendar sessions enable target identity checks; weekdays alone are not an exchange calendar. The software validates the declaration and dates, not the authority of the source.

## Run from project root

The paths below are placeholders for your permitted files in a sibling `../permitted-data/` directory, outside this repository—not a bundled market dataset. Replace them with your actual permitted locations.

```powershell
python -m alphasentry.data_check --catalog "../permitted-data/catalog.json" --bars "../permitted-data/daily.csv" --manifest "../permitted-data/daily.manifest.json"
```

With a verified calendar:

```powershell
python -m alphasentry.data_check --catalog "../permitted-data/catalog.json" --bars "../permitted-data/daily.csv" --manifest "../permitted-data/daily.manifest.json" --calendar "../permitted-data/calendar.json"
```

No environment settings are changed. No provider requests, API import/server, SQLite writes, model fit, outcome settlement, or output files are involved. An existing configuration is not used to fill missing command arguments. The catalog is revalidated for each local bundle rather than trusting a previous instrument lookup.

## Interpret JSON and exit code

| Exit | Status | Meaning |
|---|---|---|
| 0 | `inputs_valid` | Structural checks passed and at least one pre-today row exists. **Not model readiness, permission certification, or a trading signal.** |
| 1 | `needs_closed_history` | File structure is valid but all rows are today/future dates in IST. |
| 2 | `invalid` | A supplied file/metadata/calendar was unreadable or rejected. JSON includes the reason. |

Argparse reports missing/invalid command-line arguments through its standard usage error, not dataset JSON.

The report includes manifest provenance, full-file coverage/hash, actual last closed session, excluded today/future row count, and per-asset bar/instrument/session/zero-volume counts. `unexpired_contract_count` counts imported contracts whose expiry has not passed today; it does **not** imply adequate feature history or executable liquidity. A bundle containing stocks only can pass while Futures/Options each report `no_closed_history`.

A calendar is `unverified` when absent and `operator_verified` when its explicit declaration and dates pass. `forward_evidence_verified` remains false: inspecting input files cannot establish a prospective track record. `training_checked` remains false.

## What still blocks real F&O forecasts

- Permitted actual contract histories and reliable current/expired metadata have not yet been supplied to this project.
- Counts are not usable ML samples. Training still requires at least 180 matured reference-session dates after causal feature warmup; a short-lived single contract is not a multi-year dataset. Existing training pools real imported expiries.
- Historical lot-size changes, corporate actions, universe membership, calendar authority, liquidity, costs and data rights require explicit provenance. A single catalog lot value does not certify a date-varying lot history.
- Zero option prices remain eligible only under existing validation rules; a zero expiry close can produce a premium-loss label only on matching expiry. Zero entry/volume does not become a trade.
- Futures returns use notional, options returns use premium. Neither represents account growth or returns on margin. No 2–10x return claim is supported.

Once a permitted bundle passes, use the existing [Prediction workflow](prediction-workflow.md) to configure it and perform an explicit local research run. Do not run CLI refresh concurrently with API learning. Importing data does not turn research candidates into approved trading models.
