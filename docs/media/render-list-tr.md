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
2. **Printer scene: DROPPED, do not render** (owner decision: the drawn printer, C-PAPER f7d0ca76, wins). Render nothing for walk_to_printer or at_printer.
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

## Voice, Turkish batch 2 (after delta 222e2e3c26cb, before the non-Turkish batch)
The 2 cp_rest_20min told-confirmations skipped in batch 1, now with the numeral written as the booth speaks it (the booth's spoken normaliser, `compiler.normalise_clip_text`, turns «20» into «yirmi» before keying). These keys are on the expanded text; the old numeral-text keys are removed from the list.
1. «Göğüs ağrınızın dinlenirken başladığını ve yirmi dakikadan uzun sürdüğünü söylediniz. Doğru anladım mı?», key `53d3bc84faae1afff55cd02c26c8b4a665b1763f50ed4ce4511e54c1230159b9`
2. «Hastanın göğüs ağrısının dinlenirken başladığını ve yirmi dakikadan uzun sürdüğünü söylediniz. Doğru anladım mı?», key `222d609bc28492c85c7e2a98ad351a0cd5875113407016deebb8e4982fcd597d`

Not needed: «Anladım, teşekkürler.» (the acknowledgement the owner approved). It already has a Viva clip in cbcb (key `a357eb9f5c3b…`).

## Voice, non-Turkish batch (after all the Turkish voice lines)
Key rule for other languages: sha256("<lang>:" + the NFC, whitespace-collapsed text).
1. Arabic T.C. "invalid" line, corrected to the formal plural (ar.ts / booth_phrase_clips.py ONBOARDING_AR["invalid"]): «يبدو أن في الرقم خطأ. هل تدخلونه مرة أخرى؟», key `8e204acce18ab14d3f80977d9cc3a5cdd51735eb1bba5c936ce0e978c85ec508`. Until it is voiced, it plays in the live voice.
