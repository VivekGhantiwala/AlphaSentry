param(
    [string]$StateDir = (Join-Path $env:TEMP "alphasentry-demo"),
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $SkipInstall) {
    python -m pip install -e "$root\backend[dev,report]"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npm ci --prefix "$root\frontend"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Push-Location $root
try { python -m scripts.generate_demo_fixture $StateDir } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Demo fixture ready: $StateDir"
