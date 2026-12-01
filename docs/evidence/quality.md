# Local quality checks

The `quality` job in [CI](../../.github/workflows/ci.yml) checks Python formatting and lint in `backend/src`, `backend/tests` and `scripts`; mypy checks the complete `alphasentry` package. Coverage is a statement count, not a count of profitable forecasts or a claim about the hosted workflow. The Python guide is 85% overall; the enforced floor is 70% for **each** package module, using unrounded counts. The frontend job reports V8 coverage of the runtime frontend source; 80% is a guide, not a pass threshold.

## Missing third-party types

The initial mypy run reported `import-untyped` for precisely the following imports. The [override](../../backend/pyproject.toml) permits missing upstream typing information only at those import boundaries. It does not suppress errors in any AlphaSentry module.

| Upstream module(s) | Why these imports have an override |
|---|---|
| `sklearn`, `sklearn.impute`, `sklearn.linear_model`, `sklearn.metrics`, `sklearn.pipeline`, `sklearn.preprocessing` | The pinned scikit-learn distribution supplies the model pipeline and evaluation functions but does not ship recognized typing metadata for these imports. |
| `nse` | The optional cash-market adapter imports this package. The installed distribution lacks stubs or a `py.typed` marker. |
| `yfinance`, `yfinance.exceptions` | The optional historical-data adapter imports the client and its exception types; neither import has recognized typing metadata. |
| `feedparser` | The timed-evidence parser has no recognized type declarations in the installed version. |

Pandas is **not** exempt. The pandas 2.3.3 stubs are pinned to the actual published version `2.3.3.260113`. No TA-Lib job is configured: enabling its compiled dependency is an owner decision.

## Reading blame across formatting

The [ignore file](../../.git-blame-ignore-revs) contains only the standalone Ruff formatting revision. `git blame --ignore-revs-file .git-blame-ignore-revs -- <file>` works without changing shared repository configuration. An operator who wants that behavior by default can set `blame.ignoreRevsFile` to `.git-blame-ignore-revs` in a checkout containing this file.

## Measurement 4 measurement

On the local Windows checkout, Python covered 3,918 of 4,219 statements (92.87%). All 24 modules met the floor; the lowest was `models.py`, 19/24 (79.17%). Frontend units covered 1,039/1,384 statements (75.07%), 950/1,413 branches (67.23%), 308/447 functions (68.90%) and 740/967 lines (76.52%). Statement coverage is below the frontend guide; no files were exempted to meet it. See the [measured totals and module denominators](quality.json).
