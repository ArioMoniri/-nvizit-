# Installing v1.0.0 on the hospital pod

This is the v1.0.0 install guide: a fresh install, and an upgrade from kit 3c, 3e or 3f. Both bring the full
media pack, so the booth keeps its voice and video. For the details behind each step (the installer's
options, the ready gate, the layout, the bundled database, the outside services), see
[install.md](install.md). This guide only adds what is new for v1.0.0.

Placeholders: `<server>` is the pod's address, `<operator>` the account you copy files with, `<v>` the
version (`1.0.0`), `<pack>` the media pack id (12 hex characters, named in the
[release notes](../release/v1.0.0.md) and by the installer itself). Ports, paths on the site, model names
and keys are never written in this repository: take them from the site's own records.

Run every command on the server as root (drop `sudo`, as in install.md).

**Run every installer with `bash`.** On the pod, `sh` is dash, and the installer inside the bundle stops there with
"Illegal option -o pipefail". Use `bash install.sh …` and `bash onvizit-<v>-linux-x86_64.run …`, or run the
installed copy directly (`/opt/onvizit/current/install.sh …`), never `sh /opt/onvizit/current/install.sh`.

## 0. Before you start

- **Pick a quiet hour.** An upgrade stops the booth for a few minutes (migrations and the restart).
- **The media pack must fit the kit.** v1.0.0 has its own clip manifest, so the pack is
  `onvizit-media-<pack>.tar`, where `<pack>` is the first 12 characters of the kit's clip manifest sha256
  (`BUNDLE.json` › `clip_manifest_sha256`). A pack for another manifest is refused, and nothing changes.
  The installer prints the pack it expects. **Never upgrade to v1.0.0 with `--no-media`**: kits 3c and
  earlier ship with the Turkish-only pack, so the booth would lose the en/ar/ru, Vida and Vela clips.
- **Have a backup.** `onvizitctl db backup` (on kits 3c to 3f; `--verify` arrives with v1.0.0). The upgrade takes its own backup before the migrations
  too (`var/backups/pre-<v>.dump`). Keep the path it prints: a rollback after migrations needs it.

## 1. Get the kit (a computer with GitHub access)

```sh
scripts/ops/move-kit.sh --release v<v> --bundle --media <pack> --to <operator>@<server>
```

This makes one file, `onvizit-kit-<v>.tar` (the install file, the full media pack and their checksums), and
copies it to the server's `/var/tmp`. move-kit downloads the media parts from `media/pack`, resumes and
re-checks each one against `<pack>.tar.parts`, and joins them. Without `--to`, it only downloads, checks and
packs (`--out kit`), and you copy the file yourself.

On the server, check and unpack it:

```sh
cd /var/tmp && sha256sum -c onvizit-kit-<v>.tar.sha256 && tar --no-same-owner -xf onvizit-kit-<v>.tar
cd onvizit-kit-<v>
```

## 2a. Fresh install

```sh
bash install.sh                                          # checks every file, installs, imports the media pack
onvizitctl admin create-first --username <alias>       # first admin: prints a one-time password once
```

The kit's `install.sh` installs with the bundled PostgreSQL (`--local-db`). For the hospital's own
PostgreSQL, run the `.run` file instead, as in install.md › *Without questions*, with `--media`. Then sign in to the admin panel and enter the services in
*Ayarlar* (step 3 below).

## 2b. Upgrade from kit 3c, 3e or 3f

```sh
onvizitctl media status          # note the pack in use (3c and earlier: the Turkish-only pack)
readlink /opt/onvizit/current    # note the running release: the rollback target (kits 3c-3f have no `release list`)
bash install.sh --upgrade          # the kit's install.sh passes --media itself; check that it says so
```

The upgrade installs v1.0.0 beside the running release. It backs up the database, runs the migrations,
switches, imports the v1.0.0 media pack, starts the services and waits on the ready gate. If the kit has
media deltas, it applies them after that. If our own processes or data do not come up, it switches back by itself (exit 13).
An outside service that is down (model, speech, appointments) never blocks the switch: it is printed as a
`WARNING` at the end.

**The pack must fit before the start.** The ready gate includes `voice.clips` (once the hotfix line is
merged into the train): in production, a release that can't serve a clip doesn't become ready, and the
upgrade switches back. A full pack given with `--media` is imported before the services start, so it
counts. Deltas the kit applies afterwards don't. So for v1.0.0, use the **full** pack of the release's clip
manifest, not an older pack plus deltas. If you only have a delta, apply it with `onvizitctl media
apply-delta` **before** `install.sh --upgrade`, as in the kit 3f note (`docs/handoff/install-3f.md`).

**If you ran the `.run` file by hand**, give the pack explicitly:

```sh
bash onvizit-<v>-linux-x86_64.run --upgrade --media onvizit-media-<pack>.tar
```

### Keep the voice: the clip check (issue #430)

On kits 3b and 3c, the speech service looked for clips under a `clips/` sub-folder, while the media pack
holds them flat. After an upgrade, every pre-rendered clip then answered 404, and the booth showed a moving
mouth with no sound, while `onvizitctl health` still passed. v1.0.0 must carry the fix (f298e7d9, on the
hotfix line for kit 3e): the speech service reads the pack's clips directly, and clips it renders itself
are kept in `var/clip-store`, outside the release and the pack, so `media import` no longer wipes them.

**Check it after every install or upgrade.** With the hotfix line merged, `onvizitctl health` does it:

```sh
onvizitctl health | grep voice.clips    # want: ok  voice.clips  served source=pack ... clip=ok video=ok
```

`voice.clips` fetches one clip of the manifest in use from the speech service, and one line video from the
booth gateway. `clip_not_served` or `video_not_served` fail in production. On a release without that check,
do it by hand:

```sh
onvizitctl media status                                   # the v1.0.0 pack, its clip and video counts
sha=$(grep -o -m1 '"[0-9a-f]\{64\}"' /opt/onvizit/var/media/clips-manifest.json | tr -d '"')
curl -sk -o /dev/null -w '%{http_code}\n' "https://<server>:<booth port>/api/v1/clips/$sha.mp3"   # 200
```

Then play one line on the booth monitor itself (decision 198). If the answer is 503 or 404:

```sh
onvizitctl media import - < /var/tmp/onvizit-kit-<v>/onvizit-media-<pack>.tar && onvizitctl restart
```

and try again. If it still fails, the kit does not have the fix: roll back (step 7) and report it on #430.

## 3. Settings to check after install

Read each setting with `onvizitctl settings get <key>`, or look in *Ayarlar*. Set a missing one in the panel,
or with `onvizitctl settings set <key> <value>`. Each change is audited.

| Setting | What it should be | Why |
|---|---|---|
| `model.name` | the model the owner designated (from the site's records; never written here) | an empty name means no model call: the booth uses its rules alone |
| `model.allowed_names` | a list holding only that name | decision 174: any other name is refused before a request is sent |
| `model.thinking` | `off` (and `model.thinking_lanes` empty) | the designated model must answer without thinking first |
| `model.interactive_budget_ms` | `3500` (the default) | the patient never waits on the model longer than 3.5 s (decision 174) |
| `voices.viva.on_prem_voice` | a **female** voice of the hospital's text-to-speech service | Viva's live lines, such as the read-back (decision 183) |
| `voices.vida.on_prem_voice` | a **male** voice of the same service (added with #426) | Vida speaks the told-confirmation lines (decision 202) |
| `voices.vela.on_prem_voice` | a **female** voice, different from Viva's | Vela speaks every unscripted line (decisions 172, 177) |
| `stt.tls_pin_sha256`, `appointments.tls_pin_sha256` | the SPKI pin shown by `onvizitctl health` (and *Bağlantılar*) | the two certificates expire on 9 Jan 2027 (decision 185); clear each pin once the renewed certificate is in |
| `backup.copy_to` | empty for now, or an off-box folder when the site has one | decision 186: backups stay on the database volume for now |
| `voice.heard_pick_ms` | `1500` (the default) | when "what we heard" is off, a spoken option stays shown pressed this long before it is sent; a tap or a key replaces it (decision 208) |
| `voice.barge_level` | `0.12` to start (0.03–0.6), **tuned on the pod** | the microphone level at which the patient's speech stops Viva's voice (decision 210): raise it if her own voice cuts her off, lower it if she doesn't stop when the patient speaks |

The voices check refuses a voice of the wrong sex for a character, and warns when it doesn't know the sex.
Then check that Vida's voice is used:

```sh
onvizitctl health | grep voice.vida_on_prem   # want: ok  voice.vida_on_prem  set (advisory)
```

- `set`: his setting is used.
- `default`: the service's default male voice is used instead.
- `missing`: no male voice is known, and his lines fall to Vela, so fix `voices.vida.on_prem_voice`.

**Certificate pins (9 Jan 2027):**

- **Before the renewal:** `onvizitctl health | grep certificate.` shows each endpoint's days left and the
  SPKI sha256 it presents. That is the value for `stt.tls_pin_sha256` and `appointments.tls_pin_sha256`.
- **Once the hospital installs the renewed certificates:** `health` shows the new expiry. Clear each pin
  (*Ayarlar*, or `onvizitctl settings set stt.tls_pin_sha256 ""` and the same for
  `appointments.tls_pin_sha256`), and check `certificate.*` again.

Also check:

- **Restart without a login** (decision 187): the platform's restart policy or the
  `onvizitctl boot --foreground` entrypoint (install.md › *Container without systemd*).
- **Clock**: `onvizitctl health` › `host_clock` reads `ok` or `skew_covered`.
- **Backups**: `onvizitctl db backup --verify` writes a dump and reads it back; the pod-health alerts in
  the panel show the last backup's time.

## 4. Health

```sh
onvizitctl health            # every check; exit 0 when all pass
onvizitctl health --ready    # our own processes and data only (the installer's gate)
```

**Expected advisories** (warnings, not failures): `host_clock` shows the pod's clock offset (about
+634 s on 23 Dec) until the site's clock sync is fixed, and `certificate.*` warns as the speech and
appointment certificates near 9 Jan 2027 (decision 185).

In production, every line must pass: processes, database and its owner, keys, content, knowledge, clock,
certificates, retention rounds, and each outside endpoint (`endpoint.model`, `.stt`, `.tts`,
`.appointments`). An outside endpoint that fails is the hospital team's to fix. The booth carries on
without it (install.md › *The ready gate*), but go-live waits until it passes.

## 5. Model evals

```sh
onvizitctl eval --lane all
```

This runs each model lane's eval set (extraction, interpret, side_reply, followup) against the designated
model, using the `model.*` settings from step 3, and prints one pass/fail table. Every lane must pass. A
failing lane names its threshold; don't go live on a failing lane.

## 6. Acceptance

```sh
onvizitctl acceptance --identities /root/acceptance-ids.json
```

This produces one pass/fail table: every health check, both panels and the admin sign-in, the booth bundle
("no staff call"), the speech round trip, and one scripted interview per identity through the booth, with
the admin panel's checks of each written row. The identities file stays outside the repository and the kit.
Use at least three departments. Exit 0 only when every row passes. Afterwards, remove the test rows:
`onvizitctl test-data purge --dry-run`, then without `--dry-run`.

Then the checks done by people (issue #403):

- a 20-visit round on the designated model, with valid severities, before and after the upgrade, with the
  timings **split by route**:
  - `POST /narrative`: count, p50, p95, max, and every wait over 10 s with its trace id (decision 209);
  - `POST /answers` and `POST /confirmations`: count, p50, p95, max, and the `interactive_budget_cut`
    count.

  The bar for each route is p95 under 4 s;
- one visit per language (tr, en, ar, ru), with sound and picture checked **on the booth monitor** by a
  person (decision 198): Viva's clips and videos, Vida's follow-up questions and confirmations, and Vela's
  live lines, each in its own voice;
- the booth screens at the kiosk sizes.

## 7. Rollback

```sh
onvizitctl release rollback              # back to the previous release (= current/install.sh --rollback)
onvizitctl release rollback --to <v>     # another installed release (see: onvizitctl release list)
```

If the upgrade ran migrations, the rollback refuses and names the dump to restore first:

```sh
onvizitctl stop
onvizitctl db restore /opt/onvizit/var/backups/pre-<v>.dump --yes
onvizitctl release rollback
```

The imported media pack stays in `var/media`, but it fits only v1.0.0's clip manifest. After rolling back to
kit 3c, 3e or 3f, import that kit's own pack, so the older release has its clips:

```sh
onvizitctl media import - < onvizit-media-<old pack>.tar && onvizitctl restart
```

Then run the clip check from step 2b again. Rollback and upgrade never touch `var/pgdata`, `var/objects`,
`var/backups` or `etc/`.

## 8. After a healthy install

```sh
bash install.sh --upgrade --remove-kit     # or delete /var/tmp/onvizit-kit-<v>* by hand
```

Record the result (release, pack id, health, eval, acceptance) on the coordination PR, without patient data,
addresses or model names.
