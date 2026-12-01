# Broker-free market-data routes

Researched 2026-11-13. User does not want to share or connect broker data. No brokerage credentials, accounts, holdings, trade history, orders, purchases, or server startup were involved. This is a source/access investigation, not a completed importer or F&O activation.

## Recommended: official NSE end-of-day research reports

The [NSE research-data list dated 2025-07-28](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Data%20list%20under%20NSE%20Data%20Sharing%20Policy%20for%20Research%20and%20Analysis_20250728.pdf) explicitly places the following in **First Basket (Freely Available Research Data)**:

- Capital-market security-wise OHLC/turnover and bhavcopy archives.
- Equity-derivative contract specifications and contract-wise price/volume data.
- Daily/monthly derivative reports, including bhavcopies, settlement prices and open interest.

This is a stronger research-access source than assuming every public report is unavailable without a broker subscription. It supports investigating a bounded non-commercial academic/educational data route. It is not a blanket commercial, redistribution, model-training-for-profit or investment-advice licence. The same document separately classifies voluminous datasets over 2 GB and historical contract masters as chargeable research data. Do not split a paid corpus to circumvent its access terms.

The [official derivatives report page](https://www.nseindia.com/all-reports-derivatives) was read. It lists:

- F&O UDiFF Common Bhavcopy Final, 2026-11-12, approximately 1.31 MB compressed.
- F&O daily settlement-price and open-interest files.
- F&O MII contract-file snapshots.

The page states legacy F&O/Common Bhavcopy CSV formats were discontinued from 2024-07-08 and points to UDiFF. A future importer must not assume the legacy schema works for current reports.

Published sample URL:
`https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20261112_F_0000.csv.zip`

**Access proof boundary:** the official listing and URL were verified, but two normal, bounded GET probes timed out (25-second attempt, one 40-second retry). No CSV rows/header were obtained, no historical corpus was assembled and no derivative forecast was activated. Probe limit: 4 MiB response / 32 MiB declared CSV; archives would be inspected in memory, not extracted/executed. No anti-bot, CAPTCHA, proxy, cookie or paywall workaround was attempted. Failure summary is private under `.local/nse-public-probe-retry-*/`.

## Standalone vendor: broker-independent, but not automatically a licence fit

[TrueData's own Market Data API page](https://www.truedata.in/products/marketdataapi) describes TrueData-issued login/keys, NSE F&O support and REST historical/EOD bars. It does not describe a brokerage-account requirement: this is a provider account rather than a broker connection.

However, current usage sections restrict onward distribution/personal charting and exclude gaming/virtual trading/simulation without approvals. Marketing references to backtesting do not override those terms. Exact expired-contract depth and permission for AlphaSentry's ML/paper-evaluation/public-demo use were not established. Do not register, buy, or integrate it automatically. A suitable research/application licence would be needed for this project's intended use.

## Other leads

Previously checked Kaggle NSE mirrors remain historical leads, not current feeds. Their uploader licence declarations do not independently establish upstream rights or historical/current metadata completeness. The large/stale mirrors were not downloaded; see [prior source check](contract-data-source-check-2026-11-13.md).

## Development recommendation

1. Keep equity research working with its current bounded historical route.
2. Pursue official NSE public EOD files for a bounded educational F&O study, subject to stated source-use conditions.
3. First verify one actual UDiFF file plus its matching contract metadata. If normal automated access is unavailable, import an official publicly downloaded file, not a personal broker export.
4. Add a format adapter using explicit exchange contract identities, expiry, type/strike and applicable lot metadata; never fabricate missing fields or premiums.
5. Build a limited, chronological pooled-contract dataset only after data access/schema/usage are established. Use existing offline preflight, model/label/calibration checks and immutable outcome lifecycle.
6. Keep it research-only; no real-time claim, guaranteed returns, orders or public redistribution.

The learning pipeline needs AlphaSentry's original forecasts and later market observations, not the user's holdings, personal trades or broker P/L. Broker-free collection can therefore support model-error analysis without accessing their account.
