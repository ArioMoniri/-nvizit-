<#
.SYNOPSIS
  One-time setup of a Windows kiosk for the booth, with no certificate and no administrator rights.
.DESCRIPTION
  1. Makes this kiosk's own SSH key (%USERPROFILE%\.ssh\onvizit_kiosk) unless it has one.
  2. Copies kiosk-tunnel.ps1 to %LOCALAPPDATA%\Onvizit\kiosk.
  3. Starts the tunnel and the booth at every login (a shortcut in the user's Startup folder).
  4. Puts an "Onvizit Kiosk" shortcut on the desktop.
  5. Prints the one line to add on the pod: onvizitctl kiosk add <name> --pubkey '<public key>'.
  Running it again changes nothing but the two shortcuts. See docs/handoff/kiosk-access.md.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File setup-kiosk.ps1 -SshHost root@<pod>
#>
param(
  [Parameter(Mandatory = $true)][string]$SshHost,   # the account `onvizitctl kiosk add` names, @ the pod's address
  [string]$Name = '',                               # this kiosk's name on the pod (default: the computer's name)
  [int]$SshPort = 22,
  [int]$Port = 8080,                                # the booth's loopback port on the pod
  [int]$LocalPort = 0,                              # the port on this computer (0: the same as -Port)
  [switch]$NoAutostart,
  [switch]$NoShortcut
)
$ErrorActionPreference = 'Stop'
if ($SshHost -notmatch '^[A-Za-z0-9._-]+@[A-Za-z0-9.:-]+$') { throw 'setup-kiosk: -SshHost ACCOUNT@POD is needed' }
if ($LocalPort -eq 0) { $LocalPort = $Port }
if (-not $Name) {
  $Name = ($env:COMPUTERNAME.ToLowerInvariant() -replace '[^a-z0-9-]', '-').Trim('-')
  if ($Name.Length -gt 32) { $Name = $Name.Substring(0, 32).Trim('-') }
  if (-not $Name) { $Name = 'kiosk' }
}
if ($Name -notmatch '^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$') { throw 'setup-kiosk: -Name: a-z, 0-9 and -, at most 32' }

$dir = Join-Path $env:LOCALAPPDATA 'Onvizit\kiosk'
$tunnel = Join-Path $dir 'kiosk-tunnel.ps1'
$sshDir = Join-Path $env:USERPROFILE '.ssh'
$key = Join-Path $sshDir 'onvizit_kiosk'
$keygen = if ($env:KIOSK_KEYGEN) { $env:KIOSK_KEYGEN } else { "$env:SystemRoot\System32\OpenSSH\ssh-keygen.exe" }

New-Item -ItemType Directory -Force -Path $dir | Out-Null
$source = Join-Path $PSScriptRoot 'kiosk-tunnel.ps1'
if ((Resolve-Path $source).Path -ne [IO.Path]::GetFullPath($tunnel)) { Copy-Item -Force $source $tunnel }

if (-not (Test-Path $key)) {
  New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
  # An empty passphrase: Windows PowerShell 5.1 drops a bare '' argument, PowerShell 7.3+ passes it.
  $empty = if ($PSVersionTable.PSVersion -ge [version]'7.3') { '' } else { '""' }
  & $keygen -q -t ed25519 -N $empty -C "onvizit-kiosk:$Name" -f $key
  if ($LASTEXITCODE -ne 0) { throw "setup-kiosk: ssh-keygen failed ($LASTEXITCODE); is the OpenSSH client installed?" }
}
if (-not (Test-Path "$key.pub")) { throw "setup-kiosk: $key.pub is missing; delete $key and run again" }
$public = (Get-Content -TotalCount 1 "$key.pub").Trim()

$arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$tunnel`" " +
  "-SshHost $SshHost -SshPort $SshPort -Port $Port -LocalPort $LocalPort -Open"
function New-Launcher([string]$Path) {
  $shell = New-Object -ComObject WScript.Shell
  $link = $shell.CreateShortcut($Path)
  $link.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
  $link.Arguments = $arguments
  $link.WorkingDirectory = $dir
  $link.WindowStyle = 7   # minimised
  $link.Description = "Onvizit booth through the SSH tunnel (http://localhost:$LocalPort)"
  $link.Save()
}

$autostart = 'none'; $shortcut = 'none'
if (-not $NoAutostart) {
  $autostart = Join-Path ([Environment]::GetFolderPath('Startup')) 'Onvizit Kiosk.lnk'
  New-Launcher $autostart
}
if (-not $NoShortcut) {
  $shortcut = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Onvizit Kiosk.lnk'
  New-Launcher $shortcut
}

$account = $SshHost.Split('@')[0]
Write-Output @"
Onvizit kiosk "$Name" is set up (no certificate needed).
  Key       : $key (stays on this computer)
  Autostart : $autostart
  Shortcut  : $shortcut

Last step: on the pod, logged in as $account (the account in -SshHost), add this kiosk's key:

  onvizitctl kiosk add $Name --pubkey '$public'

Then sign out and in again, or double-click "Onvizit Kiosk": the booth opens at http://localhost:$LocalPort.
"@
