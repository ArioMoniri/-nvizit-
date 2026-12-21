# Installing Önvizit on the hospital's server

One file moves the whole product onto one Linux x86-64 machine. The machine needs no internet, no Docker,
no Node, no Python and no PostgreSQL of its own: the bundle carries PostgreSQL 16 for a server without one
(`--local-db`, see *Bundled database*), and uses the hospital's PostgreSQL where there is one. Everything that differs per hospital
(speech, appointment and model services and their keys, voice and video provider keys, ICD tables,
department forms) is entered later in the admin panel, not here.

## The move in five commands

The bundle is built by CI (`.github/workflows/bundle.yml`): download `onvizit-<v>-linux-x86_64.run` and its
`.sha256` from the GitHub Release of tag `v<v>`, or from the `bundle` workflow run of a main commit (artifact
`onvizit-<version>`, kept 90 days). Voices and videos come separately, as the media pack
`onvizit-media-<sha>.tar` and its `.sha256` (see *Voices and videos*).
The server itself needs no GitHub access: on a computer that has it (signed in with `gh`), the move kit
downloads both, checks them and copies them (RB-56):

```sh
scripts/ops/move-kit.sh --bundle --to <operator>@<server>   # ONE file: onvizit-kit-<v>.tar -> <server>:/var/tmp
scripts/ops/move-kit.sh --to <operator>@<server>            # the four files instead
scripts/ops/move-kit.sh --release v<v> --bundle --out kit   # a release; only download, check and pack
```

On the server, with the one-file kit (it needs no network; checked by installing it in a network namespace
with no outside network):

```sh
cd /var/tmp && sha256sum -c onvizit-kit-<v>.tar.sha256 && tar -xf onvizit-kit-<v>.tar
cd onvizit-kit-<v> && sudo sh install.sh               # checks every file, bundled PostgreSQL, voices, videos
sudo onvizitctl admin create-first --username <alias>  # first admin: prints a one-time password
# later kits: sudo sh install.sh --upgrade
```

Or by hand, on a computer that can reach the server (`<server>` is its address, `<v>` the version):

```sh
# 1. copy the bundle, the media pack and their checksums
scp onvizit-<v>-linux-x86_64.run* onvizit-media-<sha>.tar* <operator>@<server>:/var/tmp/
```

On the server:

```sh
# 2. check the copies
cd /var/tmp && sha256sum -c onvizit-<v>-linux-x86_64.run.sha256 onvizit-media-<sha>.tar.sha256
# 3. install with the bundled PostgreSQL and the media pack; asks for the first admin, prints the two links
sudo sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-<sha>.tar
```

In a browser:

4. **Sign in.** Open the *Yönetim paneli* link the installer printed. Use the work alias and the one-time
   password the installer showed once; the panel then asks for a new password and shows a QR code for an
   authenticator app.
5. **Addresses, forms, test patients.** In *Ayarlar*, enter each service's address and key (speech-to-text,
   text-to-speech, appointment service, model), press *Bağlantıyı dene*, then *Bunu kullan*. Add each
   department's examination form and the ICD-10 / ICD-11 lists. Add the test patients on *Test hastaları*
   and run `sudo onvizitctl acceptance` (see *Acceptance*).

**After any container restart** run `/opt/onvizit/bin/onvizitctl boot` (owner decision 109; see *Container
without systemd*).

Until step 5 is complete the pod runs in the *commissioning* phase: `onvizitctl health` reports each
service that is not entered yet as `not configured` (or `stand_in`) and still exits 0.

### What the installer asks

| Question | Answer |
| --- | --- |
| PostgreSQL: existing database, create one, or the bundled one | `1` when a database and login were made for Önvizit; `2` to create both with an administrator login (its password is used once and not stored); `3` the PostgreSQL in the bundle, created and run on this machine (the default when nothing answers on 127.0.0.1:5432) |
| Host, port, names, password | typed at the prompt; passwords are not echoed and never written to the log |
| Create the first admin account now? | `y`, then a work alias such as `yonetici-1` (never a person's name). The one-time password is shown on the terminal only |

Nothing else is asked. Ports are picked (booth 8443, admin 8444, or the next free ones), a self-signed
certificate is made for every address of the machine, and keys and internal tokens are generated on the
machine and never printed.

### Without questions

```sh
# a server without PostgreSQL: the bundled one
sudo sh onvizit-<v>-linux-x86_64.run --non-interactive --local-db
# the hospital's PostgreSQL, creating the login and the database:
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
`--health-timeout`, `--boot-hook cron|none` (see *Container without systemd*), `--media FILE` (see *Voices
and videos*).
`sh onvizit-<v>-linux-x86_64.run --help` lists them all.
The chosen service manager is written to `deployment.service_manager` in `etc/onvizit.toml`; later runs
with `auto` keep it, and `onvizitctl status | stop | restart` ask systemd only when it says `systemd`.

## What happens, in order

1. **Bundle check.** Every file against `SHA256SUMS`; the signature too when `--verify-key` is given.
2. **Preflight.** Nothing is changed yet; a refusal ends the run with exit code 10.
   - CPU architecture (x86-64) and the C library: glibc is read on the machine (`getconf`) and compared
     with the newest baseline any bundled compiled part needs (`MIN_GLIBC` in `BUNDLE.env`; 2.28 for the
     current wheels). musl is refused.
   - memory (refused under 2 GB, a note under 8 GB), free disk for the prefix (three times the bundle).
   - root, systemd, the two preferred ports, PostgreSQL answering on the given address; with `--local-db`
     it reports `PostgreSQL: bundled 16.x, will be created` (or `... is kept` on a later run) instead, and
     refuses a bundle built `--without-postgres` and a service account that is root.
   - GPU and MIG instances through `nvidia-smi` when present: reported only.
3. **Release.** The bundle is copied to `/opt/onvizit/<v>/` and its Python environment is built there from
   the bundled wheels (offline, every wheel hash-pinned). Then `onvizitctl preflight` of that release checks
   the machine's C library against the wheels now installed (the same check `onvizitctl health` reports as
   `libc`); a refusal is exit code 10. `/opt/onvizit/current` points at it.
4. **Bootstrap file** `/opt/onvizit/etc/onvizit.toml`, written once; later runs keep it.
5. **Database.** With `--local-db`: `onvizitctl db init-local` creates the bundled database (see
   *Bundled database*). Otherwise the login and database are created (option 2) or the given login is checked: it must
   reach its database, PostgreSQL must be version 13 or newer (16 is the tested one), and the login must be
   able to create tables. A refused login stops the run before anything stays behind.
6. **Keys and tokens** in `etc/keys/` and `etc/secrets.env` (owner-only), made once.
7. **Ports** (`onvizitctl ports assign`) and the **certificate** (`etc/tls/`, self-signed for every
   interface address, valid 825 days; never replaced once there).
8. **Migrations.** Our login creates every table and therefore owns them; this is checked afterwards.
9. **Knowledge check** (`onvizitctl verify`): signed packs, clip files, prompt index.
10. **Services.** systemd units (`onvizit.target`) where systemd runs, otherwise the built-in supervisor
    (`onvizitctl boot` starts `onvizitctl run` in the background). Without systemd the start after a
    reboot is the `@reboot` crontab line (see *Container without systemd*).
11. **Health**, then the **access links** (also in `/opt/onvizit/var/access-links.txt`) and the **first
    admin** step.

Running the installer again with the same bundle changes nothing: the release is checked against its
checksums, the database login is checked, keys, ports and the certificate are kept, and the services are
not restarted.

## Layout

| Path | Content |
| --- | --- |
| `/opt/onvizit/<v>/` | one release: `runtime/` (Python), `postgres/` (PostgreSQL 16), `venv/`, `web/`, `knowledge/`, `media/`, `installer/`, `install.sh` |
| `/opt/onvizit/current`, `previous` | links to the running and the previous release |
| `/opt/onvizit/etc/` | `onvizit.toml`, `secrets.env`, `keys/`, `tls/`, `postgres-superuser.secret` with `--local-db` (owned by the service account, 0700) |
| `/opt/onvizit/var/` | recordings (`objects/`), `backups/`, `log/`, `run/`, `access-links.txt`, `pgdata/` (the bundled database), `media/` (the imported media pack) |
| `/opt/onvizit/bin/onvizitctl` | the command for this machine (also linked as `/usr/local/bin/onvizitctl`) |

## Upgrade and rollback

```sh
sudo sh onvizit-<new>-linux-x86_64.run --upgrade
```

The new release is installed beside the running one and its knowledge is verified before anything stops.
When the new version brings database migrations, `onvizitctl db backup` writes `var/backups/pre-<new>.dump`
first (the bundle's `pg_dump` for the bundled database, the machine's otherwise; `--no-backup` skips it when a
backup was taken another way). Then the services stop, the migrations run,
`current` switches atomically, and the services start. If they do not become ready, `current` switches
back. Releases older than the previous one are removed.

```sh
sudo /opt/onvizit/current/install.sh --rollback
```

switches back to the previous release. An imported media pack is kept across both; it is used while it
fits the running release's clip manifest, so an upgrade to a version with another manifest takes
`--media <its pack>` too (until then the booth speaks those lines through the text-to-speech service). When the upgrade had migrated the database, the rollback refuses
and names the dump to restore first (`onvizitctl stop; onvizitctl db restore var/backups/pre-<new>.dump --yes`),
because the older code expects the older schema. Upgrade and rollback never touch `var/pgdata`.

## Uninstall

```sh
sudo /opt/onvizit/current/install.sh --uninstall                    # programs gone; etc/ and var/ stay
sudo /opt/onvizit/current/install.sh --uninstall --purge-data       # also the bundled database (var/pgdata)
sudo /opt/onvizit/current/install.sh --uninstall --purge --purge    # also keys, secrets, recordings, backups
```

The hospital's database is never dropped by the installer; it prints the two SQL statements for a
database administrator. The bundled database's data stays unless `--purge-data` (or the double `--purge`)
is given. The `@reboot` line is removed. The service account is kept.

## Voices and videos (media pack)

The voice clips and the lip-synced line videos are not in git, so the CI bundle carries none. The media pack
adds them to an installed pod, without a reinstall:

```sh
sudo sh onvizit-<v>-linux-x86_64.run --media onvizit-media-<sha>.tar   # with the installed version's bundle
sudo onvizitctl media import - < onvizit-media-<sha>.tar && sudo onvizitctl restart   # without it
onvizitctl media status                                                  # what the booth uses
```

Every file is checked against the pack's `SHA256SUMS`, every clip against the signed clip manifest and every
video against its index and the voice it was lip-synced to; the pack must be for the clip manifest the
installed release was built from (`clip_manifest_sha256` in `BUNDLE.json`). It replaces `var/media` in one
step; the same pack again changes nothing, and a refused pack leaves the media in place untouched.

**Making the pack from the current cloud server** (once per clip manifest; `<pack>` names below are examples):

```sh
# on the cloud server: the inference container's clip folder (compose service `inference`; `docker ps` shows the name)
docker exec onvizit-inference-1 tar -C /var/lib/onvizit -cf - clips > clip-store.tar
# on the build machine (this checkout), after copying clip-store.tar there
mkdir clip-store && tar -C clip-store -xf clip-store.tar
python3 scripts/bundle/collect_clips.py export --clips clip-store/clips \
  --manifest content/clips/manifest.json --out clip-export
# the masters are in the same store, under their own hash names; the lip-sync videos are on branch media/store
git fetch origin media/store && git archive FETCH_HEAD lipsync | tar -x
scripts/bundle/media_pack.sh --clips clip-export --videos lipsync \
  --masters clip-store/clips/clips    # -> dist/onvizit-media-<sha>.tar
```

`media_pack.sh` ends with the installer's own check, run through `uv` from this checkout (`uv sync` first).

**Masters (owner decision 110).** Media is kept at high quality: every clip or video whose manifest or index
entry names an original master (`"master": {"object_key": "<file>", "sha256": "<hex>"}`, the highest-quality
file the provider returned) travels in the pack beside its playback copy, under `masters/clips/` and
`masters/videos/`, and `media import` restores both into `var/media`, each checked by hash. `--masters DIR`
names the folder that holds them (default: `clip-export/masters`); a named master that is missing or differs
stops the build. Size: the playback copies alone are tens of MB (about 700 short MP3 clips and ~40 short
silent videos); with masters (lossless audio, full-resolution video) expect several times that, roughly a few
hundred MB to a few GB; the server needs twice the pack's size free in `/opt/onvizit/var` while importing.

`--videos` is the lip-sync render folder (`<text sha>.mp4`; when it is on the cloud server, copy it with `tar`
the same way). Left out, the pack carries clips only and the stage plays its generic speaking loop.

## Bundled database (no PostgreSQL on the server)

`--local-db` (choice `3` at the prompt) uses the PostgreSQL 16 in the bundle's `postgres/` folder:

- `initdb` under `/opt/onvizit/var/pgdata`, owned by the service account (PostgreSQL never runs as root),
  SCRAM-SHA-256 for every login, listening on `127.0.0.1` only (no Unix socket), on the first free port
  from 5433. `etc/onvizit.toml` gets `database.bundled = true` and that address.
- Two passwords are generated on the machine and never printed: the superuser's (`postgres`) in
  `etc/postgres-superuser.secret`, the app login's (`onvizit`) in `etc/secrets.env`, both 0600.
- The login and the database are created, then the migrations run as for any database.
- `postgres` is a supervised process that starts first; the API waits until the bundle's `pg_isready`
  answers. `onvizitctl status` and `onvizitctl health` list it (`process.postgres`). Under systemd it is
  the unit `onvizit-postgres.service`.

Backup and restore use the bundle's `pg_dump` and `pg_restore`:

```sh
sudo onvizitctl db backup                         # var/backups/onvizit-<time>.dump, owner-only
sudo onvizitctl db backup --to /backup/onvizit.dump
sudo onvizitctl stop                              # restore needs the services stopped
sudo onvizitctl db restore /backup/onvizit.dump --yes
sudo onvizitctl boot                              # start again (systemd: systemctl start onvizit.target)
```

Copy the dumps, and `etc/` (keys and the two passwords), off the machine on the hospital's backup
schedule. A later bundle with another PostgreSQL major version refuses to start on the old data directory
and says so: restore a dump into a fresh one instead.

## Container without systemd

**After every container restart, the first step: run `/opt/onvizit/bin/onvizitctl boot` yourself**
(owner decision 109). The hooks below are optional conveniences; do not rely on them.

Some servers are containers whose first process is `sshd`: no systemd, so nothing starts the pod when the
container starts. The installer picks the built-in supervisor there (`--service-manager none`), and the
pod is started by one idempotent command, safe to run any number of times (it does nothing while the pod
runs):

```sh
/opt/onvizit/bin/onvizitctl boot
```

That is the exact line the container platform should run at start. With another `--prefix`, it is
`<prefix>/bin/onvizitctl boot`. As root it switches to the service account itself.

- **cron (optional; installed by default where `crontab` exists).** The installer adds one line to the crontab of the account
  that ran it, once, prints it in its summary, and removes it on uninstall (`--boot-hook none` leaves it
  out):

  ```
  @reboot /opt/onvizit/bin/onvizitctl boot >/dev/null 2>&1 # onvizit boot hook (/opt/onvizit)
  ```

  `@reboot` fires only if a cron daemon runs when the container starts; otherwise run `boot` by hand.
- **Only sshd runs (fallback, not installed by default).** A login hook starts the pod the first time
  someone logs in after the container started. Put this in `/etc/profile.d/onvizit-boot.sh` yourself:

  ```sh
  # Start Önvizit once per container start, at the first login (fallback: prefer the platform's start command).
  if [ ! -e /run/onvizit-boot.done ] && [ -x /opt/onvizit/bin/onvizitctl ]; then
    if [ "$(id -u)" = 0 ]; then touch /run/onvizit-boot.done; /opt/onvizit/bin/onvizitctl boot >/dev/null 2>&1; fi
  fi
  ```

  `/run` is emptied when the container starts, so the guard lets it run once per start; logins by other
  accounts skip it. An sshd `ForceCommand` can call the same `boot` command before the login shell.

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
| `postgres/` | PostgreSQL 16 (server, `initdb`, `pg_ctl`, `pg_isready`, `pg_dump`, `pg_restore`, `psql`), compiled on the build machine from the official source pinned in `scripts/bundle/postgres.toml`, for glibc 2.28 or newer, relocatable; PostgreSQL License in `postgres/COPYRIGHT`, build note in `postgres/NOTICE`. Left out with `--without-postgres` |
| `runtime/` | CPython 3.12 from python-build-standalone (relocatable; licence in `runtime/NOTICE` and `lib/python3.12/LICENSE.txt`). A bundle built with `--python-runtime none` has none and needs `python3.12` on the server (`--python`) |
| `web/patient`, `web/admin` | the two static exports, served by the gateways |
| `knowledge/` | signed packs, clip manifest, lexicons, ICD tables with their licence and source files, prompt index, eval datasets; `KNOWLEDGE.json` lists every file with its hash |
| `media/clips/` | the voice clips named in the clip manifest (empty in a `--no-clips` bundle such as the CI one, whose manifest is empty too; the media pack brings them) |
| `config/onvizit.example.toml`, `install.sh`, `installer/` | the installer and the bootstrap template |
| `BUNDLE.json`, `BUNDLE.env`, `SHA256SUMS` | version, minimum glibc, Python, schema head, clip count, knowledge hash, the clip manifest and video index a media pack must match; checksums of every file |

Never in a bundle: secrets, keys, certificates, hospital data, model weights, the raw examination form.
The build fails when its forbidden-content scan finds any of them.

## Building a bundle (build machine, with network)

CI does this on every push to main, on `v*` tags (with a GitHub Release) and by hand
(`.github/workflows/bundle.yml`): `build_bundle.sh --no-clips`, then a smoke install of the `.run` as root
(install, health, uninstall). By hand, for a bundle that carries the clips and videos itself:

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
PostgreSQL is compiled once per pin (a few minutes) from the source and with the compiler named in
`scripts/bundle/postgres.toml` (both checked by SHA-256; the source comes from `ftp.postgresql.org`, the
compiler is the `ziglang` wheel from PyPI) and kept in `dist/.cache` (or `$ONVIZIT_POSTGRES_CACHE`);
`--without-postgres` leaves it out.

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

## Hardening drills

Run on the server before go-live, while the pod is in the *commissioning* phase (each drill refuses a pod in
production unless `--force`). Each runbook has the recorded run, its numbers and the exact commands:

| Drill | Command | Runbook |
| --- | --- | --- |
| Load: N virtual kiosks of synthetic visits | `scripts/ops/load_test.py` | [docs/runbooks/load-test.md](../runbooks/load-test.md) |
| Chaos: model lane and speech-to-text unreachable | `scripts/ops/chaos_drill.py` | [docs/runbooks/chaos-drill.md](../runbooks/chaos-drill.md) |
| Restore: backup, canary rows, restore, checks | `onvizitctl db drill --yes` | [docs/runbooks/restore-drill.md](../runbooks/restore-drill.md) |
| Alerting without Prometheus: error and latency burn over 1 h and 6 h | `onvizitctl slo` | [docs/runbooks/slo-burn.md](../runbooks/slo-burn.md) |

The two scripts are not in the bundle: copy `scripts/ops/podclient.py`, `load_test.py` and `chaos_drill.py`
to the server with the bundle and run them with the bundle's Python (`/opt/onvizit/current/venv/bin/python`).
`onvizitctl slo` is also the admin panel's *Bağlantılar › Hizmet hedefleri* card.

## Troubleshooting

| Exit | Meaning | What to do |
| --- | --- | --- |
| 2 | an option is wrong or missing | the line names it; `--help` |
| 10 | preflight refused the machine | each `REFUSED` line says why; nothing was changed |
| 11 | the bundle does not match its checksums or signature | copy it again and re-check step 2 |
| 12 | database | login refused (wrong password), not reachable, too old, lacking a right, or tables owned by another login; with `--local-db`, the bundled database did not start (`var/log/postgres-maintenance.log`, `var/log/postgres.log`) |
| 13 | the services did not become ready | `onvizitctl health`, then the logs in `/opt/onvizit/var/log/` (and `journalctl -u 'onvizit-*'` under systemd) |

- A failed run prints the path of its full log. A successful one keeps it as `var/log/install-<time>.log`.
- `glibc X, but the bundle's compiled parts need glibc Y`: build the bundle with `--glibc-ceiling X`.
- `port N ... in use by another program`: leave out `--booth-port`/`--admin-port` and let the installer
  pick, or free the port.
- The links show an address the kiosks cannot reach: run again with `--public-host <address>`.
- `onvizitctl status`, `onvizitctl restart`, `onvizitctl health` work as root through the wrapper; they run
  as the service account.
