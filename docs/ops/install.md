# Installing Önvizit on the hospital's server

One file moves the whole product onto one Linux x86-64 machine that already has PostgreSQL. The machine
needs no internet, no Docker, no Node and no Python of its own. Everything that differs per hospital
(speech, appointment and model services and their keys, voice and video provider keys, ICD tables,
department forms) is entered later in the admin panel, not here.

## The move in five commands

On a computer that can reach the server (`<server>` is its address, `<v>` the version):

```sh
# 1. copy the bundle and its checksum
scp onvizit-<v>-linux-x86_64.run onvizit-<v>-linux-x86_64.run.sha256 <operator>@<server>:/var/tmp/
```

On the server:

```sh
# 2. check the copy
cd /var/tmp && sha256sum -c onvizit-<v>-linux-x86_64.run.sha256
# 3. install: answers two questions (database, first admin) and prints the two links
sudo sh onvizit-<v>-linux-x86_64.run
```

In a browser:

4. **Sign in.** Open the *Yönetim paneli* link the installer printed. Use the work alias and the one-time
   password the installer showed once; the panel then asks for a new password and shows a QR code for an
   authenticator app.
5. **Upload the department forms.** In the admin panel, add each department's examination form. The panel
   parses it into a field map and makes the department's voice and video clips. Then open *Ayarlar* and
   enter the speech-to-text, text-to-speech, appointment and model addresses and keys, and the ElevenLabs
   and Higgsfield keys, as they become available.

Until step 5 is complete the pod runs in the *commissioning* phase: `onvizitctl health` reports each
service that is not entered yet as `not configured` (or `stand_in`) and still exits 0.

### What the installer asks

| Question | Answer |
| --- | --- |
| PostgreSQL: existing database or create one | `1` when a database and login were made for Önvizit; `2` to create both with an administrator login (its password is used once and not stored) |
| Host, port, names, password | typed at the prompt; passwords are not echoed and never written to the log |
| Create the first admin account now? | `y`, then a work alias such as `yonetici-1` (never a person's name). The one-time password is shown on the terminal only |

Nothing else is asked. Ports are picked (booth 8443, admin 8444, or the next free ones), a self-signed
certificate is made for every address of the machine, and keys and internal tokens are generated on the
machine and never printed.

### Without questions

```sh
sudo sh onvizit-<v>-linux-x86_64.run --non-interactive \
  --db-admin-dsn postgresql://postgres@127.0.0.1:5432/postgres --db-admin-password-file /root/pg-admin.txt
# or, for a database and login that exist already:
sudo sh onvizit-<v>-linux-x86_64.run --non-interactive \
  --db-dsn postgresql://onvizit@127.0.0.1:5432/onvizit --db-password-file /root/onvizit-db.txt
```

A password is never an argument: it is read from a file (or a prompt). Without a terminal the installer
does not create the first admin; it prints the command instead:

```sh
sudo onvizitctl admin create-first --username yonetici-1
```

Other options: `--prefix` (default `/opt/onvizit`), `--service-user` (default `onvizit`, created when
missing), `--service-manager auto|systemd|none`, `--scheme https|http`, `--public-host`, `--booth-port`,
`--admin-port`, `--tls-cert FILE --tls-key FILE` (the hospital's certificate), `--verify-key`,
`--health-timeout`. `sh onvizit-<v>-linux-x86_64.run --help` lists them all.
The chosen service manager is written to `deployment.service_manager` in `etc/onvizit.toml`; later runs
with `auto` keep it, and `onvizitctl status | stop | restart` ask systemd only when it says `systemd`.

## What happens, in order

1. **Bundle check.** Every file against `SHA256SUMS`; the signature too when `--verify-key` is given.
2. **Preflight.** Nothing is changed yet; a refusal ends the run with exit code 10.
   - CPU architecture (x86-64) and the C library: glibc is read on the machine (`getconf`) and compared
     with the newest baseline any bundled compiled part needs (`MIN_GLIBC` in `BUNDLE.env`; 2.28 for the
     current wheels). musl is refused.
   - memory (refused under 2 GB, a note under 8 GB), free disk for the prefix (three times the bundle).
   - root, systemd, the two preferred ports, PostgreSQL answering on the given address.
   - GPU and MIG instances through `nvidia-smi` when present: reported only.
3. **Release.** The bundle is copied to `/opt/onvizit/<v>/` and its Python environment is built there from
   the bundled wheels (offline, every wheel hash-pinned). Then `onvizitctl preflight` of that release checks
   the machine's C library against the wheels now installed (the same check `onvizitctl health` reports as
   `libc`); a refusal is exit code 10. `/opt/onvizit/current` points at it.
4. **Bootstrap file** `/opt/onvizit/etc/onvizit.toml`, written once; later runs keep it.
5. **Database.** The login and database are created (option 2) or the given login is checked: it must
   reach its database, PostgreSQL must be version 13 or newer (16 is the tested one), and the login must be
   able to create tables. A refused login stops the run before anything stays behind.
6. **Keys and tokens** in `etc/keys/` and `etc/secrets.env` (owner-only), made once.
7. **Ports** (`onvizitctl ports assign`) and the **certificate** (`etc/tls/`, self-signed for every
   interface address, valid 825 days; never replaced once there).
8. **Migrations.** Our login creates every table and therefore owns them; this is checked afterwards.
9. **Knowledge check** (`onvizitctl verify`): signed packs, clip files, prompt index.
10. **Services.** systemd units (`onvizit.target`) where systemd runs, otherwise the built-in supervisor
    (`onvizitctl run`, started in the background; add `@reboot /opt/onvizit/bin/onvizitctl run` to the
    service account's crontab to start it after a reboot).
11. **Health**, then the **access links** (also in `/opt/onvizit/var/access-links.txt`) and the **first
    admin** step.

Running the installer again with the same bundle changes nothing: the release is checked against its
checksums, the database login is checked, keys, ports and the certificate are kept, and the services are
not restarted.

## Layout

| Path | Content |
| --- | --- |
| `/opt/onvizit/<v>/` | one release: `runtime/` (Python), `venv/`, `web/`, `knowledge/`, `media/`, `installer/`, `install.sh` |
| `/opt/onvizit/current`, `previous` | links to the running and the previous release |
| `/opt/onvizit/etc/` | `onvizit.toml`, `secrets.env`, `keys/`, `tls/` (owned by the service account, 0700) |
| `/opt/onvizit/var/` | recordings (`objects/`), `backups/`, `log/`, `run/`, `access-links.txt` |
| `/opt/onvizit/bin/onvizitctl` | the command for this machine (also linked as `/usr/local/bin/onvizitctl`) |

## Upgrade and rollback

```sh
sudo sh onvizit-<new>-linux-x86_64.run --upgrade
```

The new release is installed beside the running one and its knowledge is verified before anything stops.
When the new version brings database migrations, `pg_dump` writes `var/backups/pre-<new>.dump` first
(`--no-backup` skips it when a backup was taken another way). Then the services stop, the migrations run,
`current` switches atomically, and the services start. If they do not become ready, `current` switches
back. Releases older than the previous one are removed.

```sh
sudo /opt/onvizit/current/install.sh --rollback
```

switches back to the previous release. When the upgrade had migrated the database, the rollback refuses
and names the dump to restore first (`pg_restore --clean --dbname ... var/backups/pre-<new>.dump`),
because the older code expects the older schema.

## Uninstall

```sh
sudo /opt/onvizit/current/install.sh --uninstall                    # programs gone; etc/ and var/ stay
sudo /opt/onvizit/current/install.sh --uninstall --purge --purge    # also keys, secrets, recordings, backups
```

The database is never dropped by the installer; it prints the two SQL statements for a database
administrator. The service account is kept.

## Kiosk browser (Chrome)

Start the booth machines' Chrome in kiosk mode with autoplay allowed, so the assistant's voice and video
play without a tap:

```sh
google-chrome --kiosk --autoplay-policy=no-user-gesture-required \
  --user-data-dir=/var/lib/onvizit-kiosk https://<pod-ip>:<booth-port>
```

- **HTTPS (default).** The certificate is self-signed: trust it once on each kiosk. Copy
  `/opt/onvizit/etc/tls/server.crt` to the kiosk and import it into the system trust store (or Chrome's
  certificate settings) as a trusted authority. With the hospital's own certificate (`--tls-cert`,
  `--tls-key`) nothing is needed. The microphone works because the page is secure.
- **HTTP (`--scheme http`).** Browsers keep the microphone off on plain HTTP pages. Add
  `--unsafely-treat-insecure-origin-as-secure=http://<pod-ip>:<booth-port>` to the command line above; the
  installer prints the exact line. Without it the booth works by typing only.

## Models

The bundle carries no model weights. The model runs on the pod's own model server (an OpenAI-compatible
endpoint on the GPU, with its MIG instance assigned there); its weights stay in that server's own storage
and are loaded by it. Önvizit only calls its address, which is entered in the admin panel (*Ayarlar →
Model*). Until then the health report lists the model as `not configured`.

## Connecting the hospital's local services

Önvizit loads no model of its own on the pod: it calls the speech and model services the hospital already
runs, usually on loopback. Ask the hospital which address and port each service listens on; everything below
is entered in the admin panel (*Ayarlar*) and applies within 15 seconds, with no restart. `<port>` stands for
the service's own port.

1. **Model** (*Ayarlar → Model*): the OpenAI-style endpoint chosen for Önvizit, `http://127.0.0.1:<port>`, its
   API style and model name; its key, if any, under *Anahtarlar*.
2. **Speech to text** (*Ayarlar → Konuşmadan metne*): adapter `http`, address
   `http://127.0.0.1:<port>/transcribe`. Press *Bağlantıyı dene* under *Bağlantı testi*: it sends one second
   of silence, tries the common request shapes when the first is refused, and shows what the service took and
   where its answer keeps the text (for example `İstek: multipart (file), wav16k · Yanıt 200 application/json,
   metin: text`). *Bunu kullan* saves it. If the service wants something else, set it by hand: *İstek biçimi*
   (form, raw body or contract), *Dosya alanı adı*, *Ek alanlar* (JSON, e.g. `{"task": "transcribe"}`),
   *Gönderilen ses biçimi* (converted with ffmpeg), *Metin alanı yolu* (e.g. `result.text`,
   `segments[].text`).
3. **Text to speech** (*Ayarlar → Metinden konuşmaya*): adapter `http`, address
   `http://127.0.0.1:<port>/synthesize`. A service that takes `{"text": …}` needs *İstek gövdesi* =
   *Şablon* with *Gövde şablonu* `{"text": "{text}"}` (add a voice or speed field the service knows). Press
   *Bağlantıyı dene*: it says "Merhaba" and shows how the audio came back (audio file, base64, address or file
   path), its format and length. *Bunu kullan* saves the kind and the field. A service that answers with a file
   path needs *İzin verilen ses klasörü* set to the folder it writes in; nothing outside it is read. A second
   service may be entered as *İkinci seslendirme adresi*; it is used when the first fails, and tested with its
   own *Bağlantıyı dene*. Clips are kept as MP3: ffmpeg converts other formats (it is on the server already
   when `ffmpeg -version` answers).
4. **De-identification** (optional, *Ayarlar → Özellikler*): when the hospital runs one, set
   *Kimliksizleştirme adresi* and *Kimliksizleştirme hizmeti* (`JSON` or `Düz metin`), then test it. While it
   is on, a research text the service fails on is not kept.

Keys for any of them go under *Anahtarlar*; *Anahtar başlığı* says which header carries one. The
*Bağlantılar* page then shows each service's calls, latency and errors (`stt`, `tts`, `tts_secondary`,
`deid`). Use only services the hospital assigned to Önvizit; never point Önvizit at a service set aside for
something else.

## What the bundle holds

| Part | Notes |
| --- | --- |
| `wheels/` | every Python package of the four services and `onvizitctl`, with all dependencies, as manylinux wheels (glibc 2.28 or older baselines), pinned by SHA-256 in `wheels/requirements.txt` |
| `runtime/` | CPython 3.12 from python-build-standalone (relocatable; licence in `runtime/NOTICE` and `lib/python3.12/LICENSE.txt`). A bundle built with `--python-runtime none` has none and needs `python3.12` on the server (`--python`) |
| `web/patient`, `web/admin` | the two static exports, served by the gateways |
| `knowledge/` | signed packs, clip manifest, lexicons, ICD tables with their licence and source files, prompt index, eval datasets; `KNOWLEDGE.json` lists every file with its hash |
| `media/clips/` | the voice clips named in the clip manifest (empty in a `--no-clips` bundle, whose manifest is empty too) |
| `config/onvizit.example.toml`, `install.sh`, `installer/` | the installer and the bootstrap template |
| `BUNDLE.json`, `BUNDLE.env`, `SHA256SUMS` | version, minimum glibc, Python, schema head, clip count, knowledge hash; checksums of every file |

Never in a bundle: secrets, keys, certificates, hospital data, model weights, the raw examination form.
The build fails when its forbidden-content scan finds any of them.

## Building a bundle (build machine, with network)

```sh
uv sync --all-packages && pnpm install --frozen-lockfile
python3 scripts/bundle/collect_clips.py export --clips "$CLIP_STORE" \
  --manifest content/clips/manifest.json --out /path/to/clip-export      # docs/RUNBOOK-onprem.md
scripts/bundle/build_bundle.sh --clips /path/to/clip-export --videos /path/to/lipsync
```

`--videos DIR` adds the lip-synced line videos (`<text sha>.mp4`, as the render wrote them): each one listed in
`assets/mascot/line_videos.json` is checked by size and sha256 and must match the voice clip it was synced to,
then lands in `media/mascot/lines/` with the booth's `index.json`; the gateway serves that folder at
`/media/mascot`. Videos the panel renders later on the pod live in the same folder. Without `--videos` the
stage plays its generic speaking loop. `--no-clips` makes a bundle without voice clips (the booth then speaks through the text-to-speech
service). `--glibc-ceiling 2.17` limits the wheels to an older C library when the server needs it; the build
fails if a dependency has no such wheel. `--with-stubs` adds the stand-in servers for commissioning drills.

**Signature (optional).** `--sign-cmd CMD` runs `CMD SHA256SUMS` in the bundle folder and expects it to
write `SHA256SUMS.sig`, for example a script that runs
`openssl dgst -sha256 -sign <private key> -out SHA256SUMS.sig SHA256SUMS` on a signing machine. On the
server, `--verify-key <public key>` makes the installer refuse a bundle whose signature does not verify.

## Acceptance (go-live check)

```sh
sudo onvizitctl acceptance --identities /root/acceptance-ids.json
```

One pass/fail table: every health check, both panels and the admin sign-in, one scripted interview per entry
of the file through the booth (T.C. → appointment → consent → complaint → every question → story approved →
done; use one identity per department, three for go-live), and the admin panel's checks of each written row
(form JSON against its field map, page, red, story, ICD block, revision history). The file stays outside the
bundle: `{"kardiyoloji": {"tc": "<11 digits>"}, ...}`, people the appointment service (or its stand-in while
commissioning) has an appointment for today. Numbers are never printed. Exit 0 only when every row passes.

## Troubleshooting

| Exit | Meaning | What to do |
| --- | --- | --- |
| 2 | an option is wrong or missing | the line names it; `--help` |
| 10 | preflight refused the machine | each `REFUSED` line says why; nothing was changed |
| 11 | the bundle does not match its checksums or signature | copy it again and re-check step 2 |
| 12 | database | login refused (wrong password), not reachable, too old, lacking a right, or tables owned by another login |
| 13 | the services did not become ready | `onvizitctl health`, then the logs in `/opt/onvizit/var/log/` (and `journalctl -u 'onvizit-*'` under systemd) |

- A failed run prints the path of its full log. A successful one keeps it as `var/log/install-<time>.log`.
- `glibc X, but the bundle's compiled parts need glibc Y`: build the bundle with `--glibc-ceiling X`.
- `port N ... in use by another program`: leave out `--booth-port`/`--admin-port` and let the installer
  pick, or free the port.
- The links show an address the kiosks cannot reach: run again with `--public-host <address>`.
- `onvizitctl status`, `onvizitctl restart`, `onvizitctl health` work as root through the wrapper; they run
  as the service account.
