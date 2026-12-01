# Six-minute offline demo

Audience: technical reviewer. Independent project; no employer affiliation. Use only the host-only generated demo. Do not open private `.local/` research or imply a market forecast.

## Setup

```powershell
npm run setup
npm run demo
```

Open `http://127.0.0.1:4175/demo.html`. Keep `docs/evaluation-report.md` ready in a second window.

## 0:00–0:40 — State the boundary

“AlphaSentry connects chart interaction with tested Python research and deterministic options risk. This offline build uses independently generated fictional data. It demonstrates software behavior—not market skill, live prices, or advice.”

Point to `DEMO DATA · SYNTHETIC`, `SIMULATED`, and the generated-fixture source. Explain that browser/provider egress is blocked in demo acceptance.

## 0:40–1:35 — Chart and identity

- Show ALPHA, 180 generated daily bars, OHLC/volume readout, date cutoff, EMA/VWAP, and chart data table.
- Pan/zoom and add a horizontal level.
- Search BETA or GAMMA, then return to ALPHA to show session continuity.
- Mention that generated weekdays are not a certified exchange calendar and intraday controls stay disabled.

## 1:35–2:35 — Prediction without a claim

- Open **Prediction**.
- Point to “Synthetic pipeline demo · no market-skill claim,” 3/3 fictional coverage, and “Calendar not certified.”
- Show next-session/one-week/one-month identities and one generated forecast card.
- Explain that risk targets are scenarios around a reference price—not model forecast prices or guaranteed fills.
- Open **Stock check** and show fundamentals/news unavailable because external services are disabled.

## 2:35–3:35 — Evaluation evidence

Open `docs/evaluation-report.md`:

- 20 independently generated fixtures; no planted signal.
- Train → purge → validation → purge → test chronology.
- Exact no-shuffle parity before label controls.
- Training/validation labels shuffled within partitions; test truth/splits/dates/seeds stay fixed.
- Primary model precision@1 equals prior-return baseline: 48% versus 48%.
- Production/control ranges cross zero; costs reduce fixed-selection reference returns.

Say: “The useful result is that the pipeline does not manufacture an attractive headline.”

## 3:35–4:45 — Deterministic options risk

Return to **Signal Room → Derivatives**, open **Hypothetical option calculator**:

- Point to generated option contracts and `MODEL VALUES · NOT QUOTES`.
- Show assumed spot, IV, rate, expiry, call/put model values and Greeks.
- Add a model leg and explain captured entry premium, lot scaling, breakeven/risk semantics, and no order execution.
- State European/no-dividend assumptions and that expiry P/L excludes transaction costs.

## 4:45–5:25 — Show unavailable/failure behavior

- Enter an invalid option input or create an incompatible leg state.
- Show stale risk disappearing instead of becoming zero.
- Return to valid inputs.
- Connect this to missing outcomes/fills in Python: unavailable evidence stays unavailable.

## 5:25–6:00 — Close with reproducibility

Show commands:

```powershell
npm run verify
npm run test:demo
npm run test:e2e --prefix frontend
```

Close with limits: no bundled licensed real-market corpus, no certified calendar, no real F&O forecasts, no broker execution, no deployment claim. Next real-evidence step requires permitted history and an untouched protocol—not a more complex model.
