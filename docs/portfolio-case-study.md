# Signal Room: what does a 48% result tell us?

> **Draft · pending owner walkthrough.** Independent portfolio project. This describes the implementation, not the owner's personal experience or a trading record.

## Problem

On a chart, a candle, a forecast and an option payoff can all look like statements about the same stock, even though each answers a different question. A candle records an observation. A forecast is a claim made at some cutoff, before anyone knows the answer. A payoff is arithmetic under assumptions someone chose. Put all three on one screen and the hardest part stops being the chart — it's deciding what to leave off. A missing forecast drawn as zero reads like a confident guess. A fictional bar slipped in during an outage reads like history.

Signal Room makes those differences something a reviewer can click into. Pick a fictional instrument, look at the bars behind its chart, follow an evaluation result back to the selection rule that produced it in Python. The project earns its place only if that trail still holds when the model fails to beat a simple baseline.

## Constraints

The demonstration must run on a host machine without a broker account or permission to redistribute a vendor's history. Its calendar is generated weekdays, not a certified exchange calendar. A symbol must identify its exchange, and a derivative must not silently inherit its underlying's prices. Tests use fixtures; verifying an adapter with a mock transport does not verify a provider's live identifiers or adjustment policy. There is no order submission step in the walkthrough.

## What I built — implementation record

The [workspace](../frontend/src/App.tsx) ties instrument discovery, the daily chart and the research panel to an explicit identity and date. The chart has a data table as well as a canvas. A reviewer can add a price level, visit another symbol and return to the original chart. Replay changes how many bars are displayed; it does not move the research cutoff. Prediction records take a different route from chart history. Connecting a chart source therefore does not create a forecast or populate Market Movers.

The [Python option model](../backend/src/alphasentry/options.py) illustrates a third route. Adding a leg captures its entry premium, side, lots and units per lot. At expiry, the model subtracts that premium from intrinsic value and scales the result. Changing an assumed volatility can change a new leg's model premium; it does not turn an existing scenario into a market quote. The payoff table lets a reviewer check a number without reading a value off a pixel.

## Three decisions and their rejected alternatives

**Keep sessions together, rather than split rows randomly.** Several symbols can share one signal date. Splitting rows could put that date on both sides of an evaluation boundary. The [splitter](../backend/src/alphasentry/evaluation.py) partitions dates first, then maps them back to rows. For the published next-session task, training expands, calibration follows training, and testing follows calibration. Leaving one session unused at both boundaries costs observations. It also prevents a boundary label from borrowing the adjacent partition's session. That particular gap is not a general prescription for longer horizons.

**Select before looking for a fill, rather than replace a missing winner.** Suppose the top-ranked symbol has no bar on the next supplied session. Choosing the runner-up because a price happens to exist would use tomorrow's information to improve yesterday's selection. The [experiment](../backend/src/alphasentry/experiments.py) retains the original candidate; the [paper fill](../backend/src/alphasentry/backtest.py) records the missing entry. The consequence can be an unavailable precision estimate or an unfilled allocation. Both describe the research problem better than a complete-looking trade list.

**Inject a demo at startup, rather than fall back to generated prices.** The [demo harness](../scripts/demo_harness.py) supplies fictional bars and contract metadata to shared calculations. Production descriptive intelligence returns an explicit unavailable response when it cannot serve a request; it does not switch to the demo. Maintaining two entry paths costs an extra integration test. In exchange, a reviewer can disconnect external sources without changing what a price on either screen means.

## What the measurement showed

The [synthetic evaluation](evaluation-report.md) starts with three fictional symbols across 300 generated weekdays: 900 input bars, not 900 independent forecasts. The primary run scored 300 symbol-session rows. Ranking one symbol per test session yielded **48.00% precision@1 for the model and 48.00% for the prior-return baseline**. Their difference is **0.00 percentage points**. That does not say they always picked the same symbol. Neither a paired confidence interval for the difference nor the smallest detectable effect was measured.

Twenty generated fixtures explore variation under different seeds. The unshuffled control must match the production calculation before any training or calibration labels are permuted. The spread across those runs is not an interval for the primary difference. It describes the experiment on generated inputs, not the chance of beating a market benchmark.

## What licensed data would change

Permitted history could replace the fixture in a separately identified experiment. It would need a point-in-time universe, documented adjustments, certified sessions and a record of missing or delisted instruments. Contract studies also need exact expiries and historical lot sizes. Before inspecting outcomes, freeze the comparison, selection rule, costs and untouched evaluation period. Permission to use data does not by itself grant redistribution rights, eliminate selection bias, or predict a positive result. The same pipeline must be able to report a loss, a tie or insufficient evidence.

**What went wrong — TODO(VIVEK):** reserved for the owner. **What I would do next — TODO(VIVEK):** reserved for the owner.
