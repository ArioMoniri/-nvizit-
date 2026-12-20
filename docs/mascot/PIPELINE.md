# Mascot pipeline

The booth's host is an original 3D-cartoon character in a close-up, video-call framing: head and
shoulders, plain background, face to the camera, notepad and pen. She is the one taking the pre-visit.
This page describes the code that tags, keys, indexes and builds her videos. Nothing here calls a paid
service: the only generator in the repository is a dry-run one.

## States

Closed set, in `onvizit_protocols.mascot_states`:

| State | What she does |
|---|---|
| `idle` | waits |
| `speaking` | says a line (lip-synced video, or a fallback rung below) |
| `listening_notes` | writes notes while the patient speaks or types |
| `look_up` | stops writing and looks at the camera before a pack question |
| `checking_notes` | glances at her notes before a follow-up, then asks |

`behaviour_for(source)` gives the lead-in and the state after the line:

| Line | Lead-in | After |
|---|---|---|
| pack question | `look_up` | `listening_notes` |
| clarify template, clarify phrase, follow-up phrased at run time | `checking_notes` | `listening_notes` |
| option label, confirm phrase | none | `listening_notes` |
| greeting, transition, closing, RED script | none | `idle` |

Barge-in (`BARGE_IN`): the patient may interrupt in every mode (cached clip, live speech, video). Speech
and video stop at once with a 120 ms fade, she switches to `listening_notes`, and the interrupted line is
not replayed unless the patient asks.

No mascot file carries sound of its own. The only sound is the voice line.

## Expressions

`neutral`, `warm`, `concerned`, `encouraging`, `celebrating`. `concerned` means attentive and soft, never
alarmed. `onvizit_protocols.expression.expression_for(source)` reads metadata only (never wording); first
match wins:

1. Text written at run time (model-phrased follow-up, patient story): `neutral`.
2. RED scripts and staff phrases: `concerned`.
3. Pack text of a `red_flag` item or in section `warning_signs` (question, options, clarify template):
   `concerned`.
4. Section `pain`, kind `scale`, or a sensitive module (list in code): `concerned`.
5. Clarify templates: `encouraging`. Open questions (`free_text`): `warm`. Other pack text: `neutral`.
6. Phrases: the two closing lines that end the visit are `celebrating`; clarify and re-ask lines are
   `encouraging`; greeting, onboarding, transition, acknowledgement, confirm and other closing lines are
   `warm`; the rest are `neutral`.

One text used in several places takes the most careful value. No pack text is ever `celebrating`. At run
time `guard_expression(expression, red=...)` turns `celebrating` into `warm` when the session's red
column is set.

## Which lines get a video

Only fixed signed lines: pack questions, clarify templates, RED scripts and fixed booth phrases
(`video_eligible`). Never sent to a generator: option labels, templates with per-session slots, follow-up
questions phrased at run time, the patient story, anything from a session. A generator receives a silent
speaking plate and an approved audio clip, never text.

## Vela: the off-screen voice (owner decisions 103, 104)

Only Viva's own cloud clips are lip-synced, and a video plays only with the clip it was made from (hash match).
A line the API gives to Vela (`speaker: vela`: no clip of Viva's cloud voice, a model-phrased line, a clip
rendered on the pod) is never animated: Viva goes to the listening / note-taking pose turned toward the
off-screen voice (the `lookaway` / `hold` clips), the stage shows the caption chip "Vela soruyor" with the
audio-wave icon, and the text bubble is attributed to Vela. Vida keeps her own handling (`colleague.mode`).
Child mode is the same.

## Fallback ladder

`fallback_ladder(has_video, has_audio, calm)` returns the rungs to try in order:

1. `video`: the cached video with the voice line. If it has not started within 400 ms, go on.
2. `pose_audio`: the expression's rest pose, the voice line (cached clip or live speech) and mouth shapes
   driven by the audio level. This is where a line with no cached video starts, for example a follow-up
   phrased at run time.
3. `pose_text`: the rest pose; the text is on screen anyway. Always works.

Calm mode or reduced motion never uses video. A video is not used without its voice line.

## Cache key and files

```
video_key = sha256(canonical_json({text_sha256, language, voice_fingerprint, rate, state,
                                   expression, character_rev}))
```

`text_sha256` is the audio clip key, `voice_fingerprint` is the audio manifest's `settings_sha`, `rate` is
the rate baked into the audio with two decimals (`1.00`; the booth changes speed at play time). A changed
voice, rate, expression, state or character gives another key, so a stale video is never played with a new
voice: the lookup misses and the booth uses the next rung.

Files, relative to the mascot root (`ONVIZIT_MASCOT_ROOT` or `--out`):

```
mascot/<rev>/poster.<expression>.webp
mascot/<rev>/plate.speaking.<expression>.mp4
mascot/<rev>/loop.<state>[.<expression>].mp4
mascot/<rev>/lines/<key[:2]>/<key>.mp4
mascot/<rev>/contact-sheet.html
```

The index is `assets/mascot/video_manifest.json` (generated, outside signed content, hashes and closed-set
names only). A pod-local overlay index with the same shape is looked up first. `manifest.check_index`
verifies the index against the files and against `content/clips/manifest.json`: missing or changed file,
orphan file, approved audio changed or rendered with another voice.

## Approval and the base frame

`assets/mascot/approval.json` records, per character revision, the sha256 of the approved base frame, the
date and the approving role. The image itself is not in the repository. Point the build at it with
`--base-frame` or `ONVIZIT_MASCOT_BASE_FRAME`; a run is refused when the revision has no record or the
file's hash differs from the record.

## Build

```
python -m onvizit_inference.mascotbuild --dry-run            # count, seconds, estimated credits
python -m onvizit_inference.mascotbuild --dry-run --stage 1  # fixed phrases and RED scripts only
python -m onvizit_inference.mascotbuild --check --out <root> # verify the index
```

A dry run spends nothing and writes nothing. Any other run needs `--yes`, a `--max-credits` ceiling (no
default), `--out`, and the approval above. The run stops before a clip that would pass the ceiling and
keeps its progress. `--stage 2 --top N --frequency <file>` takes clarify templates and the N most served
questions (`{text hash: count}`); `--stage 3` takes the remaining questions.

The credit estimate uses planning figures (`--credits-per-second`, `--retake-factor`); the ceiling is what
limits a run.

QC (`mascot/qc.py`) rejects a clip with the wrong length, with a sound track of the generator's own, with
an end pose or background that moved, or over the size cap. A rejected clip is retried once, then listed;
it never enters the index. Every attempt counts against the ceiling, a rejected one included: nothing is
credited back.

Output of the dry-run generator is marked `dry-run` in the index and is never returned by the serving
lookup. Such a rehearsal needs a scratch `--index`; it is refused on the repository index. Rehearsal clips
count as present only for another rehearsal render: `--dry-run` and a run with any other generator still
plan those lines, so a rehearsal never lowers the estimate, and a real render replaces its entries.

## Adding a generator

Implement `MascotVideoGenerator` (`mascot/generator.py`): `profile` (a neutral label), `spends`,
`needs_inputs`, `quote(seconds)`, `submit(job)`, `poll(job_id)`. The generator must keep the plate's
framing, face and background, change only the mouth region to match the audio, and return a video as long
as the audio. The same contract tests run against every implementation.
