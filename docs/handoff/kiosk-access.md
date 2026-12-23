# Kiosk access without a certificate

For the on-site team. A kiosk reaches the booth through an SSH tunnel to the pod and opens
`http://localhost:8080`. Browsers treat `localhost` as a secure page, so the microphone works, and SSH
encrypts the way to the pod. **No certificate is installed or trusted anywhere, and the hospital IT changes
nothing**: the kiosks only need the pod's SSH port, which they already reach. Never post the pod's
address, keys or fingerprints in a PR.

Below, `<pod>` is the address the kiosks use to reach the pod's SSH port, and `<account>` is the account
you log in to the pod with over SSH (often `root`).

## Set up a kiosk (5 steps, once per kiosk)

1. **Copy the two kiosk files** from `scripts/kiosk/` to the kiosk (a USB stick is fine):
   Windows: `setup-kiosk.ps1` and `kiosk-tunnel.ps1`. macOS or Linux: `setup-kiosk.sh` and `kiosk-tunnel.sh`.
2. **Run the setup on the kiosk**, as the user the kiosk runs as (no administrator rights needed):
   - Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File setup-kiosk.ps1 -SshHost <account>@<pod>`
   - macOS or Linux (Terminal): `bash setup-kiosk.sh --host <account>@<pod>`

   Add `-SshPort N` / `--ssh-port N` when the pod's SSH port is not 22. The setup makes this kiosk's own
   key, starts the booth at every login, puts an "Önvizit Kiosk" shortcut on the desktop, and prints one line.
3. **Run that line on the pod**, logged in as `<account>`. It looks like this:
   ```sh
   onvizitctl kiosk add kiosk-3 --pubkey 'ssh-ed25519 AAAA... onvizit-kiosk:kiosk-3'
   ```
   It lets this kiosk's key open the booth's tunnel and nothing else (no shell, no other port, never the
   admin panel).
4. **Sign out and in again on the kiosk** (or double-click "Önvizit Kiosk"). The booth opens full screen
   at `http://localhost:8080`.
5. **Check:** the booth's microphone test hears you. `onvizitctl kiosk list` on the pod shows the kiosk.

To take a kiosk out: `onvizitctl kiosk remove kiosk-3` on the pod. Its tunnel stops at its next connection.

### What the setup does, and if something goes wrong
- The key is `~/.ssh/onvizit_kiosk` (Windows: `%USERPROFILE%\.ssh\onvizit_kiosk`). It never leaves the
  kiosk; only its public line goes to the pod. Running the setup again keeps the key.
- The tunnel (`kiosk-tunnel.sh` / `.ps1`) keeps `ssh -N -L 127.0.0.1:8080:127.0.0.1:8080` up, reconnects
  on a drop (backoff from 1 to 60 seconds) and opens Chrome, or Edge when there is no Chrome, in kiosk
  mode once the tunnel answers. The pod's host key is learnt at the first connection and checked every
  time after (`StrictHostKeyChecking=accept-new`); a changed host key stops the tunnel.
- The kiosk browser has its own profile and answers the microphone prompt by itself
  (`--use-fake-ui-for-media-stream`): this profile only ever opens the booth.
- Autostart: Windows, a shortcut in the user's Startup folder; macOS, a launch agent
  (`~/Library/LaunchAgents/tr.onvizit.kiosk-tunnel.plist`, log in `~/.onvizit-kiosk/tunnel.log`);
  Linux, `~/.config/autostart/onvizit-kiosk.desktop`.
- Port 8080 already taken on the kiosk: run the setup again with `-LocalPort 18080` / `--local-port 18080`.
- "Permission denied" in the tunnel log: step 3 was not done for this key, or it was done as another
  account than the one in `--host`.
- Windows says `ssh-keygen` is missing: turn on the optional feature *OpenSSH Client* (Settings, Apps,
  Optional features); Windows 10 (1809 or later) and 11 have it on by default.

### On the pod
- The booth answers plain HTTP on `127.0.0.1:8080` only (`access.booth_loopback_port`; 0 turns it off).
  It never listens on another address, and the admin panel is never on it. The booth's own port (8443)
  keeps working as before.
- `onvizitctl kiosk add` writes to `~/.ssh/authorized_keys` of the account running it (run as root, it is
  root's). Each kiosk gets one line:
  ```text
  restrict,port-forwarding,permitopen="127.0.0.1:8080",command="/bin/false" ssh-ed25519 AAAA... onvizit-kiosk:kiosk-3
  ```
  `restrict` turns off the shell, the terminal, agent and X11 forwarding; `port-forwarding` and
  `permitopen` allow the booth's tunnel only; `command="/bin/false"` ends any login at once. To write the
  line into another account's file yourself: `onvizitctl kiosk add kiosk-3 --pubkey '...' --print`.
- The pod's SSH server must allow TCP forwarding (`AllowTcpForwarding yes`, the default).
- Through the tunnel every kiosk arrives from the pod itself, so the booth tells kiosks apart by a label
  cookie the booth gives each kiosk browser (the per-kiosk lookup limits keep working).
- The access links can point at the tunnel: `sh install.sh --upgrade --prefix <prefix> --public-booth-url http://localhost:8080`.
  `onvizitctl access links` then shows the booth at `http://localhost:8080` with the microphone working.

## Fallback: a direct port, still without a certificate

Only if the hospital network ever opens the booth port to the kiosks. A plain-HTTP address that is not
`localhost` is not a secure page, so the browser is told to treat this one address as secure:

```text
chrome --kiosk --user-data-dir=C:\onvizit\kiosk-profile ^
  --unsafely-treat-insecure-origin-as-secure=http://<pod-ip>:<port> http://<pod-ip>:<port>
```

- The same flags work for Edge (`msedge.exe`). `--user-data-dir` is required: Chrome ignores the flag
  in the normal profile. Chrome may show a bar about an unsupported flag; it can be ignored.
- The pod must then serve plain HTTP on that port: `sh install.sh --upgrade --prefix <prefix> --scheme http`
  (the admin panel is plain HTTP as well then; use it on a trusted network only).
- Traffic on that port is not encrypted. The tunnel above is the better choice whenever SSH is reachable.

## Optional: HTTPS on the direct port with the kit's own certificate authority

Not needed for the tunnel. For a direct `https://<pod-ip>:8443` without browser flags, every kiosk has to
trust the kit CA once:

1. On the pod, as root: `onvizitctl access ca > /var/tmp/onvizit-kit-ca.crt` (it prints the SHA-256
   fingerprint). Give the installer the address the kiosks use, so the certificate names it:
   `sh install.sh --upgrade --prefix <prefix> --public-booth-url https://<pod-ip>:8443`.
2. Copy the file to the kiosk (a public certificate, not a key) and trust it:
   - Windows: `certutil -user -addstore Root onvizit-kit-ca.crt` (all users, as administrator:
     `certutil -addstore -f Root onvizit-kit-ca.crt`).
   - macOS: `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain onvizit-kit-ca.crt`.
   - ChromeOS: `chrome://certificate-manager`, *Local certificates*, *Custom*, *Import*.
   - Linux (Chrome): `certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n onvizit-kit-ca -i onvizit-kit-ca.crt`.
3. Check that the fingerprint the kiosk shows matches, then open `https://<pod-ip>:8443`: no warning.

A new pod address later only needs the installer run again; a kiosk that trusts the CA needs nothing new.
