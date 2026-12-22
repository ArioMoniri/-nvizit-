# On-prem bring-up: runbook for the on-site session

Two Claude sessions work through this PR's comments:
- **Build session (cloud):** fixes and pushes code.
- **On-site session (the owner's Mac):** moves the kit to the hospital server, installs and checks it, and reports.

The on-site session posts every finding as a comment on this PR, using the report format below. The build session answers there with the fix and the new kit version.

## Rules for every comment
- Never post the server's address, hostname, ports, usernames, internal network or file paths other than `<data>/onvizit`, model names, keys, tokens, passwords, or any patient data.
- Redact log lines before posting: replace addresses with `<ip>`, hosts with `<host>`, and personal or medical text with `<redacted>`.
- Paste only the lines that matter (the error and about 10 lines around it), not whole logs.

## 1. On the Mac: download the kit to the external SSD
The server has no internet, so everything travels in one file. The Mac's internal disk is low, so use the SSD.
```sh
SSD=/Volumes/<your SSD>             # the external SSD
mkdir -p "$SSD/onvizit" && cd "$SSD/onvizit"
gh auth status                       # must be signed in to an account with access to the repository
gh api 'repos/ArioMoniri/-nvizit-/contents/scripts/ops/move-kit.sh?ref=main' \
  -H 'Accept: application/vnd.github.raw' > move-kit.sh
bash move-kit.sh --bundle --out "$SSD/onvizit/kit"
# leaves kit/onvizit-kit-<version>.tar and its .sha256 (about 150 MB)
```
move-kit.sh uses `shasum -a 256` where `sha256sum` is missing (macOS), and packs the kit without AppleDouble (`._*`) files or extended attributes, every file owned by root (uid and gid 0).

## 2. Copy the kit to the server
```sh
scp "$SSD/onvizit/kit/"onvizit-kit-*.tar* <user>@<server>:/var/tmp/
```

## 3. On the server: look first, change nothing
The server is a container: you log in as root and there may be no `sudo`. Run every command below as root and leave out `sudo`.
Collect these and post the summary (counts, versions, yes/no), never raw addresses:
```sh
cat /etc/os-release | head -3; uname -m; nproc; free -h; df -h / /data /var/tmp
ls -la /data                         # what is already there
id; command -v sudo || echo no-sudo
command -v systemctl docker podman psql crontab 2>/dev/null
ps -eo comm | grep -qx 'cron\|crond' && echo cron-daemon || echo no-cron-daemon
date -u                              # compare with the Mac's `date -u`; post only the difference
ss -ltn | awk 'NR>1{print $4}' | sed 's/.*://' | sort -n | uniq | tr '\n' ' '   # ports in use (post only whether 443/8443/5432 are taken)
curl -s -m 3 https://github.com >/dev/null && echo internet-yes || echo internet-no
```
Also check, without posting addresses or model names, whether the local text model, STT and TTS endpoints answer. Post OK, error or timeout for each.

## 4. Install under /data (as root)
```sh
mkdir -p /data/onvizit/kit && mv /var/tmp/onvizit-kit-*.tar* /data/onvizit/kit/
cd /data/onvizit/kit && sha256sum -c onvizit-kit-*.tar.sha256 && tar --no-same-owner -xf onvizit-kit-*.tar
cd onvizit-kit-*/ && sh install.sh --prefix /data/onvizit --boot-hook profile 2>&1 | tee /data/onvizit/kit/install.log
/data/onvizit/bin/onvizitctl admin create-first --username <alias>
```
- The installer brings its own PostgreSQL 16, voices and videos, and needs no internet.
- It prints the health result and the access links, which are also in `/data/onvizit/var/access-links.txt`. Don't post the links.
- **No cron daemon:** the installer installs no `@reboot` line then, and warns. `--boot-hook profile` writes `/etc/profile.d/onvizit-boot.sh` for `/data/onvizit`: the first root login after a container restart starts the pod. Without it, run `/data/onvizit/bin/onvizitctl boot` after each restart. An older `@reboot` line of the same prefix is removed.
- **Upgrade with a newer kit:** `sh install.sh --upgrade --prefix /data/onvizit`.

## 4a. Reaching the panels from the hospital network
Only the ports the platform maps into the container are reachable from outside, often the SSH port alone. The booth listens on 8443 and the admin panel on 8444 (the defaults) inside the container.
- **Testing:** an SSH tunnel from the Mac: `ssh -L 8443:127.0.0.1:8443 -L 8444:127.0.0.1:8444 <user>@<server>`, then open `https://127.0.0.1:8443` and `https://127.0.0.1:8444` on the Mac.
- **Real use:** the kiosks are on the hospital network and reach the pod by address and port. Give the
  installer that address, so the links, the certificate and the admin origin check use it:
  `sh install.sh --upgrade --prefix /data/onvizit --public-booth-url https://<pod-ip>:8443 --public-admin-url https://<pod-ip>:8444`
  (on a re-run of the same kit, run it without `--upgrade`; `--bind <pod-ip>` listens on that address only).
  Then trust the kit CA on each kiosk (`onvizitctl access ca`) and start Chrome in kiosk mode:
  [kiosk-access.md](kiosk-access.md). A device that cannot reach the port uses the SSH tunnel fallback
  described there (`scripts/kiosk/`). Don't post any address.

## 4b. Server clock behind (no NTP yet)
The admin sign-in codes allow 30 s either way. When the server's clock is minutes off, every code is refused. The admin panel shows a note on the sign-in page when the clocks differ by more than a minute. The API log says why a step failed, without the code, for example `totp_rejected step=login reason=no_match nearest_drift_steps=21`.
- The fix is NTP from the hospital time server: ask the platform team.
- Until then, as root: `/data/onvizit/bin/onvizitctl auth clock-offset --from-browser`. Open the printed link once on the Mac and type `yes` at the terminal to apply the measured offset. Or give the seconds yourself: `onvizitctl auth clock-offset 630`. Set it back with `onvizitctl auth clock-offset 0` once the clock is right. Health warns while an offset is set.
- If the first admin could not finish enrolment: `/data/onvizit/bin/onvizitctl admin reset --username <alias>` prints a new one-time password and starts the enrolment again.

## 5. Check and report
- Open the admin panel and the booth from a hospital computer (or through the SSH tunnel, step 4a).
- Set the model, STT and TTS endpoints in the admin panel (Settings), then press "Bağlantıyı dene" for each.
- Run one test visit with a made-up patient.

Report format (one comment per round):
```
Kit: onvizit-kit-<version>
Step: <1–5>  Result: OK / FAIL
Machine: <OS, arch, CPUs, RAM, free space on /data>  Internet: no
Endpoints: model OK|ERR  stt OK|ERR  tts OK|ERR  (latency ms)
Installer: <last 15 lines, redacted>
Issues:
1. <what you saw> | <command> | <redacted error>
Next: <what you will try / what you need>
```
