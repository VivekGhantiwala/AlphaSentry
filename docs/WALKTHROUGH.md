# Signal Room — five-minute walkthrough

Draft rehearsal script, not a record of an owner demonstration. The timings below are a pacing budget, not a measured delivery. Read the quoted part while you do the action next to it. Use only the offline demo. Before you start, run `npm run demo` in the prepared environment, then open `http://127.0.0.1:4175/demo.html`, with the evaluation report and verification JSON open in two other tabs. If the synthetic badge or the fixture source is missing, stop there instead of switching to another feed.

### 0:00–0:45 · Signal Room → source and table

Point to **DEMO DATA · SYNTHETIC**, ALPHA, its date cutoff and its bar count. Open **View data table** and compare the last row with the chart readout.

“Start with what one number means. This close belongs to a fictional instrument on a generated weekday. The table and the chart show the same observation. The date is a cutoff, not today's quote, and these weekdays are not a certified exchange calendar. The demo supplies its own bars at startup; it isn't what the production chart displays when history goes missing.”

Evidence: [demo data selection](../scripts/demo_harness.py), [fixture provenance](../demo/fixture/provenance.json), [chart and data table](../frontend/src/features/charts/ChartWorkspace.tsx).

### 0:45–1:35 · Chart → drawing → second instrument → replay

Add one horizontal level. Select BETA, then return to ALPHA. Enter replay, move the slider and point to the unchanged analysis cutoff. Exit replay.

“The level belongs to this symbol and timeframe, not to whatever happens to occupy the canvas. Replay lets the reader inspect a prefix of the chart. Moving this slider is not a request to retrain or change the research date. For keyboard use there are explicit zoom and pan controls and a data table. The visual tests mask chart canvases: those checks could catch a displaced toolbar, but not a candle drawn at the wrong price.”

Evidence: [session reducer](../frontend/src/state/workspace.ts), [replay](../frontend/src/features/charts/ChartReplay.tsx), [interaction tests](../frontend/e2e/chart-interactions.spec.ts), [mask limitation](visual-checks.md).

### 1:35–2:20 · Prediction → Forecasts → Stock check

Open **Prediction**, show the synthetic warning, select a horizon, and point to the signal date and reference levels. Open **Stock check**.

“A forecast is a separate record. Its horizon tells us which future session would settle it. The entry displayed in a risk plan is a reference close, not a fill; its targets are scenarios, not probabilities of reaching those prices. Here the forecast is a demonstration of the pipeline. Stock check cannot supply external news or fundamentals in this demo. A missing statement is not a zero and a missing news source is not evidence that nothing happened.”

Evidence: [forecast UI](../frontend/src/features/predictions/PredictionWorkspace.tsx), [risk calculations](../backend/src/alphasentry/risk.py), [offline context assertion](../frontend/demo/offline-demo.spec.ts).

### 2:20–3:35 · Evaluation report → chronology → primary result

Show the fold figure, then the primary metrics. In the summary JSON, locate `coverage`, `primary_run.metrics.sample_count` and `primary_run.metrics.uncertainty`.

“The experiment starts with three symbols and 300 generated weekdays, or 900 input rows. It scored 300 symbol-session rows. The ranking is evaluated by session: pick one symbol, then check its next-session after-cost label. Today's close supplies features; the next session supplies the opening and closing prices for that outcome. Randomly mixing rows would not preserve this timing. Training, calibration and test windows stay in order, with unused sessions between them.

“The model scored 48 percent precision at one. Ranking by prior return also scored 48 percent. The difference is zero percentage points. That is a point estimate, not a zero-width confidence interval. No paired interval or minimum detectable effect was measured. The other generated seeds and the label-shuffle control help check the software; they are not additional market observations.”

Evidence: [summary](assets/evaluation/evaluation-summary.json), [report](evaluation-report.md), [fold implementation](../backend/src/alphasentry/evaluation.py), [controls](../scripts/evaluation_controls.py).

### 3:35–4:25 · Signal Room → Derivatives → hypothetical calculator

Return to Signal Room. Open **Hypothetical option calculator**. Point to **MODEL VALUES · NOT QUOTES**, add a model leg, and compare the expiry table with the diagram.

“This value answers a what-if question. Spot, volatility, rate and expiry are assumptions. At expiry the calculation uses intrinsic value, the captured entry premium, the side and the number of units. Pick a row of the table and check the sign of the payoff. A short call can have unbounded loss; the right edge of a drawing is not a limit on that loss. Nothing in this step sends an order.”

Evidence: [calculator](../frontend/src/features/options/OptionsLab.tsx), [bounds and units](../backend/src/alphasentry/options.py), [payoff tests](../backend/tests/test_options.py).

### 4:25–5:00 · Latest verification → scope and limits

Show the starting SHA, dirty flag, one command, its status and exit code. End on the evidence index, not a return curve.

“This is a local verification record for the working tree described here. Each gate has a command, and a later gate cannot pass simply because an earlier one failed. Reproducing a synthetic tie checks the pipeline. Evidence about markets would need permitted history, an appropriate calendar, a frozen universe and an untouched comparison. The walkthrough does not establish those things.”

Evidence: [verification JSON](evidence/latest-verification.json), [claim-to-command index](evidence/README.md), [runner](../scripts/verify_evidence.py). After the demonstration, use the launcher's printed stop command before running the verifier.
