# Kit 3f.1: install note for the hospital pod (draft)

> **State (23 Dec, 22:30 UTC):** kit 3f was installed and then **rolled back to kit 3e at 22:22** (the owner's OK;
> kit 3f's voice P0, #271). **Kit 3f.1 replaces kit 3f.** Install it only after the voice P0 fix has been verified on a
> booth visit. Until then the pod stays on kit 3e. Don't reinstall kit 3f.
>
> **Run every installer with `bash`.** On the pod, `sh` is dash, and the installer inside the bundle stops there
> with "Illegal option -o pipefail". Use `bash install.sh …` and `bash onvizit-<v>-linux-x86_64.run …`, or run
> the installed copy directly (`/opt/onvizit/current/install.sh …`, whose first line asks for bash), never
> `sh /opt/onvizit/current/install.sh`.

**Kit 3f:** `onvizit-2026.12.23-g7b6d7f8e76-linux-x86_64.run` (version `2026.12.23-g7b6d7f8e76`, 105,242,163
bytes, sha256 `b072f81f234a80ebca98909fc4d8641e20815e23050a13a9170597b2965b54dd`; CI artifact
`onvizit-2026.12.23-g7b6d7f8e76`). Its BUNDLE.env pins clip manifest `082bddd31a7c…9771` (checked on the file
itself), the same as the committed `content/clips/manifest.json` at 7b6d7f8e and the media delta's target. The bundle is built without clips (`CLIPS=0`), so its own verify line says "clips 0": that is expected,
because the clips come from the media delta below. Kit 3f.1 gets its own version and sha in the build side's
comment.

Below, `<v>` is the version of the kit being installed (kit 3f: `2026.12.23-g7b6d7f8e76`).

**Which kit:** the kit named in the build side's comment on #271: kit 3f (built
from `claude/kit-3f` at 7b6d7f8e, CI run 51434260651, bundle run 51434264938) or kit 3f.1 (kit 3f plus the P0 reader fix #463: an absent function,
such as no urine, no vision or no feeling, is never read as "no" on a red flag). Both have the same clip
manifest, so this note is the same for both.

Choose the media step by what `onvizitctl media status` shows, not by the kit's name:

| `media status` shows | Install | Media step (section 1) |
|---|---|---|
| `df07fc0a0a17` (kit 3c or 3e, never on 3f) | kit 3f.1 | the delta below, before the upgrade |
| `082bddd31a7c` (the pod as it is now: back on 3e after 3f, media kept by the rollback) | kit 3f.1 | none: skip section 1's `apply-delta` (applying it again would change nothing) |

Rounds (section 6) run on whichever kit is installed. After 3f.1, rerun the red-flag personas with an
absent function ("idrar yapamıyorum", "göremiyorum", "hissetmiyorum").

**Upgrades:** kit 3c, 3e or 3f on the pod. **Media:** one delta from `media/pack` (719c8915), applied on a pod whose pack is `df07fc0a0a17`
(kits 3c and 3e). Kit 3f's and 3f.1's clip manifest is **`082bddd31a7c`** (`claude/kit-3f` at 7b6d7f8e, the final head, with
revision 41). Read the kit's own manifest before anything else, and go on only if it is that one.

```sh
cd /var/tmp/onvizit-kit-<v>          # the unpacked kit (step 1)
run=$(ls onvizit-*-linux-x86_64.run); v=${run#onvizit-}; v=${v%-linux-x86_64.run}
lines=$(head -n 40 "$run" | sed -n 's/^lines=\([0-9]*\)$/\1/p' | head -n 1)
tail -n +"$lines" "$run" | tar -xzOf - "onvizit-$v/BUNDLE.env" | grep '^CLIP_MANIFEST_SHA256='   # as move-kit reads it
```

| Kit's clip manifest | Delta to apply | Adds | Size | sha256 | Result |
|---|---|---|---|---|---|
| `082bddd31a7c` | `onvizit-media-delta-df07fc0a0a17-082bddd31a7c.tar` | 121 clips: T.C. lines 32, revision 38 port 64, revision 40 5, hearing 16, revision 41's "Kaç kız, kaç erkek?" 4 (decision 214) | 9,953,280 | `1a80b7c3…6239` | 893 clips, 38 videos, 190 masters |
| anything else | **stop**: ask the media agent before installing | | | | |

The delta also has a two-step form (`df07fc0a0a17-767cccd2edb9`, `ac0aa821…f79f`, then
`767cccd2edb9-082bddd31a7c`, `e596020c…fc69`), which gives the same media. Checked on the real `df07fc0a0a17` pack with the hotfix line's
`onvizitctl`, single delta and steps alike: the counts above, with the same files both ways. Each
delta a second time changes nothing. The media stays bound to the release it was imported for, and a `082bddd31a7c`
release uses it too.

The summary notepad clips (`scenes.notepad_turn`, `scenes.notepad_full`, decision 210) ship inside the
booth app, not in the media pack, so they need no media step.
The kit adds: the T.C.-screen lines' clips, revision 40, Vida's told-confirmation lines (live, decision
202), the notepad turn and full-page clips, and the `voice.heard_pick_ms` and `voice.barge_level` settings.

`<v>` is the kit's version (above). `<server>` is the pod. No addresses, ports, site paths or model names in this
file. Run every command as root on the pod, like install.md.

**Known red tests in kit 3f's CI:** protocols `test_understand` r3 (`kan mafi`) and evals r12-17. The build
side reports both as safe abstains (the booth asks again instead of guessing), fixed in v1.0.0. Any other red
test means stop and ask the build side.

## 0. Before

1. **Rounds before** (the on-site session, on the designated model): a 20-visit round on the running kit,
   with the timings split by route (section 6). Keep it as the "before" column.
2. Note what the pod runs:

   ```sh
   readlink /opt/onvizit/current # the running release: the rollback target (no `release list` before v1.0.0)
   onvizitctl media status       # the pack in use; its clip manifest must be df07fc0a0a17
   onvizitctl health             # the baseline; keep the output
   ```

3. Backup: `onvizitctl db backup` (`--verify` exists only from v1.0.0). The upgrade takes
   `var/backups/pre-<v>.dump` itself too.

## 1. Media delta first, then the upgrade

Apply the delta **before** `install.sh --upgrade`. The ready gate now includes `voice.clips`: in
production, an upgrade whose release can't serve a clip doesn't become ready, and it switches back. So the
new release's clip manifest (`082bddd31a7c`) must already be the media in place when it starts.

```sh
cd /var/tmp && sha256sum -c onvizit-kit-<v>.tar.sha256 && tar --no-same-owner -xf onvizit-kit-<v>.tar
cd onvizit-kit-<v>
sha256sum -c onvizit-media-delta-df07fc0a0a17-082bddd31a7c.tar.sha256
onvizitctl media apply-delta onvizit-media-delta-df07fc0a0a17-082bddd31a7c.tar   # the running kit's onvizitctl
onvizitctl media status                                                        # now: clip manifest 082bddd31a7c
```

- With the two-step form, apply them in order: each delta's `from` must be the media in place. A delta for another `from` is refused,
  and nothing changes. The same delta again changes nothing.
- No restart is needed here: the running release keeps playing its own clips. A delta keeps the media
  bound to the release it was imported for.
- **Mouth envelopes:** the hotfix line's `onvizitctl` (kits 3c, 3e and 3f) doesn't read the delta's
  `mascot/mouth/` envelopes. The clips and masters are added, the envelopes are skipped (#411 is on the
  release train only). On kit 3f the mouth moves only while the audio sounds, which is accepted for these
  clips. The 32 envelopes take effect from v1.0.0, whose `onvizitctl` carries #411.

Then upgrade, without `--media` (the kit's `install.sh` passes it only when the kit carries a full pack):

```sh
bash install.sh --upgrade
```

When it carries deltas, the kit's `install.sh` applies them again after the switch. Each one already in
place changes nothing.

## 2. Vida's on-prem voice (decision 202)

Vida says the told-confirmation lines ("…söylediniz. Doğru anladım mı?") live, in a **male** voice of the
hospital's text-to-speech service.

```sh
onvizitctl settings set voices.vida.on_prem_voice <a male voice of the hospital TTS>
onvizitctl health | grep voice.vida_on_prem      # want: ok  voice.vida_on_prem  set (advisory)
```

- `set`: the setting is used.
- `default`: the setting is empty, or isn't a voice the service lists, so the service's default male
  voice is used.
- `missing`: no male voice is known, and those lines fall to Vela, so fix the setting.

On kits 3f and 3f.1, `voices.vida.on_prem_voice` is the only on-prem voice setting. `voices.viva.*` and
`voices.vela.*` answer `unknown_key`; they arrive with v1.0.0.

## 3. Clips served

```sh
onvizitctl health | grep voice.clips             # want: ok  voice.clips  served source=pack ... clip=ok video=ok
```

`voice.clips` fetches one clip of the manifest in use from the speech service, and one line video from the
booth gateway, so naming a pack is no longer enough (#430). `clip_not_served` or `video_not_served` fail in
production: run `onvizitctl media status`, then import the matching full pack, restart and check again.
Then play one line on the **booth monitor** itself (decision 198), with a person listening.

**Expected advisories in `onvizitctl health` on the pod** (warnings, not failures; seen on kit 3f):
`host_clock` reports an offset (about +634 s on the pod) until the site's clock sync is fixed, and
`certificate.*` warns about the speech and appointment certificates (16 days left on 23 Dec; they expire on
9 Jan 2027, see section 5). Anything that fails is a different matter: stop and report it.

## 4. New settings

| Setting | Default | What it does | On the pod |
|---|---|---|---|
| `voice.heard_pick_ms` | `1500` | when "what we heard" is off, a spoken option stays shown pressed this long before it is sent; a tap or a key within that time replaces it (decision 208) | keep 1500 unless the round shows older patients still miss it |
| `voice.barge_level` | `0.12` (range 0.03–0.6) | microphone level that, with the booth's voice detector hearing speech, stops Viva's voice at once (decision 210) | tune on the pod: raise it if her own voice cuts her off, lower it if she doesn't stop when the patient speaks |

```sh
onvizitctl settings get voice.heard_pick_ms
onvizitctl settings get voice.barge_level
onvizitctl settings set voice.barge_level 0.15       # example: a step at a time, then retest at the booth
```

`voice.barge_level` comes with the barge-in change (`claude/bargein-3b`). If `settings get` says the key is
unknown, the kit doesn't have it yet. A live setting applies within 15 seconds.

## 5. Certificate pins (expiry 9 Jan 2027, decision 185)

```sh
onvizitctl health | grep certificate.            # each endpoint: days left, and the SPKI sha256 it presents
```

- **Before the renewal:** `stt.tls_pin_sha256` and `appointments.tls_pin_sha256` hold the SPKI sha256
  that `health` shows (*Ayarlar* › *Sertifika anahtarı sabitleme*, or `onvizitctl settings set <key>
  <sha256>`). Past the expiry, only the pinned key is accepted, and the host name and chain are still
  checked.
- **Once the hospital installs the renewed certificate:** `health` shows the new expiry. Then clear each pin
  (*Ayarlar*, or `onvizitctl settings set stt.tls_pin_sha256 ""` and the same for
  `appointments.tls_pin_sha256`), and check `certificate.*` again. A valid certificate is used as always,
  so a renewed certificate with a new key doesn't depend on the old pin.
- Every change is audited.

## 6. Rounds after, split by route

The on-site session reruns the same 20-visit round on kit 3f with the designated model (thinking off), and
reports before and after side by side, **per route**:

| Route | What it is | Report | Bar |
|---|---|---|---|
| `POST /narrative` | the AI's reading of the story before the first question (decision 159) | count, p50, p95, max; **every wait over 10 s with its trace id** (decision 209) | p95 < 4 s; any > 10 s reported at once |
| `POST /answers` | one answer read, and the next question | count, p50, p95, max, `interactive_budget_cut` count | p95 < 4 s; cuts at 3.5 s |
| `POST /confirmations` | the end check | count, p50, p95, max, `interactive_budget_cut` count | p95 < 4 s |

Also: no 5xx; every red correct; one confirmation per fact (decision 203); Vida's told lines heard in his
voice; the T.C. lines heard; the barge-in tried (speak over Viva, tap over Viva); a spoken option shown for
1.5 s before it is sent; `onvizitctl test-data purge` afterwards (0 test rows left).

**Left for the pod by the booth verifier** (C-VERIFY-3F passed kit 3f at 7b6d7f8e on the static export, but
couldn't check these off the pod):
- one whole visit in Arabic (only the revision 41 page and the island were checked in ar);
- a nöroloji visit (no smoke flow covers it);
- barge-in with the pod's own microphone and speaker at `voice.barge_level` 0.12: Viva's own voice must not
  cut her off, and the patient speaking must stop her (section 4).

## 7. Rollback

```sh
/opt/onvizit/current/install.sh --rollback      # back to the previous kit (`onvizitctl release rollback` exists only from v1.0.0)
```

When the upgrade migrated the database, the rollback names the dump to restore first (`onvizitctl stop;
onvizitctl db restore var/backups/pre-<v>.dump --yes`). The media stays at `082bddd31a7c`. It is still bound to
the release it was imported for, so the previous kit keeps its clips. Check `voice.clips` after the rollback.
