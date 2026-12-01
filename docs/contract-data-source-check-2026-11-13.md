# Contract-history source check

Date: 2026-11-13. Narrow follow-up on previously uninspected Kaggle mirrors; prior broker/NSE research was not repeated. No data archive, credential, paid plan, notebook, or executable was downloaded or used.

## Findings

| Candidate | Confirmed from source | Decision |
|---|---|---|
| NSE India Futures & Options Daily (2000-20) — former Kaggle listing, URL returned 404 during 2026-11-21 audit | Kaggle dataset metadata previously reported daily stock/index derivatives from 2000-06-12 to 2020-08-31; source acknowledged as NSE daily archives; uploader declared CC0; version 1 was last updated 2020-09-06; total bytes 9,556,134,962. The archive/schema was never downloaded or inspected. | Historical note only. Listing is no longer a usable source. Do not assume uploader could relicense every upstream right. |
| NSE Stock Market Daily Update Bhavcopy — former Kaggle listing, URL returned 404 during 2026-11-21 audit | The page previously described NSE-sourced stocks/options/futures/currency/commodity history, a CC0 uploader label, 1.52 GB CSV and 43 columns. Visible preview showed 2022 dates. No archive was downloaded. | Historical note only. Listing is no longer a usable/current source; metadata, lot sizes and upstream permission chain remain unverified. |

An uploader's CC0 declaration is recorded, not dismissed or treated as independent proof of all upstream rights. See the already reviewed [NSE/source usage context](real-data-prediction-research.md). These candidates may support a separately permitted historical study after provenance/schema checks; neither justifies presenting current F&O predictions or circumventing provider restrictions.

## Next data prerequisite

Obtain a permitted, bounded contract-history export and matching historical/current metadata, not an unfiltered multi-gigabyte mirror. Validate it with [offline preflight](contract-data-preflight.md) before any training. Actual current F&O activation remains blocked. A validated exchange calendar, adjustment/universe policy, forward observations and a defined risk/return objective remain separate requirements.
