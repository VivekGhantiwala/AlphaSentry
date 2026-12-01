# Signal Room visual checks

**Chart pixels are not compared.** Playwright masks the native chart canvases. A matching image verifies the surrounding layout, text, controls and canvas footprints, not candle colors, plotted values, axes, or chart interaction. The chart interaction tests and offline demo journey exercise separate behavior.

The two full-page screenshots use the synthetic demo entry at 1440 × 1000 and 390 × 844 CSS pixels, a fixed clock and local fixtures. Fonts and transitions settle before capture. Screenshot animations are disabled. Playwright permits a maximum different-pixel ratio of 0.001; the checkpoint additionally compares the masked PNG bytes for an exact match.

From the repository root, with matching Playwright browsers installed:

```powershell
$env:VISUAL_EXACT = '1'
npm run test:e2e --prefix frontend -- --config playwright.visual.config.ts --grep @visual --update-snapshots=none
```

On Windows, exact equality is a stricter diagnostic than the Playwright tolerance. Repeated 1440px Chromium captures of the **unmodified** frontend also showed one-channel rounding differences at control edges. Keep exact failures visible; a threshold pass alone does not establish identical pixels.

References in `frontend/e2e/workspace-visual.spec.ts-snapshots/` are keyed by browser and OS. The Windows references are not Linux references. CI excludes `@visual`, not keyboard or behavioral tests. For intentional visual changes, review baselines locally and commit them with the change; never update them to make an unexpected diff disappear.

The cash-minute journey also captures unmasked desktop/phone charts in both themes to its ignored test output; those captures are inspection evidence, not new reference baselines. Run browser suites one at a time. Concurrent suites on a small machine produced load-related fixture errors that did not reproduce when run alone.
