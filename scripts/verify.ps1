param([string]$StateDir = (Join-Path $env:TEMP "alphasentry-demo-verify"))

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONPATH = "$root\backend\src"
$env:ALPHASENTRY_STATE_DIR = $StateDir
$env:ALPHASENTRY_MARKET_SOURCE = "files"
python -m pytest "$root\backend\tests" "$root\scripts\tests" -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm run verify --prefix "$root\frontend"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm run demo:build --prefix "$root\frontend"
exit $LASTEXITCODE
