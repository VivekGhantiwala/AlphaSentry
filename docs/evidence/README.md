# Evidence index

Generated from cash chart and session-review measurements at `fc8821f5238d259c789823e54666a48a00e42cee`, on the feature branch. These are local working-tree observations, not a clean-clone result, hosted CI, or owner sign-off. Run the commands from the repository root using the documented full offline environment.

| Measured claim | Source | Reproduce | Output artifact |
|---|---|---|---|
| Python: 832 collected, 831 passed, 1 skipped across backend and scripts. | [Report reader](../../scripts/collect_metrics.py) | `python -m scripts.collect_metrics --write-readme` | [Counts, scopes and provenance](metrics.json) |
| Frontend: 113 passing Vitest unit cases; browser journeys counted separately. | [Live count check](../../scripts/tests/test_readme.py) | `python -m scripts.collect_metrics --write-readme` | [Unit count](metrics.json) |
| 3 fictional symbols × 300 generated weekdays = 900 input rows; 300 scored symbol-session rows. | [Generator](../../scripts/generate_report.py) | `python -m scripts.verify_evidence --evaluation` | [Coverage and primary metrics](../assets/evaluation/evaluation-summary.json) |
| Precision@1: model 48.00%, prior return 48.00%. Difference 0.00pp; paired interval and smallest detectable effect not measured. | [Fold-safe scoring](../../backend/src/alphasentry/evaluation.py) | `python -m scripts.verify_evidence --evaluation` | [Primary result](../evaluation-report.md) |
| Full summary and report reproduce across 20 generated runs. This is a software check, not evidence of market skill. | [Control and parity tests](../../scripts/tests/test_report.py) | `python -m scripts.verify_evidence --evaluation` | [Run records and controls](../assets/evaluation/evaluation-summary.json) |
| Signal Room hero: 1280 × 640, 103,849 bytes, synthetic badge verified against image pixels. | [Capture contract](../../scripts/verify_media.py) | `python -m scripts.verify_media docs/assets/demo` | [Hero](../assets/demo/social-preview.png) and [hash + label crop](../assets/demo/capture-manifest.json) |
| 280 QA questions across 28 package modules; minimum 10 each. Case study: 889 whitespace-delimited words. | [Inventory check](../../scripts/verify_evidence.py) | `python -m scripts.verify_evidence --docs` | [Owner QA](../OWNER-QA.md) and [case study](../portfolio-case-study.md) |

For gate-by-gate verification use `powershell -File scripts/verify_all.ps1`. The [verification JSON](latest-verification.json) identifies its own revision and checkout status; its results are not included in these measurements. Screenshots do not verify chart pixels in the masked visual tests: see [visual limits](../visual-checks.md).

Cash chart verification used synthetic prices and no provider calls. The desktop build passed, and the single-worker Chromium suite passed all 46 non-visual tests in that run. An earlier attempt reported 45 of 46; that failure came from running several browser suites concurrently on this 8-core machine and did not reproduce when a suite ran alone. Existing masked references were not replaced; new cash chart checks also inspect unmasked desktop and phone renders. No account-specific minute entitlement or predictive improvement was measured.
