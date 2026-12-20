# Child mode: what a booth view renders (RB-47, owner decision 75)

In a paediatric visit a parent or the child answers. The server decides everything about it and sends it in the
session state; a view renders what it is sent and invents nothing. This page is the hand-off for the stage view
(`claude/rb-stage-ui`); the chat booth (`apps/patient-web/src/child/`, `src/app/child.css`) is the reference build.

Taken up by the stage view so far: the choice screen (section 2) comes before the stage view in a paediatric
visit, and the stage's single celebration gate uses `presentation.celebration_level` when child mode sends one.
Still to build in the stage view: the sizes, decorations, star path, clap clip and parent check below.

Off by default: `child.mode_enabled` is `false` in every profile, and outside a child pack all three fields below
are `null`. A view that gets `null` renders exactly as it does today.

## 1 Payload (`SessionState`)

```json
{
  "answerer": {"value": "child", "required": false, "options": ["parent", "child"],
               "age_band": "playful", "age_source": "appointment", "can_switch": true},
  "presentation": {"child_mode": "playful", "audience": "child", "voice_rate": 1.0, "celebrate": true,
                   "celebration_level": "full", "cheer_expression": "clap",
                   "narrative_prompt_tr": null, "narrative_help_tr": null},
  "parent_check": {"required": false, "item_ids": []},
  "question": {"item_id": "ear_side", "text_tr": "Hangi kulağın ağrıyor?", "audience": "child",
               "options": [{"code": "sag", "text_tr": "Sağ kulağım"}],
               "decoration": {"topic": "ear", "emoji": "👂", "reward": "star", "mascot_expression": "smile"}}
}
```

| Field | Values | What the view does |
|---|---|---|
| `answerer.required` | boolean | `true`: show the choice screen (section 2) and nothing else. `POST /narrative` answers `409 answerer_required` until a choice is posted. |
| `answerer.options` | `parent`, `child` | The tiles to show, in this order. A missing `child` means the child may not answer (under `child.min_age`, no approved child wording, or a session that is not Turkish). With one option there is no screen: the server records the parent. |
| `answerer.value` | `parent`, `child`, `null` | Who answers now. |
| `answerer.can_switch` | boolean | Show "the other person continues" in the menu (section 6). |
| `answerer.age_band` | `unknown`, `none`, `playful`, `teen` | Information only; render from `presentation.child_mode`. |
| `presentation.child_mode` | `off`, `playful`, `teen` | The only switch for sections 3 to 5. `off` for a parent, on RED, and under the minimum age. An unknown age is `teen` (restrained), never playful. |
| `presentation.audience` | `patient`, `parent`, `child` | Who the words are for. On the RED core and the RED screen it is `parent`. |
| `presentation.voice_rate` | number or `null` | Default playback rate while the patient picked none (`1.0` for a child, pitch kept); `null`: the view's own default. |
| `presentation.celebrate` | boolean | `false`: show no reward star and no section-complete moment. It goes `false` for good once a red-flag fact was told (a red-flag item or RED-rule input answered or told "yes" or "don't know", or RED). |
| `presentation.celebration_level` | `off`, `subtle`, `full`, `null` | The celebrations level of this session (owner decisions 78 and 79). Child mode decides it: `full` when playful, `subtle` for a teen, `off` once a red-flag fact was told or where the site set `celebrations.level` to `off` (the setting belongs to the adult stage layer; the server reads it defensively and obeys only its `off`). `null` outside child mode: the adult layer's own setting applies. |
| `presentation.cheer_expression` | `clap`, `null` | The host's cheer at a celebration: `clap` (the child cheer clip, owner decision 80) only when playful at `full`. |
| `presentation.narrative_prompt_tr`, `narrative_help_tr` | string or `null` | The opening question in the child's words; `null`: the view's signed opening phrase. |
| `question.audience` | as above | Marker for the clip lookup (section 7). |
| `question.decoration` | object or `null` | Section 4. `null` whenever `child_mode` is `off`. |
| `parent_check.required` | boolean | Section 8. |

Option `code`s never change with the answerer; only `text_tr` may. Always send the code.

## 2 The choice screen ("Soruları kim yanıtlayacak?")

- Heading `child.choiceTitle`, 30 to 40 px, weight 800; one line under it (`child.choiceLead`, 20 px).
- One tile per entry of `answerer.options`: a line icon (72 px; an adult with a child, a child), the name (28 px,
  weight 800) and one hint line (18 px). No emoji on this screen: it speaks to the adult too.
- Tile: at least 260 by 240 px, 2 px border, gap 20 px. The two tiles differ by colour, icon and corner radius
  (parent 28 px, child 44 px), never by colour alone (decision 24).
- A tap posts `POST /sessions/{id}/answerer {"answerer": "parent"|"child", "reason": "start"}`.
- No mascot speech is required here. If the stage view speaks the heading, it uses live speech: the line has no clip.

## 3 Sizes in child mode

| Element | `off` | `teen` | `playful` |
|---|---|---|---|
| Option tile, minimum height | 56 px | 64 px | 76 px, radius 24 px, 24 px type |
| Yes / No cell, minimum height | 80 px | 80 px | 104 px, radius 24 px, 28 px type |
| Onset cell, minimum height | 72 px | 72 px | 88 px |
| Question text | as today | as today | 1.12 times |

Nothing interactive is under 44 by 44 px in any mode. Yes and No keep their icon, colour and shape (decision 24).

## 4 Decorations (closed vocabulary)

`question.decoration = {topic, emoji, reward, mascot_expression}`. The server maps the item to a topic and sends
the character; the view draws it only if it is on this list, and draws nothing else.

| topic | emoji | topic | emoji | topic | emoji |
|---|---|---|---|---|---|
| `talk` | 💬 | `fever` | 🌡️ | `sleep` | 😴 |
| `time` | 📅 | `ear` | 👂 | `food` | 🍎 |
| `feeling` | 🙂 | `cough` | 😷 | `drink` | 🥤 |
| `birthday` | 🎂 | `skin` | 🩹 | `breath` | 🌬️ |
| `child` | 🧒 | `tummy` | 🤢 | `medicine` | 💊 |
| `shield` | 🛡️ | `head` | 🤕 | `allergy` | 🤧 |

- `emoji`: shown once per question, 44 px on a 72 px rounded tile beside the answer tray, `aria-hidden`. Never
  inside the question text, never on an option, never spoken.
- `reward`: `star` or `none`. After the answer to a question whose decoration said `star`, and only if the next
  state has `presentation.celebrate: true`, one star pops beside the tray (section 5). Decorative, `aria-hidden`.
- `mascot_expression`: `smile`, `calm`, `care`, `clap`. The stage view maps it to the host's expression plate; the
  chat booth has no host on a question and ignores it. `care` is for red-flag questions: attentive, never smiling
  (the "attentive unsmiling" loop of decision 80). `clap` is never sent on a question: it is the cheer of a
  celebration (`presentation.cheer_expression`, section 5).
- Red-flag items and inputs of a RED rule always come with `emoji: null`, `reward: "none"`, `care`.
- `teen`: every decoration is `emoji: null`, `reward: "none"`, `calm`. Only the progress cue differs from adult.

## 5 Motion (CSS only, no sound added)

| Moment | Motion | Duration, easing |
|---|---|---|
| Emoji tile appears | scale 0.8 to 1, rotate -6° to 0, fade in | 520 ms, `--ease-emph`, once |
| Star path step filled | fill to gold, scale 1.08 | 220 ms fill, 420 ms scale |
| Reward star | rise 32 px, scale 0.6 to 1.1 to 1, fade out | 900 ms, `--ease-out`, once |
| Section complete (`question` to `summary`, playful, `celebrate`) | card rises 12 px and fades; six stars drift up 26 px, 40 ms apart | 1800 ms card, 1500 ms stars, once |
| The same with `cheer_expression: "clap"` | the host claps in an 88 px circle beside the line: clip `/child/clap.mp4` (white background, no audio track, muted), `mix-blend-mode: multiply` on a soft circle so no rectangle shows (decision 42) | card held 3600 ms, clip plays once |

- Nothing loops and nothing blinks: every animation runs once, the shortest is 520 ms (no flashing).
- `prefers-reduced-motion: reduce`: no child-mode animation at all; the end states are shown still; no clap clip.
- Low-power kiosk (`localStorage["onvizit.low_power"] = "1"`, or the browser's save-data hint): the same.
- Stage view: the clap is a host clip like the others (`clap` beside idle, speaking, notes); it plays in her own
  window, once, at the section-complete moment, then she returns to idle. Never during a question, never after a
  red-flag fact (`cheer_expression` is `null` then).
- No sound is added for any of this. The pen sound and the voice are as the settings say.
- No confetti, no dashed borders, no overshoot easing (the booth's motion rules).

Progress cue ("star path"): five steps joined by a 3 px line in the header, filled from `progress.fraction`
(`floor(fraction * 5)`, at most 4 while questions remain, 5 after them), never backwards, never a number or a
percent. `playful`: 28 px stars, filled ones gold (`#f5b800`, outline `#8a6100`). `teen`: 14 px dots, filled ones
ink. One `role="img"` with the label `child.starPath(done, 5)`.

## 6 Switching the answerer

`answerer.can_switch` → a menu entry `child.switchTo.parent` or `child.switchTo.child` (the option that is not
`answerer.value`). It posts `{"answerer": …, "reason": "menu"}`. The reply carries the same question in the new
person's words; the view says `child.switched.<who>` once and asks that question again. Answers already given keep
who gave them.

## 7 Voice

- `question.audience` rides on every spoken line (`audience` in the utterance contract, `onprem-v1.md` section 7.3).
- Clips are keyed by the hash of the spoken text, as today. A child or parent wording has no clip until one is
  rendered; until then `clip_url` is `null` and the line is spoken live, or shown as text.
- Rate: `presentation.voice_rate` (setting `child.voice_rate`, 1.0) instead of the default 1.2, pitch preserved,
  for audio and the host's speaking video together. A rate the patient picked on screen always wins.

## 8 Parent check

`parent_check.required` (on the summary, with `child.confirm_with_parent`): above the summary, a card
`child.parentCheck.title` with the rows named in `parent_check.item_ids` (label and value from the summary) and one
button `child.parentCheck.confirm` → `POST /sessions/{id}/parent-check`. A wrong value is corrected in the summary
itself (`/summary/edits`); a corrected row leaves the list. Approving the summary is disabled until `required` is
`false` (the server answers `409 parent_check_required`). The card speaks to the parent: adult wording, no
decoration.

## 9 RED

On `red_core` and `red` the server sends `child_mode: "off"`, `audience: "parent"`, `celebrate: false` and no
decoration. The view shows the adult RED presentation unchanged; the RED core questions are the signed adult
wording addressed to the parent.

## 10 Examples

Age 8, the child answers, question `ear_side`: `child_mode: "playful"`; text "Hangi kulağın ağrıyor?"; options
"Sağ kulağım", "Sol kulağım", "İkisi de" as 76 px tiles; 👂 tile beside them; header star path with one gold
star; after the answer one reward star; rate 1.0. The next question `child_breathing_difficulty` (a red flag):
child wording, no emoji, no reward, expression `care`; a "yes" there sets `celebrate: false` for the rest.

Age 15, the child answers, the same question: `child_mode: "teen"`; the same child wording and option labels;
64 px tiles; no emoji, no reward, expression `calm`; the header shows five plain dots; rate 1.0.

Age 4: `answerer.options` is `["parent"]`, no choice screen, `child_mode: "off"`: the adult view, parent wording.

## 11 Strings

`child.*` in `apps/patient-web/src/i18n/{tr,en,ar,ru}.ts`: screen strings (choice screen, star path, parent check),
unsigned drafts, marked there. The question wordings themselves (`content/overlays/answerer_wording_tr.yaml`) are
signed in Turkish (clinician, 2026-12-19); en/ar/ru sessions use the signed pack texts. The child's own guide
phrases (greeting, acknowledgements, "I did not understand") are still the booth's signed "siz" phrases; a child
set needs wording and sign-off before it can replace them.
