[CmdletBinding(DefaultParameterSetName='Run')]
param(
    [Parameter(ParameterSetName='Run')][switch]$OneClick,
    [Parameter(ParameterSetName='Run')][switch]$DownloadMaster,
    [Parameter(ParameterSetName='Run')][string]$MasterFile,
    [Parameter(ParameterSetName='Run')][ValidateSet('provider_reported','adjusted_bundle')][string]$Basis='provider_reported',
    [Parameter(ParameterSetName='Run')][ValidateRange(1024,65535)][int]$Port=8000,
    [Parameter(ParameterSetName='Run')][switch]$NoBrowser,
    [Parameter(ParameterSetName='Replace',Mandatory=$true)][switch]$ReplaceToken,
    [Parameter(ParameterSetName='Forget',Mandatory=$true)][switch]$ForgetToken
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'windows_analytics_token.ps1')
if ($ForgetToken) {
    Remove-SignalRoomToken
    Write-Host 'Removed the saved copy, if present. Open shells and running servers are unchanged; this does not revoke it at Upstox.'
    exit 0
}
if ($ReplaceToken) {
    $newToken = Read-Host 'Enter the replacement Analytics Token to save for this Windows user (hidden)' -AsSecureString
    try { Save-SignalRoomToken -Token $newToken -Replace } finally { $newToken.Dispose() }
    Write-Host 'Saved replacement. Stop the old backend, then double-click Start-SignalRoom.cmd from Explorer or use a shell without an older token set.'
    exit 0
}
if ($DownloadMaster -and $MasterFile) { throw 'Choose -DownloadMaster or -MasterFile, not both.' }
# Never attach to or kill a server we did not start. The actual server bind is authoritative.
$probe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
try { $probe.ExclusiveAddressUse=$true; $probe.Start() }
catch { throw "Port $Port is occupied or unavailable. If your previous backend is running, stop it in its own window. No process was stopped." }
finally { $probe.Stop() }

if ($MasterFile) { $MasterFile = (Resolve-Path -LiteralPath $MasterFile).Path }
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { $python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source }
$tokenName='ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN'
$sessionToken=$null; $chosen=$null; $server=$null; $started=$false
$oldPythonPath=$env:PYTHONPATH
if ($env:ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN) { $sessionToken=ConvertTo-SecureString $env:ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN -AsPlainText -Force }
Push-Location $root
try {
    # Import/build children must not inherit a session token. Restore the caller on return.
    [Environment]::SetEnvironmentVariable($tokenName,$null,'Process')
    $env:PYTHONPATH=(Join-Path $root 'backend/src') + [IO.Path]::PathSeparator + $root
    if ($OneClick) {
        $dist = Join-Path $root 'frontend/dist'
        if (Test-Path -LiteralPath $dist) {
            if ([IO.File]::GetAttributes($dist) -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing to serve or build into a linked UI directory.' }
        }
        if (-not (Test-Path -LiteralPath (Join-Path $dist 'index.html') -PathType Leaf)) {
            if ((Test-Path -LiteralPath $dist) -and @(Get-ChildItem -LiteralPath $dist -Force).Count -gt 0) {
                throw 'Production UI is incomplete. Inspect frontend/dist before rebuilding; the launcher will not overwrite it.'
            }
            if (-not (Test-Path -LiteralPath (Join-Path $root 'frontend/node_modules/vite/bin/vite.js') -PathType Leaf)) {
                throw 'Frontend dependencies are not installed. Complete the documented first-time setup first.'
            }
            Write-Host 'Building the local production UI once from installed dependencies...'
            & npm.cmd --offline --prefix frontend run build
            if ($LASTEXITCODE -ne 0) { throw 'The offline frontend build failed. No server was started.' }
        }
        & $python -m scripts.serve_cash_ui --check-build
        if ($LASTEXITCODE -ne 0) { throw 'UI or backend setup incomplete. Check the installed environment and rebuild the frontend before starting.' }
        if (-not $DownloadMaster -and -not $MasterFile) {
            $catalog = & $python -c "from alphasentry.cash_inputs import private_home; print('present' if (private_home() / 'catalog.json').is_file() else 'missing')"
            if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the private instrument catalog. Check backend setup.' }
            if ($catalog -eq 'missing') {
                $answer=Read-Host 'No saved catalog. Download the public NSE instrument list once (not price history)? [y/N]'
                if ($answer -notin 'y','yes') { throw 'No download made. Import an approved local master with -MasterFile, then double-click again.' }
                $DownloadMaster=$true
            } elseif ($catalog -ne 'present') { throw 'Unexpected catalog status. No provider was contacted.' }
        }
    }
    if ($DownloadMaster) { & $python -m scripts.setup_cash --download; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
    if ($MasterFile) { & $python -m scripts.setup_cash --file $MasterFile; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
    if ($Basis -eq 'provider_reported') {
        if ($OneClick) { $chosen=Get-SignalRoomLaunchToken -SessionToken $sessionToken }
        elseif ($null -ne $sessionToken) { $chosen=$sessionToken; Assert-SignalRoomToken $chosen }
        else { throw 'Set the token in this session, or double-click Start-SignalRoom.cmd to use a hidden prompt or saved token.' }
    }
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName=$python; $info.WorkingDirectory=$root; $info.UseShellExecute=$false
    $info.Arguments=if ($OneClick) { "-m scripts.serve_cash_ui --port $Port" } else { "-m uvicorn alphasentry.api:app --app-dir backend/src --host 127.0.0.1 --port $Port" }
    if ($OneClick -and $NoBrowser) { $info.Arguments+=' --no-browser' }
    $info.EnvironmentVariables['ALPHASENTRY_MARKET_SOURCE']='upstox-research'
    $info.EnvironmentVariables['ALPHASENTRY_UPSTOX_BASIS']=$Basis
    $server=[Diagnostics.Process]::new(); $server.StartInfo=$info
    try {
        if ($null -ne $chosen) { $info.EnvironmentVariables[$tokenName]=[Net.NetworkCredential]::new('', $chosen).Password }
        $started=$server.Start()
    } finally { $info.EnvironmentVariables.Remove($tokenName) }
    if (-not $started) { throw 'Could not start the local server.' }
    while (-not $server.WaitForExit(300)) { }
    $code=$server.ExitCode
} finally {
    try {
        if ($started -and -not $server.HasExited) { $server.Kill(); $server.WaitForExit() }
        if ($null -ne $server) { $server.Dispose() }
    } finally {
        $env:PYTHONPATH=$oldPythonPath
        if ($null -ne $chosen -and -not [object]::ReferenceEquals($chosen,$sessionToken)) { $chosen.Dispose() }
        if ($null -ne $sessionToken) {
            try { [Environment]::SetEnvironmentVariable($tokenName,[Net.NetworkCredential]::new('', $sessionToken).Password,'Process') }
            finally { $sessionToken.Dispose() }
        }
        Pop-Location
    }
}
exit $code
