# Pipeline validation on synthetic data — NOT evidence of market skill

**DEMO DATA — synthetic.** Generated 20 independent software fixtures with no planted signal. Results validate pipeline behavior only; they do not establish a trading edge, expected return, exchange-calendar validity, or market generalization.

## Primary deterministic run

- Generator seed: `20261120`
- Input bars SHA-256: `f5a204a307dc9b005d44e9e2f2b0bd71d4301030a9d4314beea52889ad4ed245`
- Coverage: 2025-08-07 through 2026-09-30 (300 generated weekdays; not an exchange calendar)
- Sample: 3 fictional symbols × 300 sessions = 900 OHLCV rows
- Walk-forward: 120 expanding training / 40 validation / 20 test sessions, one generated-session purge at each boundary
- Signal/fill timing: features after generated session close; entry at next generated weekday open; exit at that session close
- Model precision@1: 48.00%
- Prior-return precision@1: 48.00%
- Difference: 0.00%
- PR-AUC: 0.4342; Brier score: 0.2494
- Production/control parity: **passed** for predictions, fold rows, and metrics before label shuffling

![Chronological fold partitions](assets/evaluation/fold-chronology.png)

![Reliability](assets/evaluation/reliability.png)

## Negative controls and uncertainty

Training and calibration labels are permuted only within each chronological fold partition after production labeling. Missing-label positions, test outcomes, date identities, splits, feature code, logistic seed, calibrator seed, and fitting/scoring functions remain unchanged. Generator and permutation seeds are separately recorded in `evaluation-summary.json`. Every unavailable/failure status is retained in each run's `fold_statuses`.

- Production baseline-delta distribution: mean 0.30%, 2.5–97.5 percentile -8.53% to 9.57%
- Shuffled-control baseline-delta distribution: mean 0.05%, 2.5–97.5 percentile -8.05% to 11.52%
- Shuffled-control reference-return distribution: mean -24.83%, 2.5–97.5 percentile -45.99% to -9.63%
- These are distributions across generated fixtures, **not** market confidence intervals.

- No persistent positive association threshold triggered across these generated fixtures. This does not prove absence of leakage.

![Negative-control distribution](assets/evaluation/control-distribution.png)

## Fixed-selection cost sensitivity

Probabilities, training labels, top-1 selection policy, and selected symbol/session rows are held fixed. `cost_bps_per_side` varies over 0/5/10/20 bps; slippage stays 5 bps per side. Round-trip drag is `2 × (cost + slippage)`.

| Strategy | Cost/side (bps) | Slippage/side (bps) | Round trip (bps) | Reference return |
|---|---:|---:|---:|---:|
| model | 0 | 5.0 | 10.0 | 1.85% |
| model | 5 | 5.0 | 20.0 | -7.85% |
| model | 10 | 5.0 | 30.0 | -16.63% |
| model | 20 | 5.0 | 50.0 | -31.78% |
| prior_return | 0 | 5.0 | 10.0 | -3.36% |
| prior_return | 5 | 5.0 | 20.0 | -12.57% |
| prior_return | 10 | 5.0 | 30.0 | -20.90% |
| prior_return | 20 | 5.0 | 50.0 | -35.29% |

![Reference return curves](assets/evaluation/reference-returns.png)

![Cost drag](assets/evaluation/cost-drag.png)

Reference curves compound non-overlapping next-generated-session intraday returns at equal notional while skipped fills remain cash. They are software diagnostics, not an account-equity or market-performance claim.

## Reproducibility and limitations

Deterministic outputs are listed in `evaluation-summary.json` and reproduced byte-for-byte by two isolated generations in the test suite. `assets/evaluation/run-metadata.json` contains measured `elapsed_seconds`; that field is explicitly nondeterministic and excluded from byte comparison. No timestamp is inserted into deterministic evidence.

- Independent random walks are software fixtures, not market evidence.
- Weekdays are not a certified exchange calendar.
- Three fictional symbols are not a point-in-time investable universe.
- No volume/impact screen, corporate-action adjustment, licensed market history, or independently validated forward sample is present.
- Calibration bins and return paths are reported without fabricating missing metrics.
- Existing `docs/experiment-report.md` remains the production experiment contract/status document; this report is separate synthetic pipeline evidence.
- Real evaluation remains blocked until permitted historical data, certified sessions, adjustment policy, and frozen universe are supplied.
