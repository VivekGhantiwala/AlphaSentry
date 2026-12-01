# AlphaSentry · Signal Room

Signal Room connects a daily price chart to the Python evaluation that scores forecasts against a prior-return baseline.

> **Machine-prepared · pending owner walkthrough.** Independent portfolio project. Not an employer product, trading service, or validated market model.

![ALPHA daily candlesticks in Signal Room, labeled DEMO DATA · SYNTHETIC](docs/assets/demo/social-preview.png)

## What you can do in 60 seconds

After setup, open the demo and follow one fictional instrument from chart to evaluation:

1. Start `npm run demo` and open `http://127.0.0.1:4175/demo.html`.
2. On **ALPHA**, pan across the synthetic daily bars, inspect a close, and add a horizontal level. Switch to **BETA** and back to see which drawings belong to which symbol.
3. Open **Prediction** and find the session a forecast refers to. Compare the selection rule with the [evaluation and its baseline](docs/evaluation-report.md).

**First-time setup (Windows PowerShell 5.1+):** use Python >= 3.11.5 on the supported 3.11 line and Node 22.13.x or newer even-numbered LTS. Leave loopback ports 4175 and 8000 free.

```powershell
python -m pip install -e "./backend[dev]"
npm run setup
npm run demo
```

Setup adds the report tools and installs the locked frontend dependencies. The launcher prints its stop command. The [five-minute walkthrough](docs/WALKTHROUGH.md) includes the chart, forecast and options views.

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

The app factory chooses demo or production services. The demo reads synthetic bars and uses the same Python calculations as the research code. In production, daily chart history, frozen Prediction records and descriptive intelligence have separate data paths: configuring a chart adapter does not populate the other two.

In **Stock Analysis**, targets and stops are historical-pattern projections, not promises; the Technical Score describes price and volume, and agreement between indicators is not a probability. In **Derivatives**, prices and Greeks are hypothetical European option calculations, not quotes. Scenario legs change the payoff diagram; there is no broker execution.

## The honest result

AlphaSentry is the product name; the published evaluation finds no measured edge.

| Primary run | Evidence |
|---|---|
| Precision@1: model vs prior-return baseline | 48.00% vs 48.00%; difference **0.00pp** |
| Dataset provenance | `alphasentry-demo-v1`: seeded independent random walks, no planted signal |
| Input and evaluation sample | 3 fictional symbols × 300 generated weekdays = 900 input rows; 300 scored symbol-session rows |
| Confidence interval on the difference | not measured |
| Smallest detectable effect | not measured |

The report measures pipeline behavior, not market skill. Its percentiles describe variation across generated fixtures, not uncertainty on the primary paired difference. No measured edge on this dataset; the pipeline is built to report exactly that. [Inputs, results and controls](docs/evidence/research-sources.md).

For private NSE cash research on Windows, double-click [Start-SignalRoom.cmd](Start-SignalRoom.cmd). See [first launch, encrypted token reuse and data requirements](docs/upstox-cash-research.md). The chart-only and synthetic demo profiles remain separate.

## Verify it yourself

Stop the demo with the launcher’s printed stop command before verification; the launcher test needs both ports free. For the full fixture-backed suite, add the optional intelligence stack in the same environment after setup: `python -m pip install -e "./backend[dev,intelligence]"`. On Python 3.11.0–3.11.4, pip cannot resolve `soupsieve<5,>=4.0`; a failed install can then look like optional `yfinance` / `curl_cffi` test skips. Check the install exit code before interpreting skip counts.

```powershell
# 832 Python tests, 113 frontend unit tests, production build, demo typecheck/build
npm run verify
python scripts/collect_metrics.py --write-readme
python -m pytest scripts/tests/test_readme.py -q
```

The Python marker counts **collected** backend and script cases, including skips; the frontend marker counts passing unit tests. See [measured outcomes and definitions](docs/evidence/metrics.json). For separate browser checks, run `npm run test:demo` (offline-demo Chromium) or `npm run test:e2e --prefix frontend` (production Chromium, fixture-routed). If Chromium is missing, install it with `frontend\node_modules\.bin\playwright.cmd install chromium`. `npm run capture:demo` regenerates local demo media with FFmpeg and ExifTool installed.

For a SHA- and version-stamped local run, use `powershell -File scripts/verify_all.ps1`. The [evidence index](docs/evidence/README.md) maps each claim to its command and artifact.

## Engineering decisions

- [0001 · Keep sessions together in purged folds](docs/adr/0001-purged-folds.md)
- [0002 · Publish a synthetic evaluation first](docs/adr/0002-synthetic-first.md)
- [0003 · Generate client types from OpenAPI](docs/adr/0003-generated-openapi-types.md)
- [0004 · Return 503 for unavailable intelligence](docs/adr/0004-unavailable-intelligence.md)
- [0005 · Isolate the demo at startup](docs/adr/0005-offline-demo-isolation.md)
- [0006 · Keep both HTTP client distributions](docs/adr/0006-httpx-and-httpx2.md)

## Limitations

The fixture calendar is generated weekdays. No certified calendar, point-in-time market universe or licensed derivatives corpus is bundled. Provider rights, live instrument identity and corporate-action adjustments remain unresolved; mock tests cannot clear them. The counts above come from a local run on the development branch: no hosted CI result or committed raw log is published yet, so rerun the verification block in your own clone. See the [release checklist](docs/release-checklist.md) and [data card](docs/data-card.md).

## License and security

[MIT](LICENSE) covers the code, not third-party market data. Use the [security policy](SECURITY.md) to report a vulnerability; keep credentials, private history and local databases out of reports.
