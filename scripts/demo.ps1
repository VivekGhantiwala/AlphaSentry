param([string]$StateDir = (Join-Path $env:TEMP "alphasentry-demo-e2e"), [ValidateRange(1024,65535)][int]$ApiPort=8000, [ValidateRange(1024,65535)][int]$WebPort=4175)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$occupied = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in $WebPort,$ApiPort }
if ($occupied) { throw "Demo tests require free loopback ports $WebPort and $ApiPort. Stop existing listeners first." }
$priorWebPort = $env:ALPHASENTRY_E2E_PORT
$started = $null
try {
    Push-Location $root
    try { $started = python -m scripts.start_demo --state-dir $StateDir --api-port $ApiPort --web-port $WebPort } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $match = [regex]::Match(($started -join "`n"), 'Demo API PID (\d+); web PID (\d+)')
    if (-not $match.Success) { throw "Demo launcher did not return process identifiers." }
    $apiId = [int]$match.Groups[1].Value
    $webId = [int]$match.Groups[2].Value
    $env:ALPHASENTRY_E2E_PORT = [string]$WebPort
    npm run demo:e2e --prefix "$root\frontend"
    exit $LASTEXITCODE
}
finally {
    $env:ALPHASENTRY_E2E_PORT = $priorWebPort
    foreach ($id in @($webId, $apiId)) {
        if ($id) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    }
}
