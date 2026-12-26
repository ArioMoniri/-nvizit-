# Installing Önvizit on the hospital's server

One file moves the whole product onto one Linux x86-64 machine. The machine needs no internet, no Docker,
no Node, no Python and no PostgreSQL of its own: the bundle carries PostgreSQL 16 for a server without one
(`--local-db`, see *Bundled database*), and uses the hospital's PostgreSQL where there is one. Everything that differs per hospital
(speech, appointment and model services and their keys, voice and video provider keys, ICD tables,
department forms) is entered later in the admin panel, not here.

**Run every command as root.** The commands below are shown as root types them: logged in as root (a
container often has no `sudo` at all), drop `sudo` and type them as shown; an operator who is not root puts
`sudo` in front. Nothing in the installer calls `sudo`, and the commands it prints carry no `sudo` when root
ran it.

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
scripts/ops/move-kit.sh --media <id> --bundle                 # with the media pack the installer named
```

The media pack (often over 100 MB, so kept on `media/pack` in parts) comes from the raw file host: each
part is resumed after a cut connection (`curl -C - --retry 5 --retry-all-errors`), retried with growing
waits, and checked against its sum in `<pack>.parts` before the parts are joined (the joined file is
checked again). When the raw host keeps failing on a part, that part comes from the git blob API (`gh`).

A hotfix kit that pins the media pack the server already has needs no media at all:

```sh
scripts/ops/move-kit.sh --run <run id> --bundle --no-media --to <operator>@<server>
```

`--no-media` downloads, checks, packs and copies no media pack (it prints the clip manifest the install
file pins: `onvizitctl media status` on the server shows the installed one). The kit's `install.sh` then
only upgrades (`sh install.sh --upgrade`, without `--media`; a first install is refused) and the installed
voices and videos are kept; the installer says so, or warns when the installed pack was made for another
clip manifest (the booth then uses text-to-speech until a fitting pack is imported with `--media`).

On the server, with the one-file kit (it needs no network; checked by installing it in a network namespace
with no outside network):

```sh
cd /var/tmp && sha256sum -c onvizit-kit-<v>.tar.sha256 && tar --no-same-owner -xf onvizit-kit-<v>.tar
cd onvizit-kit-<v> && sh install.sh                    # as root: checks every file, bundled PostgreSQL, voices, videos
onvizitctl admin create-first --username <alias>       # first admin: prints a one-time password
# later kits: sh install.sh --upgrade
# another place for the pod, for example a data disk: sh install.sh --prefix /data/onvizit
```

`--no-same-owner` makes the extracted files root's whoever packed the kit (the kit is packed with owner
and group 0 anyway). A kit made on a Mac carries no AppleDouble (`._*`) files or extended attributes, and
its `install.sh` skips any `._*` file a copy may still add. Without `sha256sum` (macOS), the move kit and
the kit's `install.sh` use `shasum -a 256`.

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
sh onvizit-<v>-linux-x86_64.run --local-db --media onvizit-media-<sha>.tar
```

In a browser:

4. **Sign in.** Open the *Yönetim paneli* link the installer printed. Use the work alias and the one-time
   password the installer showed once; the panel then asks for a new password and shows a QR code for an
   authenticator app.
5. **Addresses, forms, test patients.** In *Ayarlar*, enter each service's address and key (speech-to-text,
   text-to-speech, appointment service, model), press *Bağlantıyı dene*, then *Bunu kullan*. Add each
   department's examination form and the ICD-10 / ICD-11 lists. Add the test patients on *Test hastaları*
   and run `onvizitctl acceptance` (see *Acceptance*).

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

Nothing else is asked. Ports are picked (booth 8443, admin 8444, or the next free ones), the kit's own
certificate authority (`etc/tls/ca.crt`) issues a certificate for every address of the machine (and the
addresses of `--public-booth-url`, `--public-admin-url` and `--bind`), and keys and internal tokens are
generated on the machine and never printed. The kiosks need no certificate: each keeps an SSH tunnel to
the booth's loopback listener (`127.0.0.1:8080`) and opens `http://localhost:8080`
(`scripts/kiosk/setup-kiosk`, `onvizitctl kiosk add`; `docs/handoff/kiosk-access.md`). Trusting
`ca.crt` is only for an optional direct HTTPS port.

### Without questions

```sh
# a server without PostgreSQL: the bundled one
sh onvizit-<v>-linux-x86_64.run --non-interactive --local-db
# the hospital's PostgreSQL, creating the login and the database:
sh onvizit-<v>-linux-x86_64.run --non-interactive \
  --db-admin-dsn postgresql://postgres@127.0.0.1:5432/postgres --db-admin-password-file /root/pg-admin.txt
# or, for a database and login that exist already:
sh onvizit-<v>-linux-x86_64.run --non-interactive \
  --db-dsn postgresql://onvizit@127.0.0.1:5432/onvizit --db-password-file /root/onvizit-db.txt
```

A password is never an argument: it is read from a file (or a prompt). Without a terminal the installer
does not create the first admin; it prints the command instead:

```sh
onvizitctl admin create-first --username yonetici-1
```

Other options: `--prefix` (default `/opt/onvizit`; for example `--prefix /data/onvizit` on a data disk),
`--service-user` (default `onvizit`, created when missing), `--service-manager auto|systemd|none`,
`--scheme https|http`, `--bind ADDRESS`, `--public-host`, `--public-booth-url URL` and `--public-admin-url URL` (see *Container:
ports and outside addresses*), `--booth-port`, `--admin-port`, `--tls-cert FILE --tls-key FILE` (the
hospital's certificate), `--verify-key`, `--health-timeout`, `--boot-hook cron|profile|none` and
`--profile-dir DIR` (see *Container without systemd*), `--media FILE` (see *Voices and videos*),
`--require-external` (see *The ready gate*).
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
7. **Ports** (`onvizitctl ports assign`) and the **certificate** (`etc/tls/`, issued by the kit CA for
   every address the panels are reached on, valid 825 days; issued again by the same CA when an address
   is added; a supplied one is never replaced).
8. **Migrations.** Our login creates every table and therefore owns them; this is checked afterwards.
9. **Knowledge check** (`onvizitctl verify`): signed packs, clip files, prompt index.
10. **Services.** systemd units (`onvizit.target`) where systemd runs, otherwise the built-in supervisor
    (`onvizitctl boot` starts `onvizitctl run` in the background). Without systemd the start after a
    reboot is the `@reboot` crontab line (see *Container without systemd*).
11. **Health** (the ready gate below), then the **access links** (also in
    `/opt/onvizit/var/access-links.txt`) and the **first admin** step. A `WARNING` block about the
    hospital's outside services, when one does not answer, is the last thing printed.

### The ready gate

After a start, a switch (`--upgrade`) or a switch back (`--rollback`, or the automatic one), the installer
waits for **our own processes and data** only: every `process.*` check of `onvizitctl health` answers, and
none of `secrets`, `database`, `database.owner`, `keys`, `content`, `knowledge` fails
(`onvizitctl health --ready` is the same gate). The hospital's outside services, `endpoint.model`,
`endpoint.stt`, `endpoint.tts` and `endpoint.appointments`, are run by other teams: they never block the
switch and never cause a rollback, in the commissioning and the production phase alike (in production
`onvizitctl health` itself still fails and exits 1 while one does not answer). One that is set but does not
answer is printed at the end:

```text
WARNING: outside services that do not answer. The hospital's other teams run them; the switch
went ahead without them and they never cause a rollback (--require-external waits on them).
  - model (endpoint.model unreachable), not answering since at least 2026-12-23 01:02:03 UTC
    meanwhile: visits go on; the booth asks its questions in the fixed order without the model
```

"Since" is the first time an installer run saw it down (kept in `var/outside-services.json`: names, codes
and times only); the admin panel's *Bağlantılar* page has the service's own call and error history. Meanwhile
the booth goes on: without the model the questions come in the fixed order, without speech to text the patient
types, without text to speech the recorded clips still play and other lines are shown as text, without the
appointment service staff start the visit. The install still exits 0. A service that is not entered yet
stays a `not configured yet` line, as before.

`--require-external` waits on the outside services too: one that fails then blocks the switch, and the
upgrade switches back, saying that this is the only reason ("its own processes and data are ready, but
--require-external was given and an outside service fails: endpoint.model unreachable").

Running the installer again with the same bundle changes nothing: the release is checked against its
checksums, the database login is checked, keys, ports and the certificate are kept, and the services are
not restarted.

## Layout

| Path | Content |
| --- | --- |
| `/opt/onvizit/<v>/` | one release: `runtime/` (Python), `postgres/` (PostgreSQL 16), `venv/`, `web/`, `knowledge/`, `media/`, `installer/`, `install.sh` |
| `/opt/onvizit/current`, `previous` | links to the running and the previous release |
| `/opt/onvizit/etc/` | `onvizit.toml`, `secrets.env`, `keys/`, `tls/`, `postgres-superuser.secret` with `--local-db` (owned by the service account, 0700) |
| `/opt/onvizit/var/` | recordings (`objects/`), `backups/`, `log/` (with `release-audit.jsonl`, every prune and rollback), `run/`, `access-links.txt`, `pgdata/` (the bundled database), `media/` (the imported media pack) |
| `/opt/onvizit/bin/onvizitctl` | the command for this machine (also linked as `/usr/local/bin/onvizitctl`) |

## Upgrade and rollback

```sh
sh onvizit-<new>-linux-x86_64.run --upgrade
```

The new release is installed beside the running one and its knowledge is verified before anything stops.
An upgrade kit whose knowledge lacks the consent texts (or has an unreadable copy) is refused at this step,
with exit code 1 and `install.sh: the consent texts of <new> (knowledge/content/consent/text_sha256.json)
are missing or unreadable; the upgrade is refused, nothing was switched or stopped: <previous> keeps
running`: the running release, the booth and the staff screens are not touched. Use a kit built from a
complete repository (its `content/consent/` included) and run the upgrade again.

A pod that runs without its consent texts (a fresh install from such a kit, or the file unreadable later)
starts degraded (owner decision 2026-12-26): the api starts and staff screens work, but no consent can be
taken and every patient who reaches the consent step is sent to staff. The installer ends with `WARNING:
this pod runs DEGRADED. The consent texts (knowledge/content/consent/text_sha256.json) are missing ...`;
`onvizitctl health` shows check `consent_texts` as `warn degraded_missing` (or `degraded_unreadable`) with
a `DEGRADED:` line on standard error, and the admin panel lists it as a pod alert. Install a complete kit
with `--upgrade`.
When the new version brings database migrations, `onvizitctl db backup --verify` writes (and reads back)
`var/backups/pre-<new>.dump` first (the bundle's `pg_dump` for the bundled database, the machine's otherwise; `--no-backup` skips it when a
backup was taken another way). Then the services stop, the migrations run,
`current` switches atomically, and the services start. If our own processes and data do not become ready
(see *The ready gate*: an outside service never counts), `current` switches back and the message names what
failed, for example `<new> is not ready: process.api unreachable. Switching back to <previous>`, then either
`<previous> runs again (its own processes and data are ready)` or, if the previous release is not ready
either, `after the switch back, <previous> is not ready: <checks>`. The switch back waits on the previous release's own
processes alone and is judged by the new installer's rule, not the older one's. Exit code 13 in both cases.

Once every process is ready and the health check passes, the upgrade prunes (`onvizitctl release prune
--keep 1`): the new release and exactly one previous release (the rollback target) stay; older release
folders (with their `venv/`), half-copied releases of an interrupted run, unpacked bundles a cut-off `.run`
left in `/var/tmp`, `etc/.check-*.toml` copies, an interrupted media import and the pip cache go. Never
touched: `etc/` (bootstrap file, keys, secrets, certificates), `var/pgdata`, `var/objects`, `var/media`,
`var/backups`, `var/log` and the database. Each prune is a line in `var/log/release-audit.jsonl`.

```sh
onvizitctl release list                 # every release folder: current, previous, older, half-copied
onvizitctl release prune --dry-run      # what a prune would remove
sudo onvizitctl release prune --keep 2  # keep two previous releases instead of one
sudo onvizitctl release rollback        # = /opt/onvizit/current/install.sh --rollback
sudo onvizitctl release rollback --to <v>   # another installed release (see release list)
```

A prune never removes the running release or the rollback target, and refuses while an `install.sh` runs.

```sh
/opt/onvizit/current/install.sh --rollback
```

switches back to the previous release. An imported media pack is kept across both; it is used while it
fits the running release's clip manifest, so an upgrade to a version with another manifest takes
`--media <its pack>` too (until then the booth speaks those lines through the text-to-speech service). When the upgrade had migrated the database, the rollback refuses
and names the dump to restore first (`onvizitctl stop; onvizitctl db restore var/backups/pre-<new>.dump --yes`),
because the older code expects the older schema. Upgrade and rollback never touch `var/pgdata`.

### The kit after the install

The server needs nothing of the kit once the install or the upgrade is healthy: the release folder under
`/opt/onvizit` holds its own copy of the installer (`current/install.sh`, used for `--rollback` and
`--uninstall`). Delete `onvizit-<v>-linux-x86_64.run`, the media pack and their `.sha256` files (or the
`onvizit-kit-<v>.tar` and its unpacked folder) from `/var/tmp`, or let the installer do it:

```sh
sh onvizit-<new>-linux-x86_64.run --upgrade --remove-kit      # or: sh install.sh --upgrade --remove-kit
```

`--remove-kit` deletes them only after a healthy run (a failed one keeps everything), never anything under
the prefix, and an `onvizit-kit-<v>` folder only when it holds nothing but kit files.

## Uninstall

```sh
/opt/onvizit/current/install.sh --uninstall                    # programs gone; etc/ and var/ stay
/opt/onvizit/current/install.sh --uninstall --purge-data       # also the bundled database (var/pgdata)
/opt/onvizit/current/install.sh --uninstall --purge --purge    # also keys, secrets, recordings, backups
```

The hospital's database is never dropped by the installer; it prints the two SQL statements for a
database administrator. The bundled database's data stays unless `--purge-data` (or the double `--purge`)
is given. The `@reboot` line is removed. The service account is kept.

## Voices and videos (media pack)

The voice clips and the lip-synced line videos are not in git, so the CI bundle carries none. The media pack
adds them to an installed pod, without a reinstall:

```sh
sh onvizit-<v>-linux-x86_64.run --media onvizit-media-<sha>.tar   # with the installed version's bundle
onvizitctl media import - < onvizit-media-<sha>.tar && onvizitctl restart   # without it
onvizitctl media status                                                  # what the booth uses
onvizitctl media apply-delta onvizit-media-delta-<from>-<to>.tar && onvizitctl restart   # new clips only
```

Every file is checked against the pack's `SHA256SUMS`, every clip against the signed clip manifest and every
video against its index and the voice it was lip-synced to; the pack must be for the clip manifest the
installed release was built from (`clip_manifest_sha256` in `BUNDLE.json`). It replaces `var/media` in one
step; the same pack again changes nothing, and a refused pack leaves the media in place untouched. A pack
for another clip manifest draws a warning at the bundle check, before anything changes, and again when it is
refused, naming the pack that fits: "this kit expects media pack onvizit-media-<id>.tar; download it with
scripts/ops/move-kit.sh --media <id>" (`<id>`: the first 12 characters of the kit's clip manifest sha256; the
pack is taken from the tip of branch `media/pack`, else from the newest commit of the branch that holds it).

**A media delta** carries only the clips a newer clip manifest adds (`onvizit-media-delta-<from>-<to>.tar`,
made with `scripts/bundle/media_delta.py --from OLD --to NEW --clips DIR`, published on `media/pack` next to the
full pack). `media apply-delta` takes it only when the media in use has the clip manifest `<from>`, checks every
hash, rebuilds the media folder beside `var/media` with the new clips and the manifest `<to>` (byte for byte),
checks it whole and swaps it in one rename. A refused delta leaves the media untouched, and the same delta again
changes nothing. The media stays the installed release's (`release_clip_manifest_sha256` in `MEDIA.json`), and
a later release built with manifest `<to>` uses it as it is. The admin panel's "Ses/video eksik" banner reads the
manifest in use and drops those lines; restart so the booth plays them.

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
onvizitctl db backup                         # var/backups/onvizit-<time>.dump, owner-only
onvizitctl db backup --to /backup/onvizit.dump
onvizitctl stop                              # restore needs the services stopped
onvizitctl db restore /backup/onvizit.dump --yes
onvizitctl boot                              # start again (systemd: systemctl start onvizit.target)
```

**Scheduled backups** (`[backup]` in `etc/onvizit.toml`; on by default). Under `onvizitctl run` the
supervisor looks every hour, under systemd `onvizit-backup.timer` runs `onvizitctl db backup --scheduled`
hourly; a backup is taken when the last good one is `interval_hours` (24) old, or an hour after a failed
one. Each one is read back (`pg_restore --list` must list table data; a dump that does not read back is
deleted and the round counts as failed), gets a `.sha256` next to it, is copied to `copy_to` when set, and
the oldest beyond `keep` (7) go, here and there. The two newest `pre-<version>.dump` of upgrades stay; drill
dumps and anything else in the folder are never touched. `var/backups/last.json` says how the last round
went and `onvizitctl health` has a `backup` line: `recent`, or a warning `none_yet`, `failed`, `stale`
(no good one within the interval plus two hours: is the supervisor running?), `copy_failed` or
`scheduling_off`.

```sh
onvizitctl db backup --scheduled        # the timer's call, by hand: "not due" or "ok onvizit-<time>.dump"
onvizitctl db backup --to F --verify    # a backup now, read back
onvizitctl db verify var/backups/onvizit-<time>.dump   # tables with data, and its sha256
onvizitctl db drill --yes               # the full restore drill (commissioning; --force in production)
```

**Off the machine.** A dump on the same disk does not survive the disk. By default (owner decision 186) there
is no copy: the dumps stay on the server's database volume, and the admin panel's **Yedekler** page and the
health line say "kopya yok: yedekler yalnızca sunucuda". The copy folder is the runtime setting
`backup.copy_to` (*Ayarlar › Yedekler*, `platform_operator`; or `onvizitctl settings set backup.copy_to
/mnt/yedek/onvizit`): an absolute folder on another disk or a mounted share that exists on this server when it
is set, outside `var/backups`, never a URL (`smb://`, `//nas/…`) or a user name; mount the share on the server
first. The backup job reads it at the start of every round, so a change applies to the next backup with no
restart; a folder that is missing at backup time (an unmounted share) is not created on the system disk, the
round's copy is `failed:not_a_folder` and the dump on the server is still good. Under systemd the backup unit
may write under `/mnt`, `/media` and `/srv` (and the file's `copy_to`); put the share there. While the panel has
no value, `[backup] copy_to` of `etc/onvizit.toml` still applies (`copy_to = "/mnt/yedek/onvizit"`). Every new
dump and its checksum are copied there (under a temporary name, then renamed) and the same number is kept. The
Yedekler page shows the last backup (time, file, size, tables), the folder and the last copy's result. Without one, copy
`var/backups/onvizit-*.dump` and `etc/` (keys and the two passwords) off the machine yourself, for example
from the laptop that reaches the pod: `scp -P <ssh port> root@<pod>:/opt/onvizit/var/backups/onvizit-*.dump .`.
Keep `etc/keys/kek.bin` apart from the dumps (`onvizitctl keys export`): a dump is useless without it, and
the two together are everything. A later bundle with another PostgreSQL major version refuses to start on the old data directory
and says so: restore a dump into a fresh one instead.

## Container: ports and outside addresses

In a container only the ports the platform maps are reachable from the hospital network; often that is the
SSH port alone. The panels listen inside the container on the booth port (default 8443) and the admin port
(default 8444), on every address, but the printed links work from other machines only once the platform
maps both:

1. Ask the platform team to map the booth port and the admin port into the container, each to an outside
   address and port they choose.
2. Give those outside addresses to the installer (any run; they are kept in `etc/onvizit.toml` as
   `access.public_booth_url` and `access.public_admin_url`, and later runs keep them):

   ```sh
   sh install.sh --upgrade --public-booth-url https://<outside address>:<port> \
     --public-admin-url https://<outside address>:<port>
   ```

   `onvizitctl access links`, the summary and `var/access-links.txt` then show the outside addresses, with
   the inner ones (`... (iç)`) beside them for use on the machine itself. The server certificate is issued
   by the kit's own CA (`etc/tls/ca.crt`) for every address the panels are reached on; when an address is
   added, the next installer run issues it again from the same CA, so a kiosk that trusts the CA needs
   nothing new. A certificate given with `--tls-cert` is never changed.
3. Without a mapping, a kiosk that reaches only the SSH port uses the SSH tunnel: `scripts/kiosk/kiosk-tunnel.sh`
   (or `kiosk-tunnel.ps1` on Windows) forwards the booth port alone and reconnects by itself; the restricted
   per-device key and autostart are in `docs/handoff/kiosk-access.md`. For a quick test from a laptop:
   `ssh -L 8443:127.0.0.1:8443 -L 8444:127.0.0.1:8444 <operator>@<server>`, then open
   `https://127.0.0.1:8443` and `https://127.0.0.1:8444` there.

## Clock behind and no NTP yet

The admin sign-in's one-time codes allow 30 seconds either way. A server whose clock is minutes off (a
container shares its host's clock, and setting it needs the platform team) refuses every code with
"Kullanıcı adı, şifre ya da kod hatalı". The admin panel shows a note on the sign-in page and in the
panel when this computer's clock and the server's differ by more than a minute, and the API log says why
a step failed, without the code: `totp_rejected step=login reason=no_match nearest_drift_steps=-21`
(the code belongs to 21 steps of 30 s, about ten minutes, before the server's time), `password_rejected`,
`otp_expired` (the one-time password is past its 72 hours), `enrol_pending` (the account has not set its
password and code yet), `account_locked`.

The fix is the clock: ask the platform team to run NTP from the hospital's time server. Until then, root
can set a bounded offset that is added to the server's clock for one-time codes only (the window stays
one step either way; nothing else uses it). It can be measured from the hospital's time server, from a
browser, or given in seconds:

```sh
onvizitctl auth clock-offset --from-ntp <time server>   # asks the time server once (SNTP, UDP 123)
# shows "measured: +630.214 s from the time server ..." and asks:
#   Apply 630 s for one-time codes? Type y or yes to confirm:
onvizitctl auth clock-offset --from-ntp --yes  # the same without asking (a script; `echo y |` works too)
onvizitctl auth clock-offset --from-browser   # prints a one-time link to the sign-in page
# open it once on a computer whose clock is right; the command shows the measured offset and asks:
#   Apply 630 s for one-time codes? Type y or yes to confirm:
onvizitctl auth clock-offset 630              # or give the seconds yourself (-3600 to 3600)
onvizitctl auth clock-offset 0                # once the clock is right
```

It is written to `etc/onvizit.toml` (`[auth] totp_clock_offset_s`) and the API restarts with it (the built-in
supervisor reads the bootstrap file again at every start of a process, so a restart takes the new value).
`onvizitctl health` compares it with the offset the running API reports (`GET /admin/v1/auth/info`) and fails
with `offset_not_applied` when they differ (then `onvizitctl restart api`). The
measured value is never applied without the typed `yes`. While it is not 0, `onvizitctl health` shows
`clock_offset offset_in_use ... note=clock offset in use; fix NTP`, and every sign-in audit row records
`offset_s`. Only root may set it (`onvizitctl` on the machine runs as the service account and tells it
that root called it).

### The offset from the time server, kept up to date

When the hospital's time server answers the pod but the platform cannot run NTP on it, give the server to
Önvizit in `etc/onvizit.toml` and restart the API:

```toml
[auth]
ntp_host = "<time server>"   # a host name or address, optionally :port; or https://host[:port]; empty = none
```

```sh
onvizitctl restart api
onvizitctl auth clock-offset --from-ntp        # once, by hand: HOST defaults to auth.ntp_host
```

The API then asks the time server at start and every hour (SNTP over UDP 123, nothing but the standard
library). When the measured offset differs from the one in use by more than 5 seconds it takes the measured
one: never beyond -3600..3600 s (a clock further off must be set instead), with a log line
(`ntp_offset_applied old_s=0 new_s=630`) and an admin audit row (`auth.clock_offset`, old and new value,
source `ntp`). When the time server does not answer, or answers with no usable time, the last offset stays
and the log warns (`ntp_failed reason=timeout offset_s=630 kept`). `GET /admin/v1/auth/info` shows
`clock_offset_source` (`none`, `bootstrap`, `ntp`) and `ntp_status` (`off`, `pending`, `ok`, `failed`,
`out_of_range`); `onvizitctl health` shows the source in its `clock_offset` line, warns with
`ntp_failed` or `ntp_out_of_range`, and does not count an offset from the time server as `offset_not_applied`.
UDP 123 to the time server must be open from the pod; the time server's address is a setting of the pod,
never a value in the release.

**Where UDP 123 is closed** (no hospital IT to open it): give an `https://host[:port]` address instead, a
hospital server whose clock is right, such as the appointment service's. The API then reads the `Date`
header of a `HEAD /` to it (whole seconds, good to about one second; the certificate is not checked, as an
NTP answer is not authenticated either), at start and every hour, exactly as above. `onvizitctl auth
clock-offset --from-ntp` with no host and no `ntp_host` measures against the first outside service that is
not on the pod itself (appointments, speech, voice, model) and says which.

**Health measures the clock itself.** `onvizitctl health` has a `host_clock` line: this machine's clock
against `auth.ntp_host`, else against the first outside service off the pod (by its `Date` header). `ok`
within 5 s; otherwise a warning that says how far off the clock is and whether the offset in use covers it
(`skew_covered`) or not (`skew`, with the exact `onvizitctl auth clock-offset <seconds>` to run). From 60 s
on it is also printed on standard error as an `ATTENTION:` line. What follows the offset: the one-time codes
and the day the booth's T.C. lookup asks the appointment service for (so a clock 10 minutes behind does not
look up yesterday's appointments just after midnight). What does not: log lines and stored time stamps keep
this machine's own time; each change of the offset is an `auth.clock_offset` audit row, which says from when
on they are off and by how much. Tokens and cookies are issued and checked by the pod's own clock with
relative lifetimes (`Max-Age`), so a skew does not shorten or lengthen them; the audit chain is ordered by its
own sequence, not by time.

**Finishing the enrolment at the terminal.** When the panel's first sign-in does not finish, root can do it on
the server, with the same checks (password rules, the code at this clock plus the offset, the lock after
repeated failures), audited as the panel's first sign-in (`via: terminal`):

```sh
onvizitctl admin enrol --username <alias>    # new password twice (hidden), then the key/address for the app, then one code
onvizitctl admin disable --username <alias>  # close an account (a throw-away one, for example); its sessions end
```

The authenticator secret of an unfinished enrolment is made once and shown again on every visit (a reload, a
second tab and the terminal show the same QR code and key), so the code already added to the app keeps
working; the panel's *Yeni kare kod oluştur* (or `admin enrol --new-code`) makes a new one.

**Why a step failed** is in `var/log/api.log` (`totp_rejected ... nearest_drift_steps=...`, `password_rejected`,
`otp_expired`, `enrol_pending`; never a code, password or secret). The api's application log level is
`onvizit=INFO`; `onvizitctl log-level onvizit.local_auth DEBUG` changes one (`[logging] levels`) and restarts the
api, `onvizitctl log-level` lists them.

**Restarting an account's enrolment.** When the first admin could not finish (codes refused, phone lost,
the one-time password expired):

```sh
onvizitctl admin reset --username <alias>
```

prints a new one-time password, drops the account's code secret and ends its sessions; the next sign-in
starts the enrolment again (new password, new QR code). Ten wrong attempts lock the account for 15 minutes
(the reset unlocks it); the per-address throttle of five attempts in 15 minutes ends with that window or
with `onvizitctl restart api`.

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

**As the container's entrypoint (or a start command that must stay in the foreground).** A container lives
as long as its first process, so the platform needs a command that does not return:

```sh
/opt/onvizit/bin/onvizitctl boot --foreground
```

It boots exactly as `boot` does (idempotent: it starts nothing if the pod already runs, for example after a
login hook), then stays in the foreground. On SIGTERM or SIGINT (the platform stopping the container) it
stops the pod in order and exits 0. It exits 1 at once when the supervisor does not start, so a restart
policy `on-failure` (or `always`) tries again. As the container's PID 1 it collects any orphaned process.

Use it with the platform's restart policy, for example `restart: unless-stopped` (compose),
`--restart unless-stopped` (docker or podman run), or `restartPolicy: Always` (Kubernetes). Then a host
reboot or a crash brings the pod back with nobody logging in. Maintenance still works: `onvizitctl stop`
(for a restore) stops the pod but not the entrypoint, so the container stays up, and `onvizitctl boot`
starts the pod again. When `sshd` must stay the first process, the platform's "start command" or
`post-start` hook runs the plain `boot` instead.

- **cron (optional; installed by default where `crontab` exists and a cron daemon runs).** The installer
  adds one line to the crontab of the account that ran it, once, prints it in its summary, and removes it
  on uninstall (`--boot-hook none` leaves it out):

  ```
  @reboot /opt/onvizit/bin/onvizitctl boot >/dev/null 2>&1 # onvizit boot hook (/opt/onvizit)
  ```

  `@reboot` fires only if a cron daemon runs when the container starts. **No cron daemon:** where none runs
  (a container whose first process is `sshd`), the installer installs no `@reboot` line, since it would
  never fire, and says so in a warning: run `boot` by hand after each restart, have the platform run it,
  or use the login hook below. `--boot-hook cron` given anyway adds the line, with the same warning.
- **Only sshd runs (fallback: `--boot-hook profile`).** A login hook starts the pod the first time root logs
  in after the container started. `--boot-hook profile` writes it as `/etc/profile.d/onvizit-boot.sh`
  (another folder with `--profile-dir DIR`) for the prefix in use, removes the `@reboot` line of the same
  prefix, never replaces another prefix's hook, and is undone by `--uninstall`. Written by hand it is,
  for the default prefix:

  ```sh
  # Start Önvizit once per container start, at the first login (fallback: prefer the platform's start command).
  if [ ! -e /run/onvizit-boot.done ] && [ -x /opt/onvizit/bin/onvizitctl ]; then
    if [ "$(id -u)" = 0 ]; then touch /run/onvizit-boot.done; /opt/onvizit/bin/onvizitctl boot >/dev/null 2>&1; fi
  fi
  ```

  `/run` is emptied when the container starts, so the guard lets it run once per start; logins by other
  accounts skip it. With `--prefix /data/onvizit` both paths read `/data/onvizit/bin/onvizitctl`. An sshd `ForceCommand` can call the same `boot` command before the login shell.

## Kiosk browser (Chrome)

Start the booth machines' Chrome in kiosk mode with autoplay allowed, so the assistant's voice and video
play without a tap:

```sh
google-chrome --kiosk --autoplay-policy=no-user-gesture-required \
  --user-data-dir=/var/lib/onvizit-kiosk https://<pod-ip>:<booth-port>
```

- **HTTPS (default).** The certificate is issued by the kit's own CA: trust the CA once on each kiosk.
  `onvizitctl access ca > /var/tmp/onvizit-kit-ca.crt` prints it with its SHA-256 fingerprint; copy it to the
  kiosk and import it as a trusted root (Windows, macOS, ChromeOS and Linux steps, and the microphone policy
  `AudioCaptureAllowedUrls`: `docs/handoff/kiosk-access.md`). With the hospital's own certificate
  (`--tls-cert`, `--tls-key`) nothing is needed. The microphone works because the page is secure.
- **HTTP (`--scheme http`).** Browsers keep the microphone off on plain HTTP pages. Add
  `--unsafely-treat-insecure-origin-as-secure=http://<pod-ip>:<booth-port>` to the command line above; the
  installer prints the exact line. Without it the booth works by typing only.

## Models

The bundle carries no model weights. The model runs on the pod's own model server (an OpenAI-compatible
endpoint on the GPU, with its MIG instance assigned there); its weights stay in that server's own storage
and are loaded by it. Önvizit only calls its address, which is entered in the admin panel (*Ayarlar →
Model*). Until then the health report lists the model as `not configured`.

### Model name, allow list, thinking and output budgets

Önvizit has no built-in model name. Until `model.name` is set, no model call is made at all: every lane
answers with its rules path (as when the model server is down), the inference log says
`model_call_refused lane=<lane> error=model_not_configured` and *Bağlantılar* shows the model row as
*Yapılandırılmadı*. Set the name the hospital gave for Önvizit (never another model on the same server):

```sh
onvizitctl settings set model.api_style chat_completions             # or responses; as the server speaks
onvizitctl settings set model.name <model-name>                      # a text setting: as typed
onvizitctl settings set model.thinking off                           # the default; see below
```

`model.allowed_names` is optional. Empty (the default) puts no limit on the name. Set it to pin the pod to
the names it may use: from then on any other name is refused when it is saved (`refused: model_not_allowed`,
in the panel "Bu model adı izinli modeller listesinde yok") and, should one arrive another way, refused
before any request is sent (`error=model_not_allowed`; *Bağlantılar*: *Model izinli değil*). Set the list
before the name:

```sh
onvizitctl settings set model.allowed_names '["<model-name>"]'      # a list: JSON
onvizitctl settings set model.name <model-name>
```

A model that thinks before it answers spends most of a lane's timeout thinking. `model.thinking` (`off` by
default) sends `chat_template_kwargs: {"enable_thinking": false}` with every request (chat completions and
responses alike); `on` sends `true`. `model.thinking_lanes` turns it on or off for single lanes, ahead of
`model.thinking`, for example for the doctor note and the story only, which have the long summary timeout:

```sh
onvizitctl settings set model.thinking_lanes '{"note": "on", "story": "on"}'
```

`model.extra_body` is a JSON object merged into every request (one level deep for objects), for a field the
server needs that has no setting of its own. It may not set `model`, `messages`, `instructions`, `input`,
`stream` or `prompt`, and is at most 4096 bytes. Its values under a key named like a key, token, secret or
password are hidden in the audit log and in `onvizitctl settings get`. If the server refuses
`chat_template_kwargs` or an extra field (an HTTP 400 that names it), those fields are dropped for that
endpoint and the request is sent once more without them (`model_extra_fields_refused` in the inference
log).

`model.max_output` is the `max_tokens` a lane's request is sent with, so a model that runs on cannot use
up the timeout. It is empty by default: every lane keeps its own per-request sizing (the extraction budgets
by answer kind, the ranker's, the rank plan's and the translation's short answers). A lane named here is
sent with its value, the others keep theirs. Turning thinking on for a lane needs room for the thinking
too:

```sh
onvizitctl settings set model.max_output '{"planner": 256, "extraction": 1500, "note": 4000, "story": 4000}'
```

Only the answer (`message.content`, or the responses `output_text`) is read. A `reasoning_content` or
`reasoning` field, and reasoning items of the responses API, are never read, logged or kept; their tokens are
counted in `onvizit_inference_model_tokens_total{kind="reasoning"}` only.

Between two answers the patient waits at most `model.interactive_budget_ms` (3500) for a model call: the
planner, the ranker, the reading of one answer, the reading of a reply's other words (the next question
depends on it), a list name, a follow-up or side reply, a translation. Past
it the booth goes on with its rules and the api log says
`interactive_budget_cut lane=planner path=/internal/plan budget_ms=3500 latency_ms=...`; the speech service
stops its model call 0.3 s earlier, so the slot is free again. In every booth request but the story turn
(`POST /sessions/{id}/narrative`) a reading of the story (the late read of a turn the model had not read, a
turn queued while the GPU warmed) is waited for no longer than the budget either, counted from the start of
the request: the rules' reading stands, `interactive_budget_cut lane=extraction` is logged, and the model's
reading is merged when it comes. The story turn's own reading is not bound by it (owner decision 159: it is
waited for up to the extraction deadline).

The end of the confirmations (the step to the story screen) waits for the model's note and story at most
`model.summary_budget_ms` (6000; owner decision 207), not the lanes' `previsit_text_deadline_s`. Past it
the api log says `summary_budget_cut lane=note budget_ms=6000 latency_ms=...` and the story screen shows the
signed template text made from the answers; the patient approves that, and the row keeps exactly what was
approved. The model's note, when it comes, is added to the row for staff only (`_onvizit.model_note`,
marked "Model tarafından yazılmış not. Hastanın onayladığı metin değildir.", shown under the story in the
admin panel's record view); it never replaces the approved text.

All of these are also on the panel under *Ayarlar → Model* and apply within 15 seconds, with no restart.
The bootstrap file's `[defaults.model]` (`name`, `allowed_names`, `thinking`) are first-start values only.

### What each lane sends (API style `chat_completions`)

Every call is `POST <model.base_url>/v1/chat/completions` with OpenAI fields only: `model` (*Model adı*),
`messages` (one `system` message with the lane's prompt, one `user` message with the lane's JSON payload),
`temperature: 0`, `max_tokens` (`model.max_output`), `chat_template_kwargs.enable_thinking` (`model.thinking`)
and, for structured output, `response_format`. No other vLLM-only field (`structured_outputs`, `guided_json`)
is sent unless `model.extra_body` adds it.

| Lane (log `lane=`) | `max_tokens` | Structured output | Timeout setting (default) |
|---|---|---|---|
| ranker | 24 (v1) / reasoned plan | `{"answer": <one eligible id>}` or the plan schema | its own deadline (0.8 s; static order after) |
| planner | 256 | `{"add_items": [ids]}`, ids an enum of unplanned items | `model.timeout_ms.planner` (20000) |
| extraction, interpret, list_name | `model.max_output.extraction` (256 for a reply's words, four times it for the opening story, at most 1500) | facts with `item_id` enums and quotes, at most one per item shown (a reply: 6) | `model.timeout_ms.extraction` (25000) |
| note, story, summary | `model.max_output.summary` (1500) | sentences that cite fact ids | `model.timeout_ms.summary` (45000) |
| judge | 8 | `{"answer": "evet" \| "hayir"}` | `model.timeout_ms.summary` |

How the schema is asked for is `model.json_mode`: `json_schema` (default; `response_format` `json_schema`,
`strict: true`), `json_object` (`response_format` `json_object` and the schema in the system message) or
`off` (the schema in the system message only). The schema sent leaves out keywords guided decoding refuses
(`uniqueItems`, `format`, `minProperties`, ...); the whole schema is still checked on our side. When the
server answers 400 to a `response_format`, that lane steps down one mode by itself (logged as
`model_json_mode_stepped_down`) and keeps the lower mode once it answers. An answer is read after a
`<think>` block or a ```json fence. The api waits for a lane 3 s longer than its timeout (twice the timeout
for the note and the story: the draft and the judge), so the lane's own answer, or its fallback, arrives
first.

An extraction answer cut at its budget (`finish_reason=length` on its `model_call` line, with a
`model_answer_truncated` line) keeps the complete facts written before the cut; with none it is asked once
more for at most three short ones (`onvizit_inference_extraction_truncated_total{action}`). An answer waits for
the model's reading of its words only when they name a red flag of the department: a reply the rules read in
full ("hayır", "evet", "bilmiyorum", a number, an option's words) makes no extraction call, and any other free
text is read after the answer is stored (`ONVIZIT_REPLY_EXTRACTION`, `auto` by default; `always` makes every
typed reply wait). Whether the doctor's note asks the model is `model.note.model_text`: `auto` (default) stops
asking after three notes in a row kept under half of their model sentences (the next 20 notes are the template
text), `off` never asks, `on` always does.

A model endpoint that keeps answering 4xx (a wrong key, no credit, a wrong model name, a quota) is counted per
lane: after 5 within 5 minutes (`ONVIZIT_LLM_CLIENT_ERROR_ALERT_AFTER`, `ONVIZIT_LLM_CLIENT_ERROR_WINDOW_S`) one
ERROR line `model_client_errors_repeated lane=... error=http_402 count=5 window_s=300` is written per window,
`onvizitctl health` warns (`model.client_errors repeated_4xx lanes=extraction`) and the admin panel's
Bağlantılar page says which lane. A 401, 402, 403, 404 or 429 counts against the breaker like a 5xx; a 400 the
JSON-mode step-down handles does not. The booth goes on with the rules meanwhile.

Every model call is one line in `var/log/inference.log`, with no prompt or answer text:

```
... INFO onvizit.inference.model model_call lane=planner json_mode=json_schema http_status=200 latency_ms=6120 attempts=1 completion_tokens=41 finish_reason=stop
... WARNING onvizit.inference.model model_call lane=extraction json_mode=json_schema http_status=400 error=http_400 latency_ms=95 attempts=3
... WARNING onvizit.inference.model model_schema_invalid lane=note pointer=/sentences/2/fact_ids/0 keyword=enum
... WARNING onvizit.inference.text text_sentences_rejected lane=story outcome=rejected codes=term_not_in_facts:2,too_long:1 kept=0 total=3
... WARNING onvizit.inference.extraction extraction_chunks_late lane=extraction late=1 chunks=3
```

Errors the speech service did not handle, a lane's own 5xx, calls refused before they reached the model and an
opened breaker are logged too (no text):

```
... ERROR onvizit.inference unhandled_exception path=/internal/extract exception=FileNotFoundError file=body_sites.py:372:_load
... ERROR onvizit.inference lane_failed lane=ranker http_status=502 error=breaker_open outcome=error latency_ms=3
... WARNING onvizit.inference.model model_call_refused lane=ranker error=breaker_open latency_ms=0
... ERROR onvizit.inference.model model_breaker_opened lane=followup error=timeout attempts=5
```

Each service loads its lexicons at start (`content_unreadable file=... error=...` in its log when one cannot be
read), and `onvizitctl health` runs the same check for the api and the speech service, each with its own
environment and from another working directory (`content: fail content_unreadable service=... file=...`).

The api logs every lane call and every note and story text it was given in `var/log/api.log`, with no text:

```
... INFO onvizit.api.inference inference_call lane=extraction path=/internal/extract deadline_ms=28000 outcome=responded detail=ok latency_ms=8104 degraded=no
... WARNING onvizit.api.model_text model_text lane=note outcome=invalid mode=mixed pointer=/sentences/0 keyword=line rejected=-
```

A note or story whose every model sentence the guards replaced is the MEDLOG outcome `rejected` with
`schema_valid` true (the answer fitted its schema; `text_sentences_rejected` names the guards' codes). When more
than 30 % of the model's sentences fail a grounding guard, all of them are replaced; a sentence that is only too
long is replaced alone. Extraction reads a long catalogue in chunks of 60 at once; each chunk has the extraction
timeout, so a server that works on a few calls at a time is waited for.

## Connecting the hospital's local services

Önvizit loads no model of its own on the pod: it calls the speech and model services the hospital already
runs, usually on loopback. Ask the hospital which address and port each service listens on; everything below
is entered in the admin panel (*Ayarlar*) and applies within 15 seconds, with no restart. `<port>` stands for
the service's own port.

An address may be a host name, such as an HTTPS name behind a wildcard certificate: it is taken when every
address the name resolves to is loopback or private (`10/8`, `172.16/12`, `192.168/16`, `fc00::/7`). A name
with a public address among its answers, or a link-local one (`169.254/16`), is refused when it is set
(`refused: out_of_bounds`) and again on every connection, so DNS cannot move it off the pod; the connection
goes to the checked address and TLS still verifies the certificate for the name. To accept only certain
names, list them in the bootstrap file and restart:

```toml
[network]
allowed_hosts = ["<speech service name>", "<appointment service name>"]   # exact names; empty: any private name
```

The end of a visit waits up to 20 seconds for the model's doctor note and story, then writes the signed
template texts instead (the patient is never kept waiting longer). A slower model needs more: set it in the
bootstrap file (`[api]`, 0.1 to 120 seconds; the variable `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` is the same
setting) and restart the API:

```toml
[api]
previsit_text_deadline_s = 25
```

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

## The appointment service by settings

The booth finds the patient's appointments of the day from the hospital's appointment service (contract
section 5). Its address, key and shape are runtime settings: *Ayarlar → Randevu servisi* in the panel, or
`onvizitctl settings set` on the server (next section). Nothing about the service is in the release, and
every default is the canonical shape, so a service that already answers it needs only the first three
lines below. Ask the hospital's integration team for the address, the key and one example request and
answer (with a test identity), then set:

```sh
onvizitctl settings set appointments.adapter http
onvizitctl settings set appointments.url http://<address>:<port>/<path>     # loopback or the hospital network only
onvizitctl secrets set appointments.api_key --from-file /root/appointments.key   # write-only; never on a command line
# a gateway that drops Authorization: the header it keeps, and the word before the key (empty: the key alone)
onvizitctl settings set appointments.auth_header <Header-Name>
onvizitctl settings set appointments.auth_prefix ""
# a body of its own: {tc} is the number, {date} the day (YYYY-MM-DD), {date_fmt:%d.%m.%Y} the day in that form
onvizitctl settings set appointments.request_template --from-file /root/request-template.json
onvizitctl settings set appointments.method POST                             # or GET (the body is still sent)
# where its answer keeps each field: canonical path -> its path (contract section 5.1)
onvizitctl settings set appointments.field_map --from-file /root/field-map.json
onvizitctl settings set appointments.patient_scope appointment               # patient fields inside each appointment
onvizitctl settings set appointments.date_formats '["%d.%m.%Y", "iso"]'       # iso, iso_datetime or strptime formats
onvizitctl settings set appointments.doctor_optional true                    # it sends no doctor name
onvizitctl settings set appointments.synthesize_id true                      # it sends no appointment id
```

A template file holds one JSON object, for example `{"query": {"idNo": "{tc}", "day":
"{date_fmt:%d.%m.%Y}"}}` (made-up names: use the service's own). In `appointments.field_map` the `patient.*`
paths are read inside each appointment when `patient_scope` is `appointment`, and at the root where an
appointment has none. Without an appointment id each appointment gets a stable one made from the number,
the day, the time and the department (`OV1-…`, contract section 5.1), so one row per appointment still holds;
the owner's side can compute the same id.

Check it with *Bağlantıyı dene* (the request without a number: `401`/`403` is a refused key, `405` a wrong
method), then with an acceptance test identity at the booth. `GET /healthz/profile` shows
`appointments_last` and `appointments_fault`: `auth` (401/403: key or key header), `request` (400, 405, 415,
422: body template or method) or `response` (the answer could not be read: field map, date formats, a
missing id or doctor). Every change, from the panel or the shell, is an admin audit row (`settings.update`,
an address by its host only; `secret.set` / `secret.rotate` with the name only).

## Settings from the shell

The panel's runtime settings can be read and set on the server, for on-site staff who cannot sign in to the
panel yet (see *Clock behind and no NTP yet*):

```sh
onvizitctl settings get                         # every key and its value; (changed) marks the panel's
onvizitctl settings get appointments.url        # one value as JSON
onvizitctl settings set model.base_url http://127.0.0.1:<port>
onvizitctl settings set stt.timeout_ms 9000     # numbers, true/false, null, lists and objects are JSON
onvizitctl settings set tts.body_template --from-file /root/tts-body.json   # - reads standard input
onvizitctl secrets set stt.api_key --from-file /root/stt.key                # a key of the panel's store
```

`--from-file` is opened by whoever runs `onvizitctl` (root included) before the command switches to the
service account, so a root-owned 0600 file works.

A text setting takes the value as typed; every other kind is JSON. The value is checked exactly as the panel
checks it (bounds, rules across keys, addresses on the pod's own network); a refused value changes nothing
and says why (`refused: out_of_bounds (appointments.url)`). A live setting applies within 15 seconds; the
`access.*` and `database.*` keys are applied by a restart and stay with the installer. `secrets set` with a
dotted name (`appointments.api_key`, `previsit_query.token`, `model.api_key`, `stt.api_key`, `tts.api_key`, `mascot.generator_key`,
`elevenlabs.api_key`, `higgsfield.api_key`) writes the panel's write-only store, read from a file or a hidden
prompt, never an argument, and never shown again; an `ONVIZIT_*` name writes the bootstrap secrets file as
before. Each change is audited like the panel's, with the realm `local-cli`.
### Certificates of the hospital's HTTPS endpoints

The hospital renews its certificates on its own schedule. `onvizitctl health` (`certificate.<endpoint>`) and
the *Bağlantılar* page (*Uç nokta sertifikaları*) read each https endpoint's certificate (model, speech to
text, text to speech, appointment service) and warn 21, 7 and 1 days before it expires. An expired
certificate is refused (fail closed): speech to text then fails and the booth says so and lets the patient
type. To keep using the service until the hospital renews it, an admin pins the key it still presents:
copy the SHA-256 shown on *Bağlantılar* (or in `onvizitctl health`) into *Ayarlar* → the endpoint's
*Sertifika anahtarı sabitleme* (`stt.tls_pin_sha256`, `tts.…`, `model.…`, `appointments.…`; audited like
every setting). Then only that key is accepted past expiry; the host name and the chain to a trusted root
are still checked. A valid certificate is used as always. Clear the pin once the new certificate is in.

The hospital's systems fetch the approved pre-visit record with `GET /api/v1/previsit` (contract section 17),
from the hospital network only, with the token `previsit_query.token` (at least 32 characters) as
`Authorization: Bearer <token>`:

```sh
head -c 32 /dev/urandom | base64 | tr -d '/+=' > /root/previsit-query.token
onvizitctl secrets set previsit_query.token --from-file /root/previsit-query.token
```

### Retention rounds

The API deletes research records past `research.retention_days` (every 6 hours) and conversation traces and
line reports past `traces.retention_days` (hourly); the speech service deletes session clips past
`ONVIZIT_SESSION_CLIP_RETENTION_DAYS` (hourly). Each round leaves its last run in `var/run/jobs/<job>.json`
(times, outcome, counts and an error class name only), and `onvizitctl health` has one advisory check per
round: `retention.research`, `retention.traces`, `retention.session_clips`. `ok ran` gives the last run
without an error (`last_ok_at`, `hours_since`, what it deleted); `warn overdue` means no good run within the
round's period plus one hour; `warn last_round_failed` means the latest round failed after an earlier good
one; `fail never_ran` / `fail never_succeeded` means there is no good run at all (the service is down, or the
folder cannot be written); `skipped not_scheduled` is a round this installation does not run (the research
round without the pre-visit flow). The checks never change the exit code. The admin panel shows the same as
pod alerts and lists every round's last run under *Bağlantılar* → *Sunucu durumu* → *Saklama süresi işleri*.
Look in `var/log/api.log` (`research_retention_round_failed`, `trace_retention_round_failed`) or
`var/log/inference.log` (`session_clip_purge_failed`) for the cause.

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
| `README-install.md`, `docs/` | this guide, the on-prem runbook, kiosk access and admin sign-in |
| `BUNDLE.json`, `BUNDLE.env`, `SHA256SUMS` | version, minimum glibc, Python, schema head, clip count, knowledge hash, the clip manifest and video index a media pack must match; checksums of every file |

Never in a bundle: secrets, keys, certificates, hospital data, model weights, the raw examination form.
The build fails when its forbidden-content scan finds any of them. Only what the server runs: no tests,
fixtures, sourcemaps, TypeScript sources, development packages, cloud-only configuration (Keycloak,
GlitchTip, Unleash, Caddy, OpenBao, compose files) or media packs, and the Python runtime without its test
suite, Tcl/Tk, headers, static and shared libpython, pip, 2to3 and pydoc topics. `bundle_tools.py contents`
(an allow/deny list) fails the build when such a path comes back.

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

## Test patients and department routing from the shell

While the panel cannot be signed into (see *Clock behind and no NTP yet*), both can be set as root:

```sh
# acceptance test patients (owner decision 99): the booth answers them itself, never the appointment service
onvizitctl acceptance-patient add --label kabul-1 --department kardiyoloji --time 10:30 --tc-file - < /root/tc-1.txt
# a child's visit (a parent answers, the child's wording): give the age or the birth date, and the sex
onvizitctl acceptance-patient add --label kabul-cocuk --department pediatri --age 6 --sex F --tc-file - < /root/tc-2.txt
onvizitctl acceptance-patient list          # T.C. masked: the last two digits only
onvizitctl acceptance-patient remove --label kabul-1
```

The T.C. number comes from a file (`-` reads standard input; the root shell opens the file, so it may stay
root's own), never as an argument, and must pass the checksum, on a test pod too. `--department` is a question
pack's code; the appointment is `TEST-<label>` today, with an optional `--first-name`, `--last-name`, `--doctor`,
`--sex F|M` and `--age N` or `--birth-date YYYY-MM-DD` (without them the booth asks the age and sex, as for an
adult; a paediatric test visit needs the child's age).

The appointment service sends its own department code and name. They are matched to a question pack whatever the
capitals or Turkish letters ("KARDİYOLOJİ" = "kardiyoloji"), without "Polikliniği", "Kliniği", "Bölümü" and the
like, and a numeric code without its leading zeros. A department that matches nothing is interviewed with the
general pack (the requested code stays in the record), and `onvizitctl health` and the panel's *Bölüm formları*
page list those of the last 7 days with counts. Map them there or here:

```sh
onvizitctl department-route list                                         # aliases, routes, unmapped (7 days)
onvizitctl department-route set --match "KALP DAMAR POLİKLİNİĞİ" --pack kardiyoloji
onvizitctl department-route set --match 0731 --pack dahiliye             # a numeric service code
onvizitctl department-route remove --match 0731
onvizitctl department-route discovered                                   # departments learnt from lookups
```

No department list is needed from the hospital: every lookup that returns appointments records each
department they name (its code and name only, with the first and last day seen and a count; nothing of the
patient, the appointment, its time or the doctor). A department whose name is a pack's name or part of it
("İç Hastalıkları" of "Dahiliye (İç Hastalıkları)") or a known other name ("Cildiye", "KBB", "Göğüs
Hastalıkları ve Tüberküloz") is routed at once by an automatic alias (audited as `forms.alias_auto`; *Geri al*
on *Bölüm formları* takes it back for good). The others stay on the general pack and are listed there as
*Yeni görülen bölümler*, with the suggested pack one click away.

When the hospital does hand over its whole department list (CSV with the service code, the numeric id, the
name and whether it is in use), it is imported once, and its routes win over the automatic ones. Keep the file
outside the installation; nothing of it is stored but the routes:

```sh
onvizitctl department-route import /root/bolumler.csv --dry-run            # the table; changes nothing
onvizitctl department-route import /root/bolumler.csv --pack-column pack   # with a column of chosen packs
onvizitctl department-route import - --columns code=KOD,id=NO,name=AD,active=DURUM < /root/bolumler.csv
```

Each department in use gets a route to its pack (the pack column, else one from its name), its numeric id and
the imported examination form of the same code, id or name; the panel's *Bölüm formları* page then lists the
departments with a form, without a form and without a pack, and the forms no department names. If the
appointment service sends the numeric id, map that field to `appointments[].department.id` in
`appointments.field_map`, never to `department.code`: ids and service codes overlap.

## Acceptance (go-live check)

```sh
onvizitctl acceptance --identities /root/acceptance-ids.json
```

One pass/fail table: every health check, both panels and the admin sign-in, the booth bundle (`booth bundle: no staff
call` fails if any file the booth serves still names the removed "Görevli çağır"), one scripted interview per entry
of the file through the booth (T.C. → appointment → consent → complaint → every question → story approved →
done; use one identity per department, three for go-live), and the admin panel's checks of each written row
(form JSON against its field map, page, red, story, ICD block, revision history). The file stays outside the
bundle: `{"kardiyoloji": {"tc": "<11 digits>"}, ...}`, people the appointment service (or its stand-in while
commissioning) has an appointment for today. Numbers are never printed. Exit 0 only when every row passes.

### Model evals (`onvizitctl eval --lane all`)

Each model lane's shipped eval set against its bounds in `evals/thresholds.yaml` (`acceptance --evals` adds
one row per lane). The model is called as the booth calls it: `model.base_url`, `model.name`,
`model.api_style`, `model.thinking`, `model.extra_body`, `model.max_output` from the runtime settings (the
panel or `onvizitctl settings set`) and the key of `onvizitctl secrets set model.api_key`; the api must be
running. A name off `model.allowed_names` is refused (`model_not_allowed`), nothing is sent. To try another
endpoint once, export `ONVIZIT_LLM_BASE_URL` and `ONVIZIT_LLM_MODEL` (also `ONVIZIT_LLM_API_KEY`,
`ONVIZIT_LLM_PROVIDER`, `ONVIZIT_LLM_THINKING`) in the same shell: they win for that run (root's too, the
wrapper hands them to the service account), the allow list still holds. The first line says which was used
(`model endpoint: settings` or `env`); the key and the endpoint's address are never printed.

## Hardening drills

Run on the server before go-live, while the pod is in the *commissioning* phase (each drill refuses a pod in
production unless `--force`). Each runbook has the recorded run, its numbers and the exact commands:

| Drill | Command | Runbook |
| --- | --- | --- |
| Load: N virtual kiosks of synthetic visits | `scripts/ops/load_test.py` | [docs/runbooks/load-test.md](../runbooks/load-test.md) |
| Chaos: model lane and speech-to-text unreachable | `scripts/ops/chaos_drill.py` | [docs/runbooks/chaos-drill.md](../runbooks/chaos-drill.md) |
| Restore: backup, canary rows, restore, checks | `onvizitctl db drill --yes` | [docs/runbooks/restore-drill.md](../runbooks/restore-drill.md) |
| Alerting without Prometheus: error and latency burn over 1 h and 6 h | `onvizitctl slo` | [docs/runbooks/slo-burn.md](../runbooks/slo-burn.md) |
| Where a visit broke: the step chain and the first failing check of a trace | `onvizitctl trace explain <trace-id>` | [contract section 17](../contracts/onprem-v1.md) |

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
| 13 | our own processes or data did not become ready (the message names the checks; an outside service only with `--require-external`) | `onvizitctl health --ready`, then the logs in `/opt/onvizit/var/log/` (and `journalctl -u 'onvizit-*'` under systemd) |

- A failed run prints the path of its full log. A successful one keeps it as `var/log/install-<time>.log`.
- `glibc X, but the bundle's compiled parts need glibc Y`: build the bundle with `--glibc-ceiling X`.
- `port N ... in use by another program`: leave out `--booth-port`/`--admin-port` and let the installer
  pick, or free the port.
- The links show an address the kiosks cannot reach: run again with `--public-host <address>`, or, in a
  container whose ports the platform maps elsewhere, with `--public-booth-url`/`--public-admin-url` (see
  *Container: ports and outside addresses*).
- Every one-time code is refused: see *Clock behind and no NTP yet*.
- `onvizitctl status`, `onvizitctl restart`, `onvizitctl health` work as root through the wrapper; they run
  as the service account.
