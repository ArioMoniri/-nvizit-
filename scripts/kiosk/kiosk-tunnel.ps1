<#
.SYNOPSIS
  Fallback for a Windows kiosk that cannot reach the pod's booth port on the hospital network.
.DESCRIPTION
  Keeps an SSH local forward to the booth up with the built-in OpenSSH client (ssh.exe), reconnecting
  with backoff, and optionally opens https://localhost:8443 in Chrome kiosk mode. The kit certificate
  names localhost. See docs/handoff/kiosk-access.md for the restricted key and for autostart.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File kiosk-tunnel.ps1 -SshHost kiosk@<pod> -Open
#>
param(
  [Parameter(Mandatory = $true)][string]$SshHost,
  [string]$Key = "$env:USERPROFILE\.ssh\onvizit_kiosk",
  [int]$SshPort = 22,
  [switch]$Admin,   # also forward the admin panel (127.0.0.1:8444): only on the owner's or IT device
  [switch]$Open,
  [int]$MaxTries = 0
)
$ErrorActionPreference = 'Stop'
$ssh = if ($env:KIOSK_SSH) { $env:KIOSK_SSH } else { "$env:SystemRoot\System32\OpenSSH\ssh.exe" }
$sshArgs = @('-N', '-i', $Key, '-p', "$SshPort",
  '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes',
  '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3', '-o', 'ConnectTimeout=10',
  '-L', '127.0.0.1:8443:127.0.0.1:8443')
if ($Admin) { $sshArgs += @('-L', '127.0.0.1:8444:127.0.0.1:8444') }

function Open-Booth {
  # In the background, a moment after ssh has bound the local port; Chrome retries by itself.
  $url = 'https://localhost:8443'
  $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $chrome) { Write-Warning "kiosk-tunnel: Chrome not found; open $url yourself"; return }
  Start-Job -ArgumentList $chrome, $url -ScriptBlock {
    param($c, $u)
    Start-Sleep -Seconds 3
    Start-Process -FilePath $c -ArgumentList @('--kiosk', '--autoplay-policy=no-user-gesture-required', $u)
  } | Out-Null
}

$tries = 0; $wait = 1; $opened = $false
while ($true) {
  $tries++
  $started = Get-Date
  if ($Open -and -not $opened) {
    Open-Booth
    $opened = $true
  }
  & $ssh @sshArgs $SshHost
  $status = $LASTEXITCODE
  if (((Get-Date) - $started).TotalSeconds -ge 60) { $wait = 1 }   # it was up for a while
  Write-Warning "kiosk-tunnel: connection ended (exit $status, attempt $tries); retrying in ${wait}s"
  if ($MaxTries -gt 0 -and $tries -ge $MaxTries) { Write-Warning "kiosk-tunnel: giving up"; exit 1 }
  Start-Sleep -Seconds $wait
  $wait = [Math]::Min($wait * 2, 60)
}
