# Use the installed worktree environment; never install packages or browsers here.
[CmdletBinding()]
param([string]$Python)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not $Python) {
        $Python = Join-Path $root '.venv/Scripts/python.exe'
        if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { $Python = 'python' }
    }
    & $Python -m scripts.verify_evidence --powershell-version $PSVersionTable.PSVersion.ToString()
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
