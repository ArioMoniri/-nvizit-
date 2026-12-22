# Question catalogue ("Sorular")

Owner decision 72, issue RB-45. Contract: [onprem-v1.md section 14](../contracts/onprem-v1.md#14-question-catalogue).
On-prem profile only: the cloud deployment has none of this.

The page lists every department's questions. For each question it shows the wording in every offered language,
the voice clip and the video of each wording, and the follow-ups. Wording can be changed, approved and rolled
back; clips and videos can be regenerated.

## Who can do what

| Role | Can |
| --- | --- |
| any signed-in admin (also `auditor`) | read everything, play clips and videos, see jobs and provider status |
| `content_author`, `platform_operator` | write and delete drafts; ask a quote and start a regeneration |
| `clinical_approver` | approve a draft, roll a wording back to the signed text, delete a draft |
| `clinical_approver`, `platform_operator` | switch "allow live follow-ups" for a question |

Accounts are made on the pod with `onvizit-admin create-admin --username <work alias> --role <role>` (repeat
`--role` for more than one). With two-person approval on, the author of a draft cannot approve it.

## Changing a wording

1. Open the department, then the question. The signed text is shown; ids, rules, thresholds and option codes
   are read-only and cannot be changed here.
2. Type the new wording and save. It is now a **draft**: no patient sees or hears it.
3. A clinical approver opens the same question, reads the draft and approves it. From that moment the booth
   shows the new wording. The approval is recorded for good with the exact text, its hashes, both roles and the
   time.
4. The old clip does not match the new text, so the wording shows "voice is stale" and is spoken through live
   speech until its clip is regenerated.
5. "Back to the signed text" (clinical approver) undoes it in one action.

A wording is refused when it is empty, longer than 600 characters, has more than one question mark, a line
break, markup or a placeholder. When the signed pack itself is re-signed with other wording, an approved change
of that text stops applying (the new signed text is used) and a draft of it is marked stale; write it again
against the new signed text.

Not editable here: RED scripts, triage texts, labels, units, section titles, the host and colleague lines (those
are settings) and anything that is not wording.

## Follow-ups

- **Signed**: the pack rules an answer to this question can fire, with the questions each opens. Read-only; the
  wording of an opened question is edited as its own entry.
- **Live**: the switch "allow live follow-ups" decides whether the model may phrase a follow-up of its own after
  this question. It is stored in the setting `followup.blocked_items` and only matters while `followup.enabled`
  is on. The follow-ups actually asked are not recorded in this build, so the list under the switch is empty.

## Voice and video

Provider per kind is a setting (Settings › Questions and media): `media.voice.provider`, `media.video.provider`.

| Choice | Voice | Video |
| --- | --- | --- |
| `auto` | cloud provider when its key is connected, else the on-prem endpoint (`tts.url`) | cloud provider when connected, else the on-prem endpoint (`mascot.generator_url`), else voice only |
| `cloud` / `on_prem` | that one, or nothing when it is not connected | that one, or voice only |
| `off` | no regeneration | no regeneration |

Voice only is the baseline (owner decision 53): a line with no lip-synced video is spoken with the generic
plate of its expression, and that is never an error for the patient.

Regenerating (one wording, the selected questions, or every stale clip of a department):

1. The panel asks for a **quote**. Nothing is sent to a provider. The quote says how many items, how many
   characters (voice), which provider, whether it is paid, and what is left of today's cap.
2. Confirm. The job appears in the job list: queued, running, done or failed with a reason.
3. A clip or video is used only for the exact text it was rendered from. If the wording changes while a job is
   waiting, that item fails with "the text changed meanwhile" and nothing is sent for it.

Caps for a paid provider, per day (Europe/Istanbul): `media.daily_cap.voice_chars` (default 5000 characters) and
`media.daily_cap.video_items` (default 20 videos). `0` allows nothing. A job that failed as a whole takes
nothing from the cap. The on-prem endpoints are not capped.

**Who speaks it** (owner decisions 103, 104). Each wording's voice shows its speaker and provider: `Viva`
(the host's cloud voice; shipped clips and cloud renders) or `Vela` (the third, off-screen character; every clip
rendered on the pod by the on-prem endpoint, and every wording with no clip, which Vela says live). An on-prem
clip is never played as Viva's and never gets a lip-sync video. Every quote, including "Kalanları tamamla",
lists the lines that would be Vela's while the cloud voice stays off (`vela_lines`: the count and the first 50
keys). Vela's name is `vela.name` (Settings › Voice); her voice is the on-prem text-to-speech (`tts.url`,
`tts.voice`), pinned at each visit's start.

**The banner** (owner decisions 93, 106). Every page shows "Ses/video eksik: N satır — kredi olduğunda
tamamlayın" while a line meant for Viva lacks its cloud voice clip (question wordings, and the booth's own
signed phrases and intro, hand-over and return lines) or its lip-sync video (`GET /catalogue/media/missing`:
`lines`, `voice.lines` and `voice.characters` for ElevenLabs, `total` and `credits` for lip-sync, `balance`
where the provider exposes one, `affordable`). "Kalanları tamamla" is greyed out while a known balance is below
the quote. Until completed, such a line is said by Vela or by Viva without lip-sync (decision 103).

A video needs the clip of the same text first and the silent speaking plate of the line's expression under the
pod's mascot folder (`ONVIZIT_MEDIA_VIDEO_ROOT`, `mascot/<rev>/plate.speaking.<expression>.mp4`). A video whose
length does not match the voice line, or that still carries sound of its own, is rejected.

### Quality: masters and playback copies (owner decision 110)

Every generated voice clip and video keeps its **master** (the best the provider returns) next to the
**playback copy** the booth plays. The booth's copies do not change: MP3 44.1 kHz 128 kbit/s for voice,
720 px wide for video.

| Setting (Settings › Ses ve video) | Values | Master |
| --- | --- | --- |
| `media.voice.quality` | `standard`, `high`, `studio` (default) | MP3 128 kbit/s, MP3 192 kbit/s (ElevenLabs Creator tier and above), 44.1 kHz PCM kept as WAV (Pro tier and above) |
| `media.video.quality` | `720`, `1080`, `original` (default) | the 720 px copy itself, a 1080 px copy of the download, the provider's download untouched |

A format the account does not allow is refused by the provider without a charge; the render steps down to the
next quality, and the quality reached is recorded. The quality → output format map of the cloud voice is
`ONVIZIT_TTS_QUALITY_FORMATS` (default `standard=mp3_44100_128,high=mp3_44100_192,studio=pcm_44100`); the
offline clip build uses `ONVIZIT_TTS_QUALITY` or `--quality`, and `--upgrade` re-renders clips below it. An
on-prem endpoint is asked for WAV (its lossless output).

Each manifest entry (`content/clips/manifest.json`), video index entry and catalogue asset carries
`master: {object_key, sha256, format, ...}` (voice: `sample_rate`, `bitrate`); clips made before masters
existed have `master: null`. `verify_manifest` accepts null and, with `--check-objects`, checks the master's
hash. Voice masters live in the clip store under `masters/<clip sha>.<master sha prefix>.<wav|mp3>`; video
masters under `mascot/<rev>/masters/`. The media pack carries the masters.

**Daha yüksek kalitede yeniden üret.** In the question catalogue (one line, "Bölümü", "Tüm bölümler") and on
the banner ("Tümünü"), media made below the chosen quality is re-rendered after the usual quote and confirm
(`POST /catalogue/media/quote` with `upgrade: true`; without `department` for every department, 500 lines a
job, `more` says how many are left). The text and the speaker stay the same: a voice is re-rendered only by its
character's provider (Viva's cloud voice; Vela's on-prem one); the quote counts the lines left out
(`other_speaker`). The new master is written under a new name and read back, the new playback copy is checked,
and only then is the playback copy replaced and the old master removed; until then the old pair stays.

**Video yeniden gerekli.** A regenerated voice no longer matches the lip-sync video made from it. Such a line's
video shows `redo` in the catalogue and is counted on the banner (`video_redo`); the pod stops handing it out,
and the speech service moves it to `stale` in the booth's line index (`ONVIZIT_MEDIA_BOOTH_LINES_DIR`, which `onvizitctl` sets to the
`lines` folder of the gateway's `/media/mascot`), so the booth shows the listening pose for that line until the
video is made again ("Kalanları tamamla").

## Connecting providers

| Provider | Connected when | Where it is set |
| --- | --- | --- |
| Cloud voice | the voice provider key is present | Settings › Anahtarlar, `elevenlabs.api_key` (or the start value `ELEVENLABS_API_KEY`) |
| On-prem voice | `tts.adapter` is `http` and `tts.url` is set | Settings › Text to speech; key `tts.api_key` |
| On-prem video | `mascot.generator_url` is set | Settings › Features; key `mascot.generator_key` |
| Cloud video | the key and the lip-sync model are set, and ffmpeg is on the machine | Settings › Anahtarlar, `higgsfield.api_key` (`<key id>:<key secret>`); Settings › Questions and media, `media.video.cloud_model` |

Keys are set, rotated and deleted on the Settings page and apply within 15 seconds, with no restart. The panel
shows only whether a key is set and a short fingerprint, never the key.

**Cloud video** (`services/inference/src/onvizit_inference/mascot/higgsfield.py`) follows the provider's public
API: upload the silent plate and the clip (converted to WAV), submit to the lip-sync model, poll, download, then
drop the sound and hold the last frame 300 ms. The provider's public documentation does not name a lip-sync model
yet: put the model path from the provider's console in `media.video.cloud_model`; while it is empty the cloud
video provider stays off.

The lip-synced lines made so far (owner decisions 93 and 94) used Higgsfield's **`sync_so`** ("Sync Lipsync 3")
with `sync_mode: bounce`, one silent speaking plate as `input_video` (the same plate for every line) and the
approved clip as `input_audio`; it takes no text prompt. They were made through the provider's app tools, not its
REST API. The public REST reference (`api.higgsfield.ai`, `Authorization: Key <id>:<secret>`,
`POST /<model path>`, `GET /requests/{id}/status`, result `video.url`) gives no path for `sync_so`. Owner decision
112: every unknown is a live setting on Settings › Questions and media: the model path (`media.video.cloud_model`,
empty), the two input names (`media.video.cloud_video_input` / `cloud_audio_input`, default `video_url` /
`audio_url`; `sync_so` names them `input_video` / `input_audio` in the app) and `media.video.cloud_sync_mode`
(`bounce`, `loop`, `cut_off`, `silence` or `remap`; default `bounce`, sent with every line). "Bağlantıyı dene"
spends nothing: it reads the status of a request that does not exist, so a refused key shows "anahtar reddedildi"
and, while the path is empty, an accepted key shows `model_unknown` ("anahtar geçerli; dudak eşleme modelinin yolu
henüz bilinmiyor"). One line costs about 18.48 credits; the quote dialog shows the total before anything
is sent. The on-prem video endpoint speaks the small interface of `mascot/http_generator.py`.

**Missing videos.** While any question line has no lip-synced video, every page shows "Videolar eksik: N satır".
On the Sorular page, "Kalanları tamamla" quotes the department's missing lines (count and credits) and, once
confirmed, regenerates them all.

The pod has no internet: a cloud provider can only be reached where the network allows it. A provider that
cannot be reached fails the job with "could not reach the provider"; nothing else is affected.

## What is recorded

- `admin_audit.v1`: one row per draft saved or deleted, approval, rollback and regeneration, with role, ids and
  hashes. No wording, no key.
- `question_overlay_signoff`: every approval and rollback, write-once.
- `runtime_settings_history`: every change of the live follow-up switch and of the provider and cap settings.
- `media_job`: every job with each item's outcome.

## Failure reasons

| Reason | Meaning |
| --- | --- |
| `provider_unavailable` | the chosen provider is not connected |
| `text_changed` | the wording changed between the quote and the job |
| `unreachable`, `timeout` | the provider did not answer |
| `quota` | the provider's own quota is used up |
| `rejected`, `bad_response` | the provider refused the request, or its answer could not be used |
| `language_unavailable` | the language is not offered on this pod |
| `no_voice_clip` | a video was asked for a text that has no clip yet |
| `no_plate` | the speaking plate of the expression is not on the pod |
| `qc_failed` | the video did not pass its checks |
| `interrupted` | the service restarted while the job was waiting or running |
| `internal` | an unexpected error; see the service log (it names the error type only) |

## Question management ("Soru yönetimi")

Page `/soru-yonetimi/` (on-prem only). Four views and a tracking card:

- **Soru ağacı**: per department, the sections and modules as the patient meets them, the follow-up rules that open
  each question, red-flag badges, the RED and YELLOW rules and RED scripts (read-only), the signed status of the
  pack in `content/packs/SIGNOFF.md`, the pack and revision hashes, and per line its signed and active wording,
  text hash, approved hash, sign-off and clip status. Search and filters (red flags, outdated clips, switched off).
- **Değişiklikler ve imza**: a structure revision (`onvizit_protocols.revision`): questions and follow-ups switched
  off, or a follow-up's condition changed, for one department. It is a draft (`structure_draft`) until a
  `clinical_approver` signs it in an explicit sign step that shows the diff, the role, the time and the hash
  (`approved_sha256` = `revision_sha256` of the department, the signed pack hash and the change set). Sign-offs are
  write-once (`structure_signoff`); "Önceki imzalı revizyona dön" goes back one signed revision. A switched-off
  question becomes "Doktor tamamlar" for that department only.
- **Klipler**: lines whose clip in Viva's voice is not current, the clip request export and the media delta import.
- **Uyarılar**: drafts awaiting sign-off, signed changes since the last clip kit, outdated clips, switched-off
  questions and rules, protocol-check failures and departments the appointment service sends without a route.
  The panel shows a one-line reminder on every page while a draft, a check failure or an outdated clip waits.

**Locks.** Red flags, RED-rule inputs, YELLOW-rule inputs, core (T0) questions, the RED-core closing question and
follow-ups that open a red-flag question can't be switched off or changed. RED rules and their scripts stay
read-only (a change needs a new signed pack revision). The wording of a red-flag question can be changed only
through the sign step with its warning acknowledged.

**Checks before signing** (a failing draft can't be signed): the locks; the revised department compiles under
every compiler rule; P10: every red flag and RED-rule input the signed pack can ask can still be asked. A wording
draft passes the signed-template checks (`onvizit_protocols.wording_check`): the form rules, "siz" in every patient
line ("sen" only for a line spoken to the child who answers, RB-47), no diagnosis or treatment language. Every
draft, sign, rollback, export and import writes an audit row (ids, roles and hashes; never wording).

### Clips for changed wording (the pod has no internet)

1. A changed line is spoken live at once through the hospital's speech service (Vela, owner decisions 103, 104):
   no clip URL is offered for its new clip key, so the old clip is never played. The line shows "Klip güncel değil".
2. "Klip talebi dışa aktar" downloads `klip-talebi-<id>.json`: line ids (clip keys), the text and its spoken form,
   the expression of the speaking plate, and the voice settings the shipped clips were made with (voice, model,
   settings, fingerprint, `mp3_44100_128`) and the lip-sync settings (`sync_so`, `bounce`). No patient data.
3. On a connected machine with a checkout of this repository:

   ```bash
   uv run python scripts/media/render-clip-requests.py klip-talebi-<id>.json        # dry run and quote
   export ELEVENLABS_API_KEY=… HIGGSFIELD_API_KEY=<id>:<secret>
   uv run python scripts/media/render-clip-requests.py klip-talebi-<id>.json --confirm \
       --max-chars <quote> --max-credits <quote> --plates <folder with plate.speaking.<expression>.mp4> \
       --video-model <model path from the provider console>        # or --no-video for voice only
   ```

   Nothing is sent to a provider without `--confirm`, and the caps must cover the quote.
4. "Medya paketini içe aktar" uploads `medya-paketi-<id>.json`. Every file is checked (asked for in that request,
   wording unchanged since, sha256, MP3/MP4, video length) and stored where a render on the pod would put it; the
   line becomes "Klip güncel" and the booth plays Viva's clip. A refused file is named with its reason.

With the on-prem speech service connected, only the audio part can also be regenerated on the pod ("Eski sesleri
yenile" in Sorular); that voice is Vela's and never takes the place of Viva's clip.
