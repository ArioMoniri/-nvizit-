# Turkish voice delta (not code)

`onvizit-media-delta-cbcbb977bb39-222e2e3c26cb.tar` (18,155,520 bytes, sha256 `9827dd0a…613e`, check with its
`.sha256`): clip manifest **cbcbb977bb39** (the v1.0.0 pack on the pod, 3,394 entries) → **222e2e3c26cb**
(3,589 entries). 195 new Viva clips, each with its master (the playback copy, mp3_44100_128) and its mouth
envelope, from `docs/media/render-list-tr-voice.tsv` (branch `claude/media-render-list-tr` @ 9ed8492c).

- Voice: the same voice, model, seed and settings as the cbcb clips, fingerprint `008b12e1c85864c4`
  (checked on the pod before rendering).
- Keys: sha256 of the NFC text with whitespace runs collapsed (each TSV key checked against its text; all 197 match).
  Spoken text = TSV text (the booth's spoken normaliser leaves every rendered row unchanged).
- Groups: told_confirmation 132 of 134, readback_closer 1, onset 54, ack 8.
- Skipped: 2 told_confirmation rows `cp_rest_20min` (01a0bb0f26af, 0dbb43ca5862): the text holds the numeral "20",
  which the booth's spoken normaliser expands, so the booth would look the clip up under another key (and numerals
  are never sent to speech, P12). Not renamed; they need a text/key fix in the list.
- Characters: 15,846 sent, once, no retry. Balance before 65,547 remaining (cap 75% = 49,160).
- `clips-tr-voice.json`: per clip group, id, key, text, characters, bytes, audio_sha256, duration (s).
- `clip-manifest-222e2e3c26cb.json`: the resulting content/clips/manifest.json (cbcb plus the 195 entries, as the
  clip build writes it), for the train.
- Envelopes made with `onvizit_inference.voice.mouth` (release train d7eecff8); delta made with
  `scripts/bundle/media_delta.py`. The tar reproduces 222e2e3c26cb byte for byte from cbcb.

    sha256sum -c onvizit-media-delta-cbcbb977bb39-222e2e3c26cb.tar.sha256
    onvizitctl media apply-delta onvizit-media-delta-cbcbb977bb39-222e2e3c26cb.tar
