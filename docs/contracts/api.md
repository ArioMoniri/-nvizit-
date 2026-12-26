# API contract v1

On-prem rebuild: the pod contracts (pre-visit table, appointment lookup, model endpoint, speech adapters, runtime
settings, ports, form JSON, ICD suggestions) are in [`onprem-v1.md`](onprem-v1.md). This file stays the contract
for flow 1.

All JSON. Base path `/api/v1`. Errors: `{"error": {"code": "string", "message_tr": "string", "retryable": bool}}`.
On patient routes (`/sessions/{id}/…` except `red/acknowledge`) of a non-Turkish session the error also carries
`"message"` (the patient text in the session language) and `"language"`; `message_tr` stays Turkish for staff.
Timestamps ISO-8601 UTC. Ids are UUIDv7 strings. The browser never sees model names, prompts or raw scores.
An unexpected server failure is `500 internal_error` with `"retryable": false` and an `error_id` (sim review r11,
M1): the booth does not offer it again. There is no staff call (owner decision: the hospital has no
staff-call feature; `POST /sessions/{id}/staff-call` and `SessionState.staff_call` were removed).

## Booth (patient-web) — origin `onvizit.<domain>`

Auth: the booth device holds a Keycloak `booth` realm client credential (server side, in the Next.js BFF). A staff member signs in on P1 (`staff` realm, short session) to start each patient session. The session cookie `__Host-onvizit_booth` is bound to one patient session and is destroyed at P10 or after 10 min idle.

Booth BFF cookie relay (apps/patient-web): the BFF keeps its own AES-GCM sealed cookie `__Host-onvizit_bff`
(session id, idle window and the API booth token taken from the API's `Set-Cookie` on `POST /booth/sessions`)
and sends that token upstream as `Cookie: __Host-onvizit_booth=<token>` on every `/sessions/{id}/…` call. It
also sets `__Host-onvizit_booth` itself to the API's token (same attributes, same lifetime) so the STT
WebSocket, which the edge routes from the browser straight to `services/api`, carries the cookie the API
checks. When the API destroys its cookie (`done`, `health_data_processing` withdrawn, `401 session_idle`,
`booth_cookie_invalid`) the BFF clears both.

### `GET /booth/departments` → `[ { "code": "string", "name_tr": "string", "names": { "en": "string|null", "ar": "string|null", "ru": "string|null" } } ]`
From the loaded `PackRegistry`: the full outpatient list (26 departments), sorted by `name_tr` in Turkish
alphabetical order with `genel` last. `names` is null for a language without a complete translation. Unknown
codes resolve to `genel`. No authentication (no personal data).

### `GET /booth/languages` → `[ { "code": "tr|en|ar|ru", "name": "Türkçe", "dir": "ltr|rtl", "reviewed": true } ]`
Languages the booth offers now: Turkish always; another language only when `ONVIZIT_BOOTH_LANGUAGES` lists it
and every pack has a complete, current translation (unsigned AI drafts also need
`ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=true`, refused in production). `reviewed: false` marks a draft.
No authentication.

### `GET /booth/phrases?lang=xx` → `{ "lang": "xx", "phrases": { "<key>": "text" } }`
Booth assistant phrases from `content/phrases/ui_phrases_<lang>.yaml`. Keys include `greeting`, `how_it_works`,
`voice_or_type`, `narrative_prompt`, `ack_short_1`..`ack_short_3`, `transition_questions`, `clarify`,
`confirm_prefix` ("Yani"), `closing`, `summary_intro`, `fatigue_ok`, `staff_coming` and the older ids. A language
not offered → `422 language_unavailable`; missing phrase files → `503 phrases_unavailable`. No authentication.

### `POST /booth/sessions`
Staff starts a session. Staff JWT (realm `staff`, role `booth_staff`, audience `onvizit-api`) in `X-Staff-Authorization: Bearer <jwt>`
(sent by the booth BFF) or, if absent, `Authorization: Bearer <jwt>`.
```json
{ "first_name": "string", "last_name": "string", "protocol_no": "string", "language": "tr|en|ar|ru (default tr)", "booked_department": "code|null", "mode": "typed|voice (default typed)" }
```
A language the booth does not offer → `422 language_unavailable` ("Bu dil şu anda kullanılamıyor."). The
session language never changes; triage runs on item ids and codes only and is identical in every language.
→ `201 { "session_id": "uuid", "resume_until": "ts", "state": SessionState }`
Identifiers are stored encrypted (column-level, key from OpenBao). Never logged.
Sets `__Host-onvizit_booth` (Secure, HttpOnly, SameSite=Strict, Path=/). Every `/sessions/{id}/…` call below
requires that cookie for that session; it is destroyed by `GET /done`, by withdrawing `health_data_processing`,
by `POST /booth/reset`, or after 10 min without a request (`401 session_idle`).

On the pod (on-prem profile) the same path also takes a lookup ticket instead (`lookup_id`, `choice_id`,
`confirmed`): the session of flow 2, bound to one pre-visit row, with no staff token. That body, its answer and the
story routes `GET /sessions/{id}/story` and `POST /sessions/{id}/story/decision` are defined in
[`onprem-v1.md`](onprem-v1.md) sections 5.4 and 10.6. In the cloud profile a ticket body is refused (`422`).

### `POST /booth/sessions/{id}/resume`
Staff (same auth as above) re-issues the booth cookie for an unsigned session within 7 days of its start
(`410 resume_window_closed` otherwise). → `SessionState`

### `POST /booth/reset` → `200 { "ok": true }`
End of a patient's turn at the booth (RB-66: done, idle, "not me", staff reset, RED acknowledged). Every live
booth cookie of the session the sent `__Host-onvizit_booth` belongs to is destroyed, so a replayed request with
the old cookie or session id gets `401 booth_cookie_invalid`; the response clears the cookie and is `no-store`.
No other credential: holding the cookie is the right to end it. Answers the same with no cookie or a dead one.
The cloud BFF calls it from `POST /bff/reset`; the pod booth, which has no BFF, calls it directly.

### `POST /booth/warm` → `202 { "ai": AiStatus }`
Staff (same auth as above), no body, no patient data. The booth calls it on app load and on the identity
screen so the on-demand GPU (cold start ≈ 8.5 min) is warming before the patient reaches the narrative;
`POST /booth/sessions` and `…/resume` warm it too (in the background). Idempotent: while the GPU is launching,
loading or ready nothing happens, and at most one warm request per `ONVIZIT_AI_WARM_INTERVAL_S` (default 30)
reaches inference from an API process. Answers the current readiness (below).

### `GET /sessions/{id}/state` → `SessionState`
```json
{
  "session_id": "uuid",
  "screen": "consent|department|narrative|confirm|question|red_core|red|summary|readback|story|research|done",
  "department": { "code": "kardiyoloji", "name_tr": "Kardiyoloji" } ,
  "booked_department": { "code": "...", "name_tr": "..." },
  "progress": { "answered": 7, "estimated_total": 18, "fraction": 0.39 },
  "time_left_s": 240,
  "mode": "voice|typed",
  "question": Question | null,
  "language": "tr|en|ar|ru",
  "red": { "script_id": "string", "language": "tr|en|ar|ru", "text": "patient text (session language)",
           "text_tr": "same as text (key kept)", "staff_text_tr": "Turkish text for staff",
           "clip_url": "string|null", "staff_handoff": StaffHandoff } | null,
  "red_core": RedCore | null,
  "pending_confirmations": [ExtractedFact],
  "can_finish_early": true,
  "consents": ["health_data_processing", "voice_recording"],
  "narrative": NarrativeState,
  "ai": AiStatus,
  "deferred": ["item_id"],
  "collected": Collected | null
}
```
`Collected` (the patient's live "collected information" panel; display only):
```json
{ "language": "tr|en|ar|ru",
  "progress": { "done": 5, "total": 12 },
  "sections": [ { "section_id": "medications", "title_tr": "İlaçlarınız ve alerjileriniz",
                  "progress": { "done": 1, "total": 3 },
                  "items": [ { "item_id": "current_medicines", "label_tr": "Düzenli kullanılan ilaç",
                               "value_tr": "Evet|null", "status": "done|to_check|asking|upcoming|skipped|not_needed",
                               "chips": ["string"], "entries": [CollectedEntry] | null,
                               "rank": 0, "added": true, "added_by_label": "Ateş",
                               "reason": "covered_by|out_of_scope", "by_label": "string",
                               "previous_value_tr": "string" } ] } ] }
```
What the booth has written down so far, computed on every state from the engine state with the same section
and label logic as the patient `/summary`: sections in pack order with their `/summary` ids and titles, signed
pack labels in the session language (the summary's own fallback to Turkish), never model text. `done`: answered
or confirmed (also "Bilmiyorum"), `value_tr` exactly as `/summary` renders it; `to_check`: a fact told in the
story or a reply that waits for the patient's check, `value_tr` as `pending_confirmations` shows it (the end
check); `asking`: the current question (`value_tr` is a told value or null); `upcoming`: still to be asked
(`value_tr` null); `skipped`: the patient skipped it (`value_tr` null). Items the engine will not ask (out of
scope, covered by another answer, past the question budget) are left out, so `/summary`'s "Sorulmadı" items
never appear. `chips`: a multi-choice value's option texts (empty otherwise). `progress`: done over
done + to_check + asking + upcoming (skipped counts in neither), per section and overall. Never carries the
triage level, red-flag logic, scores or staff-only data; never read by triage (P2) and never part of the
summary or its `document_hash`, which stay byte-identical; a pure function of the log (P15). `null` before a
department is set, on RED (the panel is hidden), and from an engine without the panel.
While the opening story is still open, `upcoming` follows a preview plan the story's pending facts make (as if
the story were closed; display only, nothing is asked from it). What the latest patient turn changed is marked
for one state, from the log alone (the engine state's `panel_before`): `not_needed` rows (planned before the
turn, now covered by another answer, `reason` `covered_by` with the covering item's signed `by_label`, or out
of the plan's scope, `out_of_scope`; never a red flag, never the question budget, outside `progress`);
`added: true` with `added_by_label` (the signed label of the patient-told item whose answer or story fact
opened the row); `previous_value_tr` on a corrected answer. `rank` (upcoming rows): the place in the asking
order. These keys are absent when not set.
`entries` (medicine capture; `medicine_list`, `allergy_list`, `chronic_illness_list` when `done`): the names
the patient confirmed, corrected or typed with the latest answer (`POST /answers` `entries`), read from the
vault, never logged: `{ "name": "string", "dose": number|null, "unit": "mg|…|null", "frequency":
EntryFrequency|null, "status": "confirmed|corrected|typed" }`. Entries the patient skipped ("Bilmiyorum") or
the server's own unconfirmed reading are never shown; absent (null) otherwise, and the item shows `value_tr`.
The booth words dose and frequency in the session language ("Glifor 1000 mg · günde 2 · sabah, akşam") and
shows each entry as a chip. Display only, like the rest of the panel.

`AiStatus` (always present):
```json
{ "state": "ready|warming|unavailable", "eta_s": 300, "late_read": "pending" }
```
`late_read` (sim review r7 C2) is present only as `"pending"`, with `state: "warming"`, once the session's
wait has ended while the GPU still warms and a story turn only the rules read can still be read by the model
(screen `narrative` or `question`, before the end check); the booth does not hold the patient for it.
`eta_s` is an integer number of seconds (an estimate, never below 30 while warming), `0` when `ready`, `null`
when `unavailable`. `warming` with the screen `narrative` means the booth is waiting for the AI (see "AI
readiness gate" under the narrative). `unavailable`: inference unreachable, the GPU cost cap reached, a failed
launch, no `ai_processing_cross_border` consent, or this session's wait already ended without the AI and no
late read can come; the
interview runs on the deterministic fallback. The status is fetched from inference's
`GET /internal/gpu/status` and reused for `ONVIZIT_AI_STATUS_CACHE_S` (default 5) seconds, so polling booths
do not load inference; a `cold` GPU found by a status read is warmed (same throttle as `/booth/warm`).
For a `cold` GPU `eta_s` is the cold start observed (sim review r23 C5): the controller's `cold_start_s`, else
the warm-up this API process saw, else `ONVIZIT_AI_TYPICAL_ETA_S`.

`ai_notice` (sim review r23 C5; staff only, Turkish; `null` when the AI is ready or near, without AI consent,
and after the story): `{ "code": "ai_unavailable", "eta_s": null, "text_tr" }` or
`{ "code": "eta_over_story_cap", "eta_s": 1418, "story_cap_s": 180, "text_tr" }` when the estimate is beyond
the signed story time limit, so the model will not read this story in time. Nothing is blocked.
`deferred`: items the narrative or a question-phase reply already mentioned; they wait in
`pending_confirmations` for the single batched check at the end and are not asked again. Never deferred: red
flags, items a RED rule reads and items whose trigger opens red-flag questions; those are asked directly and
first, and the answer supersedes the pending fact. Once the end check has begun (engine `final_check`), no
new reply facts are taken.

`NarrativeState`:
```json
{ "open": true, "turns": 2, "max_turns": 4, "time_left_s": 95,
  "closed_reason": "patient_done|max_turns|time_cap|red_flag|null", "queued": 0,
  "follow_prompt": { "n": 1, "text_tr": "…" },
  "covered": [ { "item_id": "chief_complaint", "label_tr": "Ana şikâyet", "status": "pending|will_ask|confirmed" } ] }
```
`covered` lists the items the patient's own words (narrative turns and replies) cover so far, by their signed
label in the session language; never model text; one entry per item. `status`: `pending` waits for the end
check; `will_ask` is an urgent item (red flag, an item a RED rule reads, an item whose trigger opens red-flag
questions) the story mentioned, which is still asked directly and first (P6/P9), so it is not waiting for the
end check; `confirmed` was decided by the patient (an API-only status string; the booth may show any status
the same way). `max_turns` and `time_left_s` are the signed policy limits in force, also before the first turn
(then the full `time_cap_s`); `max_turns` is 1 and `time_left_s` null when no signed narrative policy is in
force. `queued` counts the turns kept while the booth waits for the AI and not read by the model yet
(the deterministic fills read them at once, R6-M1). `follow_prompt` (RB-22, null when none) is the next signed
follow prompt of the open story, asked instead of "anything else?", in the session language. Order (owner decision
111): the story, prompt 1 while the story leaves one of its signed `covers` untold, then the red-flag questions,
then prompt 2: once no red-flag question is due the API writes `narrative_reopened` with `follow_prompt` (the
engine's `narrative.follow_waiting`) and the story opens again for it. The turn after a prompt is logged as
answering it (`narrative_submitted.follow_prompt`). It never covers a red flag or an item a RED rule reads, and it
is off until `content/overlays/open_prompts_follow_tr.yaml` is signed and `follow.enabled`; `closed_reason: "red_flag"` means a red-flag mention ended the narrative at once (see below).
`progress.fraction` never decreases within a session (server clamps). Patient-facing keys (`text_tr`,
`help_tr`, option `text_tr`, `label_tr`, `value_tr`, `title_tr`, `readback_text_tr`, `patient_text_tr`) keep their
names and carry the session language; `department` and `booked_department` also carry `names`. Staff read
`red.staff_text_tr` and `red.staff_handoff`.

`RedCore` (the short RED core interview, owner instruction 2026-12-12; null when the session never entered
it, absent on older servers):
```json
{ "started_at": "ts", "time_cap_s": 120, "time_left_s": 87, "max_questions": 6, "asked": 2,
  "closed_reason": "patient_stop|staff_arrived|time_limit|null" }
```
When triage turns RED the staff alert goes out at once, exactly as before (the rules-triage MEDLOG record that
feeds the ops safety view and `/internal/ops/red`, `red.staff_handoff`, `onvizit_api_red_triggers_total`), in
the same request that recorded the deciding answer. The API then appends the engine event
`red_core_started { slots, max_questions, skip_told, skip_listed }` (slots: the core list of
`onvizit_protocols.red_core`, filtered to the session pack's existing signed, non-red-flag items; `max_questions`
6; `skip_told`: the list items passed over while told; `skip_listed`: `current_medicines` passed over once
`medicine_list` is answered with entries; `flag_slots` (sim review r23 M6): the red-flag items among the slots
the core may ask, in ortopedi the signed head-injury flags after a confirmed head strike; absent in older
logs; pack revision 20, absent in older logs: `closing_item`, the open closing question
`red_core_anything_else`, asked once after the slots are done, as the core's last question and within
`max_questions` like every core question (a core that used the limit on its slots does not ask it), never
after `red_core_ended`, its reply stored word for word and shown under `handoff.core`; pack revision 21 (owner
decision of 2026-12-19), absent in older logs: `closing_beyond_max: true`, with which the closing question is
always the core's last question and may be one beyond `max_questions` (a seventh after six slot questions;
the slot questions themselves stay within `max_questions`, and `red_core.asked` counts the closing question
too, so it can read 7 beside `max_questions` 6); pack revision 22: the `slots` of the rule that decided the RED
follow the department's own slots (dahiliye's `fever_present` after `r_drowsy_confused`, `red_core.RED_CORE_RULE_SLOTS`),
written into `slots` like every slot, so replay never reads the table; `told_open_slots`, ortopedi's weight-bearing slot `cannot_bear_weight`, asked after the
head-injury slots once an injury is confirmed or told, or the item itself is told) and the screen becomes
`red_core`: `question` is the next core item, `red` is
already filled (script, staff text, handoff). The core asks, in this order and only when not yet answered,
skipped or waived: `age_years`, `sex`, `allergies`, `allergy_list`, `current_medicines`, `medicine_list`,
`chronic_illness` (or `chronic_conditions`), `chronic_illness_list`, `pregnancy`; list items and `pregnancy`
only when their gate is met by confirmed answers. A "yes" to a list-opening question on `red_core` that names
lexicon entries ("penisilin var kızım") records them as a pending told fact of the list item
(`facts_extracted`, `origin: reply`), and that list slot is not asked (sim review r12 M8). A fact the patient
already told is asked as a quick check (`question.told`, `confirm_tr`). At most `max_questions` slot answers,
then the closing question (pack revision 21: also when the slots used them all); no
other question and no further red-flag screening. Triage stays RED whatever the answers. The booth shows a
calm banner ("Görevli geliyor, bu arada birkaç kısa soru") with a stop button. The core ends, and the screen
becomes `red`, when its items are done or the cap is reached, when the patient stops
(`POST /red/core/stop`), when staff take over (`POST /red/acknowledge`), or after `ONVIZIT_RED_CORE_TIME_CAP_S`
(default 120) seconds: the API writes `red_core_ended { reason }` (`patient_stop|staff_arrived|time_limit`;
the time limit is checked on `GET /state` and on every write, against the API clock; the engine reads no
clock). Answers, `interpret` and corrections (`PUT /answers`) work on `red_core` as on `question`. Logs
without `red_core_started` replay unchanged (straight to `red`). Metric
`onvizit_api_red_core_total{outcome="started|patient_stop|staff_arrived|time_limit"}`.

`StaffHandoff` (staff-only, always Turkish, never part of `PatientSummary` or the signed document; the booth
shows it in the Turkish staff block of the RED takeover; the same object is `handoff` of
`GET /sessions/{id}/staff-summary`):
```json
{ "level": "RED|YELLOW|GREEN",
  "trigger": { "rule_id": "r_blood_vomit_stool", "items": [StaffEntry] } | null,
  "complaint": StaffEntry | null,
  "medicines": [StaffEntry],
  "age": StaffEntry | null, "sex": StaffEntry | null,
  "told": [StaffEntry],
  "core": [StaffEntry], "core_status": "asking|done|patient_stop|staff_arrived|time_limit|null",
  "doctor_completes": [StaffEntry],
  "told_lines": [ { "item_ids": ["string"], "said_tr": "string", "core": true, "text_tr": "string" } ],
  "narrative_alert": [ StaffAlert ],
  "story_red_flags": [ StaffAlert ],
  "priority": "high|null",
  "conflicts": [ { "item_id": "string", "label_tr": "string", "said": "alert|story_yes|story_list",
                   "answer_tr": "Hayır", "text_tr": "Hikâyede anlattı, soruya \"Hayır\" dedi: kontrol edin" } ],
  "concerns": [ { "label_tr": "Hastanın endişesi", "text_tr": "kalp krizi mi geçiriyorum diye korkuyorum" } ],
  "prompts": [ { "code": "orthostatic", "text_tr": "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun" } ] }
```
`prompts` (pack SIGNOFF.md revision 8, round-4 row A14 (a); absent on older servers): static staff prompts.
`orthostatic`: on a RED whose session department pack is `dahiliye` or `gastroenteroloji`, the signed line
"Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun". Revision 9 adds `rule_note` (the `staff_note_tr`
of a fired YELLOW rule, e.g. "Kapiller kan şekeri"), `glucose` ("Ev şeker ölçümü: {value} mg/dL — hastaya
sorun" when `known_glucose` is below 70 or 300 and above), `pack_years` ("Paket-yıl (hastanın
yanıtlarından): {value}") and, on a RED, `bleeding_risk` ("Kanama riskini artırabilecek ilaç
(doğrulanmadı): " and the antiplatelet, anticoagulant or NSAID names from the medicine list). On a RED,
`age`/`sex` not asked carry `value_tr` "Sorulmadı, lütfen hastaya sorun" and `status: "not_asked"`. Staff
only, Turkish only, never shown or spoken to the patient, never in the patient summary, and they never change
triage. `triage.yellow_review` may carry `red_flag_story_conflict` (revision 9, E1): a red flag the story
told was answered "no" (a review code, never the level). Revision 10 (F19) adds `red_note`: on a RED, the
`staff_note_tr` of a fired RED rule ("Belirtilerin başlama saati / son normal görülme: hastaya sorun" on the
noroloji and beyin_cerrahisi sudden weakness and speech rules).
`lists` (medicine capture; absent on older servers): `[ { "item_id": "medicine_list|current_medications|allergy_list|chronic_illness_list|surgery_list|<any free-text item>",
"label_tr": "string|null", "lexicon_version": "string|null", "entries": [ { "line_tr": "Glifor (metformin) 1000 mg · günde 2 kez",
"said", "name", "ingredient", "code", "dose", "unit", "frequency_tr", "decision": "confirmed|corrected|typed|dont_know|unconfirmed|as_told",
"decision_tr": "hasta onayladı|hasta düzeltti|hasta yazdı|hasta adını bilmiyor|doğrulanmadı|hastanın sözleri (sözlükte yok)" } ] } ]`: the structured
list of the latest answer of each list item (names read from the vault). An answer posted without `entries`
shows the server's own reading as `unconfirmed`. Every answered free-text item but the complaint has a row,
and every part of its text no entry names is an entry of its own in the patient's words as typed (`as_told`,
never accepted from the booth): a name the lexicon does not know is never left out of the handoff; after a
correction (`PUT /answers`) the corrected text's parts are shown this way until it is answered with entries
again.
Sim review r10 C3: an end-check decision on a told list
(`confirm`, or `edit` with `value.text` and optional `value.entries` as on `POST /answers`), a summary edit
(`POST /summary/edits` with optional `entries`) and a correction (`PUT /answers`) are read with the same
lexicon, so the list and its "Doktor dikkatine" checks follow them (an exact server reading counts, marked
"(doğrulanmadı)"); a rejected told list has none. Staff only, never in the patient summary or the signed document.
`core` (absent on older servers): one row per RED core item of the session pack whose gate is met, in core
order: the answer as shown, or `value_tr` "Sorulmadı, lütfen hastaya sorun" with `status: "not_asked"`.
`core_status`: `asking` while the core runs, `done` when it finished, else the `red_core_ended` reason; null
when the session never entered the core.
`doctor_completes` (pack revision 11, "shorten the core"; absent on older servers): the session pack's
examination-page items the booth never asks (DSL `doctor_completes`; a module item only when its module is
open), each with its answer if one exists (a value the patient volunteers in the story or a reply is kept
and confirmed at the end check, never asked), else `value_tr` "Doktor tamamlar" and `status: "doctor_completes"`.
`told_lines` (sim review r24 F4; absent on older servers): on a RED, what a RED-core reply told beside its
answer and the patient has not confirmed, one line per reply sentence with the patient's words: `text_tr`
"Hasta anlattı (doğrulanmadı): Baş ağrısı; Ağrının yeri: “…”". Empty otherwise. No rule reads it: the staff
lines and triage read confirmed answers only. The staff RED text (`red.staff_text_tr`) puts the core's closing
reply ("Hastanın eklediği: “…”", word for word) and these lines right after the fired rule's items.
`StaffEntry`: `{ "item_id", "label_tr", "value_tr", "status": "answered|unknown|skipped|told_unconfirmed" }`
from the staff summary (Turkish labels and values). `trigger`: the RED rule that fired and the items its
condition reads (null unless RED). `complaint` is the normalised `chief_complaint` (vault refs resolved),
`medicines` are `current_medicines` and `medicine_list`, `age`/`sex` are `age_years`/`sex`, each when shown
(answered, skipped or told). `told` lists every fact the patient told in the story or a reply and has not
confirmed, with `value_tr` "Hasta anlattı (doğrulanmadı): <value>" (an item with a confirmed answer shows the
answer instead). `narrative_alert`: the red-flag items whose mention closed the story (`closed_reason:
"red_flag"`): a decision-table alert in the closing turn's words or a red-flag "yes" extracted from the story.
`story_red_flags` (sim review r8 F2; absent on older servers): every red-flag item extracted from the story as
"yes" and not answered "no", one row each (`narrative_alert` holds only the mention that closed the story).
Rows of `narrative_alert` and `story_red_flags` for a neurological red flag (`sudden_one_side_weakness`,
`sudden_speech_difficulty`, `sudden_vision_loss`, `worst_headache`) may carry `said_tr` (r8 F19): the
patient's own story sentences behind it plus every sentence of that turn with a time word ("bu sabah …, 15
dakika sürdü"), in standard written form, at most 300 characters, never model text; absent when none.
`StaffAlert`: `{ "item_id", "label_tr", "said_tr"?, "quote_tr"?, "episode_tr"?, "side_tr"?, "priority"? }`.
Sim review r10 M4 (any red-flag row, absent when the story has none; the patient's own words in standard
written form, never model text): `quote_tr` the clause(s) holding the red flag ("Hastanın kendi sözleri":
the span the story reader recorded, else the clauses a decision-table alert matches), `episode_tr` the
episode's time, duration and course from that sentence and the sentences right after it that only add time
("bu sabah · 15 dakika sürdü · geçti"), `side_tr` a side with its body part ("sağ elim"). r10 M3:
`priority: "high"` on a possible stroke (`sudden_one_side_weakness`, `sudden_speech_difficulty`,
`sudden_vision_loss`), told as a "yes" or alerted in the words; `story_red_flags` also lists such an alert.
It shows at once, before the patient confirms it; the patient's triage still follows the answer (P2). The
handoff's `priority` is `high` when any row is. `red.staff_text_tr` (r10 m9) is built from the fired rule's
items and values, `Hastanın kendi sözleri: “…”` of its row and the rule's `red_note`; it is never a copy of
the patient's script (the script when there is no trigger). On a
RED, `bleeding_risk` also reads the told, unconfirmed medicine text (r8 F3): antiplatelet, anticoagulant and
NSAID names of the signed lexicon and the class word "ağrı kesici" (an NSAID is possible).
`conflicts`: a red-flag item mentioned in the story (`said: "alert"` an alert in any turn's words,
`"story_yes"` a "yes" extracted from the story) and then answered "no"; an alert said only in clauses that
deny it ("bayılma falan da olmadı", r18 M2) is none. `"story_list"` (r18 C1): a medicine list was told while
`current_medicines` is answered "no". Conflicts do not change triage (P2);
they are for staff to check. `concerns` (sim review round 3, m4): a fear the patient stated in the story
("… diye korkuyorum", "kötü bir şey mi"), in standard written form; it is cut from the complaint and shown
to staff only, never in the patient summary, the read-back or triage. Proposal, not implemented (left open in the
round-3 sign-off, F1: the owner has not chosen between its options): the engine's
`triage.yellow_review` (review codes that never change the level) is the natural carrier for a
`red_flag_story_conflict` code, so the conflict also reaches the queue view; it is not used now because
`yellow_review` is part of the engine's replayed triage and adding a code there is a triage change.

`Question`:
```json
{
  "item_id": "string",
  "kind": "yes_no|single_choice|multi_choice|free_text|number|scale",
  "text_tr": "verbatim pack text",
  "help_tr": "string|null",
  "why_tr": "string|null",
  "options": [ { "code": "string", "text_tr": "string" } ],
  "unit": { "code": "mg", "text_tr": "miligram" } | null,
  "allow_skip": false,
  "allow_unknown": true,
  "tier": "T0|T1|T2",
  "clip_url": "/api/v1/clips/<sha256>.mp3 | null",
  "clip_sha256": "sha256 of the spoken text; other languages hash \"<lang>:<spoken>\"",
  "language": "tr|en|ar|ru",
  "group_id": "string|null",
  "context": { "about_item": "pain_present", "about_label": "Ağrı" } | null,
  "told": { "label_tr": "Göğüs ağrısı", "value_tr": "Evet", "origin": "narrative|reply|implied",
            "value": "yes", "fact_id": "uuid" } | null,
  "confirm_tr": "Anlattığınıza göre: Göğüs ağrısı: Evet. Doğru mu?" | null
}
```
`why_tr` (pack revision 7, C1): the signed reason the booth says when the patient asks why the question is
asked (e.g. "Anlattıklarınız kanama riskini artırabileceği için soruyoruz, acil bir durumu kaçırmamak için."), in the session language; null for an
item without one (the booth then says its generic catalogue line). Never model text.
`told` is set when the patient already told this item (a pending fact) and it is still asked directly: a red
flag, an item a RED rule reads or an item whose trigger opens red-flag questions (sim review r3 M6). The booth
then puts the question as a check of what was said ("Anlattıklarınızdan not aldım: Göğüs ağrısı: Evet. Önemli
olduğu için bir kez daha soruyorum."; a booth catalogue line, the question text stays the signed pack text).
Signed label and rendered value only, never the patient's words (free-text items never carry it). The answer
still decides triage (P2).
`confirm_tr` (pack revision 10, round-8 F7; absent on older servers) is the signed told-confirm phrase
`told_confirm` ("Anlattığınıza göre: {label}: {value}. Doğru mu?", English, Arabic and Russian in
`content/phrases`) filled with `told.label_tr` and `told.value_tr`, in the session language. It is set
whenever `told` carries `value` and `fact_id`, except for a yes/no item told other than "yes" and on a clarify re-ask. The booth asks it instead of
`text_tr`: "Evet" answers the question with `told.value` (a normal `POST /answers`); "Hayır" or other words ask
or read `text_tr` as usual. Never model text; no pre-rendered clip (`clip_url` stays the question's own; the
booth speaks the filled text on demand).
`context` is set on a follow-up related to something the patient described (same module, the module a described
answer opened, or the same section): `about_label` is the signed label of that fact in the session language, so
the booth can say a templated lead-in ("Ağrı hakkında birkaç şey soracağım"). It never carries free text from the
patient or a model.
`clip_url` is null when no rendered clip exists for the text (always, for a non-Turkish session without
`ONVIZIT_CLIPS_MANIFEST`); the booth then calls `POST /tts` with the text and the session language.
`yes_no` answers are `"yes"|"no"|"unknown"|"not_understood"`. `multi_choice` is never used for red-flag items.

### `POST /sessions/{id}/consent`
```json
{ "terms_version": "string",
  "scopes": ["health_data_processing", "ai_processing_cross_border", "voice_recording"],
  "text_sha256": { "<scope>": "sha256 hex of the consent text shown for that scope" },
  "research_interest": false }
```
`research_interest` (optional, default false) is the patient's "ask me about research" tick. It is a wish, not a
consent: nothing enters the ledger. While research is available it makes the session go to `screen = research`
after signing, where the research consent is asked with its own text (`POST /research`); otherwise it is ignored.
→ `SessionState`. Every scope in `scopes` needs its `text_sha256` (`422 consent_text_hash_required`).
A non-Turkish session consents to `terms_version` `"<base>:<lang>"` with `text_sha256` of the text shown in that
language; a version for another language → `422 consent_language_mismatch`. The same applies to `POST /research`.
The text shown, and so its hash, is the deployment's variant (`legal.cloud` or `legal.onprem` in the booth's
dictionaries), picked from the server's profile: the BFF context's `deployment` in the cloud product,
`GET /api/v1/booth/presentation` `deployment` on the pod.

| Scope | Required | Effect when absent |
|---|---|---|
| `health_data_processing` | yes (KVKK md.6 açık rıza) | `422 consent_required`; session cannot start |
| `ai_processing_cross_border` | no (KVKK md.9) | no AI lanes: static question order, no extraction, no planner, deterministic read-back text |
| `voice_recording` | no | voice mode, voice narrative, STT, intake and read-back recordings are refused (`403 consent_required`); the read-back is attested by checkbox only |
| `research` | separate, later (`POST /research`) | — |
| `research_passage` | separate, later (`POST /research`, its own line), only with `research` | the read-aloud passage is refused (`403 consent_required`) |

The ledger stores terms version and text hash per scope; both go into the signed document. Text sent to
inference is anonymised first (names, protocol number, TC kimlik, phone, e-mail, addresses, dates of birth).
Consent errors: `403 { "error": { "code": "consent_required", "scope": "<scope>", ... } }`.

### `POST /sessions/{id}/consent/withdraw`
`{ "scopes": ["voice_recording" | "ai_processing_cross_border" | "health_data_processing" | "research"] }` → `SessionState`.
Withdrawing `health_data_processing` closes the session and clears the cookie. Withdrawing `voice_recording` or
`health_data_processing` deletes the session's raw intake recordings. `research` is refused here (`422
research_withdraw_needs_code`): the research record carries no session link, so this route could only record the
withdrawal and leave the record behind; research is withdrawn with its code (`POST /research/withdraw`), which
deletes the record. Every consent ledger row (grant or withdrawal, here or at `/consent`, `/research`,
`/research/withdraw`) is also written to `data_access.v1` as `consent.granted|consent.withdrawn` with `{ledger_id,
scope, terms_version, text_sha256, language, at}`, so a changed ledger row is detectable.

### `GET /sessions/{id}/records` → `PatientRecords` (staff JWT, role `booth_staff`)
The patient's acceptance and signature for this session, for staff (no name or protocol number):
`{ session_id, language, consents: [{scope, action, terms_version, language, text_sha256, at, actor, verified}],
signature: null | {signed_document_id, signed_at, document_hash, payload_sha256, key_id, signature_image_sha256,
consents_signed, readback_mode, valid}, integrity: {events_chain, consents_audited, signature}, retention:
{record_retention_years, due, destruction: "manual"} }`. `verified`: the ledger row matches its `data_access.v1`
entry; `valid`: the Ed25519 signature and payload hash check again; `due`: signing date +
`ONVIZIT_RECORD_RETENTION_YEARS` (null when unset). Audited as `session.records_viewed`; `404 session_not_found`.

### `POST /sessions/{id}/department`
`{ "code": "string" }` → `SessionState`

### `POST /sessions/{id}/narrative`
`{ "text": "string|null", "source": "typed|voice", "stt_run_id": "uuid|null", "done": false }` → `SessionState`
(`text` or `done` required, else 422). Screen `narrative` only (`409 invalid_screen` once it ended).

The narrative takes several patient turns. Each `text` is one turn: the server runs extraction on it and the
facts land in `pending_confirmations` (`confidence: "needs_check"`); `narrative.covered` reports which items
are covered so far. The screen stays `narrative` until the narrative ends, whichever comes first:
- the patient is done: `done: true` (with or without a last `text`), or a later turn that only says so
  ("Hayır, başka yok", "Bu kadar", "Nothing else", "Нет"…; not extracted);
- the signed turn limit (`narrative.max_turns`);
- the signed time limit, counted from the first turn (`narrative.time_left_s`; checked when a turn is
  extracted, so the turn that crosses it is still kept).

Then the questions follow (`screen = question`): there is no check after the narrative. Its facts stay pending
(`deferred`) and are checked once, together with reply facts, when the questions are done (`screen =
confirm`, before the summary). Once begun, that check is finished before any question; a rejected fact puts
its item back in the questions (one extra pass at most), then the flow ends. The planner runs once, when the
narrative ends. The limits come from `content/interview/narrative.yaml` (signed `Signed` values, record
`content/interview/SIGNOFF.md`; path `ONVIZIT_NARRATIVE_POLICY`, default beside `ONVIZIT_PACKS_DIR`) and are
written into the first `narrative_submitted` event, so replay never depends on the file (P15). Unsigned values
serve in dev and staging with a warning; production then keeps a single-turn narrative. The shipped limits
(4 turns / 180 s) are signed, so production runs the multi-turn narrative. Engine events:
`narrative_submitted` (per turn), `facts_extracted` (per turn, with `text_ref`), `narrative_finished`
(`reason: "patient_done"`). Pack revision 20 (sign-off item 7): outside the children's pack, a turn after
which the story reads as a relative typing for the patient ("dedem için yazıyorum") carries
`narrative_submitted.informant: "proxy"`; from then on `question.text_tr` and its clip are the item's signed
third-person wording (`text_proxy_tr`) for every item that has one, in the ordinary questions and in the RED
core. Wording only: answers, rules and triage are the same. Older logs have no such field and replay as they
were. Pack revision 22 (sign-off item SC7): the session state carries `informant` ("patient" | "proxy"); in a
relative's session `red.text` is the signed phrase `red_script_proxy` (staff keep the pack's script in
`red.staff_text_tr`) and the booth says `red_core_bridge_proxy` before the first RED-core question (cloud flow).

Fail-safe (sim review r11, C1/C2): the turn is stored before anything reads it, and the deterministic red-flag
check (the department decision table's alerts) reads its words first. Every enrichment step after it (the
model's extraction, site localisation, the complaint/onset/cue/medicine/age fills, the planner) and the
question pick on the way out (hidden differential, decision model, site question, ranker, rank plan, dedupe,
late read) is optional: one that raises is rolled back to a savepoint, logged as `optional_step_failed` with
the step's name and the exception's type only (never patient words) and counted in
`onvizit_api_optional_step_failed_total{step}`, and the booth goes on with the rules. A turn whose reading
fails as a whole is logged rules-only (`facts_extracted` with the told cues only, `skipped:
"lane_unavailable"`, owed to the model); a red flag in it still ends the story and is asked first, and staff
see it in the handoff at once. A failing pick falls back to the engine's static order, so `done` always
reaches the first question.

How a story turn is read (owner decision 159; the pod's admin setting `model.story_reading`, default `wait`):
every story turn waits for the model's reading before the booth goes on, so a red flag only the model reads in
the story is asked before any other question. The wait is bounded by the extraction lane's deadline
(`model.timeout_ms.extraction` + 3 s, 28 s by default): past it the turn is logged with the rules' reading
(`skipped: "lane_unavailable"`, owed to the model; a red flag the rules read closes the story as ever), the api
logs `narrative_wait_cut session_id=… mode=wait late_read=background` (codes only) and, on the pod, the model
reads the turn again in the background, so no later answer waits for it; its facts are the turn's late read
(`origin: "late"`, the R6-M1 path). A red flag that late reading tells as "yes" closes a story still open, or is
the next question once the one on screen is answered (the engine pins it, even where its module is not open
yet; ordering only, P2); confirmed, it is RED as any answer (on the pod the row's red value latches). The
booth never goes without an answer. With `model.story_reading` = `background` (never the default) a turn the
story's red-flag rules see nothing in is logged with the rules' reading at once (`skipped: "streamed"`, owed to
the model) and the model reads it while the booth goes on; its facts are the turn's late read when the model
answers, or in the request that ends the questions. A turn the rules see a red flag in waits for the model,
`ONVIZIT_NARRATIVE_WAIT_S` (8 s) at most, as does the request that ends the questions; past that the booth
goes on with the rules' reading (`narrative_wait_cut`) and the model's reading lands as the late read while
facts are still taken.
With `ONVIZIT_PREVISIT_TEXTS=background` (the default) the request that ends the questions and the end check
does not wait for the note and the story: they are made in the background and the row is written when they are
in; `GET /sessions/{id}/story` answers `409 story_not_ready` until then (the booth's preparing view). `wait` is the earlier behaviour. Every booth route answers with a `Server-Timing`
header (durations by cause only: `lane-<lane>`, `prefetch-<lane>`, `tts`, `db`, `total`), read by
`onvizitctl latency-sim`; `ONVIZIT_SERVER_TIMING=false` leaves it out.

`ExtractedFact`:
```json
{ "fact_id": "uuid", "item_id": "string", "label_tr": "Göğüs ağrısı", "value_tr": "Var, 2 gündür",
  "value": {}, "spans": [ { "start": 12, "end": 30 } ], "source_text_ref": "narrative",
  "confidence": "needs_check", "conflict": false,
  "related": [ { "item_id": "onset_unit", "value": "ay" }, { "item_id": "onset_amount", "value": 2 } ] }
```
`related` (pack revision 7, A4a; `[]` for every other fact): values of the item's derived items that the same
story clause states. Today only the onset filled from the story carries them ("2 aydır"); `value_tr` then
shows them after the bucket ("Birkaç ay önce ya da daha da önce (2 ay önce)"). They are recorded with the
fact's evidence only when the patient confirms the fact: never on reject or edit (an edit records only what its
own words state), and they are dropped when another story turn gives a different start.
Confirmed or edited facts are recorded with source `narrative` (evidence: the turn's or reply's text span) and
only then reach triage (P2). A fact whose item is answered meanwhile drops out of the list.

**One fact per item.** When several story turns tell the same item, the engine folds the later facts into the
first pending one (`fact_id` of the first; the later facts are `merged` and never listed), deterministically
from the log (P15): free text fragments are joined in the order told (`", "`; ≤ 2000 characters), so three
complaint fragments are one complaint; for yes/no a "yes" told in any turn wins, so a later "şimdi ağrı yok"
never undoes an earlier "ağrı var"; a multi choice is the union in the order told (`none`/`hicbiri` dropped
once a real option is named); a single choice or number keeps the first value told; a definite value always
replaces `unknown`. `conflict: true` marks a fact whose turns disagreed (yes and no, two different choices)
so the booth can ask the patient to check it with care; the patient can still edit it. Evidence of the
confirmed value cites every folded turn's span. A joined complaint may embed `txt_` references; the API
resolves them in `value_tr`, `value`, the summary and the read-back (a pending fact's `value` is never a
vault reference).

**Pending facts plan, never triage.** While a story or reply fact is pending (not a conflict, not an
urgent item), its value switches on the module its trigger opens, so those questions are asked with the
others, before the end check (pending `pain_present: "yes"` → the pain module). It never covers an item and
never reaches triage (P2); rejected or edited to another value, the module closes again (answers already
given stay).

The complaint (`chief_complaint`, the free-text item of `common.yaml` and `common_cocuk.yaml`) is never asked
after a narrative turn with text. When extraction gives no complaint fact for a turn (no facts, inference
down, no AI consent, ASCII Turkish such as "basim catliyo", or the model kept only an earlier turn's
complaint), the server fills it deterministically from that turn, so every story turn is part of the one
joined complaint: the patient's own words in standard written form (`normalise_tr`, Turkish sessions;
"başım çatlıyor"), trimmed (≤ 2000), without small talk at the start or end of the turn (greetings
"merhaba", thanks "sağolsun", an identity or language note "ben Suriye", "Türkçe az biliyor", "torunum
getirdi"; sim review round 3, m4: a greeting with particles "merhaba şükran", closings "teşekkürler",
"sağolun", a stated fear, which goes to the staff `concerns`), vaulted as a `txt_` reference, span over the kept words in that turn's `text_ref`. A turn that is
only small talk, a bare yes/no or "bu kadar" adds nothing; nor does a later turn whose words are all
covered by the other facts extracted from it ("metformin kullanıyorum" filling `medicine_list`), so the
complaint does not repeat them (the first turn always gives the complaint). It is an ordinary pending fact (`confidence: "needs_check"`) in the same `facts_extracted` event
(`run_id: null`, `filled_by: "narrative_text"`; never judged against a model run), so it goes through the
single batched check at the end (P2) and replays the same (P15). Rejected, the item is asked as a question in
the extra pass.
`value_tr` of a pending fact whose value is a `txt_` reference is the decrypted text.

The onset said in the story is filled the same way (`filled_by: "narrative_text"`, pending, checked at the
end): when exactly one clause gives when it started ("iki gündür", "dün akşam", "bu sabah başladı",
"birkaç aydır"), the item `onset` gets its bucket code (only when the department's pack has it; never
on two different starts, a range or a relative phrase). For a whole-number duration ("3 gündür", "2 aydır")
the onset fact carries the derived `onset_unit`/`onset_amount` as `related` (pack revision 7, A4a; the
amended "Derived items" rule of `content/packs/README.md`); they are never facts of their own. The onset is
then not asked again.

**Signed (pack revision 7, A4a).** Onset precision from the story (sim review r2 m5): see `related` above.

**Cue fill (deterministic).** A few items that gate a module or a rule are filled from the story's own
words when extraction gave no fact for them in that turn: `chest_pain_present` ("boğrum sıkışıyı",
"göğsüm"), `smoking` (`current`; `former` with "bıraktım"), `leg_weakness` ("sağ ayak uyuşuyo"),
`numbness_tingling`, `urination_change` ("çok tuvalete gitmek", "gece kalkmak") and `pain_sites` (body words
said with a pain word: "belim ağrıyor" → `bel`; an arm, a leg or a foot only with a side, "sağ ayağım ağrıyor" → `sag_ayak`, revision 8). The stems are one table
shared with the extraction guards (`onvizit_protocols.item_vocab`; the cue fill uses its stricter `CUE_STEMS`). Only in a clause with no negation
("sigara içmiyorum", "çişi normal") and not about someone else ("babam sigara içiyor"); only items of the
department's pack; never a derived item, and never a red flag except `sudden_one_side_weakness`. Each is a pending fact (`filled_by:
"narrative_text"`, `confidence: "needs_check"`) in the turn's `facts_extracted` event (P2, P15); an urgent
item among them (chest pain) is still asked directly, with `question.told`. Sim review r3 (M6) adds
`headache_present` ("başım ağrıyor", "kafam ağrıyor", "migren"; not "başladı"/"başka"), `fever_present`
("ateşim var", "ateşlendim"), `child_fever` ("ateşi var", "ateşlendi": third person only in pediatri),
`cp_radiation` (an arm or the jaw with a heaviness, pain or spread verb: "sol kolum da ağırlaşıyor" →
`arm`, "çeneme vuruyor" → `jaw`) and the red flag `sudden_one_side_weakness` ("sağ elim bardağı tutamadı",
"elim tutmadı": its fact stays urgent, so it is still asked directly and first, P6/P9). "mafi" denies a
clause; "yokuşta" no longer does.

Round 8 (sim review r8) adds detail cues, only for items the pack has and each pending: `cp_trigger` (`exertion`: "merdiven çıkarken", "yürürken", "yokuşta", with chest pain told), `cp_relief_rest` ("durunca geçiyor", "dinlenince geçiyor", "geciyi"), the headache items `aura_present`/`aura_minutes`, `headache_features`, `headache_frequency`, `headache_side`, `analgesic_days_month` (only once a headache was told), `family_history` (blood kin with an illness: "annemde migren") and `child_fever_max` (pediatri). The cue fill and the medicine reader also run over every question reply (`filled_by: "reply_text"`, red flags excluded). Onset prefers the complaint clause and ignores durations in history or other-symptom clauses. A peak said with a severity reply ("şu an 3 ama tutunca 8 9") is recorded as `answer_recorded.related` `severity_peak` (README A4a). Told derivations (`onvizit_protocols.told_derivations`) add pending `implied` facts: a single `pain_sites` site → `pain_location`, `child_fever_max` ≥ 38.0 → `child_fever`, `headache_present` → `pain_present`, `chronic_illness` no → `diabetes`/`hypertension` no, `hypertension` yes → `chronic_illness` yes plus its list label. They are confirmed at the end check like any told fact (P2) and never reach triage unconfirmed.

**AI readiness gate.** While the session has `ai_processing_cross_border` consent and `ai.state` is
`warming` when the narrative opens, the session waits at the narrative (event `ai_wait_started`
`{ "reason": "warming", "eta_s" }`, once per session). The patient can keep telling the story: every turn
is kept (`narrative_submitted`, vaulted) and read at once by the deterministic fills only (complaint, onset,
cues, medicines and age (R7-M2): `facts_extracted` with `skipped: "ai_warming"`, no model run; `narrative.queued` counts the turns the
model has not read yet), and `done: true` does not close the narrative yet. The wait ends
(`ai_wait_ended { "reason", "waited_s" }`) when the GPU is `ready` (`reason: "ready"`), turns `unavailable`
(`"unavailable"`), after `ONVIZIT_AI_MAX_WAIT_S` seconds (default 90; 0 turns the gate off; `"max_wait"`), on
a red-flag mention (`"red_flag"`) or by staff (`"staff_override"`), and a `done` given meanwhile closes the
narrative. The maximum is checked on every state request at the narrative. **No wait past the maximum (r9
C4):** when the GPU's `eta_s` is already beyond `ONVIZIT_AI_MAX_WAIT_S`, no wait starts:
`ai_wait_ended { "reason": "eta_over_max", "waited_s": 0, "eta_s" }` is written instead (no start, so no time
is paused; metric outcome `eta_over_max`). After the wait, while the GPU still warms, a story turn is read by
the deterministic fills only (`skipped: "ai_warming"`) and owed to the model like the turns told in the wait.
**Queued turns pause the time caps (r23):** such a turn is marked `queued: true` in its `facts_extracted`
(also `ai_wait_ended` with reason `max_wait` while turns are owed): the engine pauses the story's time cap and
the pack's time budget from then until the story closes or the model's late read arrives. Older logs carry no
mark and replay as they were. **Read again (R6-M1):** once the GPU is `ready` (at the end of the wait or on any later request),
while the screen is `narrative` or `question` and before the end check (`final_check`), every story turn only
the rules read (`skipped: "ai_warming"` or `"lane_unavailable"`) is read by the model once:
`facts_extracted { "origin": "late", "text_ref": <the turn's>, "run_id", "facts", "yellow_review" }`, logged
even when it finds nothing new. Its facts are story facts (pending, `origin: "narrative"` in
`pending_confirmations`, deferred or, for urgent items, asked directly); items already answered, skipped,
asked or told (any fact, whatever its status) are left out, and the engine refuses them too, so nothing the
patient said or decided is overwritten (P2). A lane failure leaves the turn to be read on a later request. Any `GET /state` or `POST /narrative` checks the wait, so the booth just keeps polling
`GET /state` (every few seconds) while `ai.state` is `warming`. Wait time does not count against the
narrative time limit or the session time budget. A red-flag mention typed during the wait (the department
decision table's `alerts`, deterministic, e.g. "kolum tutmuyor", "soğuk soğuk terliyorum") ends the wait and
the narrative at once (`narrative_finished { "reason": "red_flag" }`) and the red-flag questions follow
immediately, whatever `ONVIZIT_DECISION_MODEL` says.

**Red flags in any story turn.** The same holds without a wait: after every extracted narrative turn the API
checks the turn's words against the department's `alerts` and checks the turn's facts for a `"yes"` on a
red-flag item; either ends the narrative (`narrative_finished { "reason": "red_flag" }`, held by the engine
until every queued turn is extracted), so the red-flag questions come next. A red-flag "yes" from the story
stays a pending fact (P2); the item is asked directly (`covered` status `will_ask`).

### `POST /sessions/{id}/ai-wait/skip` → `SessionState`
Staff override (staff JWT as for `POST /booth/sessions`; no booth cookie needed): end the session's AI wait
now and continue with the deterministic fallback (`ai_wait_ended { "reason": "staff_override" }`, audit
action `session.ai_wait_skipped`). No open wait → the state unchanged. `404` unknown session, `410 session_closed` once it closed.

### `GET /sessions/{id}/staff-summary` → `StaffSummary`
Staff/clinician view (staff JWT as for `POST /booth/sessions`; no booth cookie needed; requires the session's
`health_data_processing` consent). Audited as `session.staff_summary_viewed` (`data_access`). Also readable
after the session closed.
```json
{ "session_id": "uuid", "language": "tr", "sections": [PatientSummary sections],
  "triage": { "level": "RED", "rules_fired": ["r_..."], "yellow_review": [], "red_flags_not_asked": true }, "handoff": StaffHandoff,
  "story_text_tr": "Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: … Hasta ayrıca şunları anlattı (doğrulanmadı): …",
  "ai": { "intake": "rules_only|ai", "state": "ready|warming|unavailable|no_consent|null", "eta_s": 1418,
          "story_turns": 2, "story_turns_read_by_ai": 0, "notice_tr": "Görüşme yalnızca kurallarla okundu: …" } }
```
`ai` (sim review r23 C5; `null` before any story turn) is read from the session's own log: `intake` is
`rules_only` when the model read no story turn (at once or late) and no reply; `state` and `eta_s` are those
recorded with the last story turn (`narrative_submitted.ai_state`, `ai_eta_s`; `null` on older logs);
`notice_tr` is the staff line of a rules-only intake, else `null`.
`triage.level` is the engine's level, except (sim review r11, C3) that a session still GREEN whose department
red-flag items none was answered or skipped (an empty or failed intake; GREEN is only the engine's default
then) reads `YELLOW` with `red_flags_not_asked: true`, and so does `handoff.level`: staff never see GREEN
before a red flag was asked. The engine's level, the MEDLOG triage record and the patient's summary are
unchanged.
`story_text_tr` (2026-12-12): the patient's story brief in the third person (`onvizit_protocols.story`, staff voice),
the facts told but not confirmed read last in one sentence marked "doğrulanmadı". Staff only, never signed.
In both briefs an answered medicine list reads from the entries recorded with it (read from the vault): each
medicine's name, then in brackets the medicine clarification's answers and the patient's own words ("Metpamid
(mide için)", "Beloc (sabah bir tane)").
`sections` are the patient summary's sections in Turkish, except that an item with no confirmed answer that
the patient told has `status: "told_unconfirmed"` and `value_tr` "Hasta anlattı (doğrulanmadı): <value>".
An item whose decision kept the patient's extra words (evidence `note`) has `note_tr` with them, appended to
`value_tr` as "(Hastanın sözleri: …)". No `readback_text_tr`, no `document_hash`: this view is never signed. `GET /sessions/{id}/summary` (what the
patient reads and signs, and its `document_hash`) is unchanged by it; it shows the same told items with the
patient wording instead (see `PatientSummary`).

### `POST /sessions/{id}/confirmations`
`{ "decisions": [ { "fact_id": "uuid", "decision": "confirm|reject|edit", "value": {} } ] }` → `SessionState` plus `edit_results`
Batch confirm is allowed (one tap "Hepsi doğru"); the booth sends a decision for every listed fact. A batch
over every listed fact always goes through: a decision on a fact that an earlier decision of the same batch
(or an answer) already settled is recorded and changes nothing. A `fact_id` that is not listed is
`409 unknown_fact`, before anything is written. For `edit`, `value` is either `{ "value": <typed> }` (the
item's kind: `"yes"|"no"|"unknown"` for yes_no, option code(s) for choices, a number for numeric, text for
free_text) or `{ "text": "2 ay önce" }`: the patient's own words, read by the deterministic reader (never a
model; `onvizit_protocols.edit_reading`):

- exact yes/no, "bilmiyorum" or option words first;
- **multi_choice** (sim review round 2, R2-M1): the words *add* to the fact's previous options, clause by
  clause ("bel, sag bacak" on `["gogus"]` → `["gogus", "bel", "sag_bacak"]`); a clause with a removal word
  ("değil", "yok", "çıkar", "hariç") takes its options out instead; "Hiçbiri" alone replaces the list.
  Clauses with words no option explains are returned as `unmatched` and the patient's words are kept with
  the answer as a vaulted note (`fact_decided.note`, summary evidence `{ "kind": "note" }`);
- **yes_no**: `understand` only, never the keyword reading's "no" ("su an yok, merdiven cikinca oluyi" is
  not "no"); when it abstains, the item's own term in the words (label words or a listed synonym,
  `item_mentions`) gives `"yes"` with the words kept as a note;
- other kinds: `understand`'s single reading ("2 ay önce" → `months`), then the keyword reading's; free
  text is stored in standard written form (as an answer).

An edit that resolves to the code the fact already had but carries more words (sim review round 3, M3:
"evet sol kola da vuruyor" on a "yes", "2 ay önce başladı, merdivende" on `months`) is `applied` with
`noted: true`: the words not explained by the code (option and label words, fillers, polarity words, the
number an onset edit used) are kept as `fact_decided.note` (summary evidence `{ "kind": "note" }`). The staff
summary shows them ("… (Hastanın sözleri: …)", `note_tr`); they never change which items are filled. An onset
with recorded `onset_amount`/`onset_unit` reads as said ("2 ay önce") when they agree with its code.

An onset edit fills its derived `onset_unit`/`onset_amount` when its words state them, by the answer rule
(`fact_decided.related`). Readable decisions are recorded; an edit whose words cannot be read holds **only
its own fact** (it stays in `pending_confirmations`, the screen stays `confirm`) and the rest of the batch
is recorded. The response lists every edit:
`edit_results: [ { "fact_id", "item_id", "status": "applied|noted|needs_clarification", "value", "value_tr",
"unmatched": ["sag ayak"], "noted": bool } ]`, so the booth can say "Şöyle anladım: Göğüs, Bel, Sağ bacak —
'sag ayak' seçeneklerde yok" and ask again about an unclear fact. A typed `{ "value": … }` that does not fit
the item still fails the whole call with `422 edit_not_understood` naming the fact (`error.fact_id`,
`error.item_id`); nothing of the batch is recorded. `value_tr` reads as the summary will (sim review r8 F16):
an edit whose words also state derived values ("3 gün önce" on a told "Birkaç gün önce") is `applied` and
reads "3 gün önce"; `noted` is only a value and derived values that did not change.

Pending facts carry `origin`: `narrative`, `reply` or `implied`. An `implied` fact comes from a confirmed
history answer (R2-M7, engine table): `heart_history`/`chronic_conditions` naming hypertension or diabetes
→ a pending `"yes"` for the single `hypertension`/`diabetes` item, "Hiçbiri" → a pending `"no"` for both;
the item is then not asked, and the patient checks it at the end (never a direct answer, P2). A pending fact
for the same item is superseded (a contradicted "yes" is flagged `conflict`). Answered, skipped and red-flag
items are left alone; nothing is implied once the end check has begun.

**Question de-duplication (signed decision tables, sim review r3: M4, M5, m1, m2).** After every step and
before the next pick, whatever `ONVIZIT_DECISION_MODEL` says, the server applies the department table's
`dedupe` rules (signed with the tables, SIGNOFF.md revision 7) and writes their outcome into the log, so
replay never reads a table (P15):
- `covers`: an active item that another answer already covers is waived, event `item_covered { "item_id",
  "by": ["item_id"], "rule": "<dept>@<version>:<sha12>#covers" }`. The item is then neither asked nor shown
  as "not asked" (`SessionState` does not list it). The engine refuses (`409 invalid_transition`) a red flag,
  a derived item, an item a RED/YELLOW rule reads, an item answered, skipped, told or being asked, and a
  waiver whose `by` items are not all answered or told with a definite value. Rules now: `pain_score` once
  `severity` is known and the complaint is pain (a pain word in the story, or the department's pain item
  "yes"); kardiyoloji `pain_qualities` ↔ `cp_character`; dahiliye `chronic_illness` once `chronic_conditions`
  is answered.
- `implies`: an answered or told item with a given value states another item, written as `facts_extracted
  { "origin": "implied", "text_ref": "event:<seq>|fact:<id>" }` with a pending fact (checked at the end,
  never a direct answer, P2; a multi-choice value is joined with the item's pending fact). Rules now:
  kardiyoloji `chest_pain_present = yes` → `pain_sites` `[gogus]`, `cp_trigger = exertion` →
  `pain_frequency` `aralikli`; nöroloji `headache_present = yes` → `pain_sites` `[bas]`.
- `order_last`: the decision model puts these items after every other item of its pick pool (the universal
  `severe_bleeding` screen after the department's red flags; dahiliye also `chronic_illness`), unless the story
  alerted them. `severe_bleeding` is still always asked (P6).

### `POST /sessions/{id}/answers`
`{ "item_id": "string", "value": any, "mode": "voice|typed", "client_ts": "ts", "skipped": false, "text": "string|null",
"entries": [ConfirmedEntry] | null }` → `SessionState`
Idempotent on `(session_id, item_id, client_ts)`.

`entries` (medicine capture; list items `medicine_list`, `current_medications`, `allergy_list`,
`chronic_illness_list` only; ≤ 30): the list as the patient left it, `{ "said", "name", "ingredient", "code",
"dose", "unit", "frequency", "match", "score", "decision": "confirmed|corrected|typed|dont_know" }`. `value`
stays the patient's text (with their corrections). The server keeps an `ingredient`/`code` only if it is in
its lexicon, else finds it again from `name`; any other `decision` is `422 invalid_answer`. Names, doses and
the patient's words go to the vault (`answer_entries`); `answer_recorded` carries `entries_ref`, per entry
only `match`/`score`/`decision`/`status` (no names), and `lexicon_version`, so replay never re-reads the
lexicon (P15). Without `entries`, a list answer stores the server's own reading with `decision:
"unconfirmed"`. Entries never reach triage (P2). Metric `onvizit_api_list_entry_decisions_total{kind,outcome}`.

Any reply can fill any item: `text` is the patient's own words for this reply (typed, or the STT transcript
sent to `/interpret`; ≤ 2000); a `free_text` answer is its own text. A `free_text` answer is stored in standard
written Turkish (Turkish sessions; `normalise_tr`, as `display` of `/interpret`), so the summary and the
read-back show "başım çatlıyor" for "basim catliyo"; the verbatim words (`text` if sent, else `value`) are
kept vaulted as the answer's quote (`answer_recorded.quote`) and are what extraction reads. A correction
(`PUT /answers/{item_id}`) of a `free_text` answer is normalised the same way. With `ai_processing_cross_border`, the
server runs extraction over it against the active items that are not answered, skipped, waiting or presented,
never red flags; the facts join `pending_confirmations` (`origin: "reply"`, `confidence: "needs_check"`), their
items go to `deferred` and are not asked. They are confirmed in one batch with the narrative facts once the
questions are done (`screen = confirm`); a rejected fact puts its item back in the questions. Once the end
check has begun no reply is extracted. Red flags are always asked directly
(P6, P9). A reply fact that is "no", "unknown" or a multi-choice "none" for an item the narrative already
told positively (a clause naming the item, by its label words or a listed synonym, with no negation or
uncertainty: "tuvalet çok gitmek" for `urination_change`) is dropped (sim review round 2, R2-M2); the
extraction lane itself keeps an "unknown" only with the item's term in the uncertain clause, one per span.
A reply fact must also be in the answer's scope (sim review round 3, M1): its item is the current item, an
item of the same pack module (related), or one the reply names by its item terms (`item_mentions`); an
"unknown" fills only the current or a named item, never a merely related one; when the current item is a
number or scale, its number does not fill a second unit-bearing number item (`height_cm`, `weight_kg`) unless
the clause holding it names that item ("1 75" for height is not a weight). Dropped facts are counted in
`onvizit_api_reply_facts_dropped_total{reason="not_named|unknown_not_named|number_used"}` (no text logged).
A free-text medicine answer keeps the drug names of every clause ("lansor ve metformin içiyorum" →
"lansor, metformin"): clauses with a medicine cue that the extracted value does not cover are appended in
standard written form, with their spans (m3).
Engine event: `facts_extracted` with `origin: "reply"`.

Paediatric departments (R2-M7): a story turn naming exactly one kind of child ("oğlum…" or "kızım…") fills
a pending `sex` fact (`erkek`/`kadin`, `filled_by: "narrative_text"`, no model), checked at the end like the
complaint and onset fills.

Derived items: when the answered item has items with `derived_from` (today `onset` → `onset_unit`,
`onset_amount`) and the deterministic reader finds exactly one reading of `text` equal to the confirmed
`value`, the amount and unit those words state are recorded with the same answer (`answer_recorded.related`,
same evidence). Never from the model lane; nothing is derived from a tapped chip or from words that say a
different value. The booth sends `text` when the confirmed interpret candidate carried `related` values.

Unsure "none" (sim review r6, R6-M5): a multi-choice answer with a "none" code (`none`, `hicbiri`) whose
`text` says the patient does not know or never saw a doctor ("ben bilmiyorum, hiç doktor yok. hiçbiri
yani") is recorded with `answer_recorded.unsure: true`. The engine then implies no "no" for the yes/no
items that "none" would (diabetes, hypertension): those are asked. Older logs have no `unsure` (false).
A `number` or `scale` answer whose `text` states a bound ("20 günden fazla, neredeyse her gün", sim review r8
F17) is recorded with `answer_recorded.note`: the vault ref of those words, kept with the answer as `note`
evidence (staff see "Hastanın sözleri: …"). The value is unchanged. Older logs have no `note`.
Words of any reply that the recorded answer did not use (sim review r11b M4: "zonkluyo gibi" to a yes/no,
"aksam sisiyo dedim. kizariklik sicaklik yok" to a compound yes/no recorded as "no") are recorded with
`answer_recorded.residue`: the vault ref of those clauses, verbatim (no rewriting, no model). Staff only:
the staff summary item carries `residue_tr` and its `value_tr` ends with "(Hastanın sözleri: …)"; the
patient summary never shows them. Older logs have no `residue`.

Correction of the question's premise (live booth 2026-12-12): `"premise": true` with `text` (interpret said
`intent: "premise_denied"`). The server reads `text` again itself (422 `premise_not_read` when it is no such
correction; `value` and `skipped` are ignored) and: (1) records the told facts in one `facts_extracted`
(`origin: "reply"`, `reply_to` the asked item, `filled_by: "premise_denied"`, words vaulted): the denied
premise as `"no"` for the pack's yes/no item whose signed label names it ("Bel ağrısı", "Göğüs ağrısı",
"Şu anda ağrı"; only when not answered, told or a red flag) and what the restated words tell (the reply
cue fill; else the complaint note when the complaint is not told yet), all pending for the end check (P2);
(2) passes the asked item over as not applicable, `answer_recorded { skipped: true, not_applicable: true,
premise_item }`, where `engine.premise_skip_allowed` holds: never once the premise was answered "yes"; a red
flag or an item a RED rule reads only when a trigger reading the denied premise opens it and the premise is
answered or told "no" (P6); any other item always, `allow_skip` or not. Otherwise `answer_recorded { value:
"not_understood" }`: the item is asked again (its clarify text where the pack has one). Never a negative
(P9): a passed-over item is "skipped" in the summary, and a later "yes" to its premise puts it back.

Body-map spot (v1.0.1, owner-signed wording 2026-12-26): a body-place answer (`pain_sites`, `skin_sites`) may
carry `"spot": [ {code, leaf, face, x, y, box} | {code, skipped: true} ]`, at most one entry per picked card.
`leaf` is the atlas leaf tapped, which must roll up to `code` (the card, which must be in `value`); `face` is an
atlas face (front, back, ftop, fsole, fmed, flat, hpalm, hback); `x`, `y` and `box` (`[x0, y0, x1, y1]`, the
leaf's box) are fractions of the face's drawing. `{code, skipped: true}`: the step was shown and the patient
chose «Bilmiyorum / Atla». A card with no entry had no spot step. An entry that does not fit (a card not
picked or named twice, a leaf that does not roll up to it, a bad face or dot; any spot on another item) is
dropped, never the answer: the answer is recorded with its cards, `answer_recorded.spot_dropped` lists
`{code, reason}` (`spot_mismatch` / `spot_not_allowed`; `code` only when it is a picked card's, else empty),
an `admin_audit.v1` `booth.spot_dropped` record is written best effort (no dot; its failure never costs the
answer), and the card reads as if no step was offered. Malformed entries (not an object, missing or mistyped
fields) are dropped the same way; a `spot` that is not a list is no spot. An answer without `spot` is recorded as
before. The entries are kept
in `answer_recorded.spot`, with the raw dot for audit only. Staff and the record read only the signed words
(`onvizit_protocols.body_spot`): the staff summary item's `value_tr` ends with "; <card> · işaretlenen yer
(yaklaşık): <term>" or "; <card> · tam yer belirtilmedi". No rule, route or question reads a spot. The
booth is offered the step only by `question.spot_step: {ui: {heading, skip, outside, outside_yes,
outside_no}}`, the owner-signed words (`heading` holds `{region}`, the card's label), sent with the body map's
words on a body-place question when the session's language is Turkish; the genital area has no spot step.
Sim review r27 D1: once the patient answered Vela's check of that "yes" (decision 105) "yes, not now" on a
red-flag question, where the yes stays, an item that is no red flag and no RED-rule input is passed over all
the same (`premise_gone: true`); an item asked again after a premise denial carries
`question.offer_answers: true` (asked at most twice, then its answer buttons are offered).

### `PUT /sessions/{id}/answers/{item_id}`
`{ "value": any, "mode": "voice|typed", "client_ts": "ts" }` → `SessionState`
The patient corrects an answer they already confirmed, mid-interview (screens `narrative`, `confirm`,
`question`, `red_core`, `red`). `value` as for `POST /answers`, or `{ "value": … }` / `{ "text": … }` as for confirmation
edits. Replaces the answer (engine event `summary_edited`, `via: "correction"`) and re-runs the deterministic
engine, so eligibility and triage re-evaluate. A correction can raise RED; it never clears it: once RED, the
session stays on `red_core`/`red` until staff acknowledge (`POST /red/acknowledge`). `409 not_answered` for an item without
an answer, `409 invalid_screen` elsewhere, `422 invalid_answer` for a bad value. Idempotent on
`(session_id, item_id, client_ts)`. Metric `onvizit_api_answer_corrections_total`.

### `POST /sessions/{id}/red/core/stop`
`{}` → `SessionState`. Booth cookie required. The patient stops the RED core questions to wait for staff:
on `red_core` appends `red_core_ended { reason: "patient_stop" }` and the screen becomes `red`; on `red` a
no-op (idempotent); `409 invalid_screen` elsewhere. Triage stays RED.

**Story red-flag pre-alert (pack revision 13, sim review r12 M9).** When the story tells a red flag that a RED
rule reads as "yes" and the patient has not confirmed it yet (the told check is pending), the request that
found it appends an API-only `story_red_flag_alerted { item_id, fact_id, text_tr }` event at once (not replayed
by the engine: triage and the interview are unchanged until the patient confirms, P2), an entry in the ops
safety view (`story_red_flags_today`, `severity: "story_red_flag"`) and an `admin_audit.v1` record
(`staff.story_red_flag`). Once per item and session; never once the session is RED. `text_tr` is
"Doğrulanmamış kırmızı bayrak (hikâyeden): " and the item's signed `label_tr` (owner-approved staff wording,
`content/packs/SIGNOFF.md` revision 13), never the patient's words.

### `POST /sessions/{id}/answers/{item_id}/interpret`
`{ "text": "string (≤ 2000)", "stt_words": [ { "w": "string", "p": 0.0–1.0 } ] | null }` → `{ "item_id", "language", "candidates": [ { "code": "string|null",
"value": "number|string|null", "label": "string", "quote": "string", "confirm_explicitly": bool,
"confidence": "confident|needs_check", "related": [ { "item_id": "string", "value": any } ],
"said_label": "string (only when more exact than label: '1 hafta önce' for 'bi hafta oldu'; the booth shows and reads back this, sim review r23 m6)" } ],
"needs_confirmation": true, "intent": "why_asked|not_understood|repeat|stop|off_topic|premise_denied|null",
"source": "llm|rules|none", "display": "string|null", "yes_no": "yes|no|unknown|null",
"abstain": "symptom_negation|episodic|said_before|past_event|other_person|negated_option|question|partial_option|conflicting_options|mixed_parts|premise_correction|null",
"correction": { "item_id": "string", "value": "yes|no" } | null,
"premise": { "skip": bool, "noted": ["string"] } | null,
"entries": [ListEntry] | null, "lexicon_version": "string|null", "stt_unsure": bool,
"list_reply": { "item_id", "list_item_id": "string|null", "kind": "medicine|allergy|condition", "entries": [ListEntry] } | null }`
Maps a free spoken or typed answer to candidate values of the current question; records nothing.
Sim review r23 M8: where the regular-medicine gate is shown as the check of the told medicine list
(`question.confirm_tr`: "Anlattığınıza göre: Kullanılan ilaçlar: …. Doğru mu?"), a "no" with words that may
deny the named list, not medicine use ("yok coumadin değil xarelto", "hayır yanlış"), gives no `no`
candidate from any lane (`source: "rules"`; medicines the words name are still read, `list_reply`), so the
booth asks again. A bare no and a plain denial of medicine use that names no medicine ("yok hiç ilaç
kullanmıyorum") are read as before. A free-text
medicine list (`medicine_list`, `current_medications`) gets at most one candidate (sim review r8 F11): every
reading joined in order with the reply's other medicine clauses, `needs_check` when anything was joined; the
names are in `entries`, never offered as alternative values. The booth
sends the value it uses through `POST /answers`, so only answered codes reach triage. Order:
1. The deterministic reader (`onvizit_protocols.understand`, no model, works with the GPU cold): case and
   diacritic folding (Turkish İ/ı; "gunderu", "hayir", "birkac gun once" match), typos at edit distance ≤1
   for words of ≥4 letters and ≤2 for ≥8, durations/onset in tr/en/ar/ru, colloquial yes/no/unknown, numbers,
   scale ranges, weight/height, option texts. Onset rule: under one day → `today`; 1–6 days → `few_days`;
   7–27 days → `weeks`; 28 days or more, months or years → `months`.
   Several numbers on a scale are all offered (checked): the highest first, except for a question about now
   (`severity`, or any item whose signed question says "şu an(da)"/"şimdi"), where each number is bound to
   its clause — a clause with şimdi/şu an/artık is the now value, one with "olunca", "tutunca", "en kötü",
   "merdivende", "atak" or an "-ınca" converb is the peak, a clause with neither takes the last time word
   before it — and the now value comes first ("şimdi yok ki. 0. merdivende olunca 5 6 olur" → 0, 6, 5).
   Yes/no items: an item term (its label words or a stem of the shared table
   `onvizit_protocols.item_vocab`, the same one the inference guards use) in an affirmative verb form whose
   only negation is a "şimdi/şu an … yok" is a checked `yes` ("dedim ya merdiven çıkınca sıkışıyı. şu an
   yok" to chest pain; "sağ ayak uyuşuyor dedim ya" to leg weakness); so is a leading dialect "he/hee/hı"
   with more words and no negation ("he biraz nefesim daralıyor").
   Polarity safety (sim-review r3): "mafi", "mafiş", "ma fi", "yoktur", "mevcut değil" are a no. An explicit
   yes with past or resolution words ("geçti", "bu sabah", "dün", "düzeldi") to a past-event or red-flag
   question is a checked `yes` ("evet dedim ya, sağ elim bu sabah. ama geçti"); "hayır, şimdi yok" still
   abstains (`past_event`). A no followed by "sadece/ama/ancak/yalnız" with the item affirmed is a checked
   `yes` ("yok, sadece merdivende sıkışıyor"); with only an affirmative verb and no item term the reader
   abstains (`episodic`, "yok ama yokuşta ağırlaşıyor"); never a no. Clauses are split at ". , ? ama ancak":
   when the whole reply gives no reading, the clause that names the item (else the first) decides, checked,
   if every other clause agrees or is about something else ("kan mafi. ama gözüm biraz bulanık olmak
   bazen" → `no`); a "bazen/şimdi" clause about the item itself still abstains. Hedges ("herhalde",
   "galiba", "belki", "sanırım") make a stated yes/no `needs_check`; alone they are `unknown`; "sanmıyorum",
   "sanmam", "zannetmem" are a checked `no`.
   A number said as a bound ("20 günden fazla", "en az 20", "20 günü aşkın", "more than 20"; sim review r8 F17)
   is always `needs_check`; an estimate ("on beş dakika kadar") is read as before.
   The reader may also **abstain** on purpose (`abstain`, below): then steps 2 and 3 are skipped.
2. Only if that finds nothing (no answer, no intent, no abstention), the model lane (`/internal/interpret`),
   which returns candidates or one intent code (an enum; never text shown or spoken to the patient). Unknown
   intents and unsupported candidates are dropped, and so is a "no" whose negated clause names no term of
   the item ("şu an yok").
3. If the model is unavailable or returns nothing, the older keyword matcher; else no candidates (the booth
   asks again). It offers `yes` only for a yes word or the item named with an affirmative verb ("ateşim
   yükseliyor"), never for the item's own word beside words it cannot read ("ateş mafi"), and offers
   nothing for a no followed by "sadece/ama …" and an affirmation.

`correction` (null on older servers and when absent): the reply restates the answer to another yes/no item
answered earlier in this session, not the current one, with a "dedim/söyledim" ("ne ateşi? ateş yok dedim,
mafi yani yok" while cough is asked → `{ "item_id": "fever_present", "value": "no" }`), and does not name the
current item. Then `candidates: []` (the reply does not answer the current question), `source: "rules"`, and
neither the model lane nor the keyword matcher is asked. **It is never applied to the record**: the recorded
answer changes only through the end check (`PATCH …/facts`) or `POST /answers`. The booth may ignore it
(patient-web does, for now) or offer the end-check edit for that item (follow-up).

`intent: "premise_denied"` with `premise` (null otherwise; rules only, live booth 2026-12-12): the reply
corrects the booth. The signed question presupposes a symptom ("Bel ağrınızla birlikte …", "Göğüs ağrınızla
…", "Baş ağrınız …"; "Ağrıyan yer …", "Ağrınız …" presuppose pain itself; `understand.presupposition`) and
the reply denies it ("belim değil", "belim ağrımıyor", "bel ağrım yok", "göğsüm değil") and/or restates
another complaint said before ("başım ağrıyor dedim", "basim agriyo dedim belim degil"). Not when the reply
also says a yes word, a relative, reported speech, the item's own term or red-flag cue, or any word the
denial and the restated words do not explain ("belim ağrımıyor ama idrarımı tutamıyorum" is read as
before), nor "dedim ya" with only a yes/no ("yok dedim ya" is a no). `candidates: []`; the model lane and
the keyword matcher are not asked. `premise.skip`: posting it (`POST /answers`, `premise: true`) passes the
question over as not applicable; false keeps it (a red flag it may not skip, P6). `premise.noted`: signed
labels (session language; a choice value as "Label: Option") of the items the restated words tell, for the
booth's `correction_noted` phrase. Same deterministic plan as the answer; nothing recorded here.

`abstain` (null on older servers and when the reader did not abstain): why the deterministic reader gave no
answer on purpose, with `candidates: []`, `intent: null`, `source: "rules"`; neither the model lane nor the
keyword matcher was asked, since both read a bare "yok" in such a reply as an absolute no (sim-review r2,
R2-C1). `symptom_negation`: the negated verb is the symptom ("nefes alamadım"); `episodic`: an event told
beside "şimdi/şu an … yok" or "geçti", or "bazen … ama şimdi yok"; `said_before`: "dedim ya" with more words
and no yes/no; `past_event`: "şimdi yok"/"geçti" with no explicit past denial ("hiç olmadı") to a question
about an event ("… oldu mu?", "… yaşadınız mı?", or a red flag whose text does not ask about "şu an");
`other_person`: only a relative's history ("babam şeker var", "annemde tansiyon var"); `negated_option`: on a
multi-choice item, only negated or untold options ("şeker hastalığı yok", "bana söylenmedi"), sim-review r4
R4-C1; `partial_option`: on a multi-choice item, one attribute of a two-attribute option ("kırmızı" for
"Kırmızı ve kabarık"), never taken or confirmed, sim review r12 M7; `conflicting_options`: on a single
choice, the reply supports two options that exclude each other ("yatınca artıyor, ayağa kalkınca da
artıyor"), sim review r14 M1; `mixed_parts`: a red flag whose label joins two parts with "ya da", one part
affirmed and the other denied ("uykulu biraz evet … kafa karışmak yok"), sim review r14 M7;
`premise_correction`: the only negation corrects the question's time frame ("haftalardır değil") and nothing
else answers it, sim review r14 M2. The booth asks again (the clarify reply with the explicit choices); it never records a value from it.

`confidence`: `confident` only when the deterministic reader matched unambiguously (folded option text, a clear
duration/number/yes-no in a single onset bucket); `needs_check` for typo-corrected matches, ranges ("8-9 arası",
"1-2 hafta"; a range spanning two onset buckets returns both), bucket boundaries (exactly 7 or 28 days, 24 hours
or more), anything from the model lane, and every red-flag item. Missing on older servers: treat as
`needs_check`. `related`: values of other items the same words state ("6 gündür" on `onset` → `onset_unit: gun`,
`onset_amount: 6`), only for items of the session's pack and only as candidates; they are recorded only
through `POST /answers` with the same words in `text`, which the server reads again itself.
`intent`: a reply about the conversation instead of an answer — `why_asked` ("ne alakası var", "neden
soruyorsunuz"), `not_understood` ("ne demek", "anlamadım", "nasıl yani", "?"), `repeat`, `stop`,
`off_topic` (model lane only; re-ask gently). With an intent, `candidates` is empty, except `why_asked` said
with a clear yes/no ("yok. ne alakası var", "hayır kanama yok, ne alakası var ki"): then `candidates` holds
that answer (`needs_check`) next to the intent, and the booth gives the reason and offers it back ("Yani
hayır, doğru mu?", taken only on an explicit "Evet, doğru") instead of asking the question again. An intent
alone is never an answer and never confirms a pending "Yani …, doğru mu?". Red-flag items always have `confirm_explicitly: true`
(an explicit yes/no tap). Only on the current question (`409 question_mismatch`).
`display`: the whole reply in standard written Turkish (`onvizit_protocols.normalise_tr`, deterministic, no
model; Turkish sessions only, else the reply as sent): letters restored and clear spoken forms written out
("basim catliyo" → "başım çatlıyor", "nefes alamiyom" → "nefes alamıyorum", "bi" → "bir"); a word it is not
sure of stays as typed; digits and negations never change. The booth shows and reads back `display` (or a
candidate `label`), never the raw typing. For `free_text` items each candidate's `value`/`label` is in that
form too (a model value already in proper spelling is kept) and `quote` is the verbatim reply.
`yes_no`: set only when the whole reply is a yes/no/unknown word ("he", "hee", "hı", "hıhı", "aynen",
"tamam", "evt", "doğru", "öyle"; "yok", "yoo", "hayır", "değil"; "bilmiyorum"), so the booth answers a pending
"Yani …, doğru mu?" with it instead of taking the reply as a free-text answer; `null` for any reply with other
content ("dün he dedi ama…").

`stt_words` (optional, ≤ 400): the final dictated words with their speech-to-text probability `p` (from
the relay, below). Words under 0.6 are "unsure". `stt_unsure`: a number, scale or duration item whose number
words were unsure; the candidates are then all `needs_check` and the booth reads the number back ("Bunu
doğru mu duydum: 47?") with "Evet" / "Düzelt" (type it). Metric `onvizit_api_stt_unsure_total{kind}`.

`list_reply` (yes/no items that open a list: allergies, current_medicines, chronic_illness, and the single
diagnoses diabetes/hypertension): a reply that is only a medicine, allergy or condition name (fuzzy, STT
fillers, spoken or typed ICD-10 codes via `onvizit_protocols.icd10`) reads as "yes plus these entries" for the
booth to show as suggestion chips; nothing is recorded until the patient confirms (P2). Denials, occasional
use (R7-m5), stopped use and questions give `null`. With the GPU warm and AI consent, unmatched words may go to
`POST /internal/list-name` (inference, MEDLOG lane `extraction`), which may only pick a lexicon name; otherwise
the entry is `unverified` and shows the patient's own words. Metric `onvizit_api_list_replies_total{kind,source}`.

`entries` (medicine capture; null for other items and when an intent is found): the list answer read by the
deterministic lexicon parser (`onvizit_protocols.medicines`, pharmacist-signed lexicons `content/lexicon/`, no model):
`{ "said", "heard", "name", "ingredient", "code", "dose", "unit": "mg|mcg|g|ml|unit|tablet|capsule|drop|puff|null",
"frequency": { "times", "per": "day|week|month|null", "when": ["morning|noon|evening|bedtime"], "food":
"fasting|with_food|before_meal|after_meal|null", "as_needed", "every_other_day" } | null, "match":
"exact|fuzzy|unknown", "score", "status": "ok|check|unknown", "reason", "drug_class", "suggestions": [] }`.
`ok`: an exact lexicon name. `check`: a near spelling ("metformil"), a name close to two ingredients, or a
name whose words were unsure in `stt_words` (`reason: "stt"`); `suggestions` are lexicon spellings. `unknown`:
a class word without a name ("tansiyon hapı"), "adını bilmiyorum", or an unknown word with a dose; the
booth asks for the name ("Adını yazabilir misiniz? Kutunun üstünde yazar.") with a "Bilmiyorum" skip. Doses
are read as said, never judged or suggested. Conditions (`chronic_illness_list`) are read in Turkish sessions
only. `lexicon_version`: `medicines_tr@<v>+conditions_tr@<v>` (null when `entries` is null). Metric
`onvizit_api_list_entries_total{kind,status,reason}` (counts only, never names or doses).

### `POST /sessions/{id}/finish-early`
`{ "reason": "tired|other" }` → `SessionState` (T0/T1 still enforced; server may return more T0/T1 questions before summary).

### Question order (decision model)
Each question is chosen, in this precedence: (1) red flags, RED-rule items and urgent mentions (the engine's
candidate slice, P3); (1b) the DDx scorer (`ONVIZIT_DDX_SCORER=on|off`, default `on`; signed weights
`content/ddx/weights.yaml`, path `ONVIZIT_DDX_WEIGHTS`, pack revision 11): when a complaint set applies on
the confirmed answers (chest pain, headache, abdominal pain, obstetric/gynaecological, in every adult
department whose patient tells that complaint) and no red flag, RED-rule input or unchecked story fact is
eligible, it keeps a hidden differential and picks the most discriminating eligible item from the signed
question bank, whatever its tier (tiers set the budget, not the order). Recorded as `question_presented`
`chosen_by: "ddx"` with `ddx: { "model": "ddx.v0", "weights_sha256": "<hex>" }` only: the differential,
scores and features are never stored, returned, shown, logged or measured (owner decision 2026-12-12); the
patient still sees only the brief and the read step; (2) the decision model (`ONVIZIT_DECISION_MODEL=on|off`, default `off`, `on` in the
compose stack and the tests): a deterministic Bayesian selector over the department's signed table
(`content/decision/<dept>.yaml`, path `ONVIZIT_DECISION_DIR`, default beside `ONVIZIT_PACKS_DIR`) that picks
the slice item with the highest expected information gain over the hidden differential, after a cost and
fatigue penalty; the rank planner's hypotheses, when known to the table, raise their prior; (3) the rank
planner and the live ranker (below) when the model has no table or no informative item; (4) static order.
Recorded as `question_presented` `chosen_by: "decision_model"` with `decision_trace: { "model":
"decision.v1", "table": "<dept>@<version>:<sha12>" }` only, which the engine ignores (P15): the hypotheses,
posteriors and gains stay in memory and are never stored, returned, shown to staff or ops, logged or
measured (pack revision 11, owner decision 2026-12-12). When every remaining
item is an optional T2 item that no rule or trigger reads and the differential is settled, the server ends
the optional questions (`finish_early_requested { "reason": "decision_model" }`; T0/T1 still enforced; not
counted as patient fatigue in `/internal/ops/fatigue`). The model never changes triage: it only orders
questions and drops optional T2 ones. **Question budget and adaptive stop (pack revision 11, "shorten the
core").** Every department pack signs `budget.max_questions_plain` (20, an empty story) and
`budget.max_questions_complaint` (25, a complaint set open); every chooser above works inside it: an
optional T2 item is eligible only while the answered questions plus the required ones still open stay under
the limit. Red flags, RED-rule inputs, T0/T1 items, items a pack's `protected` row names while its condition
holds on confirmed answers (pack revision 12), and the told-fact check are exempt. Examination-page items
marked `doctor_completes` (height, weight, fall risk, blood group, family history, smoking outside
kardiyoloji, gogus_hastaliklari and kalp_damar_cerrahisi, obstetric details) are never asked and are listed
in the staff handoff's `doctor_completes` ("Doktor tamamlar"). With `ONVIZIT_DDX_TOLD_CHECKS=on` (default
`off` since lean confirm: told facts are checked inline only where they feed a red flag) the DDx scorer may
record `told_check_requested { "item_id", "ddx" }` (a told fact it needs is checked now, with the told-confirm template,
not at the end check; counted only once confirmed, P2) and, once its differential is separated
(`stop_margin`, `stop_min_answers` in the signed weights), `finish_early_requested { "reason": "ddx" }`
(optional questions end; required ones are finished; not patient fatigue). A told medicine list whose words the medicine
reader cannot settle (an unknown or fuzzy brand, "tansiyon hapı", "adını bilmiyorum", sim review r11b M7) is
recorded once as `told_check_requested { "item_id", "reason": "medicine_clarify" }`: the list item is asked
during the questions and its answer goes through the medicine clarification (`medicine_clarify`). Tables are signed by the clinician (SIGNOFF.md revision 7); the sign-off changes no behaviour.
Before (2), when a pain is told or answered and no pain-site item is known, and the slice head is not a red
flag, the server asks the department's pain-site item (`pain_sites`, else `pain_location`) first:
`question_presented` `chosen_by: "site_pending"` (the engine shows the presented item even when pack
precedence would hold it back). Not on RED or during the final check.

### Body sites (`content/lexicon/body_sites_tr.yaml`, draft)
A generic symptom word ("ağrım var", "kızarıklık var") never fills a site item. A site named in the story,
a later turn or the free remainder of any reply fills the pack's site items as pending told facts
(`facts_extracted` with a `site` note `{ "pending": [symptom], "told": {...} }` and, per fact,
`site_label` for a "diğer" fill and `replaces` for a moved site). `pain_sites` and `pain_location` are one
concept: when one is answered or told, the other gets `item_covered` with rule `code:site_concept`. The staff
summary carries `site_words_tr`: the patient's sentence naming the site, or the neutral label when the
words are not speakable. The interpret `premise` block has `restated` (bool) and `site_label`
(string|null), set only with `ONVIZIT_SITE_ASK`.

### `POST /sessions/{id}/site` (only with `ONVIZIT_SITE_ASK=on`, default off; draft text)
`{ "ask": "where|epigastrium|chest_flank|back|hip|groin|lower|wrist|side", "keys": ["string"] (1–20) }` →
`SessionState`. Answers the "Nerede?" question shown as `site_ask { "ask", "options": ["key"], "multiple": bool }` on the
question screen (labels come from the patient-web `siteAsk` strings). Writes `facts_extracted` (origin `reply`,
`reply_to: "site_ask"`), then advances. `404` with the flag off, `409 conflict` when that ask is not open,
`422` for an unknown key.

### `POST /sessions/{id}/mode`
`{ "mode": "voice|typed" }` → `SessionState`

### Who answers in a paediatric visit (RB-47, owner decision 75)
Off unless the runtime setting `child.mode_enabled` is on (default off in every profile) and the session's pack is
a child pack (pack metadata: its signed age item stops below 18; today `pediatri`). Otherwise the three state
fields below are `null`, the endpoints answer `404 answerer_not_applicable`, and nothing of a session changes.

`SessionState` gains:
```json
{ "answerer": { "value": "parent|child|null", "required": false, "options": ["parent", "child"],
                "age_band": "unknown|none|playful|teen", "age_source": "appointment|answer|null", "can_switch": true },
  "presentation": { "child_mode": "off|playful|teen", "audience": "patient|parent|child", "voice_rate": 1.0,
                    "celebrate": true, "celebration_level": "off|subtle|full|null", "cheer_expression": "clap|null",
                    "narrative_prompt_tr": "string|null", "narrative_help_tr": "string|null" },
  "parent_check": { "required": false, "item_ids": ["allergies"] } }
```
and, while an answerer is set, `question.audience` (`parent|child`) and `question.decoration`
(`{ "topic", "emoji", "reward": "star|none", "mascot_expression": "smile|calm|care" }` or `null`).
`presentation.celebration_level` is `full` when playful, `subtle` for a teen and `off` once a red-flag fact was
told; a stored `celebrations.level: "off"` (the adult stage layer's setting, read defensively) turns it off too.
`cheer_expression: "clap"` (the child cheer clip) only when playful at `full`; both `null` outside child mode. What a view
renders from these is in `docs/design/child-mode.md`.

- **Choice.** `answerer.required` is true on `narrative` before the first turn while a child may answer; until
  then `POST /narrative` answers `409 answerer_required`. The child option needs an age at or above
  `child.min_age` (or no age known yet), a Turkish session and an approved child wording
  (`content/overlays/answerer_wording_tr.yaml`, `approved: true` with a sign-off record and the entry's words
  still hashing to its `approved_sha256`; signed in Turkish, clinician, 2026-12-19). When only the parent may
  answer there is no choice: the first `POST /narrative` records `answerer_set { answerer: "parent", reason: "auto" }`.
- **Age.** From the appointment when the session was bound to one (below), else the confirmed answer to
  `age_years`. Bands: under `child.min_age` `none`; up to `child.playful_max_age` `playful`; above `teen`; no age
  yet `unknown`, shown restrained (`child_mode: "teen"`).
- **Wording.** One seam, `onvizit_protocols.answerer.select_wording`: parent → the parent wording, else the
  signed relative's wording (`text_proxy_tr`), else the signed text; child → the child wording, else the signed
  text; one source per question (a child wording brings its own help and option labels). A clarify text or a
  signed variant stays signed. Item ids, option codes, rules, thresholds and order are the same for every
  answerer (property test `test_p16_answerer_blind.py`). `clip_sha256` is the hash of the wording asked, so a
  wording with no rendered clip has `clip_url: null` and is spoken live.
- **RED.** On `red_core` and `red`: `child_mode: "off"`, `audience: "parent"`, `celebrate: false`, no decoration;
  the core questions are adult wording addressed to the parent, never the child wording.
- **Record.** Every change is an engine event `answerer_set { answerer, reason: "start|menu|parent_check|auto" }`
  (replayed; wording only). An answer recorded while an answerer is set keeps `by: "parent|child"`.

#### `POST /sessions/{id}/answerer`
`{ "answerer": "parent|child", "reason": "start|menu|parent_check" }` → `SessionState`. Screens `narrative`,
`confirm`, `question`, `summary` (else `409 invalid_screen`); `422 answerer_not_offered` for an option the state
does not list; the same choice again changes nothing.

#### `POST /sessions/{id}/answerer/appointment`
`{ "lookup_id": "uuid", "choice_id": "c1" }` → `SessionState`. The age of the appointment the patient confirmed is
read on the server from this kiosk's lookup ticket and kept as the API-only event
`appointment_bound { age_years, source: "appointment" }`; the client sends no age (`422` for any other field).
`404` for a ticket that is gone or another kiosk's.

#### `POST /sessions/{id}/parent-check`
No body → `SessionState`. With `child.confirm_with_parent` (default on), `parent_check.item_ids` lists the child's
red-flag (and RED-rule input), medicine and allergy answers that no parent has confirmed or corrected;
`parent_check.required` is true on `summary`, where `POST /summary/approve` answers `409 parent_check_required`.
A correction goes through `POST /summary/edits` (the corrected answer is the parent's and leaves the list); this
call confirms the rest as it stands: `answerer_set { parent, parent_check }` when the child was answering, and the
API-only event `parent_check_confirmed { item_ids, by: "parent" }`.

#### Staff view
`StaffSummary` gains `answerer`, `answerer_log`, `child_reported` (`[{ item_id, label_tr, confirmed_by_parent }]`)
and `child_reported_tr` ("Çocuk bildirdi: …. Çocuk bildirdi, ebeveyn onayladı: …."). A child's answer to a
red-flag item or RED-rule input, a medicine, allergy or dose item, or a numeric item has `reported_by: "child"`
and its `value_tr` ends "(çocuk bildirdi)" or "(çocuk bildirdi, ebeveyn onayladı)". The fact sheet of the doctor
note marks the same facts `reported_by: "child"` and the stored note carries `child_reported { fact_ids, text }`.
The patient's own summary and signed document carry no mark. The two staff labels are draft wording.

### `GET /sessions/{id}/summary` → `PatientSummary`
Screens `confirm`, `summary`, `readback`, `research` and `done` only; before them `409 invalid_screen` (sim
review r11, C3: before the end check the triage level is only the engine's default GREEN and its closing line
the pack's, so an empty or failed intake would read as a verdict). The booth reads it on the summary,
read-back and done screens.
```json
{
  "sections": [
    { "section_id": "complaint", "title_tr": "Şikâyetiniz", "items": [
        { "item_id": "string", "label_tr": "string", "value_tr": "string", "status": "answered|not_asked|unknown|skipped|told_unconfirmed", "evidence": [ { "kind": "answer|narrative_span|reply_span|audio_segment|note|implied", "ref": "string" } ] } ],
      "approved": false, "clip_url": "string|null" }
  ],
  "readback_text_tr": "the story brief: an anamnez-style paragraph to be read aloud, in the session language",
  "triage": { "level": "GREEN|YELLOW|RED", "patient_text_tr": "string" },
  "language": "tr|en|ar|ru",
  "unconfirmed": ["item_id"],
  "document_hash": "sha256"
}
```
Answered and `unknown` items also carry `"source": "narrative|answer"` and `"confirmed": true` (data integrity;
`unconfirmed` lists facts still awaiting the patient's confirmation). All of it is inside `document_hash`.
`readback_text_tr` is the story brief (2026-12-12, `onvizit_protocols.story`): fixed second-person sentence
templates ("Şikâyetiniz 3 gün önce başladı. Şikâyetinizin şiddetini 10 üzerinden 6 olarak verdiniz.") filled only
with confirmed answers, in anamnez order: complaint (onset, severity, site, character), accompanying symptoms,
pertinent negatives grouped in one sentence ("Ateş ve durmayan kanama olmadığını belirttiniz."; only items asked
and answered "Hayır"), "Bilmiyorum" answers, past history, medicines, allergies, family history, social history,
then the remaining answers ("<label>: <value>."). Free text and list entries keep the patient's own words;
child packs say "çocuğunuz". No model writes it; the same answers always give the same text and hash.
Sections run complaint, pain, past history, medicines and allergies, then the remaining answers. Composite values read as the patient would say them
("3 gün önce", "6 hafta, 2 gün önce", weight with BMI marked "beyan"). There is no separate clinician or Turkish
copy: a non-Turkish patient reads and signs the read-back in their own language.
Unasked T2 items render with status `not_asked`, never as negatives. `told_unconfirmed` (sim review r8 F2): a
fact the patient told (story or reply) and has not confirmed, never `not_asked`; `value_tr` is "Anlattınız,
kontrol edilmedi: <value>" in the session language (signed with its en/ar/ru translations by Vivax
Teknoloji on 2026-12-12 on the clinical owner's instruction, SIGNOFF.md),
`evidence` is empty, it carries no `source`/`confirmed` and it is never in `readback_text_tr`. Told facts are
pending, so they appear only before the end check is done (on a RED, where there is no end check, they stay):
the summary screen, approval and signature never show one, and a session with no told facts has the same
summary and `document_hash` as before. The read-back leaves out what another sentence already says (r8 F15,
display only, every item stays in its section): `onset_unit`/`onset_amount` once the onset sentence reads "3 gün
önce", `onset_unit` once the amount does, `pain_location` folded into the pain-site sentence, and the "Evet" of
`allergies`/`current_medicines`/`chronic_illness`/`previous_surgery` when its list is answered; a red flag is
never folded. A number answer sent with words that state a bound ("20 günden fazla, neredeyse her
gün", r8 F17) keeps those words as `note` evidence (staff see "Hastanın sözleri: …"); the value is the one the
patient confirmed, and the interpret candidates for such words are always `needs_check`. The summary is shown to the patient only;
it is not sent to a doctor, the hospital (HIS) or anywhere else.

### `POST /sessions/{id}/tts`
`{ "text_tr": "string", "language": "ignored" }` → `{ "clip_url": "string" }`. Other booth speech of the session (chat
bubbles, RED script fallback), always in the session language. With `ai_processing_cross_border` any text is spoken;
without it only a signed static text (non-template phrases of `content/phrases`, pack questions, options, clarify
texts and RED scripts, and their translations); otherwise `403 consent_required` and nothing is sent.
On the pod (`ONVIZIT_DEPLOYMENT=onprem`) the voice is the hospital's own: any text is spoken without that consent, "Dinle" (`/summary/tts`) needs only the health consent, and the speech-to-text relay (`WS /sessions/{id}/stt`) the health and voice consents (`consent.speech_needs_ai`). The model lanes keep the AI consent in both profiles.
`503 voice_unavailable` when the speech service fails.

### `POST /sessions/{id}/summary/tts`
`{}` → `{ "clip_url": "/api/v1/clips/<sha256>.mp3?v=<voice fingerprint>" }`. "Dinle": the patient's read-back
spoken in the session language. The api builds the text itself (the booth sends none) and calls `services/inference`
`POST /tts` with its `api` caller token; only the text and the language are sent. Only on the summary screens
(`409 invalid_screen` before). Requires `ai_processing_cross_border` (the speech provider is abroad):
`403 consent_required` without it, and nothing is sent. `503 voice_unavailable` when the speech service fails.

### `POST /sessions/{id}/summary/edits`
`{ "item_id": "string", "value": any }` → `PatientSummary`. `value` is the typed value for the item's kind, or
`{ "value": … }` / `{ "text": … }` as for confirmation edits; a plain string is mapped the same way. Only
`free_text` items are vaulted (`txt_<uuid>`); other kinds are stored typed. List items (`medicine_list`,
`allergy_list`, `chronic_illness_list`) may add `"entries": [ConfirmedEntry]` as on `POST /answers` (r10
C3); without them the server keeps its own lexicon reading of the words, `unconfirmed`, for staff.

### `POST /sessions/{id}/red/acknowledge`
Staff confirms they have taken over a RED session. Staff JWT in `X-Staff-Authorization` (realm `staff`, role
`booth_staff`); the booth cookie is not required, so the BFF may call it from the staff sign-in callback.
Only on `screen = red` or `red_core` (`409 invalid_screen` otherwise); on `red_core` it first appends
`red_core_ended { reason: "staff_arrived" }`. Appends `red_acknowledged { staff_sub, script_id }`
(an API-only event, not replayed by the protocol engine) and an `admin_audit.v1` record. Idempotent. → `SessionState`
The booth BFF calls it from the staff sign-in callback of a RED takeover (`/bff/auth/login?intent=red_ack`) with
the new staff token, and allows it through its session proxy only while a staff sign-in is held.

### `POST /sessions/{id}/summary/approve`
`{ "section_ids": ["..."] | "all", "document_hash": "sha256" }` → `SessionState`

### `POST /sessions/{id}/readback`
multipart: `audio` (webm/opus), `document_hash`, `duration_ms`, optional `transcript` (final STT text of the
read-back). → `{ "recording_id": "uuid", "transcript_match": 0.0-1.0 }` (`0.0` when no transcript is sent).
Requires `voice_recording` consent.

### `POST /sessions/{id}/signature`
Only on `screen = readback` (every summary section approved; `409 invalid_screen` otherwise).
```json
{ "document_hash": "sha256", "attestations": ["read_aloud", "content_correct", "kvkk_ack"],
  "signature_png_b64": "string", "signed_at_client": "ts" }
```
→ `{ "signed_document_id": "uuid", "server_signature": "ed25519 base64", "key_id": "string" }`
The server signs canonical JSON (`schema: onvizit.signed_document.v2`) of {language, readback_text (the read-back
in the session language that the patient signed), summary, triage, readback recording hash (null when attested by
checkbox), signature image hash, attestations, consents (scope, terms version, text hash), pack hash, timestamps}.
All three attestations are required. `document_hash` covers summary content, not per-section approval flags.

### `POST /sessions/{id}/recordings/intake`
Raw request body: the audio clip, `Content-Type: audio/webm` or `audio/ogg` (a `codecs` parameter is allowed;
else `415 unsupported_media_type`), 1 byte to `ONVIZIT_MAX_AUDIO_BYTES` (20 MiB; else `422 invalid_audio`).
Booth cookie as for every `/sessions/{id}/…` call. Only while research is available (`404 research_disabled`
otherwise), with `voice_recording` consent (`403 consent_required`) and on `screen = narrative|confirm|question`
(`409 invalid_screen`). → `201 { "recording_id": "uuid" }`. The booth uploads the patient's speech during the
conversation; it is used only for the research record.
Raw intake audio is temporary: stored at `intake/{session_id}/{recording_id}.webm` (table `intake_recordings`)
and deleted, objects and rows, when the patient answers the research question (either way), at `GET /done`
when research was not answered, when `voice_recording`/`health_data_processing` is withdrawn, and by a purge of
anything older than 24 h (run at every `POST /booth/sessions`).

### `POST /sessions/{id}/research`
`{ "consent": bool, "terms_version": "string|null", "text_sha256": "sha256|null", "passage_consent": false,
"passage_text_sha256": "sha256|null" }` → `{ "withdrawal_code": "string|null" }` (code only when `consent` is
true). Only after signing (`409 not_signed`), once (`409 research_already_answered`), and only when flag
`research_enabled` and an ethics approval reference are set (`404 research_disabled` otherwise). `text_sha256` is
required when `consent` is true (`422 consent_text_hash_required`). The read-back recording is signature evidence
and is never research data.
`passage_consent` (optional, default false) is the screen's own unticked line for the read-aloud passage
(`POST /research/passage`). It needs `consent` true (`422 passage_needs_research_consent`) and its own
`passage_text_sha256` of that line's text as shown (`422 consent_text_hash_required`); the ledger gets a separate
`research_passage` grant with that hash and the same `terms_version`.
With `consent` true, the record's row in `research_records` is written at once (no objects yet); the background
job below adds its objects. A row without `record.json` among its `object_keys` is still being built.

After the response (background, the booth is not blocked):
- consent true: a research record with a random `research_id` (UUIDv4, not derived from the session) is written
  to `research/{research_id}/record.json`:
  ```json
  { "schema": "onvizit.research_record.v1", "research_id": "uuid", "created_at": "YYYY-MM-DD",
    "department": "code", "pack_hash": "string", "dsl_version": 2, "triage_level": "GREEN|YELLOW|RED",
    "terms_version": "string",
    "transcript": { "narrative": ["anonymised text"], "free_text_answers": { "item_id": "anonymised text" } },
    "coded_answers": { "item_id": "value" }, "summary_text_tr": "anonymised read-back text",
    "audio": ["research/{research_id}/audio/001.mp3"] | { "omitted": "no_recordings|voice_anonymiser_unavailable|voice_anonymiser_failed" } }
  ```
  No session id, protocol number, names or times (date only). Text goes through the same anonymiser as the AI
  lanes, with the patient's own names and protocol number. Each intake recording (oldest first) is sent to
  `services/inference` `POST /internal/voice/anonymise` (api caller token, raw body, the stored content type);
  `200 audio/mpeg` is stored as `research/{research_id}/audio/{n:03d}.mp3`. If any clip cannot be converted
  (`503 voice_anonymiser_unavailable`, other errors) no audio is kept and `audio` holds the reason; raw voice
  never enters `research/`. Table `research_records(research_id, withdrawal_code_sha256, object_keys,
  created_at date)` has no session column; its code hash is domain-separated from the consent ledger's.
  `data_access.v1` gets `research.record_stored` (target `research_record`/`research_id`).
- in all cases the session's raw intake recordings are deleted.
- if the record cannot be built, its row and every object listed in it are removed.

### `POST /sessions/{id}/research/passage`
Multipart: `audio` (file, `audio/webm` or `audio/ogg`, a `codecs` parameter allowed; else `415
unsupported_media_type`; 1 byte to `ONVIZIT_MAX_AUDIO_BYTES`, else `422 invalid_audio`), `withdrawal_code` (the
code `POST /research` just returned), `passage_id` (`^[a-z0-9][a-z0-9-]{0,39}$`), `passage_version`
(`^[A-Za-z0-9][A-Za-z0-9.-]{0,15}$`), `duration_ms` (optional, 0–600000) → `202 { "accepted": true }`.
Booth cookie as for every `/sessions/{id}/…` call. The patient reads a fixed short passage aloud (one per
language, about 30 s; patient-web `research.passage.lines`, id `everyday-1`, version `1-draft` until signed)
after agreeing to research. Only while research is available (`404 research_disabled`), on an open session
(`410 session_closed`), with a code from this session's research consent (`404 withdrawal_code_unknown`), with
`research` and `research_passage` granted (`403 consent_required`), and once per record (`409
passage_already_recorded`; `409 research_record_unavailable` when the record is gone). The session never stores
the research id: the code finds the record (domain-separated hash), as for withdrawal.
After the response (background): the raw audio, held in memory only and never stored, is sent to
`services/inference` `POST /internal/voice/anonymise` like the intake clips. Stored under the record:
`research/{research_id}/passage/audio.mp3` (voice-converted) and `research/{research_id}/passage/passage.json`:
```json
{ "schema": "onvizit.research_passage.v1", "kind": "passage", "research_id": "uuid", "created_at": "YYYY-MM-DD",
  "passage_id": "everyday-1", "passage_version": "1-draft", "language": "tr|en|ar|ru", "terms_version": "string",
  "duration_ms": 31000,
  "audio": "research/{research_id}/passage/audio.mp3" | { "omitted": "voice_anonymiser_unavailable|voice_anonymiser_failed" } }
```
No session id, code, names or times (date only); no transcript is made of the passage (its text is fixed). Both
keys go into the row's `object_keys`, so `POST /research/withdraw` deletes them; a passage that finishes after
a withdrawal (code or booth) keeps nothing. `data_access.v1` gets `research.passage_stored` (target
`research_record`/`research_id`). Metric `onvizit_api_research_passages_total{outcome}`.

### `POST /research/withdraw`
`{ "withdrawal_code": "XXXX-XXXX-XXXX" }` → `{ "withdrawn": true }` (`404 withdrawal_code_unknown`, `409
already_withdrawn`). No cookie needed. Records the withdrawal in the consent ledger (`research`, and
`research_passage` when granted) and deletes the research record's objects, the passage included, and row
(`data_access.v1` `research.record_withdrawn`).

### `GET /sessions/{id}/done` → `{ "visit_time": "ts|null", "location_tr": "string|null" }`

### Voice
- `WS /sessions/{id}/stt` — authenticated by the `__Host-onvizit_booth` cookie (Caddy routes it to `services/api`,
  which relays to `services/inference` `WS /internal/stt/{session_id}`); requires `health_data_processing`,
  `voice_recording` and `ai_processing_cross_border` (close codes `4401` no/invalid cookie, `4403` consent,
  `4502` upstream unavailable). The API passes the session language upstream
  (`/internal/stt/{session_id}?language=<lang>`); inference closes `4422` for a language it does not offer. Browser sends 16 kHz PCM16 mono frames; server relays to ElevenLabs realtime STT and emits `{ "type": "partial|final", "text": "string", "words": [ { "w": "string", "start_ms": 0, "end_ms": 0, "p": 0.97 } ], "stt_run_id": "uuid" }`
  (`p`: the word's probability, `exp(logprob)` of the ElevenLabs word, 3 decimals; absent when the provider sends none).
- `GET /clips/{sha256}.mp3` — cached TTS audio. Pre-rendered static clips (clipbuild) are immutable,
  `Cache-Control: public, max-age=31536000, immutable`. Clips rendered on demand by `POST /tts` are session clips:
  `Cache-Control: private, no-store`, deleted after `ONVIZIT_SESSION_CLIP_RETENTION_DAYS` (default 30; purged at start
  and every `ONVIZIT_CLIP_PURGE_INTERVAL_S`, default 3600). Static clips are never purged.
  Booth cookie required at the BFF; served by `services/inference` `GET /clips/{sha256}.mp3` (services/api has no voice routes).
- `POST /tts` `{ "text_tr": "string", "language": "tr|en|ar|ru (default tr)" }` → `{ "clip_url": "string" }`
  (`/api/v1/clips/<sha256>.mp3?v=<voice fingerprint>`: the query busts the immutable cache when the voice settings
  change and the clip is re-synthesised; the server ignores it) (dynamic text, e.g. a booth phrase or a question without a rendered clip; normalised by the language's number
  expander first; cached per language by `sha256("<lang>:<spoken>")`, Turkish by `sha256(spoken)`;
  `422 language_unavailable` for a language not in the inference `ONVIZIT_BOOTH_LANGUAGES`).
  Booth cookie required at the BFF. The BFF sends the booth's own fixed texts (intro steps, the RED screen's fallback
  line) to `services/inference` `POST /tts` with its `booth_bff` caller token; any other text goes to services/api
  `POST /sessions/{id}/tts` (below), which applies the AI / cross-border consent rule.

## Signed documents — realm `ops`
The pre-visit summary is sent nowhere: there is no clinician app, hospital (HIS) link or FHIR export.
- `GET /signed-documents/{id}/verify` (`platform_operator`, `auditor`) → `{ "signed_document_id", "valid": bool,
  "payload_sha256", "document_hash", "key_id", "server_signature", "signed_at" }`. Integrity check of the
  patient's signed attestation; written to `data_access.v1`.

## Ops — origin `ops.<domain>`, realm `ops`, served by `services/metrics` under `/ops/v1`
- `GET /ops/v1/overview?range=day|week|month|6m`
- `GET /ops/v1/monitors`
- `GET /ops/v1/slo`
- `GET /ops/v1/load`, `/ops/v1/funnel`, `/ops/v1/fatigue`
- `GET /ops/v1/safety`
- `GET /ops/v1/medlog?lane=ranker|planner|extraction|stt|triage&run_id=`
- `GET /ops/v1/packs`, `POST /ops/v1/packs/{id}/promote` (four-eyes)
- `GET /ops/v1/voice`
- `GET /ops/v1/models`, `PUT /ops/v1/models/{lane}` (four-eyes) — lane → {provider, endpoint, model, timeout_ms, enabled}
- `GET /ops/v1/access`, `GET /ops/v1/actions/pending`, `POST /ops/v1/actions/{id}/approve`
- `GET /ops/v1/research` (every ops role): the research corpus monitor ("Araştırma").
  `GET /ops/v1/research/{research_id}/transcript` and `GET /ops/v1/research/{research_id}/audio/{n|passage}`
  (`platform_operator` only, the admin role: owner decision 2026-12-14, there is no researcher role; audio is
  `audio/mpeg`, `Cache-Control: no-store`).
  `POST /ops/v1/research/batch` `{research_ids}` or `{date_from, date_to}` (`platform_operator` only): the batch
  download of `POST /internal/ops/research/batch`, passed through as it arrives (`application/zip`,
  `Cache-Control: no-store`); the API's refusals keep their code and message. ops-web forwards it at
  `/bff/ops/research/batch` with a 15-minute limit instead of the 15 s of a dataset.
- `GET /ops/v1/health` → `{ window_start, counts: {ok, warning, error, unknown}, components: [{id, name_tr, state:
  ok|warning|error|unknown, reason_tr, since, since_exact, action_tr, alerts: [rule names]}] }` (blackbox probes,
  scrape targets and firing alerts, last 24 h; `since_exact: false` = "at least since").
- `GET /ops/v1/alerts` → `{ alerts: [{name, state: firing|pending, severity, component, since, text_tr, action_tr,
  labels}] }` (labels cut to an infrastructure allow-list; no PromQL).
- `GET /ops/v1/errors` → `{ configured, issues: [{id, title, culprit, count, first_seen, last_seen, level, service,
  release, link}], link }` (source `glitchtip`; read server-side with `GLITCHTIP_API_TOKEN`; title is the exception
  type only, ids in the culprit are masked).
- `GET /ops/v1/timeseries?panel=api_latency|error_rate|sessions&range=1h|24h|7d` → `{ panel, range, start, end,
  step_s, unit: ms|ratio|count, series: [{key, label_tr, points: [{t, value}]}] }` (fixed queries from
  `queries.yaml`; nothing from the browser reaches PromQL).
Every response carries `{ "source": "prometheus|loki|tempo|event_store|medlog|glitchtip", "updated_at": "ts", "data": ... }`. Empty data is `[]`/`null`, never invented.
Errors are `{ "error": { "code", "message_tr", "retryable", "source", "reason" } }`: `source` names the upstream that
failed, `reason` its short failure code (`unreachable`, `http_<status>`, `bad_response`, ...).

`services/api` serves the event-store/MEDLOG side to `services/metrics` under `/internal/*` (header
`X-Onvizit-Internal-Token`, or `X-Internal-Token`, carrying the `metrics` caller's token; mutating calls also
forward the ops user's JWT in `Authorization`). Every `/internal/ops/*` and `GET /internal/medlog/{run_id}` route
needs caller `metrics` (role `ops`); another caller's token gets `403`. Bodies are bare JSON (services/metrics wraps them in the envelope); ids and codes only, no PHI.
- `GET /internal/ops/fatigue?start&end` → `{ per_turn: [{turn, fatigue_mean, n}], finish_early: {rate, count, sessions},
  where: [{dimension: department|triage|previous_questions, key, count, rate}], value_per_minute: [{dimension, key, value, usual}] }`.
  `fatigue_mean` = share of sessions reaching turn t that stopped there without signing; `value` = answers per
  minute of signed sessions, `usual` = the same over the 30 days before `start`.
- `GET /internal/ops/safety?start&end&today_start` → `{ red_events_today: [{session_id, at, department, rule_id,
  time_to_staff_alert_ms}],
  story_red_flags_today: [{session_id, at, department, severity: "story_red_flag", item_id, item_ids, rule_id,
  text_tr}],
  under_triage: [], agreement: [] }` (EK-4 grades are not captured by the booth). `story_red_flags_today` (pack
  revision 13): the staff-only pre-alert for a red flag the story told that the patient has not confirmed yet;
  `text_tr` is the signed staff line "Doğrulanmamış kırmızı bayrak (hikâyeden): <item label_tr>". A rule-level
  pre-alert (a RED rule the told facts would fire) is one entry: `rule_id` and every told input in `item_ids`
  (a single told red flag lists itself; `rule_id` null).
- `GET /internal/medlog/{run_id}` → `{ run_id, lane, session_id, model_id, model_version, schema_valid, outcome:
  ok|invalid|contradicted|partial|responded|failed, latency_ms, stages, input_ref, output_ref, hash, created_at }`; 404.
- `GET /internal/ops/packs` → `[{pack_id: "dept@version", department, version, hash, signer, canary_percent, state, pipeline}]`;
  `GET /internal/ops/packs/{pack_id}/diff` → `{from_version, to_version, changes}` (only the loaded pack; else 404).
- `GET /internal/ops/models` → `[{lane, provider, endpoint, model, timeout_ms, enabled, updated_at, updated_by}]`.
- `GET /internal/ops/access` → `{ realms: [{realm: "ops", accounts: [{account_id, username, roles, last_login_at,
  disabled, inactivity_disable_at}]}], inactivity_days: 60 }` from the Keycloak admin API.
- `GET /internal/ops/voice/evals/hb-c10` → `{}` and `GET /internal/ops/voice/build-jobs` → `[]` (the API holds no voice
  pipeline data).
- `GET /internal/ops/actions/pending` → `[{action_id, kind, target, summary_tr, requested_by, requested_authenticator,
  requested_at, expires_at}]`.
- `POST /internal/ops/actions` `{kind: "pack.promote", target: "dept@version", payload: {canary_percent}}` (roles
  platform_operator, content_author, content_reviewer) or `{kind: "model.update", target: lane, payload: {provider,
  endpoint, model, timeout_ms, enabled}}` (platform_operator) → `202` action.
- `POST /internal/ops/actions/{id}/approve` `{}` → executed action; `pack.*` may be approved by platform_operator or
  content_reviewer, everything else by platform_operator only. `403 four_eyes_same_user|four_eyes_same_authenticator`,
  `410 action_expired`.
- `GET /internal/ops/research` (ops user JWT required, any ops role; audited
  `research.corpus_viewed`) → enveloped `{research_available, ethics_approval_ref_set, retention_days, batch_max_records,
  active_consents, totals: {records, with_audio, with_passage}, by_day, by_language, by_department, items:
  [{research_id, created_at, language, department, terms_version, status, anonymisation: {version,
  text_redactions: {rule: count}, voice}, audio_clips, passage, retention_due}], errors: [{code, research_id?}]}`.
  Error codes: `consent_count_mismatch` (more records than currently granted research consents: no item is listed
  or served until resolved), `consent_version_missing`, `record_incomplete` (no record.json after a day),
  `record_unreadable`, `unexpected_object` (anything under the record but `record.json`, `audio/NNN.mp3`,
  `passage/passage.json`, `passage/audio.mp3`), `retention_overdue`. Records with an error are never listed.
- `GET /internal/ops/research/{id}/transcript` and `GET /internal/ops/research/{id}/audio/{n|passage}`
  (`platform_operator` only; `404`, `409 research_consent_unverified`): the anonymised transcript (passed through the
  anonymiser again) and one voice-converted clip; audited `research.transcript_viewed` / `research.audio_played`.
- `POST /internal/ops/research/batch` `{research_ids: [uuid, ...]}` or `{date_from, date_to}` (`YYYY-MM-DD`, both,
  inclusive, by the record's date; never both forms) → `200 application/zip`, streamed, `Content-Disposition:
  attachment; filename="onvizit-arastirma-YYYYMMDD-HHMMSS.zip"`. The access rule of a single read
  (`platform_operator` only; `404` for an unknown id; `409 research_consent_unverified` while the consent check
  fails or a chosen record has an error; a date range skips records with an error or still being built, as the
  listing does). `422 research_batch_empty` (nothing chosen, or no record in the range), `413
  research_batch_too_large` above `ONVIZIT_RESEARCH_BATCH_MAX_RECORDS` (default 200; the listing gives it as
  `batch_max_records`; the message says the limit and the number chosen). One `research.batch_downloaded` entry
  in `data_access.v1` per download, written before the first byte: `{mode: "ids"|"date_range", date_from?,
  date_to?, records, audio_clips, included: [{research_id, clips: ["001", ..., "passage"], transcript: true}]}`.
  Archive, records oldest first, `manifest.json` last:
  `records/{research_id}/transcript.json` (`{schema: "onvizit.research_transcript.v1", research_id, created_at,
  language, chunks: [{index, kind: "narrative"|"free_text_answer"|"summary", item_id?, text}]}`, the single read's
  transcript, passed through the anonymiser again), `records/{research_id}/transcript.txt` (the same chunks as
  text), `records/{research_id}/audio/NNN.mp3`, `records/{research_id}/passage/audio.mp3` (voice-converted only)
  and `manifest.json` `{schema: "onvizit.research_batch.v1", generated_at, selection, totals: {records,
  audio_files, bytes}, records: [{research_id, created_at, language, department, terms_version, anonymisation,
  files: [{path, kind: "transcript_json"|"transcript_text"|"audio"|"passage_audio", bytes, sha256,
  duration_ms}]}], omitted: [{research_id, reason: "record_gone"}]}`. `duration_ms` is read from the clip's MP3
  frames (the passage falls back to the length the booth recorded; `null` when unknown and for text). No name,
  identity or protocol number, session or staff user appears in a file name or the manifest. A record whose
  files are gone when its turn comes (withdrawn after the audit entry was written) is left out whole and listed
  in `omitted`. Works on every storage backend (S3, folder, sealed folder of the on-prem profile).
- `POST /internal/ops/audit` `{action: "area.verb", target}` (any ops role) → `201 {id, hash}` in `admin_audit.v1`.
- Also: `funnel`, `durations`, `red`, `medlog?range&lane&run_id`, `data-access`, `chains` (`?range=day|week|month|6m`,
  enveloped).
- `GET /internal/ops/chains` (ops) → enveloped `{medlog, admin_audit.v1, data_access.v1: {ok, checked, first_bad},
  checkpoints: {ok, checked, first_bad, latest: {day, digest, created_at, heads: {<chain>: {last_id, count,
  head_hash}}} | null, timestamp}}`. Read-only. `checkpoints` checks every daily chain-head checkpoint
  (`admin_audit.v1`, `data_access.v1`, `medlog`, `events`: one digest over all session heads) against the chains
  as they are now; `first_bad` is `<day>:<chain>`, `<day>:digest` or `<day>:timestamp`. `timestamp` is the latest
  checkpoint's RFC 3161 time-stamp: `{status: "not_configured"}` (no `ONVIZIT_TSA_URL`), `{status: "pending"}`
  (retried hourly), `{status: "no_checkpoint"}`, `{status: "stamped", gen_time, serial, tsa_host}` or
  `{status: "invalid", reason}`.

Four-eyes: requester and approver tokens must have `acr=webauthn` and `"hwk"` in `amr` (`services/metrics` checks
acr/amr, roles, requester ≠ approver and the 15 min window, then forwards; it does not read any authenticator claim). Stock Keycloak puts no
WebAuthn credential id in tokens, so the API resolves it through the Keycloak admin API (service-account client
with view-users/view-events, `ONVIZIT_KEYCLOAK_ADMIN_CLIENT_ID/SECRET`; token and `/admin` calls go to
`ONVIZIT_KEYCLOAK_ADMIN_URL`, the internal Keycloak base, default `http://keycloak:8080`, while the realm comes
from the issuer): the `LOGIN` event whose `sessionId` equals
the token's `sid` (`details.public_key_credential_id`), else the user's only WebAuthn credential; otherwise `403
authenticator_unresolved` (`503 auth_unavailable` if Keycloak is unreachable; the error carries `source:
keycloak_admin` and `reason` `http_<status>|token_http_<status>|unreachable|bad_response`). The approver must be a different
`sub` with a different credential id, within 15 minutes; both assertions are written to `admin_audit.v1` before
execution. All realms issue tokens with audience `onvizit-api`, which the API verifies.

## Service-to-service
- Internal tokens are per caller: each service holds its own token and each receiver maps tokens to callers
  (`ONVIZIT_INTERNAL_TOKENS="caller=token,…"`). The caller name is the role; a self-asserted
  `X-Onvizit-Actor-Role` header grants nothing (if sent it must equal the token's caller, else `403`).
  `services/inference` accepts `api` (lanes, `WS /internal/stt/{id}`, `gpu/activity`, `gpu/warm`, `gpu/status`,
  `/internal/models`, `/tts`, `/internal/voice/anonymise`), `booth_bff` (`/tts`, `gpu/warm`) and `metrics` (`gpu/status`, `gpu/warm`,
  `gpu/terminate`, `/internal/models`; the ops console checks `platform_operator` and audits before calling);
  `GET /clips/*` needs no token. Unknown token `401` (`4401` on the WebSocket), caller not allowed `403` (`4403`).
  Its own token (`ONVIZIT_INTERNAL_TOKEN`) is what it presents to `services/api` as caller `inference`.
- `services/api` reads `ONVIZIT_INTERNAL_TOKENS="metrics=…,inference=…,patient-web=…"` (also `booth_bff`); each
  token must be distinct, unknown caller names fail at start-up. Caller → role: `metrics` → `ops`, `inference` →
  `inference`, `patient-web`/`booth_bff` → `booth` (no internal routes yet). `X-Onvizit-Actor-Role`, if sent, must
  be the caller name or its role, else `403`. The single shared `ONVIZIT_INTERNAL_TOKEN` is accepted only in
  test/dev and only when `ONVIZIT_INTERNAL_TOKENS` is unset; staging/production refuse to start with it.
- `services/metrics` → `services/inference`: `Authorization: Bearer <metrics token>`, `X-Onvizit-Actor-Role: metrics`;
  no user JWT. `services/metrics` → `services/api`: `X-Onvizit-Internal-Token: <metrics token>` plus the ops user's JWT
  in `Authorization` on mutating calls.
- `services/api` → `services/inference` (internal, mTLS in k8s, per-caller token):
  Every call carries `Authorization: Bearer <api token>`, `X-Onvizit-Actor-Role: api` and
  `"ai_processing_cross_border": true` (sent only when that consent is granted; lanes refuse without it).
  - `POST /internal/rank` `{ "session_id", "eligible": ["item_id"], "candidates": [ { "item_id", "label_tr", "precedence": 0 } ], "context": { "department", "answered", "asked": ["item_id"], "answers": [ { "item_id", "label_tr", "value" } ], "facts": [ { "item_id", "label_tr", "value", "status" } ], "mode", "triage_level" }, "deadline_ms": 800 }` → `{ "item_id": "one of eligible", "reasoning": {...}, "run_id" }` or non-200 → caller uses static order.
    `eligible` is in follow-up order; `precedence` is 0 for red flags and required T0 items, 1 for gaps related
    to what the patient described, 2 for the rest. The engine accepts a pick only from its first group (the
    candidate slice; P3), else the head of the follow-up order. `value` is a code or number, never free text
    (null). `reasoning` (ranker.v2 hypotheses) is used in memory only and never stored (pack revision 11:
    the differential is never shown), logged, measured, summarised or shown.
  - `POST /internal/rank/plan` (the background rank plan; the same body as `/internal/rank`, `deadline_ms`
    1000..30000, default `ONVIZIT_RANK_PLAN_DEADLINE_MS` = 15000 in inference; the registry's ranker
    `timeout_ms` does not cap it) → `{ "hypotheses": ["short label"] (≤ 5), "scores": [ { "item_id", "value":
    0..1, "discriminates": [hypothesis index] } ], "completion_tokens": n | null, "run_id" }`. `scores` holds
    every eligible item not yet answered or asked, in follow-up order and across all precedence groups (an
    item the model did not score, or beyond the first 40 offered, has value 0). `409 no_rankable_item`,
    `503 no_consent|lane_disabled|gpu_not_ready`, `504 deadline_exceeded`, `502 invalid_plan`. Prompt
    `rank_plan.v<N>` (pin `ONVIZIT_PROMPT_RANK_PLAN`); MEDLOG lane `ranker`; metrics lane label
    `ranker_plan`. The model writes a compact form (`{"h": [labels], "s": [{"i": index, "v": 0..9, "d":
    [hypothesis index]}]}`, `max_tokens` = 100 + 24 per offered item) after a fixed system prompt and a user
    message ordered for vLLM prefix caching (department, then the append-only answers).
    **services/api use** (`ONVIZIT_RANK_PLANNER=on|off`, default `off`; `ONVIZIT_RANK_PLAN_DEADLINE_MS`,
    default 15000): after every step that leaves the session on a question or the batched check (an answer,
    reply facts, the end of the narrative, confirmations) the API fires the plan without awaiting it (one
    run per session; a newer step supersedes a run in flight; timeout deadline + 2 s) and caches the result
    in process memory, keyed to the event version (seq and hash of the last event). At question time a plan
    applies if it was made at the current version, or after the question just answered was presented and
    every item it scored is still eligible; the pick is then the highest-scored item of the engine's
    candidate slice (an item that splits no hypothesis counts half; ties in follow-up order), with no model
    call, recorded as `question_presented` `chosen_by: "ranker_plan"`, `run_id` of the plan run and
    `ranker_reasoning: { "source": "plan", "plan_seq" }` (the plan's hypotheses and scores stay in memory,
pack revision 11). No applicable plan, or no
    positive score in the slice: `/internal/rank` as above, then static order. A restart or another worker
    has no plan (the live ranker decides). Counter `onvizit_api_rank_plan_total{outcome}` carries outcomes
    only (`started`, `ready`, `failed`, `timeout`, `superseded`, `used`, `missing`, `stale`, `no_pick`).
  - `POST /internal/plan` `{ "session_id", "department", "catalogue": [item specs not yet planned], "planned": ["item_id"], "context" }` → `{ "add_items": ["item_id"], "run_id" }`
  - `POST /internal/extract` `{ "session_id", "text" (anonymised), "department", "language", "catalogue": [item specs with label/option texts per language], "identifiers": [first name, last name, protocol no] (transient, for the second scrub; never logged) }` → `{ "facts": [...], "yellow_review_candidates": [...], "run_id" }`.
    Facts carry codes, the patient's supporting quote and `confirm_explicitly`; a value its quote does not
    support is dropped (`value_unsupported`). Free text from a non-Turkish narrative keeps the patient's words
    (`value_original`, `original_language`) with a Turkish machine translation (`value_tr`) flagged
    `value_machine_translated`.
  - `POST /internal/interpret` `{ "session_id", "item": item spec, "text" (anonymised), "language", "identifiers" }` →
    `{ "candidates": [ { "value", "quote", "confirm_explicitly" } ], "run_id" }`, or
    `{ "intent": "why_asked|not_understood|repeat|stop|off_topic", "candidates": [], "run_id" }`
    (a classification only, no free text), or `{ "degraded": true }`. Called by the API only when its
    deterministic reader found neither an answer nor an intent.
  - `POST /internal/red-check` `{ "session_id", "text", "department", "catalogue": [item spec], "identifiers",
    "language", "deadline_ms" }` → `{ "items": [ { "item_id", "spans": [{start, end}] } ], "degraded", "run_id" }`
    (RB-23). Only items marked `red_flag` are read; an id outside them, a quote that is not in the text or lies
    on a removed identifier, and a relative's symptom are dropped. The answer only moves signed red-flag
    questions to the front. It carries no level and never sets or clears the red column: red is latched by
    the rules over confirmed answers. Always 200: no consent, no model or a missed deadline is
    `{ "items": [], "degraded": true }`. `InferenceClient.red_check` (own short deadline, no call when the
    catalogue has no red-flag item).
  - `POST /internal/context-flags` `{ "session_id", "context_text", "topics": [{topic_id, label_tr}],
    "identifiers", "deadline_ms" }` → `{ "flags": [ { "topic_id", "spans": [{start, end}] } ], "degraded",
    "run_id" }` (RB-23). The previous-visit text mapped onto the signed topic list; a flag without a quote found
    in the context, or with an id outside the list, is dropped. An empty context or topic list makes no model
    call. `InferenceClient.context_flags`.
  - `POST /internal/context-questions` (RB-46, on-prem profile; docs/contracts/onprem-v1.md section 13)
    `{ "session_id", "context_text", "department", "complaint", "topics", "told_medicines", "told_conditions",
    "mode", "disclosure", "identity_confirmed", "max_questions", "frames", "identifiers", "language",
    "deadline_ms" }` → `{ "questions": [ { "kind", "span": {start, end}, "spans", "entity", "text", "wording",
    "answer_type", "step" } ], "dropped": { code: n }, "frames_version", "validator", "degraded", "run_id" }`.
    A background lane. Medicine questions come from the signed lexicon and the fixed frame with no model; the
    model may only point at other spans and word a question, and every question passes the deterministic gate.
    An empty context, mode `off`, a zero ceiling or a language other than Turkish makes no model call.
    `InferenceClient.context_questions`.
  - Both lanes and `/internal/extract` scrub the text with `identifiers` (name tokens and the TC of the lookup)
    before the model call; a TC is also removed when read out in groups, digit by digit, as digit words or
    as a mix of these (split by spaces, line breaks, dashes, dots, commas or slashes; recognised by its
    check digits, so a number said with a wrong digit is only removed when it is in `identifiers`), and the
    model gateway applies the same TC check to every lane's payload. With `ONVIZIT_EXTRACT_FANOUT_ITEMS` > 0
    (60 in the on-prem profile, 0 = off in the cloud profile) `/internal/extract` reads a longer catalogue in parallel
    chunks behind the same gates; an item two chunks disagree on is dropped (`chunk_conflict`), and a chunk that
    fails or misses `ONVIZIT_EXTRACT_FANOUT_DEADLINE_MS` (default 0 in every profile: each chunk has the
    extraction timeout `model.timeout_ms.extraction`, which the API waits for plus 3 s) is left out
    (`"partial": true`; MEDLOG outcome `partial`, a response). The note and the story answer the outcome
    `rejected` (schema-valid, MEDLOG `schema_valid` true) when the guards replaced every model sentence by its
    template; `invalid` is kept for an answer that did not fit the schema.
  - `POST /internal/summarise` `{ "session_id", "facts": [{item_id, label_tr, value_tr}], "department" }` → `{ "readback_text_tr", "source" }`.
    The API never calls it (2026-12-12, owner rule: no model writes patient-facing text); the signed read-back
    is the deterministic story brief only.
  - `POST /internal/icd` `{ "session_id", "facts": [{ "id", "role": "complaint|stated_condition|other", "label", "value",
    "polarity": "present|absent", "status": "confirmed|told", "origin": "visit|context", "side": ""|"Sağ"|"Sol"|"Bilateral" }],
    "age_years"?, "sex"?, "enabled"?, "seats"?, "quorum"?, "max_suggestions"?, "identifiers" (transient),
    "ai_processing_cross_border" }` → `{ "icd_suggestions": <block of onprem-v1.md section 11>, "run_id" }`, always 200.
    `enabled`, `seats`, `quorum` and `max_suggestions` are the live settings `icd.*`; left out, the values set in
    the admin panel apply, and without those the service's own defaults (`enabled` false). Only confirmed facts of the visit are read; a fact of the previous-visit
    context or an unconfirmed one is neither sent to the model nor citable. On-prem profile; not called today.
  - `GET /internal/icd/status` → `{ "tables": "ready|synthetic|missing|invalid", "error", "synthetic", "version",
    "systems", "editions", "rows", "map_links", "manifest_sha256", "self_check": { "state":
    "not_run|passed|failed", "code" }, "can_enable" }`: `icd.enabled` may be switched on only while `can_enable`
    is true (real tables and a passed self-check). `version` is the table version activated in the admin panel
    (`onprem-v1.md` section 11.1), which the service fetches before it answers; `systems` is `["icd11"]` until an
    ICD-10 list has been imported. `POST /internal/icd/self-check` runs one council on a made-up case and
    returns the `self_check` object.
  - `POST /internal/gpu/activity` `{ "active_sessions": n }` on session activity (throttled to every 30 s).
  - `GET /internal/gpu/status` → `{ "enabled", "state": "cold|launching|loading|ready|draining", "eta_s": n | null,
    "cap_reached": bool, "last_error", … }` (2 s timeout; unreachable → `ai.state: "unavailable"`) and
    `POST /internal/gpu/warm` (no body) for the AI readiness gate. `eta_s`: 0 when ready, while launching or
    loading the typical cold start (`ONVIZIT_GPU_COLD_START_TYPICAL_S`, default 510; the last measured cold
    start once known) minus the time spent, never below 30; else null. `cold_start_s` (sim review r23 C5): what
    a whole cold start is expected to take (the last measured one, the typical one before any), also while cold.
  - `POST /internal/voice/anonymise` (caller `api` only; research consent checked by the API) — raw body is the
    recording (`Content-Type` `audio/webm`, `audio/ogg` or `audio/mpeg`, codecs parameter allowed; 1 byte ..
    `ONVIZIT_VOICE_ANONYMISE_MAX_BYTES`, default 10 MiB) → `200` `audio/mpeg`: the same words in one fixed synthetic
    voice (ElevenLabs Speech-to-Speech `eleven_multilingual_sts_v2`, voice `ONVIZIT_RESEARCH_VOICE_ID`, default the
    TTS voice; background noise removed). `X-Onvizit-Run-Id` header on `200`/`502`. Errors (body `{ "code" }`):
    `415 unsupported_media_type`, `413 payload_too_large`, `422 empty_audio`, `503 voice_anonymiser_unavailable`
    (no ElevenLabs key), `502 voice_anonymiser_failed` (upstream error/timeout). MEDLOG lane `voice_anonymise`
    with model id and byte sizes only (`input_ref`/`output_ref` = `bytes:<n>`); audio is never logged or kept.
    In the on-prem profile (`ONVIZIT_DEPLOYMENT=onprem`) the lane is never called: the pod keeps the patient's
    original voice (owner decision 96). If it is called there it answers `503 voice_anonymiser_unavailable` and
    sends nothing off the pod.
- `GET /internal/models` (served by api to caller `inference`, `X-Internal-Token`) → `[ { "lane", "provider", "endpoint", "model", "timeout_ms", "enabled" } ]`.
- `POST /internal/medlog` (served by api to caller `inference`, `Authorization: Bearer <inference token>` or `X-Internal-Token`) `{ run_id, lane, stage?, outcome?, model_id, model_version, input_ref, output_ref, schema_valid, latency_ms, session_id }`
  — with `stage`, one lifecycle stage; without it (the inference MedlogWriter's per-call record) `outcome`
  ok|invalid|degraded|short_circuit writes requested+responded+validated, any other outcome writes requested.
  Idempotent per `(run_id, stage)`; `409` if the stage exists with different content. A contradicted/partial
  judgement the API makes before the remote validated stage arrives is held and written when it lands.
  See `services/api/MEDLOG.md`.
- Inference mints the `run_id` for its own runs and returns it (also in error bodies); the API uses it for later
  MEDLOG stages.
- Every lane call writes a MEDLOG record via `services/api` `POST /internal/medlog` (or direct DB write through the shared writer in `onvizit_api.medlog`).
