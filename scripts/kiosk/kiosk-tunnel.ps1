<#
.SYNOPSIS
  The Windows kiosk's way to the booth, with no certificate.
.DESCRIPTION
  Keeps an SSH local forward from this computer's 127.0.0.1:8080 to the pod's 127.0.0.1:8080 (the
  booth's plain-HTTP loopback listener) up with the built-in OpenSSH client (ssh.exe), reconnecting with
  backoff, and opens http://localhost:8080 in Chrome or Edge kiosk mode. Browsers treat http://localhost
  as a secure context, so the microphone works; SSH encrypts the way to the pod. setup-kiosk.ps1 installs
  this script, its key and its autostart. See docs/handoff/kiosk-access.md.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File kiosk-tunnel.ps1 -SshHost root@<pod> -Open
#>
param(
  [Parameter(Mandatory = $true)][string]$SshHost,
  [string]$Key = "$env:USERPROFILE\.ssh\onvizit_kiosk",
  [int]$SshPort = 22,
  [int]$Port = 8080,        # the booth's loopback port on the pod
  [int]$LocalPort = 0,      # the port on this computer (0: the same as -Port)
  [switch]$Open,
  [string]$BrowserProfile = "$env:LOCALAPPDATA\Onvizit\kiosk\browser",
  [int]$MaxTries = 0
)
$ErrorActionPreference = 'Stop'
if ($LocalPort -eq 0) { $LocalPort = $Port }
$url = "http://localhost:$LocalPort"
$ssh = if ($env:KIOSK_SSH) { $env:KIOSK_SSH } else { "$env:SystemRoot\System32\OpenSSH\ssh.exe" }
# accept-new: the pod's host key is learnt at the first connection (into a file of the kiosk's own) and
# checked at every later one; a changed key stops the tunnel.
$sshArgs = @('-N', '-i', $Key, '-p', "$SshPort",
  '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes',
  '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3', '-o', 'ConnectTimeout=10',
  '-o', 'StrictHostKeyChecking=accept-new', '-o', 'UserKnownHostsFile=~/.ssh/onvizit_known_hosts',
  '-L', "127.0.0.1:${LocalPort}:127.0.0.1:${Port}")
# --use-fake-ui-for-media-stream answers the microphone prompt: this profile only ever opens the booth.
$browserArgs = @('--kiosk', '--no-first-run', '--no-default-browser-check',
  '--autoplay-policy=no-user-gesture-required', '--use-fake-ui-for-media-stream',
  '--disable-session-crashed-bubble', '--disable-features=Translate', "--user-data-dir=$BrowserProfile", $url)

function Find-Browser {
  @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") |
    Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}

function Test-Tunnel {
  $client = New-Object System.Net.Sockets.TcpClient
  try { $client.Connect('127.0.0.1', $LocalPort); return $true } catch { return $false } finally { $client.Close() }
}

$browser = Find-Browser
if ($Open -and -not $browser) { Write-Warning "kiosk-tunnel: no Chrome or Edge found; open $url yourself" }
if ($Open -and $browser -and (Test-Tunnel)) {
  # Another copy (the autostart) keeps the tunnel: the desktop shortcut only shows the booth.
  Start-Process -FilePath $browser -ArgumentList $browserArgs
  exit 0
}
if ($Open -and $browser) {
  # The browser opens once the forward answers, not before: no error page on the kiosk.
  Start-Job -ArgumentList $browser, $browserArgs, $LocalPort -ScriptBlock {
    param($b, $a, $p)
    while ($true) {
      $c = New-Object System.Net.Sockets.TcpClient
      try { $c.Connect('127.0.0.1', $p); break } catch { Start-Sleep -Seconds 2 } finally { $c.Close() }
    }
    Start-Process -FilePath $b -ArgumentList $a
  } | Out-Null
}

$tries = 0; $wait = 1
while ($true) {
  $tries++
  $started = Get-Date
  & $ssh @sshArgs $SshHost
  $status = $LASTEXITCODE
  if (((Get-Date) - $started).TotalSeconds -ge 60) { $wait = 1 }   # it was up for a while
  Write-Warning "kiosk-tunnel: connection ended (exit $status, attempt $tries); retrying in ${wait}s"
  if ($MaxTries -gt 0 -and $tries -ge $MaxTries) { Write-Warning "kiosk-tunnel: giving up"; exit 1 }
  Start-Sleep -Seconds $wait
  $wait = [Math]::Min($wait * 2, 60)
}
