# Owner QA: defend the software, not a trading claim

Draft rehearsal prompts. Text after the dash is expected substance, not an owner's own answer. Pick a question, show the code or a fixture, then explain the limit in your own words. Nothing here implies personal experience, a completed rehearsal, or sign-off. Sections cover every Python module under `backend/src/alphasentry`, including the package initializer.

## `__init__.py`

[Package entry](../backend/src/alphasentry/__init__.py) · [Packaging metadata](../backend/pyproject.toml)

1. What executes on `import alphasentry`? — A package docstring, not app construction or repository initialization.
2. How does Python locate this package after an editable install? — Setuptools discovers packages under `backend/src`; the import name is `alphasentry`.
3. How would you detect an import from the wrong checkout? — Compare `sys.executable` and `alphasentry.__file__`, not just the Python version.
4. Does importing this namespace start a scheduler? — No lifespan hook runs here; locate it in the app factory.
5. Why is `alphasentry:app` not the documented server target? — The app object belongs to `alphasentry.api`, not to the initializer.
6. Would a missing optional provider library prevent this bare import? — No provider import occurs here; constructing and using an adapter are separate steps.
7. Where is the installed distribution's version declared? — Project metadata, rather than a `__version__` constant in this file.
8. What side effect could an eager app re-export introduce? — Importing the root could then evaluate environment-dependent configuration even for a user of pure mathematics.
9. Why isn't a successful bare import proof of the full test environment? — It exercises neither provider transports nor Starlette's client; name the separate dependency gate.
10. Why include this tiny file in QA and coverage inventories? — Inventory is by package path, not complexity. A zero-statement module still needs a report entry.

## `api.py`

[App factory](../backend/src/alphasentry/api.py) · [Route tests](../backend/tests/test_api.py) · [Chart-only mode](../backend/tests/test_upstox.py)

1. Where can the demo replace data access without changing production defaults? — `create_app` accepts injected services; the demo entry supplies fictional inputs.
2. How does an unknown instrument differ from a known chart with no history? — Lookup can return 404; the historical-bars envelope can be unavailable with an empty bar list.
3. Why isn't missing research displayed as zero probability? — Check status, nullable prediction, reason and provenance together.
4. Why can't the API infer an experiment's data mode from its hash? — A digest identifies bytes; explicit artifact provenance must agree with the requested identity.
5. Which operations stay disabled in Upstox chart mode? — Prediction refresh and scheduling writes, plus legacy stock context. Chart access is not blanket provider access.
6. Does a sizing example become account state? — The endpoint reads a frozen plan by forecast ID; hypothetical capital is a request input, not a stored balance.
7. Why can't `true` stand for a one-session horizon? — Validate integer type and supported values, not boolean equality with one.
8. What prevents a model chain from inventing a listed option? — Trace exact underlying, expiry and contract metadata before Python valuation.
9. How do you catch an outdated generated client? — Compare the actual factory's schema, the tracked OpenAPI and freshly generated declarations; then typecheck consumers.
10. Why keep both `httpx` and `httpx2`? — Providers use `httpx` and its MockTransport; this Starlette `TestClient` uses `httpx2`. Exception classes are not interchangeable.

## `backtest.py`

[Paper execution](../backend/src/alphasentry/backtest.py) · [Hand-checked cases](../backend/tests/test_backtest.py)

1. When can a signal formed at today's close enter? — At the exact next supplied session's open, not at the signal close.
2. Which close supplies the exit? — The entry session's close; this is an intraday reference trade.
3. What is the gross return from open 100 to close 101? — `101 / 100 - 1`, or 0.01 as a fraction.
4. What is the round trip at 10 bps cost and 5 bps slippage per side? — Two sides times 15 bps: 30 bps or 0.003.
5. What happens when the symbol misses the intended entry session? — `skipped_missing_entry`; do not substitute a later trade.
6. How is the last signal date distinguished from a missing symbol bar? — `skipped_no_next_session` means there is no next supplied calendar date.
7. What would double-count a position? — Duplicating the symbol/session pick; the validator rejects it.
8. Can an intraday timestamp masquerade as a session date? — Calendar dates must be valid, unique, increasing and normalized; picks must belong to them.
9. Could a negative fee improve the simulated return? — Cost and slippage must each be finite and nonnegative.
10. Why isn't the cost assumption on a skipped row a realized loss? — Check status and absent net return; the row describes an unfilled pick.

## `context_schema.py`

[Public payloads](../backend/src/alphasentry/context_schema.py) · [Endpoint tests](../backend/tests/test_prediction_context_api.py)

1. How is a reference entry distinguished from an executed fill? — Read `entry_is_reference` alongside `entry`; schema acceptance does not certify execution.
2. What target shape is guaranteed by the risk-plan schema? — Exactly three values, with `targets_are_scenarios` declaring their meaning.
3. What unit is `horizon_sessions` measured in? — Supported reference-session counts 1, 5 or 21, not elapsed calendar days.
4. Can a sizing request include an account ID? — Extra fields are forbidden; forecast ID, example capital and risk percentage are the allowed inputs.
5. What must a forecast ID look like before lookup? — A 32-character lowercase hexadecimal identifier; a valid shape does not prove the record exists.
6. Which numeric requests must the sizing boundary reject? — Nonfinite or non-strict numbers, nonpositive capital/risk, excessive capital and risk above 5%.
7. How should an unavailable P/E be rendered? — Nullable value plus reason; `None` is not zero.
8. Does a statement's period end establish its publication time? — No; the schema separates `period_end` and `publication_time_verified`, which defaults to false.
9. How can news items be present without a verified cause? — Timestamped items and `cause_verified` are different fields.
10. Why retain both requested and observed dates? — `requested_as_of` can differ from nullable `price_as_of`; older data should not acquire a new date in the UI.

## `data.py`

[Daily-bar contract](../backend/src/alphasentry/data.py) · [Validation cases](../backend/tests/test_data.py)

1. What identifies a single bar? — Exchange-qualified symbol plus date-only session, with duplicates rejected.
2. Why not strip the exchange from all ticker strings? — Identical suffixes on different exchanges need not identify the same instrument.
3. What happens to unexpected input columns? — The validator requires exactly the declared daily-bar columns; it does not silently select arbitrary input.
4. Is truncating every timestamp to midnight equivalent to validation? — No. Format, timezone, validity and normalization are checked rather than repaired silently.
5. Which prices must the high–low interval enclose? — Open and close as well as a consistent high and low.
6. Is zero volume a malformed number? — Zero is accepted; missing, nonfinite or negative volume is not.
7. When can a zero price survive structural checks? — Only for explicitly permitted symbols; downstream contract eligibility is still required.
8. What if the same panel arrives in a different row order? — A copied canonical frame is stably sorted by session and symbol.
9. What manifest fields would a digest alone omit? — Mode, named source, licence notes, adjustment and universe policy, aware retrieval time and coverage dates.
10. What does a successful SHA-256 comparison leave unresolved? — It identifies the bytes, not their accuracy, adjustment policy or redistribution rights.

## `data_check.py`

[Local preflight](../backend/src/alphasentry/data_check.py) · [CLI cases](../backend/tests/test_data_check.py)

1. Why pass catalog, bars and manifest paths explicitly? — Inspect one selected local bundle, not unrelated ambient configuration.
2. Why reject an offset-free preflight clock? — It cannot reliably establish today's IST date.
3. Which rows enter closed-history counts? — Only sessions strictly before today in IST; nonfinal rows are counted separately.
4. Is the manifest hash recalculated over just the closed rows? — It describes the validated input bytes, including rows excluded from the closed subset.
5. Why report bar, instrument and session counts separately? — Many symbols can share a date and one symbol can span many dates; none is a substitute for another.
6. What does a zero-volume contract row demonstrate? — Presence in a bundle, not an executable entry.
7. What is required for `operator_verified` calendar status? — Named source, explicit verified flag and a validated session list.
8. Why might a valid calendar still yield no `next_session`? — It need not contain a date after the last closed observation.
9. How does the CLI distinguish a bad file from no closed observations? — Invalid/unreadable inputs exit 2; valid inputs needing closed history exit 1; usable closed inputs exit 0.
10. Which claims does successful preflight deliberately withhold? — Training sufficiency, forward evidence and independent rights/calendar certification; the command makes no model or state writes.

## `evaluation.py`

[Splits and metrics](../backend/src/alphasentry/evaluation.py) · [Fold tests](../backend/tests/test_evaluation.py) · [Primary result](assets/evaluation/evaluation-summary.json)

1. Why split unique sessions rather than shuffled panel rows? — All symbols on each date must share a partition; temporal ordering alone within one symbol is insufficient.
2. Where are the two purge gaps? — Between training and validation and between validation and test. Identify which adjacent outcome could otherwise cross each boundary.
3. Why can a one-session purge be defensible here yet wrong for a month-long label? — Match the gap to the label's last observation; longer-horizon Prediction explicitly checks label ends.
4. What changes from fold to fold? — Training starts at the same beginning and expands by a test-window length; later test sessions were never fitted in that fold.
5. How are ties resolved when selecting the top symbol? — Sort by score descending then symbol ascending using a stable sort, separately by session.
6. What if the chosen symbol has an unknown outcome? — It stays chosen; session precision becomes unavailable, not the result for the known runner-up.
7. Why might PR-AUC be absent when Brier score exists? — One observed target class does not support this PR-AUC report; Brier can still score existing probabilities.
8. Where does probability exactly equal to one land in a reliability table? — The last fixed bin; empty bins are not reported as zero event rates.
9. What does 0.00pp tell us about the paired confidence interval? — Only the observed difference is zero. No paired interval or minimum detectable effect was estimated; seed percentiles are not that interval.
10. How can the same precision conceal different choices? — Selections can differ yet have the same hit rate; compare session picks, overlap/turnover and probability diagnostics.

## `experiments.py`

[Experiment orchestration](../backend/src/alphasentry/experiments.py) · [Artifact and leakage checks](../backend/tests/test_experiments.py)

1. What makes the experiment identifier repeatable? — Canonicalized configuration plus dataset SHA-256; changing a cost or the input digest changes the identity.
2. Can a valid experiment ID certify a probability as historical? — No. Identity binds configuration and bytes, not verified data mode or permission.
3. Why left-join labels to feature candidates before selecting? — A missing future label must not remove a candidate from the signal-day ranking.
4. What happens to rows still in feature warmup? — Required features must be available; distinguish feature availability on signal day from future fill availability.
5. Why record partition rows for each fold? — They show dates and row counts in train, validation, test and purged partitions; a single metric hides boundary mistakes.
6. What if training contains only one class? — No fitted logistic model for that fold; retain the unavailable fold status rather than manufacture a prediction.
7. What if validation, but not training, has only one class? — Keep raw probabilities and report calibration unavailable; never calibrate on held-out outcomes.
8. Why exclude outcome columns when finding analogs? — Similarity uses numeric features of strictly earlier rows; the target's outcome cannot select its neighbors.
9. When one chosen position is unfilled, how is its allocation handled? — Leave that allocation in cash; do not resize surviving positions after seeing which entries exist.
10. What would be lost by saving only the headline precision? — Predictions, dated folds, model/configuration identity, data hashes, status and diagnostics are needed to reconstruct or challenge it.

## `features.py`

[Causal formulas and labels](../backend/src/alphasentry/features.py) · [Hand-derived cases](../backend/tests/test_features.py)

1. At what point in a session are these features available? — After the close; today's close and volume cannot justify a fill at today's open.
2. Why group before shifting a close? — The previous row in a panel might be a different symbol; each return compares the same instrument.
3. Is a five-session return a sum of five raw prices? — It is current close divided by the close five observations back, minus one.
4. Why shift volume before taking its 20-session mean? — Today's volume is the numerator and must not inflate its comparison average.
5. What is reported when the prior volume mean is zero? — Missing ratio rather than infinity or a fake confirmation signal.
6. Which volatility convention is implemented? — Sample standard deviation of 20 log returns multiplied by the square root of 252, not a certified calendar count.
7. How does a gap enter true range? — Compare high minus low and the two distances from the prior close; average over 14 before dividing by close.
8. How can a flat candle have defined close location? — The explicit neutral convention is 0.5 when high equals low.
9. Why doesn't a suspension simply push the label to the next observed bar? — Match the exact next supplied calendar date and symbol; a missing match makes no label.
10. What counts as a positive training target? — Next-session open-to-close return strictly above zero after both sides' configured label cost; an exact zero is not positive.

## `intelligence_api.py`

[Descriptive routes](../backend/src/alphasentry/intelligence_api.py) · [Route contracts](../backend/tests/test_api_intelligence.py)

1. Which five reads belong to descriptive intelligence? — Market gainers, losers and summary; stock analysis and its why route. None refreshes a trained Prediction model.
2. Why 503 rather than a successful empty movers table during an outage? — No usable observation and a genuine empty market result mean different things; the client needs to distinguish them.
3. When should a bad identity be rejected? — Validate the NSE cash symbol and catalog eligibility before consuming upstream resources.
4. How is a caller limited across analysis and why reads? — Shared admission for the direct client host, five observations in a rolling minute; even cached analysis is not a bypass.
5. What bounds a movers request independently of throttling? — Query limit 1 through 50; out-of-bounds requests must not reach the service.
6. Why recalculate freshness on a cache hit? — Time, market state and calendar certainty change even when the cached measurements do not.
7. How can the API retain useful older data without presenting it as current? — Preserve last-good values and source timestamp, recompute staleness and disclose unavailable components.
8. What if the benchmark is unavailable but stock observations exist? — Nullable benchmark fields and stale/unavailable provenance, not a fabricated zero index or neutral regime.
9. Does a hard rejection still include a numerical target and stop? — No: projections and risk outputs are null rather than encouraging an unsupported interpretation.
10. Who closes injected provider resources? — Distinguish a service-owned graph from caller-owned injections; cleanup must still run after a shutdown error.

## `intelligence_contracts.py`

[Shared contracts](../backend/src/alphasentry/intelligence_contracts.py) · [Freshness cases](../backend/tests/test_api_intelligence.py)

1. Why can `NSE:ALPHA&CO` pass while a BSE identifier cannot? — A narrow NSE symbol grammar permits ampersand and hyphen, not every exchange or arbitrary string.
2. What prevents a valid-looking prefix followed by extra text? — Full-string match with an explicit end boundary and maximum symbol length.
3. Is an accepted symbol already a provider instrument key? — No. Syntax does not establish catalog eligibility or a verified provider mapping.
4. Why reject a naive timestamp instead of assigning IST to it? — Its source offset is unknown; assigning one could move the observation across a session boundary.
5. Is a future source stamp fresh because its age is negative? — No. `is_stale` treats future or absent stamps as stale.
6. Can a calendar marked uncertain produce a fresh label? — No, even if the timestamp was recent.
7. At exactly fifteen minutes in live state, what happens? — The rule is strictly greater than fifteen minutes, assuming other prerequisites hold.
8. How does freshness work outside the live session? — Compare with the last completed close; unknown states or an absent close cannot establish freshness.
9. Does the numerical comparator relax all conditions in the scorer? — `at_least` supplies tolerance for inclusive thresholds; strict state comparisons are a different rule.
10. Why use the same exact disclaimer on several routes? — A shared literal anchors output and schema; compare returned text rather than a paraphrase that changes the claim.

## `intelligence_history.py`

[Historical adapter and budgets](../backend/src/alphasentry/intelligence_history.py) · [Mock transport tests](../backend/tests/test_intelligence_history.py)

1. Which consumer requests adjusted daily history from this service? — Descriptive stock analysis; it is not the chart-only Upstox path or a frozen Prediction store.
2. Why inspect provider identity, currency and timezone alongside a table? — A well-formed series for the wrong security is still wrong data.
3. When is a multi-index frame safe to unwrap? — A single matching ticker in a supported layout, not an arbitrary first column from several tickers.
4. Why exclude today's IST row if OHLCV is populated? — Population is not proof the daily session is final.
5. How can a cached response be useful after failure? — Return its old acquisition identity and stale/error status; never use the retry time as an observation time.
6. Why protect auxiliary library transfers as well as the main history call? — A logical read can trigger several HTTP transfers; timeout, pacing and cooldown apply at the transport boundary.
7. What must survive recreating a service or restarting its process? — Shared throttling evidence and the remaining provider cooldown, not merely one instance's cache.
8. Why use a monotonic deadline after loading a UTC retry deadline? — Wall-clock jumps must not grant an early transfer after the remaining interval has been established.
9. What if budget state cannot be parsed or persisted? — Fail closed and decline transfers rather than silently resetting the budget.
10. Why does the skip set shrink with the optional intelligence dependencies installed? — Mocked installed-transport characterization then has its library classes available. Running more fixture cases does not certify a live provider or enable TA-Lib parity.

## `market_data.py`

[Legacy chart-history adapter](../backend/src/alphasentry/market_data.py) · [Recorded responses](../backend/tests/test_real_market.py)

1. Which cash identifiers can be mapped to a Yahoo ticker here? — Supported NSE cash syntax maps to a `.NS` identity; BSE cash is not inferred from the same text.
2. How are benchmarks different from stock mappings? — The adapter uses an explicit index lookup, not a general rule for inventing index tickers.
3. What must match before any prices are accepted? — Returned symbol, INR currency and Asia/Kolkata timezone.
4. Why can the last received candle be discarded after market close? — All of today's IST rows are excluded conservatively, even with a full set of prices.
5. How do missing values differ from internally impossible prices? — Incomplete rows are counted and dropped; invalid ranges or nonfinite OHLCV reject the response.
6. Does the adapter mix adjusted close into unadjusted OHLC? — No. The response describes provider OHLC and explicitly withholds adjustment certification.
7. When can cached raw bytes be reused? — Same IST day, nonnegative age below six hours; retain the original retrieval timestamp.
8. What makes a cached response identifiable after decoding? — The digest covers the raw provider bytes; it is not a digest of a rendered chart.
9. Why not use this legacy adapter's throttling test as a runbook? — Its fixture covers a bounded legacy retry. It grants no permission to call Yahoo, retry a restricted endpoint, or bypass a 429.
10. Does a readable cache license the data for this evidence pack? — No. Local research caching, provider permission and redistribution are separate questions; use synthetic fixtures here.

## `market_movers.py`

[Movers service](../backend/src/alphasentry/market_movers.py) · [Service fixtures](../backend/tests/test_market_movers.py)

1. Why not construct the NSE client at app import? — Construction can itself perform I/O; the lazy owner validates inputs and reserves the attempt first.
2. How do gainers and losers avoid consuming two independent universes? — Both views rank a shared bounded universe snapshot.
3. What prevents simultaneous cache misses from launching a burst? — Refresh locking and a serialized provider read; returned data must not let one caller mutate the cache.
4. Which requests are refused by the shared reader? — Only named supported read methods are allowed; it is not arbitrary method dispatch or an order API.
5. How is a bad stock row distinguished from an aggregate index row? — Inspect separate diagnostics and exclusions; neither belongs in the ranked stock list.
6. Why can't a boolean be treated as the numerical quote 1? — `_number` rejects booleans and nonfinite numbers before ranking.
7. What happens to future or invalid update timestamps? — They are not replaced by cache-write time to make the snapshot appear current.
8. When is a clock-based market state uncertain? — A local trading-hour estimate is not provider-confirmed status; weekends and known holidays also matter.
9. What limits repeated refreshes while the market is closed? — Closed-session attempt tracking differs from the live refresh budget, including an empty/failed first attempt.
10. Why must private intelligence state sit outside the repository? — Client state and downloads are not redistributable inputs; path checks include resolved targets.

## `models.py`

[Baseline estimator](../backend/src/alphasentry/models.py) · [Training-only tests](../backend/tests/test_models.py)

1. Which three transformations are fitted together? — Median imputation, standardization and logistic classification form one scikit-learn pipeline.
2. Where must imputation medians come from? — Supplied training rows only; a test-set median would leak future distribution information.
3. Why retain empty feature columns during imputation? — Preserve the expected feature layout when a training column has no values.
4. Why is fitting the scaler on the full panel a leakage bug even without labels? — Its mean and variance would already depend on future feature rows.
5. Which training targets are accepted? — Nonmissing numeric binary values matching the sample length; logistic training needs both classes.
6. What does the caller still have to guarantee about alignment? — Matching lengths do not prove semantic row identity; evidence must preserve symbol/session alignment upstream.
7. Which settings make two equivalent fits easier to compare? — Fixed logistic random state and explicit maximum iterations, with the same inputs and software versions.
8. How is the constant prevalence baseline obtained? — Mean of binary training targets repeated for the requested count, never taken from held-out labels.
9. Is prevalence the baseline used for the 48% ranking comparison? — No. Constant prevalence is a probability baseline; prior return ranks symbols for precision@1.
10. Does a fitted classifier here include validation calibration? — No. Chronological validation and optional sigmoid calibration belong to the experiment orchestrator.

## `move_explainer.py`

[Timing-aware decomposition](../backend/src/alphasentry/move_explainer.py) · [Boundary tests](../backend/tests/test_move_explainer.py)

1. Which returns may be used to fit the betas for today's move? — Prior aligned sessions only; today's return is the observation being explained.
2. What do the 60-session window and 30-observation minimum each control? — One bounds lookback; the other decides whether enough aligned rows remain for a fit.
3. Can a missing benchmark session be bridged using an older close? — No: that changes the return interval and invalidates comparison with the stock move.
4. What if stock and market align but the sector series does not? — Distinguish a supported market-only fit from a missing sector contribution; do not invent a sector beta.
5. What do residual and standardized residual mean here? — The move left after modeled contributions, scaled by prior residual variation when estimable; not a causal probability.
6. Where does the external news window begin after a holiday? — At the prior actual trading close, 15:30 IST, not a guessed previous weekday.
7. Why exclude a headline published after 09:45 IST on the day explained? — It falls outside the eligible explanation window, however persuasive the headline looks in hindsight.
8. Can a date-only corporate action be treated as a timestamped filing? — No. Match materiality, identity and publication timing before assigning a source category.
9. How does failure of all evidence sources differ from successful empty searches? — A complete outage cannot be converted into a confident technical explanation; keep the limitation visible.
10. What does `source_type` establish about causation? — The category and eligibility of evidence, not proof that it caused the move; unexplained remains an admissible result.

## `options.py`

[Valuation and expiry bounds](../backend/src/alphasentry/options.py) · [Option tests](../backend/tests/test_options.py)

1. Which assumptions separate a Black–Scholes value here from a quote? — European exercise, no dividends, supplied volatility, time and rate; no executable bid/ask.
2. Why branch when time to expiry is zero? — Use intrinsic value and explicit expiry Greeks rather than divide by the square root of zero.
3. What does put–call parity check without querying an exchange? — Internal consistency between model call and put prices at shared inputs and discounted strike.
4. Are theta and vega returned in annual and unit-volatility terms? — Theta is per calendar day; vega is per one volatility percentage point.
5. How do side, lots and lot size affect expiry P/L? — Multiply signed number of units by intrinsic value minus the leg's captured premium.
6. Why reject a boolean lot size even though it compares equal to one? — Lots and lot size require positive integer counts, not flags.
7. Why can't mixed expiries be combined into this bounds calculation? — A single terminal underlying price and date cannot settle legs from different expiries; underlyings must match too.
8. Why inspect zero and strike prices rather than sample a dense grid? — Payoff is piecewise linear between its kinks; check endpoints and the final tail slope.
9. How do you find a breakeven between two strikes? — Interpolate the sign change on the linear segment; also check roots on the open-ended tail.
10. How should an unlimited short-call loss appear? — `maximum_loss=None` for the unbounded tail, not zero or the worst loss visible in the viewport.

## `prediction_service.py`

[Prediction orchestration](../backend/src/alphasentry/prediction_service.py) · [Horizon cases](../backend/tests/test_horizons.py) · [Promotion tests](../backend/tests/test_predictions.py)

1. What happens to duplicated symbols in an explicitly configured universe? — Normalize and deduplicate supported identifiers; the override accepts at most eight distinct symbols.
2. Why does a snapshot distinguish interrupted and running jobs? — Stale persisted metadata is not an active in-process refresh lock.
3. What must happen before scheduled learning can run? — Explicit opt-in plus scheduling/time/lock checks; record the attempted date before the work.
4. How do multiple horizons avoid a concurrent refresh burst? — Configured kinds and horizons are processed sequentially, retaining their separate identities.
5. When can an observation outside the supplied calendar be excluded? — Only flat zero-volume rows qualify under the reconciliation rule; traded data outside the reference is a mismatch.
6. What if the calendar advances without a terminal bar for a saved symbol? — Settle according to the observation watermark and missing-outcome policy; do not shift to a convenient later close.
7. Why not pool all model versions to reach the forward-count threshold? — Count distinct eligible opportunities for the same asset kind, horizon and cost; revisions or repeated models are not new independent outcomes.
8. What prior conditions gate promotion review? — Verified calendar, at least 100 eligible forward observations and no missing selected outcomes before comparing metrics.
9. Why isn't a positive mean return enough for review? — Compare Brier against prevalence, precision against prior return and require positive double-cost return. Missing metrics leave research-only status.
10. What action does `review_eligible` actually trigger? — It labels evidence for review; it neither promotes a model automatically nor initiates a trade.

## `predictions.py`

[Frozen forecasting and store](../backend/src/alphasentry/predictions.py) · [Prediction tests](../backend/tests/test_predictions.py) · [Horizon tests](../backend/tests/test_horizons.py)

1. Why does a multi-session forecast need both an entry and a target session? — Next-session open and the exact horizon's close define distinct observations; do not move either to a later available bar.
2. How are overlapping labels kept away from evaluation boundaries? — Purge according to label end at both fit boundaries, not merely one row for all horizons.
3. Why require an ordered, unique date-only reference calendar? — Otherwise next and fifth/21st session identities are ambiguous; every included bar must be represented.
4. How does an option expiring worthless differ from an impossible entry? — A valid positive entry can lose the premium at expiry; zero opening price or zero volume is unfilled.
5. Why distinguish futures notional returns from option premium returns? — Neither number is account growth; margin and leverage assumptions are not supplied.
6. Can a multi-session contract forecast extend beyond recorded expiry? — Expiry metadata constrains admissible targets; no invented roll into another contract.
7. Which two Prediction features go beyond the shared daily feature set? — Signed body fraction and breakout against the prior 20 highs; the breakout window excludes the current high.
8. What should happen when identical input tries to record the same forecast twice? — Idempotent storage preserves the original record instead of manufacturing another opportunity.
9. Why bind an observed entry before the final target has arrived? — A later calendar correction must not move an already fixed entry to a more favorable date.
10. Why store outcome evidence separately from the original forecast? — Settlement or corrected evidence can be revisited without changing what was issued, when, or under which model identity.

## `repository.py`

[Catalog and history repository](../backend/src/alphasentry/repository.py) · [Cache tests](../backend/tests/test_local_history_cache.py) · [Contract tests](../backend/tests/test_contract_data.py)

1. What distinguishes a catalog entry from price history? — Identity/metadata can be present while `historical_bars` returns unavailable; catalog size is not price coverage.
2. Why reject duplicate exchange-qualified catalog IDs? — Two records with the same routing key could bind a price or expiry to the wrong instrument.
3. Why can't just one explicit file path be combined with an ambient one? — Bars and manifest form one bundle; a partial override could silently join unrelated inputs.
4. Which inputs affect reuse of a validated local panel? — Catalog identity and bytes of bars and manifest; size and modification time alone miss same-size rewrites.
5. What race does reading one immutable input snapshot prevent? — Validation and cache identity must describe the same bytes despite an intervening edit or rollback.
6. What if the previously cached file disappears? — A cache hit must not bypass missing-file checks or make the bundle appear available.
7. What if prices hash correctly but the catalog changes? — Revalidate instrument routing and contract metadata before reuse.
8. How does an expired derivative bar differ from a cash history row? — Reject post-expiry contract rows; never replace the contract with an underlying-price series.
9. Can an arbitrary zero option price pass in any file? — Exact option history and settlement rules constrain zero-price allowances; cash prices are not relaxed globally.
10. Why can a reference index read be separate from a catalog instrument lookup? — It serves calendar/benchmark observation requirements; its presence is not evidence of history for every tradable symbol.

## `risk.py`

[Hypothetical risk](../backend/src/alphasentry/risk.py) · [Sizing and cutoff tests](../backend/tests/test_risk.py)

1. What time restriction is applied before building a plan? — Slice at the requested cutoff; later candles cannot change that plan.
2. Why might a valid-looking price series yield no plan? — A single instrument, sufficient history, positive prices and a finite positive risk distance are required.
3. Is ATR here the same as every indicator called ATR elsewhere? — This plan uses the 14-session mean true range, not Wilder smoothing; the method string discloses it.
4. How does the horizon change stop distance? — Multiply ATR by 1.5, 2 or 3 for 1, 5 or 21 sessions respectively.
5. What do the three targets represent? — Reference entry plus one, two and three risk units; scenarios, not price forecasts or hit rates.
6. Why exclude the current candle when measuring prior support and resistance? — The previous 20 bars supply the range against which the current observation is compared.
7. How is the hypothetical cash risk budget computed? — Example capital times risk percent divided by 100, not the broker's available funds.
8. Why can estimated quantity be smaller than risk budget divided by stop distance? — Reserve declared costs and cap integer shares by both modeled unit risk and affordability.
9. Why decline derivative sizing even if a lot size is known? — Real margin or contract risk policy is missing; cash-share affordability is not a substitute.
10. Can a stop establish a maximum realized loss? — A gap can skip the reference stop; distinguish modeled loss and a guaranteed fill.

## `stock_context.py`

[Descriptive context](../backend/src/alphasentry/stock_context.py) · [Source and cache tests](../backend/tests/test_stock_context.py)

1. Why keep requested cutoff, price date and statement retrieval time separate? — They identify different events; retrieval today does not imply knowledge on the signal date.
2. What makes revenue from two records unsafe to combine in a ratio? — Different reporting periods or currencies; reject the mismatch instead of converting implicitly.
3. When is zero debt meaningful rather than missing? — A validated numeric zero is data; missing or malformed fields must not be coerced into zero.
4. Why might P/E and market capitalization be unavailable despite fundamentals? — Currency and share basis can be unverified, so valuation cannot be inferred from one statement.
5. Why are retrieved fundamentals not automatically historical model inputs? — Period-end or retrieval date does not certify when the statement was published.
6. Which headlines must be excluded for a cutoff-constrained read? — Future or after-cutoff items, duplicate entries and irrelevant price-prediction/profile templates.
7. Why classify news by headline instead of publisher? — A publisher's name is not evidence of what the particular article reports.
8. What must happen to unsafe links or XML entity declarations? — Reject disallowed/local destinations and unsafe XML rather than exposing them to readers or expanding entities.
9. Can an old success rescue a malformed new response as if it were current? — Validate before caching, evict invalid cache contents, and report unavailable rather than silently serving stale facts.
10. What does a dated headline prove about a price move? — At most contemporaneous context. A link or category is not causal verification.

## `technical.py`

[Technical analysis](../backend/src/alphasentry/technical.py) · [Indicator, projection and rejection fixtures](../backend/tests/test_technical.py)

1. How are unavailable warmup values represented in a chart series? — Preserve date alignment with null values and indicator notes, not zero-filled observations.
2. Why test more than the last RSI value? — Check the seed and later Wilder recurrences; a coincidental endpoint could hide incorrect smoothing.
3. Which standard deviation convention is used for Bollinger bands? — Population deviation, distinct from the sample convention in the research volatility feature.
4. Why can't the current incomplete week supply weekly pivots? — Use the prior completed observed week's levels, with eligibility evaluated as of the requested date.
5. What is counted when several candidate prices cluster? — Distinct methods determine confluence, not the number of nearly identical levels from one method.
6. Why might a high-scoring candidate still lack targets? — Hard rejection overrides other signals and nulls target, stop and risk/reward fields.
7. What does `Technical Score` measure? — A descriptive price/volume heuristic assembled from components, not calibrated investment probability.
8. What if the benchmark is too short to establish regime? — Return unavailable with context rather than assuming neutral or substituting the stock itself.
9. Why is one parity case skipped and the pattern list empty? — TA-Lib is intentionally disabled. An empty list does not certify that the market has no patterns or that library parity passed.
10. Does a masked Playwright screenshot verify these indicator values? — No. Pixel tests cover surrounding UI; numerical fixtures verify the math, and a separate chart test checks gaps in the plotted series.

## `upstox.py`

[Daily chart adapter](../backend/src/alphasentry/upstox.py) · [Synthetic HTTP tests](../backend/tests/test_upstox.py)

1. What operation is actually supported by this connector? — A fixed HTTPS V3 daily historical-candle GET. No account, balance, order or live-stream operations.
2. What links a chart symbol to a provider instrument? — An operator-supplied NSE cash mapping with trading symbol, ISIN, EQ type, segment and matching instrument key.
3. How are duplicate symbols or keys handled? — Reject an ambiguous configuration, not the first row or a guessed identity.
4. What happens with no token or HTTP client installed? — History is unavailable without sending a request. No credential is needed for the mock tests.
5. How does the adapter treat a future chart cutoff? — Retain requested `as_of` but bound real candle dates to completed sessions before today in IST.
6. Which candle errors invalidate a seemingly successful response? — Bad envelope, naive timestamp, duplicate or out-of-window dates, invalid OHLCV; HTTP 200 alone is insufficient.
7. What limits the cost of a stalled or oversized read? — A ten-second total transfer deadline and one MiB response bound, including the response body.
8. What keeps parallel chart refreshes from flooding the provider? — One transfer at once with start spacing; the adapter does not automatically retry.
9. What happens on HTTP 429? — Process-wide cooldown of at least five minutes respecting a longer valid Retry-After. Suppressed requests do not start transfers.
10. What remains unverified after a green mock run? — A real account's entitlement, live mapping and corporate-action adjustment. No market skill, redistribution permission or Prediction integration follows.

## `cash_inputs.py`

[Private reference inputs](../backend/src/alphasentry/cash_inputs.py) · [Synthetic contracts](../backend/tests/test_cash_workspace.py)

1. What makes a master row eligible? — Both NSE_EQ segment and EQ instrument type, not a matching ticker suffix alone.
2. Why keep the ISIN and instrument key together? — Reject inconsistent or ambiguous mappings before any price request.
3. What if an updated master is malformed? — Validate the whole candidate before atomically replacing the prior catalog.
4. Does import time certify membership on a past date? — No. Import timestamp and source-byte digest describe the installed master only.
5. How are compressed and expanded inputs bounded? — Separate limits prevent oversized downloads or gzip expansion from consuming unbounded memory.
6. Can the full NSE master stand in for Nifty 500 membership? — No. The local close snapshot needs a separate dated membership source.
7. Can two recent closes be called consecutive market sessions? — Only when they match adjacent dates in the supplied reference calendar.
8. What happens to an unusable mover observation? — It is excluded from coverage, never assigned a zero return to complete the list.
9. How are equal percentage moves ordered? — Sort by exact qualified instrument identity after the primary change sort.
10. Which archived publication times are eligible? — Check exact symbol and session, an aware timestamp and the prior close through 09:45 IST window; no claim of causation.

## `cash_workspace.py`

[Selected-stock workspace](../backend/src/alphasentry/cash_workspace.py) · [Operator setup](upstox-cash-research.md)

1. Why can the chart work while legacy Stock Analysis is unavailable? — Chart-only mode has no injected intelligence-history provider. The opt-in research profile has a separate daily-study route.
2. Does status fetch candles to prove the token works? — No. Report configured/mapped separately from the result of a prior read.
3. What date should the Sunday study display? — The actual last returned completed session; no assumption that the preceding Friday traded.
4. How are identical concurrent reads handled? — One in-flight transfer per identity, cutoff and window; normalized successful bars have a short bounded in-memory reuse period.
5. What can be shown without verified adjustments? — Provider-reported OHLCV and descriptive indicators, not the canonical adjusted projections.
6. Why bind adjusted evidence to the bundle digest? — Evidence for one set of bytes cannot certify a different revision.
7. Can a partial indicator window yield a backfilled value? — Null warmups and explicit indicator notes preserve the missing observations.
8. Does market decomposition explain a headline? — It estimates prior-session statistical relationships, not publication timing or causal proof.
9. What prevents selected research from settling forecasts for another stock? — Isolated state keyed by source basis, qualified identity and instrument key; only selected history enters the calculation.
10. Does opening Prediction start training? — Only an explicit single-stock refresh does. Reading saved records does not enable a scheduler or provider fallback.


## `cash_capture.py`

1. What does preview read? — Only local dated membership, policy and reference sessions; it makes no quote call.
2. What makes a confirmation stale? — Changing the requested dates, policy, roster, or eligible key list changes the preview digest.
3. What limits one batch? — At most one hundred installed and dated keys, all on the fixed OHLC endpoint.
4. What limits one capture? — At most five serial batches, through the shared transport pacing and cooldown.
5. Does the latest provider quote certify a final close? — No. The local evidence must identify the final close by session and instrument.
6. Can a Monday price supply Thursday's missing close? — No. Both legs must have their own correct timestamps.
7. Why retain instrument keys with historical prices? — A reused symbol alone cannot identify the historical security.
8. What happens when a batch fails? — Stop; no per-stock fallback or automatic retry.
9. What protects a better saved ranking? — Partial coverage cannot replace a ranking containing names absent from the new result.
10. Where do observations go? — Versioned normalized records go to the permitted private cash home, never the repository.

## `cash_review.py`

1. Does opening a review issue a forecast? — No; the reader opens an existing SQLite journal read-only.
2. What if there is no journal? — Return no forecast without creating a directory, database or schema.
3. How is an instrument matched? — Match qualified symbol, provider profile, key, source basis and basis identity.
4. Which horizon is reviewed? — One reference session from entry open to target close with the frozen cash costs.
5. Why not score the top gainer's percentage? — That is a prior-close to close move and can have the opposite sign.
6. What prevents revisions inflating coverage? — Count no more than one frozen issuance per eligible target opportunity.
7. Which outcome revision applies? — Select the latest known at review time before determining its eligibility.
8. What if a newer revision says missing? — Do not revive an older observed outcome to earn forward credit.
9. Why verify the opening timestamp? — Entry must follow issuance; exceptional session hours cannot be inferred from an ordinary weekday.
10. What does the coverage number prove? — Only how many matching journal opportunities have eligible outcomes; not overall accuracy or improved skill.
