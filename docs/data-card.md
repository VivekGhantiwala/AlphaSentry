# Data card

**Status, 2026-11-21:** public repository evidence uses independently generated fixtures. Private permitted historical research may exist under ignored `.local/`, but no real market dataset is bundled or claimed as redistributable.

## Bundled public data

| Source | Content and use | Status |
|---|---|---|
| `demo/fixture/bars.csv` | 900 daily OHLCV rows: 3 fictional symbols × 300 generated weekdays, 2025-08-07 through 2026-09-30 | Synthetic software fixture; not market observations or exchange sessions |
| `demo/fixture/catalog.json` | 3 fictional cash identities and 14 fictional ALPHA option contracts | Synthetic metadata; model-option demo only |
| `demo/fixture/provenance.json` | Generator identity, seed, hashes, calendar disclosure, limitations | Public reproducibility record |
| `backend/tests/fixtures/daily_bars.csv` and test builders | Small generated panels for validation/evaluation tests | Test-only fixtures |

Primary demo seed: `20261120`. No predictive signal was planted or tuned for attractive output.

Generator-output hashes recorded by `provenance.json`:

- bars SHA-256: `f5a204a307dc9b005d44e9e2f2b0bd71d4301030a9d4314beea52889ad4ed245`
- catalog SHA-256: `e569e3e383a0a74923dcc5ba396d6442423e5a91e8b2387033de96dddb6aa551`

Git blob hashes at commit `b8990eb`:

- bars SHA-256: `f5a204a307dc9b005d44e9e2f2b0bd71d4301030a9d4314beea52889ad4ed245`
- catalog SHA-256: `48387e692e2daef822df7d40eac34bc28ee535dcfc7e378be37016384503a052`

The difference is line-ending normalization: the Windows generator writes the one-line catalog with CRLF, while `.gitattributes` stores JSON as LF. CSV has no forced EOL, so a Windows checkout may materialize CRLF even though the Git blob and generated fixture use LF. Verify generator provenance by regenerating to an external directory; verify repository identity against Git blob bytes rather than assuming checkout bytes are identical.

Generated weekdays are explicitly **not** a certified exchange calendar. Fictional symbols are not a point-in-time investable universe.

## Excluded/private data

- `.local/` is ignored and may contain private bars, caches, experiment artifacts, and prediction databases. It is not read by the public demo and must not be published.
- `prototype/terminal/catalog.json` is excluded because public endpoint access did not establish redistribution rights.
- No Yahoo/provider bars, Google headlines, broker export, account data, personal holdings, or real F&O corpus is included in the public candidate.

## Validation and timing

Python requires exchange-qualified symbols, date-only sessions, unique symbol/session keys, finite positive OHLC consistent with high/low, and finite nonnegative volume. Historical manifests require explicit mode/source/licence/adjustment/universe policies, coverage, and a SHA-256 matching exact bytes.

Features use information available by each row's close. Labels use the exact next supplied session's open-to-close return; missing symbol/session rows remain unavailable rather than moving to a later date. Production experiments require an explicit ordered session calendar and include it in artifact identity.

Demo timing is analogous but synthetic: signal after generated-session close, entry at next generated weekday open, exit at its close. This validates code paths only.

## Real-data gates

Before real evidence can be public:

- permitted storage, transformation, and redistribution terms;
- provider and point-in-time universe/delisting policy;
- independently verified exchange calendar and suspension handling;
- consistent split/dividend/corporate-action treatment;
- exact file hashes, immutable inputs, and retrieval timestamps;
- liquidity, capacity, impact, and data-quality analysis.

A present-day catalog is not a survivorship-safe historical universe. A public endpoint is not a redistribution licence.
