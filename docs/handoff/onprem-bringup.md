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
On macOS, `sha256sum` may be missing: use `brew install coreutils`, or replace `sha256sum` with `shasum -a 256` in move-kit.sh.

## 2. Copy the kit to the server
```sh
scp "$SSD/onvizit/kit/"onvizit-kit-*.tar* <user>@<server>:/var/tmp/
```

## 3. On the server: look first, change nothing
Collect these and post the summary (counts, versions, yes/no), never raw addresses:
```sh
cat /etc/os-release | head -3; uname -m; nproc; free -h; df -h / /data /var/tmp
ls -la /data                         # what is already there
id; sudo -n true && echo sudo-ok
command -v systemctl docker podman psql 2>/dev/null
ss -ltn | awk 'NR>1{print $4}' | sed 's/.*://' | sort -n | uniq | tr '\n' ' '   # ports in use (post only whether 443/8443/5432 are taken)
curl -s -m 3 https://github.com >/dev/null && echo internet-yes || echo internet-no
```
Also check, without posting addresses or model names, whether the local text model, STT and TTS endpoints answer. Post OK, error or timeout for each.

## 4. Install under /data
```sh
sudo mkdir -p /data/onvizit/kit && sudo mv /var/tmp/onvizit-kit-*.tar* /data/onvizit/kit/
cd /data/onvizit/kit && sha256sum -c onvizit-kit-*.tar.sha256 && sudo tar -xf onvizit-kit-*.tar
cd onvizit-kit-*/ && sudo sh install.sh --prefix /data/onvizit 2>&1 | tee /data/onvizit/kit/install.log
sudo /data/onvizit/bin/onvizitctl admin create-first --username <alias>
```
- The installer brings its own PostgreSQL 16, voices and videos, and needs no internet.
- It prints the health result and the access links, which are also in `/data/onvizit/var/access-links.txt`. Don't post the links.
- **After any container restart:** `/data/onvizit/bin/onvizitctl boot`.
- **Upgrade with a newer kit:** `sudo sh install.sh --upgrade --prefix /data/onvizit`.

## 5. Check and report
- Open the admin panel and the booth from a hospital computer.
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
