# Media quote: the final-report and notepad scenes (RB-61, RB-62)

Status: **#1 `walk_to_printer` and a Viva-at-the-printer clip `at_printer` rendered and wired
(2026-12-22, see "Clips 1 and 2 as rendered" at the end); the printer prop itself stays drawn.**
**#3 `notepad_show` rendered and wired (2026-12-21, magi_2 generation
01dbbaef-6f5a-4b09-a2c5-4e343689a0d5, start image 0ab32be5, 1:1, 6 s, 1080p, one take, 15 credits;
see "Clip 3 as rendered" at the end). #1 and #2: quote only, not rendered.** The scenes already run without these clips
(CSS/SVG motion over the existing plates, `apps/patient-web/src/stage/scene.ts`). Each clip below
replaces the drawn motion for its part once it is rendered and listed in the clip manifest.

Basis of the estimate: Higgsfield `magi_2` plates cost **15 credits per 6 s clip** (owner decisions
log, 2026-12-19: the note-taking test clip and the four plates). All clips are silent: the
generated audio track is stripped, as for every plate (decision 10a). None of them speaks, so no
ElevenLabs characters and no lip-sync are needed, and no new patient-facing line is involved.

## The clips

All start from the approved host frame (`assets/mascot/approval.json` revision m1, the frame of
`/stage/viva.jpg`), on the same plain white background as the existing plates, so the page's
multiply blend leaves no box. Same framing as `idle.mp4` unless a `fit` is noted after the render.

| # | Manifest key (`scenes.*`) | File | Length | Loop | Model | Est. credits |
|---|---|---|---|---|---|---|
| 1 | `walk_to_printer` | `/stage/clips/walk-to-printer.mp4` | 6 s (the booth uses 0 to 1.55 s, `to` set from the render) | no | magi_2 | 15 |
| 2 | `printer` | `/stage/clips/printer.mp4` | 6 s (the booth loops 0 to 1.25 s while it prints) | yes | magi_2 (image to video from a still made first, see note) | 15 |
| 3 | `notepad_show` | `/stage/clips/notepad-show.mp4` | 6 s (the booth uses about 0 to 0.6 s, then holds) | no | magi_2 | 15 |
| | | | | | **Total** | **45 credits** |

A retake allowance of one clip (15 credits) is sensible for #1, where a walking motion is the
hardest to keep in identity: **45 to 60 credits** in all.

### 1. Viva gathers her notes and walks to the printer (`walk_to_printer`)

> The same young woman in the navy blazer with the coral neck scarf, exactly as in the reference
> frame, on a plain white background. She glances down at her notepad, closes it gently against her
> chest with both hands, then turns slightly toward the right of the frame and takes two calm steps
> to the right, upper body only in frame, a gentle natural walking sway. Warm, friendly expression,
> soft smile, no talking. Camera follows her smoothly at chest height, she stays centred. Soft
> studio light, plain white background, no props, no text. 6 seconds.

Booth use: plays from the start of the `gather` phase to the end of `walk`; the camera pan (the
printer sliding in) still runs on CSS. For Arabic (right to left) the clip is mirrored by the
page, so one render serves both directions.

### 2. The printer, printing (`printer`)

> A small, rounded desktop printer in a soft clay style: warm white matte body, a navy paper slot on
> top, one small blue status light, soft contact shadow, on a plain white background, three-quarter
> front view from slightly above. A plain white sheet feeds smoothly up out of the top slot; the
> light glows blue; a very slight hum vibration. No logo, no text, no people. Smooth seamless loop,
> 6 seconds.

Note: `magi_2` animates a still; the still is made first from the drawn printer
(`src/stage/ScenePieces.tsx` `Printer`, exported as a 1024 x 1024 PNG) or with one image
generation (about 2 to 4 credits on the image model, not counted above). Booth use: replaces the
SVG printer under the sheet while the `print` phase runs (`mix-blend-mode: multiply`).

### 3. Viva turns her notepad to the screen (`notepad_show`)

> The same young woman in the navy blazer with the coral neck scarf, exactly as in the reference
> frame, on a plain white background. She stops writing, looks up at the viewer with a warm smile
> and turns her small black notepad around with both hands so its page faces the camera, holding it
> up at chest height, steady, as if showing what she has written. Calm, no talking. Fixed camera,
> same framing as the reference. 6 seconds.

Booth use: plays once when the patient opens the summary during the visit; the summary sheet grows
out of the notepad's place (the manifest's `notepad` anchor, to be measured on the render) and the
clip holds its last frame while the sheet is open.

## Wiring once rendered

1. Render, strip audio, keep the master next to the playback copy (decision 110).
2. Copy to `apps/patient-web/public/stage/clips/` and add to `manifest.json` under `scenes`, for
   example:

   ```json
   "scenes": {
     "walk_to_printer": { "file": "/stage/clips/walk-to-printer.mp4", "duration": 6.0, "loop": null, "to": 1.55, "paced": false },
     "printer": { "file": "/stage/clips/printer.mp4", "duration": 6.0, "loop": [0, 1.25], "paced": false },
     "notepad_show": { "file": "/stage/clips/notepad-show.mp4", "duration": 6.0, "loop": null, "to": 0.6, "paced": false, "notepad": [0.5, 0.55] }
   }
   ```

3. Nothing else changes: `sceneClip()` finds them, and the drawn motion steps aside for each.
   They ship in the media pack like every other clip (the booth fetches nothing at run time).

## Clip 3 as rendered (RB-62)

- Master 1440 x 1440, audio stripped (kept with the other masters, not in the repo). Motion: she
  writes until about 2.4 s, lifts the notepad with both hands and turns it to the camera (2.4 to
  3.6 s), and holds it flat and still from 3.8 s to the end (6.16 s).
- Playback copy `apps/patient-web/public/stage/clips/notepad-show.mp4` (1440 px so the close-up stays
  sharp, H.264, no audio, about 1.4 MB): the teal circle of the start still whitened to the page's
  pure white like the other plates (only the cool background is keyed; the warm paper of the page
  keeps its own shading); then the last frame held 0.48 s; then the lift played backwards (3.8 s
  down to 2.2 s) for the way down. 8.28 s in all, keyframes at 2.08, 3.0, 3.8 and 6.64 s.
- Still `apps/patient-web/public/stage/viva-notepad.jpg`: the held pose, for reduced motion and as
  the fallback.
- Manifest `scenes.notepad_show`: `from` 2.1 (the lift starts), `to` 6.3 (she holds it), `page`:
  the page tracked frame by frame from 3.0 s (when it faces the camera) to 3.8 s, then still at
  x 0.4247, y 0.5595, w 0.1646, h 0.2495 of the frame; her fingers cover up to 8.5 % (left) and
  13.6 % (right) of the page width between 35 % and 71 % of its height, so the booth writes inside
  11 % and 16 % margins.

## Clips 1 and 2 as rendered (RB-61)

- Two `magi_2` takes from the approved host frame (one earlier take of the printer clip rejected), masters
  1440 x 1440, 6.16 s, audio stripped (kept with the other masters, not in the repo). Both start and end on
  her front pose, the framing of `idle.mp4` exactly (no `fit`).
- `walk_to_printer`: she looks down at her notes (to about 1.5 s), turns to her left, the screen's right
  (1.5 to 3.5 s), and back to the patient (by about 4.5 s). `at_printer`: she looks to the printer as it
  prints (0.5 to 3.5 s) and back to the patient (by about 4.8 s).
- Playback copies `apps/patient-web/public/stage/clips/walk-to-printer.mp4` and `at-printer.mp4`: the teal
  circle keyed to the page's pure white as for `notepad-show.mp4` (only the cool background, the figure's
  largest region kept whole), scaled to 720 x 720 like the idle loop, H.264 High, CRF 23, no audio,
  about 420 and 340 kB.
- Manifest `scenes.walk_to_printer`: `from` 1.0, `to` 4.5, `rate` 1.85, so the look down, the turn and
  the way back fill `gather` and `walk` (500 + 1400 ms; with the drift after it, the 6 s budget exactly).
  `scenes.at_printer`: `from` 0, `to` 5.2, played from the start of `print`; it plays to its end even after
  the scene, so she faces the patient when the idle loop takes over (no snap from a turned head). The
  drawn sway and walk step aside while the clips play (`data-walkclip`). The clips are never mirrored (her
  hair would change sides at the hand-over to the idle loop): in Arabic the printer and the room come in
  from the screen's right too, the side she turns to.
