param(
    [string]$StateDir = (Join-Path $env:TEMP "alphasentry-demo-capture")
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$assets = Join-Path $root "docs\assets\demo"
$frames = Join-Path $env:TEMP ("alphasentry-media-" + [guid]::NewGuid().ToString("N"))
$verification = Join-Path $root "build\media-verification.json"
$occupied = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 4175,8000 }
if ($occupied) { throw "Media capture requires free loopback ports 4175 and 8000." }
$started = $null
$apiId = $null
$webId = $null
try {
    Push-Location $root
    try { $started = python -m scripts.start_demo --state-dir $StateDir } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $match = [regex]::Match(($started -join "`n"), 'Demo API PID (\d+); web PID (\d+)')
    if (-not $match.Success) { throw "Demo launcher did not return process identifiers." }
    $apiId = [int]$match.Groups[1].Value
    $webId = [int]$match.Groups[2].Value

    Push-Location $root
    try { node scripts/capture_demo_media.mjs "http://127.0.0.1:4175/demo.html" $assets $frames } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    ffmpeg -y -framerate 5 -i "$frames\frame-%03d.png" -vf "fps=5,scale=960:-1:flags=lanczos,palettegen=max_colors=96:stats_mode=diff" -frames:v 1 -update 1 "$frames\palette.png"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    ffmpeg -y -framerate 5 -i "$frames\frame-%03d.png" -i "$frames\palette.png" -lavfi "fps=5,scale=960:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" -loop 0 "$assets\demo-walkthrough.gif"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Push-Location $root
    try { python -m scripts.verify_media $assets --sanitize --log $verification } finally { Pop-Location }
    exit $LASTEXITCODE
}
finally {
    foreach ($id in @($webId, $apiId)) {
        if ($id) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    }
    if (Test-Path $frames) { Remove-Item -Recurse -Force $frames -Confirm:$false }
}
