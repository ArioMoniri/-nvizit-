# Turkish render list for v1.0.0 (C-MOTION, 2026-12-24)

Base: release train `d7eecff8`. Bound to clip manifest **cbcbb977bb39** (the pack on the pod). The voice fingerprint for the Viva voice settings is `008b12e1c85864c4`.
Owner decision: the remote session may spend up to 75% of what remains on each media service, in the priority order below. Stop wherever the budget ends.
This job replaces C-MOTION's earlier 728-credit quote, which was used for the 12 idle clips already rendered. C-MOTION renders nothing in parallel.

Files next to this one:
- `render-list-tr-videos.tsv`: every video row, with priority, key, audio_sha256, seconds, expression and text.
- `render-list-tr-voice.tsv`: every voice row, with group, id, key and text.
- `render-list-tr.json`: both sets plus the binding.

## Keys (the booth finds nothing if these are wrong)
- key = sha256 of the Turkish text after NFC normalisation, with runs of whitespace collapsed to one space. Turkish keys have no language prefix. The exact text is in the TSV, punctuation included.
- Voice clip: `clips/<key>.mp3`, using the Viva voice settings of fingerprint `008b12e1c85864c4` on the voice service, the same as the 3,394 cbcb clips. Add an `audio_sha256` and mouth envelope entry for each clip, as the pack builder does.
- Line video: `mascot/lines/<key>.mp4`, with no audio track. The audio is the cbcb voice clip for that key, unchanged. In line_videos.json, `audio_sha256` must equal the clip's, and the video's duration must equal the clip's duration. Use the same framing, palette and expression set as the 76 current line videos: 720x720, 25 fps, H.264 yuv420p, faststart.
- Deliver as a media delta bound to cbcbb977bb39. C-MOTION checks the binding, keys, durations and audio sha offline before the pod applies it.

## Video priority (video service)
1. **4 T.C. screen lines, 14.7 s**: onboarding.ask, .pick, .found, .exists. These are the only T.C. lines the train speaks. They have cbcb clips and come from the booth's i18n, not the packs, so a pack-driven plan will not list them.
2. **Printer scene, 2 clips** (app build, not the pack): `apps/patient-web/public/stage/clips/walk-to-printer.mp4` and `at-printer.mp4`. Each is 6.16 s, 720x720, 25 fps, H.264 yuv420p.
   - Spec: Viva walks to the printer, then prints and hands over the summary. Smooth, the same framing and palette as her other clips, no text in the picture, same length (6.16 s each, so the scene timings `from`/`to` keep working), faststart.
   - C-PAPER's code redo covers the stamp, fold and plane only, not these two videos.
   - The replacements go back into the repo at the same paths. They are not part of the media delta.
   - **Required:** the delivery must set `"sha256"` (of the new mp4) on both scene entries, `walk_to_printer` and `at_printer`, in the clips manifest. From v1.0.1 the booth plays a printer clip only when its entry carries a sha256 that is not retired. Otherwise it draws the printer in code. Retired: the old `walk-to-printer.mp4` (ea528c83…) and `at-printer.mp4` (27f1d504…).
3. **Tier A, 39 lines, 169 s**: the fixed booth phrases (35) and the red scripts (4).
4. **Tier B, 25 lines, 123 s**: the clarify templates.
5. **Tier C, 466 lines, 2,164 s**: the questions. Cut wherever the budget ends, in TSV order.

Do not render the 12 idle and listening clips again. They are already on the train.

## Voice priority (voice service, in parallel with video)
Lines that carry patient values stay live and are not on this list. Every line below is fixed text that has no clip in cbcb.
1. **134 told-confirmations** (`told_confirmation`), of the form "… söylediniz. Doğru anladım mı?". Voice these first so they can be lip-synced later.
2. **The read-back closer**: «Bunları belirttiniz. Doğru mu?» (story.READBACK_CLOSING).
3. **54 onset lines** (onset_subject.SIGNED_TR): the generic «Şikâyetiniz ne zaman başladı?» plus each signed complaint wording. All of it is fixed text with no patient value.
4. **8 acknowledgements** that the booth now says live: «Anladım.», «Teşekkürler.», «Teşekkür ederim, not aldım.», «Tamam, yazdım.», «Kaldığımız yerden devam edelim.», «Şimdi şu soruyu soruyorum:», «Not aldım», «Teşekkürler, ilettik.».
   - Three other acknowledgements already have a cbcb clip and are not listed: «Anladım, teşekkürler.», «Teşekkürler, not aldım. Devam edelim.» and «Haklısınız, kusura bakmayın.».

## Voice, non-Turkish batch (after all the Turkish voice lines)
Key rule for other languages: sha256("<lang>:" + the NFC, whitespace-collapsed text).
1. Arabic T.C. "invalid" line, corrected to the formal plural (ar.ts / booth_phrase_clips.py ONBOARDING_AR["invalid"]): «يبدو أن في الرقم خطأ. هل تدخلونه مرة أخرى؟», key `8e204acce18ab14d3f80977d9cc3a5cdd51735eb1bba5c936ce0e978c85ec508`. Until it is voiced, it plays in the live voice.
