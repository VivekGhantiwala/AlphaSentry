# Release checklist

**Status, 2026-11-21: machine-prepared local candidate; public release NOT approved.** Local Git commits and MIT licence exist. No remote, push, deployment, public repository, public demo, social post, pin, or resume claim is authorized by this checklist.

## Historical local checks

Observed on commit `4583f5c` before documentation-only updates; retained as historical evidence, not acceptance of the new intelligence layer. Rerun before any release decision.

- [x] 238 Python tests passed.
- [x] 52 frontend unit tests across 13 files passed.
- [x] Production API generation/TypeScript/Vite build passed.
- [x] Dedicated demo typecheck/Vite build passed.
- [x] 23 production Chromium journeys passed.
- [x] 1 real loopback offline-demo journey passed with browser egress blocked.
- [x] Synthetic report reproduced deterministic artifacts in separate directories.
- [x] Four screenshots, 1280×640 preview, and 18-second GIF passed size/structure/hash/pixel-label checks.
- [x] Full six-file ExifTool output contained no embedded identifying metadata after sanitation.
- [x] Exact Stage 5 staged candidate passed Gitleaks with zero findings.

Known output advisories: repeated jsdom environment creation; expected production-E2E loopback proxy refusals where fixtures run without FastAPI. Neither was suppressed.

## Intelligence acceptance and public-release blockers

**Status, 2026-11-25: offline engineering gates passed; provider and public-release acceptance remain pending.** Scoped independent backend/UI/chart reviews passed after verified fixes. Current local evidence: 760 combined Python tests passed with one disabled TA-Lib parity skip; 104 frontend tests, production/demo builds, 36 production Chromium scenarios and one offline-demo Chromium scenario passed. Warnings remain documented; these are synthetic/software checks, not live-source acceptance.

- [x] Fresh combined backend/script and frontend unit/build/type-generation verification, preserving existing tests and documenting skips/warnings; rerun against any changed release candidate.
- [x] Independent scoped UI/chart review and full legacy plus intelligence Chromium regression checks; no cross-browser or accessibility certification implied.
- [x] Fixture-backed browser walkthrough of movers → supported cash analysis → why, including rejected and Cautious profiles, outages and unavailable files/demo services; not a live-provider or owner walkthrough.
- [ ] Desktop/phone and light/dark inspection; keyboard navigation, focus, non-color labels, reduced motion and chart table alternative. Automated Chromium checks alone are not accessibility certification.
- [ ] Confirm underlying timestamps and shared stale semantics: live data older than 15 minutes; closed data earlier than the last completed session close; conservative handling of uncertain state/calendar/reference coverage or outages. Verify cache-hit freshness and shared analysis/why 5/min direct-client limit with `Retry-After`.
- [ ] Mandatory **F9**: verify Yahoo ticker identity/availability, including intended indices and special-character cash symbols. **Blocked/unverified**; local protection fixes and cooldown eligibility do not prove provider availability or authorize retries.
- [ ] Mandatory **F15**: verify raw/adjusted closes across a known split/bonus event. **Blocked/unverified**; adjusted two-year analysis must remain distinct from raw chart provenance and frozen prediction calculations.
- [ ] **F3**: verify exact NSE RSS feed URLs from the source listing, not constructed filenames; verify configured live sector constituents and their verification dates. All remain unverified.
- [x] One bounded Google News RSS request verified transport/parsing, company matching and five-minute cache reuse on 2026-11-25. No historical catalyst eligibility or content rights inferred; failure/429 behavior remains fixture-tested, not a live rate-limit experiment.
- [x] Engineering review read primary **NSE**, **Yahoo**, **Google** terms and the SEBI consolidation amended October 10, 2026. This evidence-gathering check is not permission or qualified legal sign-off.
- [ ] Resolve provider authorization **before more live acceptance or provider-data use**. [NSE terms](https://www.nseindia.in/static/nse-terms-of-use) restrict automated collection and simulation/virtual-trading uses; [Yahoo terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) restrict automated collection without prior permission. Research/personal-use package wording supplies no such authorization. Confirm access, storage, transformations, attribution, display and raw/derived data redistribution scope. Google News publisher-content rights and any legal allowance remain unresolved; no RSS-specific reuse grant established.
- [ ] Obtain **qualified legal review before any public release**, including current **SEBI (Research Analysts) Regulations, 2014**, related requirements, exclusions and provisos. The reviewed operative definition includes business of research services for consideration, broadly including indirect/noncash benefits; targets/stop-loss targets are included in research services. No registration/exemption determination was made. A disclaimer alone does not settle those obligations.
- [ ] Confirm every analysis retains the exact disclaimer; Technical Score stays heuristic/not fundamental quality/not a prediction; confluence is not probability; source_type is timing/category, not causation. Centered/unconfirmed swings remain descriptive only, outside model inputs/backtests.
- [ ] Verify patched CPython >=3.11.5 for optional intelligence extras, unchanged NumPy 1.26.4, disabled TA-Lib/empty patterns and no claimed ABI/parity coverage. Keep the base environment unchanged and do not add npm indicator dependencies.
- [ ] Repeat the approved, narrowly scoped public-candidate privacy/licence audit without traversing original private data, cookies or provider caches; keep real/provider data out unless explicitly permitted.

Owner walkthrough/reflections below remain owner-only and pending. No broker connection, orders, Docker, public deployment or publication is authorized by satisfying engineering checks.

## Owner walkthrough blockers

- [ ] Run offline demo personally.
- [ ] Run verification, production E2E, and demo E2E personally.
- [ ] Generate and explain the synthetic evaluation report.
- [ ] Explain chronology, purge, calibration, missing outcomes/fills, cost sensitivity, immutable forecasts, negative controls, and limitations without notes.
- [ ] Write `TODO(VIVEK)` failure and next-step sections in `docs/portfolio-case-study.md` personally.

## Private audit blockers

- [ ] Fresh clean-clone setup/demo/verification in space-free and space-containing paths.
- [ ] Internal/external link and fragment checks.
- [ ] Every public claim mapped to evidence or removed/qualified.
- [ ] Deterministic report/media recheck.
- [ ] Current-tree and full-history redacted leak scans.
- [ ] Tracked private/cache/vendor artifact absence.
- [ ] Final README criteria and owner-marker report.
- [ ] Hosted CI status remains unavailable until a remote is explicitly approved.

## Publication gates — separate approval for each

- [ ] Create or choose remote destination.
- [ ] Push repository.
- [ ] Change repository visibility to public.
- [ ] Create or expose a hosted demo.
- [ ] Apply repository description/topics.
- [ ] Upload social preview.
- [ ] Pin repository.
- [ ] Publish LinkedIn text.
- [ ] Add a short project summary.

Walkthrough approval is not blanket publication approval.

## Data, licence, and security

- [x] Root source licence is [MIT](../LICENSE).
- [x] Public demo fixture/catalog are independently generated and visibly synthetic.
- [x] Vendor catalog snapshot is excluded from the candidate.
- [x] `.local/`, local settings, private handoff, work ledgers, dependencies, logs, traces, and build outputs are ignored.
- [ ] Real-market storage/transformation/redistribution rights remain source-specific and unresolved for publication.
- [ ] Real F&O corpus is absent.
- [ ] Provider/exchange terms require separate review before bundling any real data.
- [ ] GitHub secret scanning/push protection/private vulnerability reporting can be verified only after an approved remote/publication action.

Runtime React/React DOM are MIT; Lightweight Charts is Apache-2.0. Development dependencies retain their own licences. MIT for project source does not grant third-party-data rights.

## Product limits to preserve

- No validated trading edge, expected return, accuracy headline, broker execution, live feed, real-time label, or employer affiliation.
- No independently certified exchange calendar, point-in-time universe, adjustment standard, liquidity/capacity study, or public external holdout.
- Model option values are hypothetical European calculations—not quotes.
- Browser automation is Chromium-only; automated checks are not WCAG certification.
- Docker and hosted deployment remain intentionally out of scope.
