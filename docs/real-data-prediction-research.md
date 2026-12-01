# Real data and prediction research

Date: 2026-11-04. Status: research and proposed implementation contract; not a trained/deployed prediction system.

## User requirement

Replace simulated market data with real data. Add a prominent **Prediction** tab. Study the previous trading session's top gainers, record prediction mistakes, and use actual outcomes to improve subsequent models. Investigate patterns and other useful methods, including the feasibility and risks of 2–10× returns. Inspect useful skills/MCPs/plugins and install additions only when they genuinely help.

This supersedes the earlier assumption that a clearly labelled simulated workspace satisfies the desired data experience. Synthetic fixtures remain useful for automated tests, not the requested production experience.

## What actually exists

The repository has causal daily features, chronological logistic/prevalence baselines, purged walk-forward evaluation, cost-aware hypothetical fills and immutable experiment evidence. `/api/research` reads probabilities already saved in an experiment's `predictions.csv`; it does not fit a current model or generate new forward forecasts.

Missing: real provider ingestion and refreshed identity mapping, production batch inference, an explicit Prediction tab, a durable forward prediction/outcome ledger, scheduled evaluation, challenger retraining and promotion/rollback. Adding a tab without these would not satisfy the requirement.

## Real data: tested and verified access

### Public historical research probe

A bounded, unauthenticated request to Yahoo's public chart endpoint for `INFY.NS`, interval `1d`, range `1mo`, returned HTTP 200 and 22 OHLCV rows. Currency was INR and exchange timezone Asia/Kolkata. This is real provider data, not our generator.

Important timing result: at 2026-11-04 09:11 UTC, the November 4 daily candle was still forming; the provider's regular-session end was later. A populated OHLCV row is **not** proof of a finalized daily bar. Exclude unfinished sessions from training, top-gainer ranking and settled labels. November 3 was the previous completed session represented in the response.

This probe proves one reachable public response, not guaranteed continuous service, exchange-certified latency, adjustment correctness, broad symbol coverage, a point-in-time universe or redistribution rights. No market-data file was copied into the repository or wired into the app. Raw response remains in an isolated temporary directory.

[yfinance's documentation](https://ranaroussi.github.io/yfinance/) describes public Yahoo data access for research/education and personal use, directs users to Yahoo's actual terms, and disclaims affiliation. This is a possible **private historical research** starting point, not a substitute for permission to publish a market-data application. Real-time broker quotations and historical research bars must be labelled separately.

### Broker-backed routes

| Route | Verified documentation | Access / limitation |
|---|---|---|
| [Upstox](https://upstox.com/trading-api/) | Standard trading/market-data APIs advertised as free. [Historical V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) documents Bearer-token requests and multiple intervals. | Existing account/app authorization needed. Specific [expired-contract historical API](https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/) requires **Upstox Plus**; do not repeat a blanket claim that all derivative history is free. |
| [Zerodha Kite](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/historical-data-and-live-market-data-payment-plan) | Paid Connect is **₹500/month per API key**, including historical and live data. Free Personal API explicitly excludes those data feeds. | Account/API subscription required. Do not generate trades to obtain subscription credits. No purchase made. |
| [Dhan](https://dhan.co/support/platforms/dhanhq-api/how-can-i-access-live-market-data-through-dhan/) | Data API subscription **₹499 plus tax/month**, including WebSocket feed, snapshots, historical/intraday data. | Account/token/subscription required. Contract coverage and adjustment policy must be verified for the chosen dataset. No purchase made. |

Recommendation: reuse the user's existing broker when practical. Otherwise, start privately with real completed daily data and make any broker feed a deliberate choice. Never silently switch providers or use synthetic candles after a failure. Keep credentials server-side and out of chat, source, browser bundles and logs. The app remains read-only; order endpoints are outside scope.

## What “2–10×” must mean

Three different targets must not be conflated:

1. **Position value/premium multiple:** a position selling for 2× its cost has a 100% gross gain; 10× means 900%, before costs. A long option can lose its entire premium. A few large winners do not establish a profitable distribution.
2. **Reward/risk multiple (R):** a 2R winner earns twice the amount initially risked, not twice the account's capital. Stop gaps and liquidity can make realized risk exceed planned risk.
3. **Account multiple:** doubling or tenfold growth of total capital over an explicit horizon. Requires a portfolio-level study with losses, cash, costs, drawdown and capacity—not a screenshot of a winning contract.

An illustrative binary premium model makes the distinction clear: if winning positions return `m` times their cost and all losers expire worthless, break-even win probability before costs is `1/m`. This arithmetic is not a strategy: actual payouts vary, costs reduce expectancy, losing streaks matter, and historical winners cannot be selected after seeing their outcome.

The current [SEBI FY25–FY26 study](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf), published August 2026, reports **87.7% loss-making individuals in FY26**, compared with **90.9% in FY25**. The report's methodology adjusts realized P/L for transaction costs. This describes its derivatives population, not this unbuilt model, and is not a forecast of any individual's outcome.

No verified evidence found establishes that adding an LLM, plugin, chart pattern collection or previous-day-gainer model can reliably produce 2–10× returns. Research can test for positive net expectancy; it cannot guarantee that result.

## Prediction experiment: learn from gainers without selection bias

**Proposed first target:** after session `t` closes, estimate the probability that the next verified session's open-to-close return is positive after declared costs. This reuses the existing target. Other horizons and 2–10× objectives require separate labels and evaluations; they are not implied by a direction probability.

“Yesterday” means the previous completed exchange session, not the previous calendar date. Rank gainers only after handling splits, bonuses, bad prints, stale prices, tradability and liquidity. Keep losers and unchanged stocks as controls. Training on winners alone would teach a biased sample; a retrospective winners-only chart would hide missed opportunities and failed continuations.

[Daniel and Moskowitz, Momentum Crashes](https://www.nber.org/papers/w20439) finds that momentum can experience persistent negative episodes, especially around panic/rebound states. It motivates testing regime dependence, **not** a proven next-day Indian top-gainer strategy. Its result about doubling alpha/Sharpe is not evidence of doubling an account.

### Candidate families and data gates

| Family | Falsifiable hypothesis | Required inputs / guardrail |
|---|---|---|
| Momentum / relative strength | Some winners continue when strength is broad and liquid. | 1/5/20-session returns, cross-sectional ranks, sector/index-relative returns. No future universe membership. |
| Reversal / exhaustion | Some extreme winners reverse rather than continue. | Prior trend distance, gaps already known at cutoff, close location, prior volume and volatility. Compare against continuation. |
| Breakout / failed breakout | A close beyond prior resistance has conditional information. | Rolling highs/lows shifted before comparison, ATR-normalized range; no future swing-high annotations. |
| Candlestick geometry | Body/wick/range shape adds information beyond returns and volatility. | Numeric causal rules and ablation tests. Pattern names are not labels of future success. |
| Volume / liquidity | Participation separates informative moves from thin-market noise. | Prior-relative volume, turnover, spreads where available, price-band/circuit constraints. Volume is not trade count. |
| Regime | The same setup behaves differently in trends, rebounds and high volatility. | Contemporaneous index/sector trends and volatility; per-slice sample counts. |
| Events / fundamentals | Announcements alter continuation/reversal probabilities. | Publication/availability timestamps and revised-versus-original records. No hindsight news joins. |
| Options | A directional edge may not survive option pricing. | Actual contract, expiry, bid/ask, liquidity, IV, lot sizes and historical contracts. No Black–Scholes premiums substituted as market evidence. |
| Intraday / order book | Execution/microstructure features may add information. | Permitted timestamped intraday/depth history; not inferable from daily candles. No fabricated resampling. |

Research breadth does not mean enabling every feature at once. [The Probability of Backtest Overfitting](https://scholarworks.wmich.edu/math_pubs/42/) explains how selecting strategies from many backtests produces misleading success. Record all trials, constrain search and leave a genuinely untouched final period. Shuffled stock-day cross-validation is inappropriate here.

### Model ladder

1. No-skill prevalence, prior-return ranking and explicit continuation/reversal rules.
2. Existing impute/scale/logistic model with chronological calibration.
3. A scikit-learn tree/gradient-boosting challenger if baseline errors suggest nonlinear signal.
4. Ensembles only if independent evidence improves.
5. Deep learning, reinforcement learning and LLM-generated trading decisions are not prerequisites. An LLM may explain retrieved records; Python computes probabilities, outcomes and money.

## Learning from mistakes

1. **Ingest and validate:** preserve response identity, retrieval/availability times, mapping, adjustment policy, universe and verified exchange calendar. Flag incomplete sessions; never silently change providers.
2. **Predict before the outcome:** freeze instrument, timestamp, feature hash, model version, horizon and probability. Record all eligible predictions and abstentions.
3. **Settle delayed outcomes:** wait for exact future sessions and finalized bars. Missing data, suspensions, no-fill and ambiguous labels are not model losses. Keep costs and execution assumptions visible.
4. **Analyse every error:** false positives/negatives, missed gainers, abstentions and data failures; slice by regime, liquidity, volatility and setup family. Never rewrite past probabilities after the move.
5. **Train a challenger:** use only available information and matured labels, combining history with new data. Do not over-weight one loss or repeatedly optimize against the same future holdout.
6. **Promote only with evidence:** require predeclared calibration/ranking/cost/drawdown gates against champion and naive baselines. Reject weak candidates; retain rollback and reasons.

Proposed stack: existing React/TypeScript/Lightweight Charts, FastAPI, pandas/NumPy/scikit-learn; standard-library SQLite for append-only prediction/outcome records; local scheduled batch commands before hosted infrastructure. No broker order client.

### Evaluation gates

- Purged chronological walk-forward splits; transformations/calibration fitted only on allowed partitions.
- Precision@k, PR-AUC, Brier/calibration, net expectancy, turnover, drawdown, tail losses, skipped fills and coverage.
- Compare per-regime/per-period performance against simple rules and champion, not only pooled averages.
- Stress costs, slippage, liquidity and price-band constraints. Profits disappearing under plausible costs are failed evidence.
- Uncertainty estimates preserve time blocks/sessions rather than treating correlated stock-day rows independently.
- Forward paper predictions stay separate from historical model-selection evidence.
- Do not claim statistically justified return/accuracy/sample-size thresholds before specifying target, dependence and decision.

## Proposed Prediction tab

A main navigation tab, not a number buried in the research drawer:

- **Next session:** real-data timestamp, eligible universe, ranked candidates, explicit probability/horizon, model version, setup evidence, counter-evidence and abstentions.
- **Previous-session gainers:** observed gainers, later continuation/reversal, which were predicted in advance, and controls. Retrospective selection is not successful prediction.
- **Prediction history:** immutable forecasts, matured outcomes, costs, missing/unfilled cases and population counts.
- **Learning journal:** error clusters, tested changes, challenger comparisons, promotion/rejection reasons and rollback history.
- **Validation:** temporal partitions, baselines, calibration, drawdown and provenance.

An unvalidated model means explicitly unavailable forecasts, never fabricated probabilities. Real quotes, historical bars, forecasts and hypothetical option scenarios retain separate labels.

## Tooling investigation

Initial workers failed on an upstream model rate limit. An explicitly selected-model tooling worker completed local inspection and three GitHub searches. Main research used You.com and direct public-source reads after Exa quota exhaustion and other connector failures. No credential/config edits were used to work around them.

**Installed: nothing.** A vetted reuse decision, not an installation-success claim:

- Reuse installed `ecc:mle-workflow` and `ecc:python-testing`, existing browser/Kaggle MCPs and financial regression tests.
- Reviewer read `wshobson/agents` backtesting-frameworks at `7e2fb559cf4b824b27f1fec49fe88f7511066d26`, its implementation reference and licence. Trade-count, drawdown-baseline and independent-return-bootstrap examples were unsuitable defaults here.
- [Official Zerodha Kite MCP](https://github.com/zerodha/kite-mcp-server) documents a hosted endpoint without user-supplied API keys or destructive trading operations. Account login/authorization is still needed. Self-hosting is a different, order-capable surface. Neither was configured. Documentation review is not runtime verification or redistribution permission.

A development MCP helps inspect data; it does not replace application data transport, a trained model or persistent learning.

## Decisions and build order

1. Existing broker/API access, or start with private real historical research data? No account opening, subscription, authorization or purchase was performed.
2. Does 2–10× mean position/premium multiple, reward/risk R multiple or account growth, and over what horizon?

Proposed order after decisions: real-only ingestion/default experience → Prediction tab with batch scoring → immutable forecast/outcome ledger → error analysis and controlled retraining → additional pattern/option/intraday experiments passing data gates.

No application changes or model training were performed in this research turn.

## User clarification after research

The user chose **Private historical research** and clarified asset scope as **stocks, options and futures**. That answer does not define whether 2–10× refers to a position, risk multiple or account balance, nor a time horizon. Keep return claims unset; the proposed first experiment uses explicit next-session outcomes.

Additional source check: NSE provides [contract-wise derivatives history](https://www.nseindia.com/report-detail/fo_eq_security) and [daily derivatives reports](https://www.nseindia.com/all-reports-derivatives). Its [data usage policy](https://www.nseindia.com/static/market-data/nse-data-policy) defines subscription/usage agreements and limits research use. A publicly accessible report or the phrase “private research” does not establish permission for all trading/profit uses. No bulk derivative archive was downloaded and no agreement was accepted.

The tested Yahoo equity route does not establish equivalent Indian options/futures coverage. Actual contract history with appropriate use rights remains a separate data gate. The requested asset scope stays all three; do not quietly replace derivatives forecasts with stock forecasts or simulated premiums.
