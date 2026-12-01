# Windows PowerShell, current-user DPAPI. Dot-sourcing defines functions only.
function Get-SignalRoomTokenFile {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or $env:LOCALAPPDATA -notmatch '^[A-Za-z]:[\\/]') {
        throw 'A local Windows application-data directory is required. Nothing was saved.'
    }
    $path = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'AlphaSentry\credentials\upstox-analytics.dpapi'))
    $repo = [IO.DirectoryInfo]::new((Split-Path -Parent $PSScriptRoot))
    if ($path.StartsWith($repo.FullName.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Refusing to store a credential inside the checkout.'
    }
    # Check parents first; never follow an existing junction or linked credential file.
    $drive = [IO.Path]::GetPathRoot($path)
    $part = $drive
    foreach ($segment in $path.Substring($drive.Length).Split('\')) {
        $part = Join-Path $part $segment
        try { $attributes = [IO.File]::GetAttributes($part) }
        catch [IO.DirectoryNotFoundException] { break }
        catch [IO.FileNotFoundException] { break }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing a linked credential location.' }
    }
    return $path
}

function Assert-SignalRoomToken([Security.SecureString]$Token) {
    if ($null -eq $Token -or $Token.Length -lt 1 -or $Token.Length -gt 4096 -or
        -not [regex]::IsMatch([Net.NetworkCredential]::new('', $Token).Password, '\A[A-Za-z0-9._~+/\-]+=*\z')) {
        throw 'Invalid token format. Enter only the Analytics Token, without spaces or a Bearer prefix.'
    }
}

function Read-SignalRoomToken {
    $path = Get-SignalRoomTokenFile
    if (-not [IO.File]::Exists($path)) { return }
    try {
        if ([IO.FileInfo]::new($path).Length -gt 65536) { throw 'Invalid record.' }
        $saved = ConvertTo-SecureString -String ([IO.File]::ReadAllText($path)) -ErrorAction Stop
        Assert-SignalRoomToken $saved
        return $saved
    } catch {
        throw 'Cannot unlock the saved Analytics Token. Use -ReplaceToken or -ForgetToken in this Windows account.'
    }
}

function Save-SignalRoomToken([Security.SecureString]$Token, [switch]$Replace) {
    Assert-SignalRoomToken $Token
    $path = Get-SignalRoomTokenFile
    if ([IO.File]::Exists($path) -and -not $Replace) { throw 'A saved token already exists. Use -ReplaceToken explicitly.' }
    $dir = [IO.Path]::GetDirectoryName($path)
    $tmp = Join-Path $dir ([guid]::NewGuid().ToString('N') + '.tmp')
    $created = $false
    try {
        # No -Key: Windows protects this ciphertext with the current user's DPAPI key.
        $cipher = ConvertFrom-SecureString -SecureString $Token -ErrorAction Stop
        [void][IO.Directory]::CreateDirectory($dir)
        $stream = [IO.File]::Open($tmp, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $created = $true
        try {
            $bytes = [Text.Encoding]::ASCII.GetBytes($cipher)
            $stream.Write($bytes, 0, $bytes.Length)
            $stream.Flush($true)
        } finally { $stream.Dispose() }
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl = [Security.AccessControl.FileSecurity]::new()
        $acl.SetAccessRuleProtection($true, $false)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', 'Allow'))
        Set-Acl -LiteralPath $tmp -AclObject $acl -ErrorAction Stop
        if ($Replace -and [IO.File]::Exists($path)) { [IO.File]::Replace($tmp, $path, [NullString]::Value) }
        else { [IO.File]::Move($tmp, $path) }
    } catch { throw 'Could not save the encrypted token. No previous token was removed.' }
    finally { if ($created -and [IO.File]::Exists($tmp)) { [IO.File]::Delete($tmp) } }
}

function Remove-SignalRoomToken {
    $path = Get-SignalRoomTokenFile
    if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) }
}

function Get-SignalRoomLaunchToken([Security.SecureString]$SessionToken) {
    $token = $SessionToken
    if ($null -eq $token) {
        $token = Read-SignalRoomToken
        if ($null -ne $token) { return $token }
        $token = Read-Host 'Paste your Upstox Analytics Token (hidden)' -AsSecureString
    }
    Assert-SignalRoomToken $token
    if (-not [IO.File]::Exists((Get-SignalRoomTokenFile))) {
        $answer = Read-Host 'Remember it encrypted for this Windows user on this PC? [y/N]'
        if ($answer -in 'y','yes') { Save-SignalRoomToken -Token $token; Write-Host 'Saved locally with Windows encryption.' }
    }
    return $token
}
