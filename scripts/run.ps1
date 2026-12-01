param([string]$StateDir = (Join-Path $env:TEMP "alphasentry-demo"), [ValidateRange(1024,65535)][int]$ApiPort=8000, [ValidateRange(1024,65535)][int]$WebPort=4175)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$occupied = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in $WebPort,$ApiPort }
if ($occupied) { throw "Demo requires free loopback ports $WebPort and $ApiPort. Stop existing listeners first." }
Push-Location $root
try { python -m scripts.start_demo --state-dir $StateDir --api-port $ApiPort --web-port $WebPort } finally { Pop-Location }
exit $LASTEXITCODE
