# Experiment report

**Real evaluation: blocked.** Updated 2026-11-02. No permitted historical OHLCV, real dataset ID, saved real model, real out-of-sample score or return series exists. The empty default research state is intentional.

## Software evidence, not predictive evidence

After the final review fix pass, 81 Python tests passed in both the shared and a clean isolated environment. `test_experiments.py` verifies deterministic experiment IDs, manifest data/model/split hash fields, artifact persistence and prior-only analog handling. Its generated two-symbol panel spans 42 consecutive dates from 2024-01-01; it is designed to exercise code, not emulate an exchange.

That fixture uses logistic regression, top-k 1, 6 train / 3 validation / 3 test sessions and one purge session at boundaries. Costs are 10 bps per side; paper execution adds 5 bps slippage per side (30 bps round trip). These tiny test settings are not a recommended trading model. Placeholder dataset digests verify serialization, not actual dataset provenance.

Synthetic/browser fixture values such as PR-AUC 0.410, precision 52% and drawdown −12% are **test constants**, not measured market results. Do not put them on a resume, presentation headline or product marketing surface.

## Artifact contract

`run_experiment(bars, manifest, config, sessions=verified_sessions)` returns metrics, test predictions and chronological fold rows. `save_experiment(result, directory)` writes an immutable experiment directory containing:

- `manifest.json`: explicit data mode, dataset/source/policies, configuration, verified sessions, library versions, feature/label definitions, model records and data/model/split hashes. The supplied calendar participates in the experiment ID.
- `metrics.json`: availability/status, baselines, calibration, costs, drawdown and limitations.
- `predictions.csv`: saved out-of-sample probabilities/outcomes/fold identities.
- `folds.csv`: partition/session membership.

Current experiment API returns manifest and metrics; it does not return exact fold boundary rows. UI presents the recorded protocol/status and explicitly labels missing boundaries. No artifact implies a live forecast.

## Reproduce current evidence

```sh
python -m pytest backend/tests -q
npm run verify --prefix frontend
npm run test:e2e --prefix frontend
```

Browser research fixtures exercise available/unavailable evidence, explicit derivative routing, source identity and density modes. Unit tests alone cannot establish deployment safety, a trading edge or generalization.

## Required first real experiment

Record approved data source/licence, exact coverage, point-in-time universe, adjustments, verified exchange calendar and file hash. Freeze candidate features, baselines, fold/holdout protocol, costs and calibration before evaluation. Report all failed/unavailable folds, aggregate and per-fold diagnostics, cost sensitivity and uncertainty. Preserve the first unsuccessful result rather than tuning against the same holdout until it looks good.
