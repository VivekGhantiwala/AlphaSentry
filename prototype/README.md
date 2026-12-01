# Evidence Dossier concept

Run `python -I prototype/serve.py` from the project root, then open `http://127.0.0.1:4173`. The local-only server supplies a standards-mode wrapper for the artifact fragment. No package installation or application backend is required. Google Fonts are optional; the interface has local font fallbacks.

This is a throwaway interaction prototype, not the production AlphaSentry application. The planned React/FastAPI stack remains unimplemented.

## Try

- Search or filter the four demo instruments, then open a case.
- Switch Guided / Professional without changing the selected case or evidence tab.
- Inspect the synthetic price chart by pointer or left/right arrow keys; open its data table.
- Open Past cases and Source notes; follow the source links in supporting observations.
- Inspect a hypothetical plan, change its whole-rupee risk budget, and copy the labeled demo scenario.
- Open an Avoid case to see why plan generation is disabled.
- Toggle light/dark appearance.

## Boundaries

All market values, rankings, returns and replay outcomes are explicitly synthetic. No live feed, validated prediction model, brokerage integration, journal persistence or public financial recommendation service exists here. Position sizing assumes exact entry/stop fills, excludes fees and slippage, and does not assess affordability. Nothing is saved or executed.

## Check

```sh
node prototype/check-demo.cjs
```

Run from the project root. The dependency-free check verifies fixture integrity, OHLC/VWAP consistency, replay counts, sizing boundaries and inline JavaScript syntax. It is not an end-to-end browser test.
