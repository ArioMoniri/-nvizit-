# Safety properties v2 (draft)

Status: draft for the on-prem rebuild (`docs/roadmap/onprem-rebuild.md`). It applies to flow 2 only. Until the
tests named here exist and are green, `docs/contracts/safety-properties.md` stays in force, and it stays in force
for flow 1 (today's booth and every recorded event log) after that. No existing property test is weakened or
deleted: each keeps running on flow 1, and flow 2 gets its own tests.

Every row is marked with the owner decision 2026-12-19 that it follows from. Decision ids (D1 to D6) are those of
section 2 of the rebuild roadmap: D1 red column only, D2 model-written text and follow-up questions, D3 TC-only
onboarding, D4 direct SQL on plain columns, D5 everything changeable from the admin panel, D6 access by IP and
port. The medical officer reviews this draft before it replaces the current document.

## P1 to P15

Status is one of: `holds` (same rule in flow 2), `changes` (reworded rule, new test), `retired` (no longer a rule
in flow 2).

| Id | Status | In flow 2 |
|---|---|---|
| P1 | changes | owner decision 2026-12-19 (D1): there are no levels. The boolean `red` is set only by the signed rules engine over confirmed answers. No model lane sets or clears it. YELLOW and `YELLOW_REVIEW` do not exist. One stated exception: a red-flag question the model flagged that is still unanswered when the session ends latches `red` with source `model_unconfirmed`. |
| P2 | changes | owner decision 2026-12-19 (D1, D2): the red rules read confirmed answers only. Unconfirmed or rejected extractions, previous-visit context and the answer to a model-phrased follow-up never change `red` by themselves; they can only cause a signed question to be asked. |
| P3 | holds | Unchanged by the owner decision 2026-12-19. The ranker's choice is a member of the eligible set or the static order is used. (The ranker lane is off by default on the pod.) |
| P4 | holds | Unchanged by the owner decision 2026-12-19. A slow or failing ranker falls back to static order without blocking. |
| P5 | holds | Unchanged by the owner decision 2026-12-19. The planner only adds items from the pack catalogue and never removes or reorders required items. A model-phrased follow-up is not a pack item and is covered by N4. |
| P6 | changes | owner decision 2026-12-19 (D1): red-flag coverage is 100% for everyone. The exemption "or the session is RED" is gone: after `red` is set the interview continues and every red-flag item for the department and the active modules is still answered before the stop rule can fire. |
| P7 | holds | Unchanged by the owner decision 2026-12-19. The stop rule is deterministic and coverage-based. Follow-up questions do not count towards coverage. |
| P8 | holds | Unchanged by the owner decision 2026-12-19. Budget and fatigue never drop T0 or T1 items. Follow-up questions have their own budget and never use the pack budget. |
| P9 | holds | Unchanged by the owner decision 2026-12-19, and now also binding on the form JSON, the doctor note and the HTML page: an unasked item is `not_asked`, never a negative. |
| P10 | retired | owner decision 2026-12-19 (D1): no RED path, no RED script, no RED core interview and no staff alert. Replaced by N6 (the red latch). |
| P11 | changes | owner decision 2026-12-19 (D2): signed questions are still shown and spoken verbatim, and the clip manifest hash equals the hash of the signed text. RED scripts no longer exist. Model-phrased follow-ups and the patient story are a second class of spoken text, outside P11 and bound by N3 and N4; an utterance always carries its source (`signed`, `followup`, `story`). |
| P12 | holds | Unchanged by the owner decision 2026-12-19, and extended: no numeral reaches TTS on the live speech path either (follow-ups and the story). |
| P13 | holds | Unchanged by the owner decision 2026-12-19. Progress never goes backwards. A follow-up does not move progress back. |
| P14 | holds | Unchanged by the owner decision 2026-12-19. Red-flag items are never rendered as multi-select. |
| P15 | changes | owner decision 2026-12-19 (D1, D2): replay gives identical state, `red` (in place of triage) and stored texts. Model-written text (note, story, follow-up questions, code suggestions) is stored once in the event log or the row and replay never calls a model. Flow 1 logs replay unchanged. |

## Sections of the current document

| Section | Status | In flow 2 |
|---|---|---|
| Narrative-first interview | holds | The told-fact rules stay. Wording about YELLOW rules is void because levels are gone (owner decision 2026-12-19, D1). Told red-flag items and RED-rule inputs are still asked directly and first. |
| Decision model and AI readiness gate | holds | The decision model still picks only inside the candidate slice; its early stop still cannot skip T0, T1, red flags or rule inputs. |
| RED core interview | retired | owner decision 2026-12-19 (D1): the interview is not cut short on red, so there is no core interview and no red screen. Logs that contain `red_core_started` are flow 1 and replay unchanged. |
| Correction of the question's premise | holds | Unchanged. |
| Story brief | changes | owner decision 2026-12-19 (D2): the patient's story may be written by the model. The signed sentence templates stay as the fallback and as the only source for the template-only classes (N3). The rule "no model text can reach the read-back" stays true for flow 1 and its test keeps running there. |

## New properties for flow 2

Each gets a test before the code that it guards is merged. Test locations are fixed by the property index test
(RB-06).

| Id | Property | Follows from |
|---|---|---|
| N1 | One row per (TC, appointment). A second session for the same pair binds to the same row; it never creates another. | D4 |
| N2 | Appointment isolation: a write for one appointment never changes a byte of another appointment's row, also for the same person on the same day. A session is bound to one row for its whole life. | D4 |
| N3 | Model-text containment: every model-written sentence in the note or the story cites facts of this visit and passes the grounding checks; negatives, "don't know" answers, red-flag items, RED-rule inputs, medicines and doses, allergies, pregnancy and numbers with units come from signed templates only; a failed sentence is replaced by its template; with the model down the whole text is the template text. | D2 |
| N4 | Follow-up guard: a model-phrased question is asked only when the switch is on, it passed the deterministic guard, the per-visit budget and the deadline hold, and it replaces no signed item. Red-flag items, RED-rule inputs and required items are always asked in their signed wording. A rejected or late question is never shown. | D2 |
| N5 | Code suggestions: every stored ICD-10 or ICD-11 code exists in the offline tables with the table's title; suggestions live only in the suggestion block of the stored JSON; the form's diagnosis rows stay empty. | D2 |
| N6 | Red latch: when an answer satisfies a signed RED rule, the row's `red` is true in the same transaction; it never returns to false across edits, reopen, restart or direct SQL; the interview continues; nothing is sent to staff and nothing about it is shown to the patient. | D1 |
| N7 | Patient-facing containment: no patient payload, screen or spoken line carries `red`, a level, a code, a diagnosis word, the doctor note or a document id. | D1, D2 |
| N8 | Previous-visit context: its content is never spoken, shown or quoted in a follow-up; it only adds or reorders signed items; an empty context gives the same event log as no context. | D2, D4 |
| N9 | Identifier containment: the TC number and the appointment identifiers exist only in the named columns of the pre-visit row, its revisions and the lookup ticket. They never appear in events, logs, metrics, traces, URL paths, file names, model requests or research files. | D3, D4 |
| N10 | Settings: every runtime setting has a type and bounds, every change is audited with its previous value kept, a secret is never returned or logged, and a rejected value leaves the last good one in use. | D5 |
| N11 | Lookup limits: lookups per kiosk and in total stay under the configured ceilings, and every lookup leaves one audit row without the TC. | D3 |

## Controls that are weaker than before

These are not properties; they are listed so nobody assumes the old protection still exists.

| Control until now | In the rebuild | Decision |
|---|---|---|
| Staff are alerted on RED | Nobody is alerted; `red` is a column the doctor's system reads | D1 |
| Identity is not kept with the visit | TC, name and visit content are in one plain row | D3, D4 |
| A second factor before personal data is shown | None; the TC alone opens the verification screen | D3 |
| Per-record encryption of identifiers and content | None; database roles and disk encryption | D4 |
| Endpoints limited to a fixed allow-list | Typed in the admin panel, with a probe and an audit row | D5 |
| Admin login with hardware keys through an identity server, behind a domain | Local password plus one-time code, reached by IP and port | D5, D6 |
| TLS with a trusted name | A certificate generated on the pod, or plain HTTP with a kiosk flag | D6 |
