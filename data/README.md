# AlphaSentry data boundary

AlphaSentry accepts one daily-bar schema:

```text
symbol, session, open, high, low, close, volume
```

- `symbol` is exchange-qualified, for example `NSE:INFY`.
- `session` is an exchange-session date.
- OHLC values must be finite and positive, with internally valid high/low ranges.
- `volume` must be finite and nonnegative.
- `(symbol, session)` rows must be unique.
- Loaders sort rows deterministically and never forward-fill missing prices.

Each dataset needs a JSON manifest containing source, retrieval timestamp, licence notes, one explicit price-adjustment policy, universe policy, SHA-256 digest, and coverage dates. Do not mix adjusted close with raw open/high/low in one dataset.

`backend/tests/fixtures/daily_bars.csv` contains generated synthetic values only. It tests software behavior; it is not market evidence.

Real experiments remain blocked until user-supplied or explicitly licensed daily OHLCV is available. Public endpoint access alone does not establish redistribution rights. Do not commit or publish vendor data without a rights review.
