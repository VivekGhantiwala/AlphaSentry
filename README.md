# AlphaSentry · Signal Room

Signal Room pairs a daily price chart with the Python code that scores forecasts against a baseline.

> **Draft · pending owner walkthrough.** Independent portfolio project. Not an employer product, trading service, or validated market model.

![ALPHA daily candlesticks in Signal Room, labeled DEMO DATA · SYNTHETIC](docs/assets/demo/social-preview.png)

## What you can do in 60 seconds

Run the demo and follow one fictional instrument from its chart through to the evaluation:

1. Start `npm run demo`, then open `http://127.0.0.1:4175/demo.html`.
2. Pick **ALPHA**. Pan across the synthetic bars, click one to read its close, and drop a horizontal level. Switch to **BETA** and back. Notice the drawing stayed with its own symbol.
3. Open **Prediction**. Check which session the forecast is about, then compare the selection rule against [the evaluation and its baseline](docs/evaluation-report.md).

**First-time setup (Windows PowerShell 5.1+):** you need Python >= 3.11.5 on the supported 3.11 line and Node 22.13.x or newer even-numbered LTS. Ports 4175 and 8000 have to be free.

```powershell
python -m pip install -e "./backend[dev]"
npm run setup
npm run demo
```

Setup installs the report tools and the locked frontend dependencies. The launcher prints the command that stops it. The [five-minute walkthrough](docs/WALKTHROUGH.md) covers the chart, the forecast view and the options view in more detail.

## Architecture

```mermaid
flowchart LR
    UI[React Signal Room] -->|typed HTTP| API[FastAPI routes]
    API --> Demo[Injected demo services]
    Demo --> Fixture[Generated fixture]
    Demo --> Quant[Python research and options]
    API --> Prod[Production repository]
    Prod --> Quant
    API --> Intel[Descriptive intelligence]
    Intel --> Source[Bounded provider adapters]
```

The app factory decides between demo services and production ones. The demo draws on synthetic bars, but the arithmetic behind it is the same Python that runs the research code. In production the three data paths are separate: chart history, frozen Prediction records and descriptive intelligence. Connecting a chart adapter gives you a chart, and nothing else.

Two things read differently from how they look. In **Stock Analysis**, targets and stops are projections from past price patterns, not promises; the Technical Score describes price and volume, and indicators agreeing with each other is not a probability. In **Derivatives**, the prices and Greeks are calculated for a hypothetical European option. There are no quotes, and no order ever leaves this app.

## The honest result

AlphaSentry is the product name; the published evaluation finds no measured edge.

| Primary run | Evidence |
|---|---|
| Precision@1: model vs prior-return baseline | 48.00% vs 48.00%; difference **0.00pp** |
| Dataset provenance | `alphasentry-demo-v1`: seeded independent random walks, no planted signal |
| Input and evaluation sample | 3 fictional symbols × 300 generated weekdays = 900 input rows; 300 scored symbol-session rows |
| Confidence interval on the difference | not measured |
| Smallest detectable effect | not measured |

The report measures pipeline behavior, not market skill. Its percentiles describe how much generated fixtures vary, not the uncertainty on the one paired difference that matters. No measured edge on this dataset; the pipeline is built to report exactly that. Start with [inputs, results and controls](docs/evidence/research-sources.md).

On Windows there is a private NSE cash research profile too: double-click [Start-SignalRoom.cmd](Start-SignalRoom.cmd). [First launch, encrypted token reuse and data requirements](docs/upstox-cash-research.md) explains what it needs. It stays separate from the chart-only profile and from the synthetic demo.

## Verify it yourself

Stop the demo with the launcher's printed stop command before you verify; the launcher test needs both ports free. The full fixture-backed suite also needs the optional intelligence stack, installed into the same environment after setup: `python -m pip install -e "./backend[dev,intelligence]"`. On Python 3.11.0–3.11.4 pip cannot resolve `soupsieve<5,>=4.0`, and a failed install then looks like optional `yfinance` / `curl_cffi` test skips. Read the install exit code before you trust a skip count.

```powershell
# 832 Python tests, 113 frontend unit tests, production build, demo typecheck/build
npm run verify
python scripts/collect_metrics.py --write-readme
python -m pytest scripts/tests/test_readme.py -q
```

The Python marker counts **collected** backend and script cases, skips included. The frontend marker counts unit tests that passed. [Measured outcomes and definitions](docs/evidence/metrics.json) has the rest. Browser checks run separately: `npm run test:demo` for offline-demo Chromium, or `npm run test:e2e --prefix frontend` for production Chromium with fixture-routed requests. If Chromium is missing, install it with `frontend\node_modules\.bin\playwright.cmd install chromium`. `npm run capture:demo` rebuilds the demo media and needs FFmpeg and ExifTool.

For a run stamped with its SHA and tool versions, use `powershell -File scripts/verify_all.ps1`. The [evidence index](docs/evidence/README.md) ties each claim to the command that produces it and the file it lands in.

## Engineering decisions

- [0001 · Keep sessions together in purged folds](docs/adr/0001-purged-folds.md)
- [0002 · Publish a synthetic evaluation first](docs/adr/0002-synthetic-first.md)
- [0003 · Generate client types from OpenAPI](docs/adr/0003-generated-openapi-types.md)
- [0004 · Return 503 for unavailable intelligence](docs/adr/0004-unavailable-intelligence.md)
- [0005 · Isolate the demo at startup](docs/adr/0005-offline-demo-isolation.md)
- [0006 · Keep both HTTP client distributions](docs/adr/0006-httpx-and-httpx2.md)

## Limitations

The fixture calendar is generated weekdays. Nothing here bundles a certified trading calendar, a point-in-time market universe or a licensed derivatives corpus. Provider rights, live instrument identity and corporate-action adjustments are still open questions, and no mock can close them. Every count on this page came from a local run on the development branch. There is no hosted CI result and no committed raw log yet, so rerun the verification block in your own clone. The [release checklist](docs/release-checklist.md) and [data card](docs/data-card.md) list what is still missing.

## License and security

[MIT](LICENSE) covers the code, not third-party market data. Report a vulnerability through the [security policy](SECURITY.md). Keep credentials, private history and local databases out of any report you file.
