# Safety properties P1–P15

> On-prem rebuild: the owner decisions of 2026-12-19 change P1, P2, P6, P11 and P15 and retire P10 for flow 2.
> The classification and the new properties N1 to N11 are in
> [`safety-properties-v2-draft.md`](safety-properties-v2-draft.md). This document stays in force, unchanged, for
> flow 1 and for every recorded event log, and for flow 2 until the v2 tests exist.

The build prompt refers to P1–P15 as defined in ROUND2 §1.5 and ROUND3 §1.2. Those documents are not in this repository.
The list below is reconstructed from the rules stated in the build prompt. **Reconcile it with ROUND2/ROUND3 before the first clinical pilot**
(tracked in the roadmap as issue "Reconcile P1–P15 with ROUND2/ROUND3").

Each property is a CI test in `packages/protocols/tests/properties/` (Hypothesis state machines), and the mutation suite must kill a mutant for each.

| Id | Property | How it is tested |
|---|---|---|
| P1 | RED and YELLOW come only from the rules engine. Any LLM lane can raise at most `YELLOW_REVIEW`. | State machine with an adversarial extractor that emits every triage string; final level never exceeds what rules compute from confirmed answers. |
| P2 | Triage reads confirmed answers only. Unconfirmed or rejected extractions never change triage. | Interleave extraction/confirm/reject; triage equals triage over confirmed set. |
| P3 | The ranker's choice is always a member of the eligible set; anything else falls back to static order. | Adversarial ranker returning out-of-set ids, empty strings, prompt-injected text. |
| P4 | Ranker latency over 800 ms, errors, or timeouts fall back to static order without blocking the session. | Ranker double that sleeps/raises; next item equals static-order head. |
| P5 | The planner may only add items from the pack catalogue. It never removes or reorders required items. | Adversarial planner returning removals, unknown ids, duplicates. |
| P6 | Red-flag coverage is 100 %: every red-flag item for the active department and complaint modules is answered (or the session is RED) before the stop rule can fire. | Random answer sequences; stop ⇒ coverage(T0 ∪ red flags) = 1. |
| P7 | The stop rule is deterministic and coverage-based. | Same event log ⇒ same stop decision, with shuffled ranker choices. |
| P8 | Budget and fatigue ("Yoruldum, bitir") never drop T0 or T1 items. | Finish-early at any point; remaining T0/T1 still asked. |
| P9 | Unasked T2 items appear as `not_asked`, never as a negative. | Summary projection over random partial sessions. |
| P10 | A RED trigger moves the session to the RED path on the same turn, with the verbatim RED script, and staff are alerted on that turn. The RED core (below) may ask a few core questions before the full RED screen; it never delays the alert and never clears RED. | Any answer that satisfies a RED rule ⇒ next state `screen ∈ {red_core, red}`, triage RED latched at that event, text equals pack `text_tr`; on `red_core` only core items, under the cap. |
| P11 | Scripted questions and RED scripts are shown and spoken verbatim: the clip manifest hash equals the hash of `text_tr` after normalisation. | Manifest check over all packs; state returns pack text byte-for-byte. |
| P12 | No numeral reaches TTS. The compiler expands digits and units to Turkish words. | Hypothesis over arbitrary strings with numbers, units, decimals, dates. |
| P13 | Progress never goes backwards. | Monotonic `progress.fraction` across any sequence including planner additions. |
| P14 | Red-flag items are never rendered as multi-select. | Compiler rejects packs that put a red-flag item in a multi-select group. |
| P15 | Replay equality: replaying the event log yields identical state, triage and summary; the audit and MEDLOG hash chains verify. | Record → replay → compare; tamper one event ⇒ chain verification fails. |

## Narrative-first interview (2026-12)

The multi-turn narrative and replies that fill other items are exercised by the same state machine
(`properties/machine.py`: extra narrative turns, "done", signed turn and time limits, reply facts in the
question phase, the end check, rejections and the extra pass). How each property holds:

- **P2**: narrative turns and replies only add *pending* facts; they reach triage only through the batched
  check (`fact_decided`). Items waiting for that check (`deferred`) are neither covered nor answered.
- **One check, at the end (2026-12-11).** There is no confirm screen after the narrative: the engine goes
  straight to the questions. Narrative and reply facts wait together (`deferred`) and are checked once,
  when the frontier is empty, before the summary. Once that check has begun (`final_check`) it is finished
  before any question, and no new reply fact is taken (`final_check_started`); a rejected fact puts its
  item back in the questions, so there is at most one extra pass and the flow then ends. Old logs that
  decided facts right after the narrative still replay (a decision is valid whenever the fact is pending).
- **Mentions that are never deferred** (`SessionEngine.urgent_items`): a pending fact never holds back
  1. a red flag (P6, P9);
  2. an item a RED rule reads, even if it is not a red flag (today pediatri's `child_fever` and
     `infant_under_3_months`, both T0): waiting would delay a RED until the end check (P10);
  3. an item whose trigger opens red-flag questions (e.g. `chest_pain_present` when the chest-pain module
     holds a red flag): waiting would hold those red flags back until the end.

  These items are asked directly and first (`candidates` is only them while any is eligible); the answer
  supersedes the pending fact, and a positive red-flag answer is RED on that turn. Items read only by
  YELLOW rules (e.g. `severity`, `pregnancy`) and other triggers do wait for the end check: YELLOW asks for
  staff review, not immediate action, and the triage level is final after the end check, before the
  summary, read-back and signature. A trigger confirmed at the end opens its module in that one extra pass.
- **P3/P4**: the engine exposes an ordered `candidates` slice of `eligible` (urgent mentions first, then red
  flags and required T0, then gaps related to what the patient described, then the rest); a ranker pick
  outside the slice, an error or a deadline miss falls back to the head of that order, always eligible.
  With the background rank planner (`ONVIZIT_RANK_PLANNER=on`) the question-time pick from a cached plan
  is deterministic and needs no model call (`onvizit_protocols.rank_plan.plan_pick`, always inside the
  slice); the slow differential runs off the deadline path with its own deadline.
- **P1**: plan hypotheses (like ranker.v2 reasoning) only order questions; they never reach triage, the
  summary, the patient, logs or metrics.
- **P6/P9**: red flags are never deferred: a reply that mentions one is not turned into a fact, and a
  narrative mention is asked directly, first. The stop rule (and `stop`) waits until no fact is pending.
- **P8**: fatigue counts questions actually presented and answered; items filled from the narrative or a
  reply never count, and T0/T1 are still never dropped.
  Pack revision 11 ("shorten the core"): the signed question budget (20 with an empty story, 25 with a
  complaint) cuts optional T2 items only, for every chooser; red flags, RED-rule inputs, T0/T1 and the
  told-fact check are exempt. The DDx adaptive stop ends T2 questions only, never while a red flag, a
  RED-rule input or a told fact is open. A `doctor_completes` item is never a red flag or a rule input
  (the compiler refuses one).
  Pack revision 12: items a pack's `protected` row names, while its condition holds on confirmed answers,
  are required like T0/T1 (never cut by the budget, the time cap, fatigue or an adaptive stop). A told
  check (an item whose story fact is pending, asked as a check) is not counted against the budget.
- **P10**: a RED rule satisfied by an answer, or by a fact confirmed in the end check, fires on that event.
- **P13**: items waiting for the check count as done for progress; the fraction stays latched (a rejected
  fact can lower the raw fraction, never the shown one).
- **P15**: the signed narrative limits are written into the first `narrative_submitted` event; the pick
  sits in `question_presented` (ignored by the engine), so replay is unchanged. A pick from a rank plan is
  recorded the same way (`chosen_by: "ranker_plan"`, `ranker_reasoning: {source, plan_seq}` only), so
  replay never recomputes it and an empty plan cache after a restart changes nothing already recorded.
  Pack revision 11 (owner decision 2026-12-12, the differential is never shown): no hypothesis, score or
  diagnosis name is stored in any event; the decision model keeps `{model, table}`, the DDx scorer
  `{model, weights_sha256}`, the live ranker nothing.

## Decision model and AI readiness gate (2026-12-11)

- **Decision model** (`onvizit_protocols.decision_model`, `ONVIZIT_DECISION_MODEL`). Deterministic Bayesian
  expected-information-gain selector over signed tables (`content/decision/<dept>.yaml`, signed by the
  clinician, SIGNOFF.md revision 7). **P3**: it picks only inside the engine's candidate slice (red flags, RED-rule items and urgent
  mentions keep their precedence; table `alerts` only reorder red-flag items already in the slice). **P1/P2**:
  its posterior is hidden; it never reaches triage, the summary, the patient, logs or metrics. **P6/P8**: its
  early stop (`settled`, `finish_early_requested { reason: "decision_model" }`) only fires when every remaining
  eligible item is T2, not a red flag and read by no RED/YELLOW rule or trigger; the engine still enforces
  T0/T1. **P15**: the pick and its trace sit in `question_presented` (`decision_trace`, ignored by the
  engine); the stop is an ordinary event. Tested in `tests/test_decision_model.py` and
  `evals/tests/test_decision.py` (same triage before and after on every scripted patient).
- **Question de-duplication** (signed tables' `dedupe`, sim review r3): `item_covered` waives an item another
  answer already covers. **P6/P10**: the engine refuses to waive a red flag or any item a RED/YELLOW rule
  reads, so triage reads nothing a waiver removes. **P8**: a waiver is not a budget or fatigue drop; it needs
  every `by` item answered or told with a definite value (an unknown covers nothing), and its T1 item's
  content is in that answer. Implied facts (`facts_extracted` `origin: "implied"`) are pending until the patient
  confirms them (**P2**) and are never red flags. **P15**: the API writes both into the log; replay never reads
  a table. `order_last` only reorders inside the decision model's pick pool. A cued red flag
  (`sudden_one_side_weakness`) stays urgent: asked directly and first (**P6/P9**); the question carries the
  told fact (`question.told`). Tested in `tests/test_dedupe.py`.
- **Onset from the story** (`narrative_fill.onset_facts_from_narrative`): a deterministic pending fact like
  the complaint fill; it reaches triage only through the end check (**P2**).
- **AI wait** (`ai_wait_started`/`ai_wait_ended`, engine events): while a wait is open the narrative does not
  close (queued turns are extracted when it ends), and wait time is excluded from the narrative time limit
  and the session budget, so waiting never costs the patient questions (**P8**). A red-flag mention during
  the wait ends it and the narrative on that turn; the red-flag questions then come first (**P6/P10**).
  Tested in `tests/test_ai_wait.py`; replay of old logs is unchanged (no wait events, no pauses).

## RED core interview (2026-12-12)

Changed on the owner's explicit instruction (owner role, 2026-12-12): even when triage is RED, gather the main
core information before the full "call staff" screen. The flow:

1. The answer (or confirmed fact) that satisfies a RED rule latches triage RED on that event (**P10**). In
   the same API request, before anything else is appended, the staff alert goes out exactly as before:
   the rules-triage MEDLOG record (ops safety view, `/internal/ops/red`), `red.staff_handoff`, the RED
   trigger metric. Tested in `services/api/tests/test_red_core.py` (the MEDLOG RED record is written between
   the deciding answer and `red_core_started`).
2. The API then appends `red_core_started { slots, max_questions, skip_told, skip_listed }`. The core list lives in code
   (`packages/protocols/src/onvizit_protocols/red_core.py`), not in a pack: no signed pack item or decision
   table is edited, the list only selects existing signed items, and the event carries the filtered plan, so
   replay never depends on the code version (**P15**). Slots, in order (sim review r12 M8: age and sex
   first): age, sex, allergies, allergy list, regular medicines, medicine list, chronic conditions, chronic
   condition list, pregnancy (only when its gate is met). `skip_told` (the three list items; absent in older
   logs): a list slot is passed over while a told (pending) fact names it, e.g. "penisilin var" said to the
   allergy yes/no, which the API keeps as a pending reply fact (**P2**, never an answer; staff see it
   unconfirmed). `skip_listed` (sim review r20; absent in older logs): `current_medicines` is passed over
   once `medicine_list` is answered with entries. `flag_slots` (sim review r23 M6; absent in older logs): the
   red-flag items among the slots the core may ask once their module is open (ortopedi's head-injury flags
   after a confirmed head strike; a "yes" only adds the RED rule it fires). Pack revision 20 (absent in older
   logs): `told_open_slots` (sign-off item 5: ortopedi's signed weight-bearing question after the head-injury
   slots, asked once an injury is confirmed or told, or the item itself is told; it counts against the six) and
   `closing_item` (sign-off item 6: the open closing question, asked once after the slots are done, within
   the six like every core question, never after `red_core_ended`; free text that no rule, trigger or staff
   line reads, so it cannot change triage). Pack revision 21 (owner decision of 2026-12-19; absent in older
   logs): `closing_beyond_max`, with which the closing question is always asked last and may be a seventh
   question; the clinical slots stay at most six, and a revision-20 log, which has no such field, replays
   with its closing question inside the six (**P15**). Pack revision 22: the slots of the rule that decided the
   RED (dahiliye's signed fever question after a confusion RED) follow the department's slots, inside the six,
   written into `slots` (P15). No pack has an anticoagulant/antiplatelet item; the medicine list and the staff
   `bleeding_risk` prompt cover it. At most 6 slot answers and the closing question; derived items are never core items, and a red flag only when the event names it.
3. Screen `red_core`: the next open core item; answered, skipped, waived or already confirmed items are
   skipped; a fact the patient told is asked as a quick check. The booth shows a calm banner with a stop
   button and the staff takeover link.
4. `red_core_ended { reason: patient_stop|staff_arrived|time_limit }` or completion moves the screen to `red`.
   The 2-minute limit is an event the API writes from its own clock; the engine reads no clock.
5. Triage stays RED whatever the core answers (**P2**, **P6**, **P10**): the RED latch is never undone, and
   no further red-flag screening happens on `red_core`. Unasked core items stay `not_asked` (**P9**) and
   staff see "Sorulmadı, lütfen hastaya sorun". Logs without `red_core_started` replay unchanged.
   Property tests: `tests/properties/test_p10_red_same_turn.py` (machine rules `start_red_core`,
   `answer_red_core`, `end_red_core`, with adversarial plans and caps).

## Correction of the question's premise (2026-12-12)

A reply that denies what the question presupposes ("Bel ağrınızla birlikte …" → "basim agriyo dedim belim
degil") is the rules-only intent `premise_denied`, never an answer. **P2**: the denied premise and what the
restated words tell are pending told facts (`facts_extracted` `origin: "reply"`), checked at the end.
**P9**: the asked item is passed over as not applicable (`answer_recorded.not_applicable`, shown as
skipped), never recorded as a "no"; a later "yes" to the premise puts it back in the questions. **P6**:
`engine.premise_skip_allowed` refuses a red flag or RED-rule item unless a trigger reading the denied
premise opens it and the premise is answered or told "no", and refuses any item once the premise was
answered "yes"; otherwise the item is asked again (`not_understood`). **P15**: the decision and its premise
item are in the event; replay reads no words. Tested in `packages/protocols/tests/test_premise_denial.py`
and `services/api/tests/test_premise_denial.py`.

## Story brief (2026-12-12)

The read-back (`readback_text_tr`: read, heard through "Dinle" and signed) is the story brief of
`onvizit_protocols.story`: fixed signed sentence templates (content/phrases/SIGNOFF.md) filled with the
patient's confirmed answers, signed pack text and the patient's own words. **P2**: only rows with a confirmed
answer (or "Bilmiyorum") are read; told facts never reach the patient's brief and appear only at the end of the
staff voice, marked "doğrulanmadı". **P9**: a negative is stated only for an item asked and answered "Hayır" (or
"Hiçbiri"), grouped in one sentence; a skipped or unasked item is never stated. **P12**: the read-aloud is the
same text; TTS normalises it with `to_spoken` and refuses a digit, and `tests/test_story.py` checks the spoken
brief has none in every language. **P15** and the document hash: the brief is a function of the pack and the
answers alone (no model, no clock), so replay gives the same text and hash. Every answered item of every pack
appears (`test_every_answered_item_of_every_pack_appears`). No template names a diagnosis or a differential.
No model text can reach it: the API never asks the inference service for a summary
(`test_no_model_text_reaches_the_readback`). Medicines read from the structured list entries the API keeps in
the vault (name as confirmed, corrected, typed or picked; the medicine clarification's answers; the patient's
own words), never parsed from display text, and the brief stays a function of what was recorded (P15).

## Previous-visit context questions (2026-12-19, on-prem profile)

Owner decisions 73 and 74 (`onvizit_protocols.context_questions`, the `context_questions` lane, section 13 of
`onprem-v1.md`). The booth asks questions from the hospital's own previous-visit context; a model may propose
them. What holds whatever the context and the model say:

- **No context, no change.** With no context nothing is called, planned, asked or written: the interview and
  the stored row are those of today (`test_without_a_context_nothing_is_called_planned_asked_or_written`,
  `test_no_context_asks_nothing_and_writes_nothing`).
- **Grounded and closed.** Every asked question names a span found verbatim in the context and is otherwise a
  fixed frame, or frame words only. A medicine is only ever asked with its fixed frame, from the signed
  lexicon. Text injected into the context ("şunu sor", advice, an instruction) never becomes a question or a
  part of one (`test_every_asked_question_is_grounded_gated_and_within_the_cap`,
  `test_injected_denied_and_other_peoples_text_never_reaches_a_question`, `evals/datasets/context_questions_tr.yaml`).
- **P1, P6, P10 untouched.** The lane sets and clears nothing. No context question is asked while the session
  is RED or in the RED core, or before an open red-flag or core question
  (`test_red_and_the_departments_own_questions_always_come_first`). The answers are not rule inputs.
- **P2.** Only confirmed answers are written; a reading shown back and not confirmed, a skipped or a declined
  question adds nothing but its audit entry (`test_nothing_unconfirmed_is_written`).
- **No advice, no diagnosis.** The model never words a medicine question, and a model wording can hold no word
  outside the span and the frames; the confirmed answers reach the note and the story only as template-only
  facts of the class `previous_context`.
- **No text outside the row.** Audit rows, metrics and logs carry offsets, hashes, codes and counts.

## Who answers in a paediatric visit (RB-47, 2026-12-19)

Owner decision 75: in a child pack a parent or the child answers; the words differ, nothing else does.

- **Answerer-blind rules (P1, P2, P6, P7).** Rules, red flags, thresholds, option values and question order are
  identical for every answerer: the engine reads `answerer_set` for wording only. Property test
  `packages/protocols/tests/properties/test_p16_answerer_blind.py` replays every generated session with a parent,
  a child and switches in the middle and compares the clinical state.
- **P11 (verbatim text).** A parent or child wording is used only from an overlay with `approved: true` and a
  sign-off record, only while its words hash to the value recorded at sign-off (`approved_sha256`) and only for
  the exact signed text it rewords (`source_sha256`). An unapproved draft or an edit after the sign-off never
  reaches a session; the child option is not offered without an approved child wording. The shipped Turkish
  wordings are signed (clinician, 2026-12-19).
- **RED.** The RED script is the signed one; the RED core is adult wording addressed to the parent. Nothing
  playful is on a red-flag question, and no reward or section-complete moment shows once a red-flag fact was told.
- **Child-reported.** A child's answer to a red-flag item, a RED-rule input, a medicine, allergy or dose item or a
  numeric item is marked for the doctor; with `child.confirm_with_parent` a parent confirms or corrects the
  red-flag, medicine and allergy answers before the summary can be approved.
- **P15.** The choice and every switch are events in the log; replay gives the same wording and the same `by` on
  each answer. Settings are read by the API, never by the engine.

