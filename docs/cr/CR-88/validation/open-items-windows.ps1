<#
.SYNOPSIS
  CR-88 open-items check, Windows side (run by the Windows owner in PowerShell). DRAFT, UNRUN, not linted
  (no PowerShell was available where it was written).

.DESCRIPTION
  Read-only by default. It prints names, counts, and yes or no only: no distribution name, folder, user,
  address, key, or token.

  Items:
    OI-5  number of WSL distributions and of running ones (precondition P-7)
    OI-6  whether the Windows managed settings file exists (WF-13). The registry policy is NOT checked:
          its key is not verified in the design
    OI-7  key names in the owner's .wslconfig (WA-U1; the value only for networkingMode)
    OI-2/3  with -FreshImage: a temporary distribution is created from Microsoft's online list
          (wsl --install -d Debian), read (VERSION_ID, key names of /etc/wsl.conf, whether openssh-server
          is installed), and removed again. This repeats, on the real machine, the check that a fresh image ships
          `wsl.conf` with `[boot] systemd` only and no openssh-server (the approver stated both on 2026-11-30).

  -FreshImage creates and then unregisters ONE temporary distribution. It refuses to run if the temporary
  name already exists, only ever unregisters that name, and supports -WhatIf. wsl --unregister deletes
  everything in that distribution, which is why the name must be new. wsl --install may need an
  administrator PowerShell (WF-27); the combination of --name, --location, and --no-launch is documented
  on separate pages and is not verified as a set: if it is refused, the script stops; if the install registered the temporary name before it failed, only that name is removed, never any other.

.PARAMETER FreshImage
  Run the fresh-image check.
.PARAMETER TempName
  Name of the temporary distribution. Must not exist.
.PARAMETER TempDir
  Folder for the temporary distribution's disk. Required with -FreshImage; must not exist or must be empty;
  the owner chooses it outside any backup or sync folder (P-2).
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$FreshImage,
    [string]$TempName = 'cr88-image-probe',
    [string]$TempDir = ''
)

Set-StrictMode -Version Latest
# Continue, not Stop: with Stop, Windows PowerShell 5.1 turns a native command's stderr text into a terminating error.
# Every failure that matters is thrown explicitly below.
$ErrorActionPreference = 'Continue'
$env:WSL_UTF8 = '1'

function Get-WslLines {
    param([string[]]$WslArgs)
    # wsl.exe may print UTF-16 on older builds; drop NULs and empty lines.
    $out = & wsl.exe @WslArgs 2>&1
    $lines = @($out | ForEach-Object { ([string]$_) -replace "`0", '' } | Where-Object { $_.Trim() -ne '' })
    return , $lines
}

function Get-Distros {
    param([switch]$RunningOnly)
    $a = @('--list', '--quiet')
    if ($RunningOnly) { $a = @('--list', '--running', '--quiet') }
    $lines = Get-WslLines -WslArgs $a
    # Messages such as "no installed distributions" are not names: names have no spaces.
    return @($lines | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^[A-Za-z0-9._-]+$' })
}

Write-Output 'CR-88 open items, Windows side (names, counts, yes/no only)'

# ---- version line only (P-1)
$ver = Get-WslLines -WslArgs @('--version')
if ($ver.Count -gt 0) { Write-Output ('ID: ' + $ver[0].Trim()) } else { Write-Output 'ID: wsl --version printed nothing' }

# ---- OI-5: distributions (P-7)
$all = Get-Distros
$running = Get-Distros -RunningOnly
Write-Output ('OI-5: distributions registered: ' + $all.Count)
Write-Output ('OI-5: distributions running: ' + $running.Count + ' (P-7: no second lab distribution; no other distribution with interop on)')

# ---- OI-6: managed settings file (WF-13)
$managed = 'C:\Program Files\ClaudeCode\managed-settings.json'
if (Test-Path -LiteralPath $managed) {
    Write-Output 'OI-6: Windows managed settings file present: yes (then wslInheritsWindowsSettings matters: the approver names the setting that allows WSL sessions, WD-13)'
} else {
    Write-Output 'OI-6: Windows managed settings file present: no (the registry policy was not checked)'
}

# ---- OI-7: .wslconfig key names
$cfg = Join-Path $env:USERPROFILE '.wslconfig'
if (Test-Path -LiteralPath $cfg) {
    Write-Output 'OI-7: .wslconfig key names (values not printed, except networkingMode):'
    foreach ($line in Get-Content -LiteralPath $cfg) {
        if ($line -match '^\s*\[(?<s>[^\]]+)\]') { Write-Output ('  [' + $Matches['s'] + ']'); continue }
        if ($line -match '^\s*(?<k>[A-Za-z][A-Za-z0-9._-]*)\s*=\s*(?<v>.*)$') {
            if ($Matches['k'] -ieq 'networkingMode') {
                Write-Output ('    networkingMode = ' + $Matches['v'].Trim())
            } else {
                Write-Output ('    ' + $Matches['k'])
            }
        }
    }
} else {
    Write-Output 'OI-7: no .wslconfig in the user folder'
}

if (-not $FreshImage) {
    Write-Output 'OI-2/3: not run (use -FreshImage -TempDir <new folder> to test a fresh Microsoft image)'
    return
}

# ---- fresh image check
if ([string]::IsNullOrWhiteSpace($TempDir)) { throw 'OI-2/3: -TempDir is required with -FreshImage' }
if ($TempName -notmatch '^[A-Za-z0-9-]+$') { throw 'OI-2/3: -TempName may hold letters, digits, and dashes only' }
if ($all -contains $TempName) { throw 'OI-2/3: the temporary name already exists; refusing, nothing was changed' }
if ((Test-Path -LiteralPath $TempDir) -and (@(Get-ChildItem -LiteralPath $TempDir -Force).Count -gt 0)) {
    throw 'OI-2/3: -TempDir exists and is not empty; refusing, nothing was changed'
}

if (-not $PSCmdlet.ShouldProcess('a temporary Debian distribution from the online list', 'install, read, and unregister')) {
    Write-Output 'OI-2/3: -WhatIf: would install, read, and unregister one temporary distribution; nothing was changed'
    return
}

# The temporary name did not exist (checked above), so whatever carries it after the attempt was created by this script.
$attempted = $false
try {
    $attempted = $true
    & wsl.exe --install -d Debian --name $TempName --location $TempDir --no-launch
    if ($LASTEXITCODE -ne 0) { throw 'wsl --install was refused (see its message; try an administrator PowerShell, or do the check by hand with the procedure part 1.4)' }
    if (-not ((Get-Distros) -contains $TempName)) { throw 'the temporary distribution is not listed after the install' }
    Write-Output 'OI-2/3: temporary distribution installed from the online list: yes'

    # The script goes in on standard input, so no quoting problem; CRs removed, a trailing comment absorbs the last one.
    $probe = @'
. /etc/os-release
echo "VERSION_ID=$VERSION_ID"
if [ -r /etc/wsl.conf ]; then
  echo "wsl.conf key names:"
  awk '/^[ \t]*\[/ { gsub(/[ \t]/, ""); print "  " $0; next } /^[ \t]*[A-Za-z][A-Za-z0-9._-]*[ \t]*=/ { k = $0; sub(/[ \t]*=.*/, "", k); gsub(/^[ \t]+/, "", k); print "    " k }' /etc/wsl.conf
else
  echo "no /etc/wsl.conf"
fi
if dpkg-query -W -f='${Status}' openssh-server 2>/dev/null | grep -q 'install ok installed'; then
  echo "openssh-server installed: yes"
else
  echo "openssh-server installed: no"
fi
echo "openssh-client installed: $(dpkg-query -W -f='${Status}' openssh-client 2>/dev/null | grep -c 'install ok installed')"
# end
'@
    $probe = ($probe -replace "`r", '')
    $result = $probe | & wsl.exe -d $TempName -u root -- sh -s
    $result | ForEach-Object { Write-Output ('OI-2/3: ' + ([string]$_ -replace "`0", '')) }
}
finally {
    # After any outcome of the install, including a non-zero result: if the temporary name is listed, remove that name only.
    if ($attempted -and ((Get-Distros) -contains $TempName)) {
        # Only the temporary name that did not exist before is ever terminated and unregistered.
        & wsl.exe --terminate $TempName 2>&1 | Out-Null
        & wsl.exe --unregister $TempName 2>&1 | Out-Null
        if ((Get-Distros) -contains $TempName) {
            Write-Output ('OI-2/3: WARNING: the temporary distribution is still listed; remove it by hand with: wsl --unregister ' + $TempName + ' (this name only)')
        } else {
            Write-Output 'OI-2/3: temporary distribution unregistered: yes'
            if ((Test-Path -LiteralPath $TempDir) -and (@(Get-ChildItem -LiteralPath $TempDir -Force).Count -eq 0)) {
                Remove-Item -LiteralPath $TempDir -Force
            }
            Write-Output ('OI-2/3: files left in the temporary folder: ' + $(if (Test-Path -LiteralPath $TempDir) { @(Get-ChildItem -LiteralPath $TempDir -Force).Count } else { 0 }))
        }
    }
}
