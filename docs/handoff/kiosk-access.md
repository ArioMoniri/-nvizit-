# Kiosk access without the hospital IT

For the on-site team. The kiosks are on the hospital's internal network and reach the pod by its
address and port, so **direct access is the normal path**. The SSH tunnel (part 3) is only for a device
that cannot reach the booth port. Nothing here needs the hospital IT: no port mapping, no certificate
from them, no change on the kiosks' network. Never post the pod's address, keys or fingerprints in a PR.

`<pod-ip>` below is the address a kiosk uses to reach the pod, and `<prefix>` is the install prefix
(for example `/data/onvizit`).

## 1. Direct access by address and port

1. **Give the installer the address the kiosks type.** The booth then links to it, the certificate names
   it, and the admin panel's origin check accepts it:
   ```sh
   sh install.sh --upgrade --prefix <prefix> \
     --public-booth-url https://<pod-ip>:8443 --public-admin-url https://<pod-ip>:8444
   ```
   On a re-run of the same kit, leave out `--upgrade`. The panels listen on every interface by default.
   To listen on one address only, add `--bind <pod-ip>`. `onvizitctl access links` prints the links.
2. **The certificate.** The installer makes the kit's own certificate authority once (`etc/tls/ca.crt`;
   its key stays in `etc/tls/`) and issues the server certificate from it, for every address of the pod,
   the `--bind` address, the addresses in `--public-*-url`, `localhost` and `127.0.0.1`. Later, a new
   address only needs the installer run again: the server certificate is issued again by the same CA,
   and a kiosk that trusts the CA needs nothing new. A pod installed by an older kit had a self-signed
   certificate; the next installer run replaces it with a CA-issued one (trust the CA on each kiosk,
   not the old certificate). A certificate given with `--tls-cert` is never changed.
3. **Copy the CA to the kiosk.** On the pod, as root:
   ```sh
   /data/onvizit/bin/onvizitctl access ca > /var/tmp/onvizit-kit-ca.crt   # prints the SHA-256 fingerprint
   ```
   Copy the file to the kiosk (scp or a USB stick). It is a public certificate, not a key. After you
   import it, check that the fingerprint the kiosk shows is the one printed here.

### Trust the kit CA on a kiosk (once per device)
The microphone opens only on a trusted HTTPS page, so this step is required.
- **Windows** (PowerShell as administrator, for every user of the machine):
  `certutil -addstore -f Root C:\onvizit\onvizit-kit-ca.crt`
  Without administrator rights, for the kiosk user only: `certutil -user -addstore Root C:\onvizit\onvizit-kit-ca.crt`.
  Chrome and Edge use the Windows store.
- **macOS** (Terminal):
  `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain ~/Downloads/onvizit-kit-ca.crt`
  Or open the file in Keychain Access, add it to *System*, open it, and set *When using this certificate*
  to *Always Trust*.
- **ChromeOS:** open `chrome://certificate-manager`, then *Local certificates*, *Custom*, *Import*, and
  choose the file. On older versions: *Settings*, *Privacy and security*, *Security*, *Manage
  certificates*, *Authorities*, *Import*, and tick *Trust this certificate for identifying websites*.
  A managed Chromebook takes it from the Admin console (*Devices*, *Networks*, *Certificates*), with
  *Chromebook* and *Use this certificate as an HTTPS certificate authority* checked.
- **Linux (Chrome):** `certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n onvizit-kit-ca -i onvizit-kit-ca.crt`
  (package `libnss3-tools`).

Then open `https://<pod-ip>:8443`: the page must show no certificate warning.

### Chrome kiosk mode
```text
chrome --kiosk --autoplay-policy=no-user-gesture-required --no-first-run \
  --disable-session-crashed-bubble --disable-features=Translate \
  --user-data-dir=<a folder for the kiosk profile> https://<pod-ip>:8443
```
- Windows: `"C:\Program Files\Google\Chrome\Application\chrome.exe" --kiosk ...` in a shortcut in
  `shell:startup` (or the Task Scheduler entry in part 3, with the Chrome command).
- macOS: `open -na "Google Chrome" --args --kiosk ...`.
- ChromeOS: set the booth URL as a kiosk app or a managed guest session start page in the Admin console.
- `--autoplay-policy=no-user-gesture-required` lets the voice clips play without a tap. Leave out
  `--unsafely-treat-insecure-origin-as-secure`: it is only for the `http` scheme.
- **Microphone permission.** Allow it once in the same profile (a normal window with the same
  `--user-data-dir`), or set the Chrome policy `AudioCaptureAllowedUrls` to `https://<pod-ip>:8443`:
  Windows `reg add HKLM\SOFTWARE\Policies\Google\Chrome\AudioCaptureAllowedUrls /v 1 /t REG_SZ /d https://<pod-ip>:8443`,
  macOS `sudo defaults write /Library/Preferences/com.google.Chrome AudioCaptureAllowedUrls -array "https://<pod-ip>:8443"`,
  ChromeOS in the Admin console (*Audio input allowed URLs*).

## 2. Check from a kiosk
- `https://<pod-ip>:8443` opens with a padlock, the microphone test of the booth hears you, and
  `https://<pod-ip>:8444` (admin, only on the owner's or IT device) signs in.
- If the page warns about the certificate: the CA is not trusted on that device (repeat the trust step),
  or the address was not given to the installer (run it again with `--public-booth-url`).

## 3. Fallback: SSH tunnel for a device that cannot reach the port
Use it only when a device cannot open `https://<pod-ip>:8443` at all but can reach the pod's SSH port.
The scripts keep `ssh -N -L 127.0.0.1:8443:127.0.0.1:8443` up, reconnect on drop (`ServerAliveInterval`,
retries with backoff from 1 to 60 seconds) and can open the booth full screen at
`https://localhost:8443`. `localhost` is in the kit certificate, so a kiosk that trusts the CA gets a
secure page and the microphone.

### A restricted key per kiosk
On the kiosk (once): `ssh-keygen -t ed25519 -N "" -f ~/.ssh/onvizit_kiosk -C kiosk-3` (Windows:
`ssh-keygen -t ed25519 -N '""' -f $env:USERPROFILE\.ssh\onvizit_kiosk -C kiosk-3`). Put the public key in
the pod account's `~/.ssh/authorized_keys` on one line, with these options:
```text
restrict,port-forwarding,permitopen="127.0.0.1:8443",command="/bin/false" ssh-ed25519 AAAA... kiosk-3
```
- `restrict` turns off everything (shell, PTY, agent and X11 forwarding, user rc), and `port-forwarding`
  turns local forwards back on. `permitopen` allows the booth port only; `command="/bin/false"` makes a
  login with this key end at once. (`restrict` already includes `no-pty`.)
- On the owner's or IT device only, the admin port too:
  `restrict,port-forwarding,permitopen="127.0.0.1:8443",permitopen="127.0.0.1:8444",command="/bin/false" ...`
- One key per device, named in the comment. To take a device out, delete its line.
- The pod's sshd must allow TCP forwarding (`AllowTcpForwarding yes`, the default).

### Run it
- macOS or Linux: `scripts/kiosk/kiosk-tunnel.sh --host <account>@<pod-ip> --open`
  (`--key FILE`, `--ssh-port N`, `--admin` on the owner's device).
- Windows (built-in OpenSSH client): `powershell -ExecutionPolicy Bypass -File kiosk-tunnel.ps1 -SshHost <account>@<pod-ip> -Open`
  (`-Key`, `-SshPort`, `-Admin`).
- Accept the pod's host key once by hand (`ssh -i <key> <account>@<pod-ip>`; the login then ends at once):
  the scripts run with `BatchMode=yes` and never ask.

### Start it at login
- **macOS (launchd):** `~/Library/LaunchAgents/tr.onvizit.kiosk-tunnel.plist`, then
  `launchctl load ~/Library/LaunchAgents/tr.onvizit.kiosk-tunnel.plist`:
  ```xml
  <?xml version="1.0" encoding="UTF-8"?>
  <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
  <plist version="1.0"><dict>
    <key>Label</key><string>tr.onvizit.kiosk-tunnel</string>
    <key>ProgramArguments</key><array>
      <string>/bin/bash</string><string>/Users/kiosk/onvizit/kiosk-tunnel.sh</string>
      <string>--host</string><string>ACCOUNT@POD-IP</string><string>--open</string>
    </array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
  </dict></plist>
  ```
- **Windows (Task Scheduler):** in a command prompt of the kiosk user:
  ```text
  schtasks /Create /TN "Onvizit kiosk tunnel" /SC ONLOGON /RL LIMITED /TR "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\onvizit\kiosk-tunnel.ps1 -SshHost ACCOUNT@POD-IP -Open"
  ```
  In the task's settings, untick *Stop the task if it runs longer than*.
