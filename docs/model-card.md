# Model card

**Status, 2026-11-21:** implemented research software with public synthetic pipeline evidence. No validated real-market release, trading edge, profitability, or deployment claim.

## Intended use

Educational end-of-day research and software validation. Signals form after a session close; hypothetical execution enters at the exact next supplied session's open and exits at that close. Not advice, automated trading, or a production risk model.

## Model and inputs

`alphasentry.models` provides a training-prevalence baseline and median-imputed, standardized logistic regression. Prior-session return ranking is the comparative selection baseline.

Eight causal features are recorded in experiment manifests:

- 1/5/20-session close returns;
- 20-session annualized log-return volatility;
- current volume / prior-20-session mean volume;
- 14-session ATR / close;
- opening gap from previous close;
- close location within daily range.

Labels mark a positive next-session open-to-close return after configured per-side costs. Label cost excludes the separate slippage parameter; paper reference returns include both cost and slippage. Hit rate and after-slippage paper return are different quantities.

## Evaluation controls

- Expanding date-level train → purge → validation → purge → test folds.
- Imputation, scaling, and model fitting on training rows only.
- Sigmoid calibration fitted on chronological validation predictions only when both classes exist.
- Test rows never fit preprocessing/model/calibration for their fold.
- Missing outcomes remain present and make affected selection metrics unavailable.
- Missing fills remain cash rather than resizing surviving positions.
- PR-AUC, precision@k, prior-return comparison, Brier score, reliability, turnover, and cost-aware reference returns where defined.
- One-class or no-prediction states remain explicitly unavailable.

## Public synthetic evaluation

The report uses 20 independent generated fixtures with no planted signal. Scripts-only orchestration must exactly match production predictions/folds/metrics before any control runs. Observed training/validation labels are then permuted within their own fold partitions while dates, splits, test truth, missing positions, features, and seeds stay fixed.

Primary generated result:

| Metric | Value |
|---|---:|
| Model precision@1 | 48.00% |
| Prior-return precision@1 | 48.00% |
| Difference | 0.00 percentage points |
| PR-AUC | 0.4342 |
| Brier score | 0.2494 |

Production and shuffled-control baseline-delta ranges crossed zero. This validates pipeline behavior—not market skill. See [evaluation report](evaluation-report.md).

## Limits and prohibited claims

- Generated weekdays are not a certified exchange calendar.
- Three fictional symbols are not a point-in-time market universe.
- No public external holdout, real-data uncertainty study, liquidity/impact model, or market robustness evidence exists.
- A displayed probability is not guaranteed calibration or trading confidence.
- Public synthetic results must not appear as resume performance, expected return, or accuracy claims.
- Private local forecasts/history, if present, are not bundled public evidence.

Before a real release: establish permitted data use, certified calendar/adjustments, frozen point-in-time universe, untouched evaluation protocol, session/block uncertainty, cost/capacity analysis, and preservation of unsuccessful results.

## Separate deterministic options model

Python Black–Scholes uses European exercise, no dividends, and supplied spot/IV/rate. Theta is per calendar day; vega per volatility percentage point. Expiry payoff is exact piecewise linear, lot-scaled, includes captured model entry premiums, and excludes transaction costs. Null risk bounds mean **unbounded**, not zero. Values are hypothetical models—not ML predictions or market quotes.
