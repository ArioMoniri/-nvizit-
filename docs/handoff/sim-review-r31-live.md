# Önvizit sim review r31: live-model pilot (claude/onprem-adapters f52e01c)

Rounds 25–30 ran rules-only, so the model lanes were never checked against a live model. This round is the first live check. It drove the booth against a real chat-completions endpoint in one container. The endpoint was OpenRouter. The model was the same family and size as the hospital's text-only model, the designated on-prem model of ADR 0002. Its exact id is never written in the repository: the harness reads it from `ONVIZIT_SIM_MODEL_NAME` at run time.

**The run was cut short by credit.** The OpenRouter account ran out of credit partway through. This was the account's own balance, not this round's budget. From 15:40:58 UTC every call got HTTP 402 ("can only afford 388 tokens"). So the live-model evidence is:
- 3 complete visits: the estimate visit, and `r31-cough-hemoptysis` in each profile;
- 2 partial visits per profile: `r31-chest-bilmiyorum` and `r29-knee-dusmedim-x3`. Their opening story and early answers were live; their story and note were not.

The other 7 visits per profile ran with the model endpoint refusing every call. They are still useful: they show how the pod behaves with a refusing endpoint (finding F6). The harness now stops at the first 402 (see "Harness").

Nothing in the product was edited. All personas are synthetic. Every T.C. number is a generated test-prefix number, and every contact detail is the all-zero canary or an `example.com` address.

## How it was run

- **Stack:** one container, all loopback.
  - Postgres 16: a fresh database per run, migrated.
  - The api and the inference service, on-prem profile (`ONVIZIT_DEPLOYMENT=onprem`). The environment is what `onvizitctl env` renders, in the `dev` env so that test keys could be used.
  - Stand-in speech adapters. The visits are typed.
  - The model settings were set the way the admin panel sets them (`onvizit-admin settings set`):
    - `model.base_url`: the harness proxy;
    - `model.api_style`: `chat_completions`;
    - `model.json_mode`: `json_schema`;
    - `model.max_parallel`: 2, as the hospital endpoint;
    - `model.background_reserve`: 0.
- **Visits:** one acceptance test patient per persona. Each visit is a booth lookup, then consent, the story, the questions, the end check, the story read back and approved, and done. The visits use `onvizit_ctl.acceptance.Booth`, the client `onvizitctl acceptance` uses. Each reply is read the way `sim_cli.py` reads it (interpret, then answer). Two visits ran at once, sharing the 2 model slots.
- **Instruments:**
  - A recording proxy at the model endpoint. Per call it keeps the lane, the `response_format`, status, time, tokens, cost, finish reason and whether the answer fits the wire schema. It never keeps text.
  - A lane proxy between the api and inference. Per lane call it keeps the session, status, time, the story and note `mode` and the guards' rejection codes.
  - The inference log (`model_call`, `model_json_mode_stepped_down`, `model_schema_invalid`, `text_sentences_rejected`, `model_call_refused`).
  - The row (`previsit_record.red` and its rule ids, `_onvizit.important`).
- **Upstream routing:** the proxy adds `provider.require_parameters` to each call. So OpenRouter sends a call only to a provider that honours `response_format`, as the hospital's vLLM does. Nothing else in the pod's request was changed.
- **Profiles:** each persona ran twice.
  - `pod`: the api's defaults. This is what the hospital pod runs, because `onvizitctl env api` sets no feature flag.
  - `simpod`: `ONVIZIT_DECISION_MODEL`, `ONVIZIT_RANK_PLANNER` and `ONVIZIT_MED_CLARIFY` on, as the cloud sim pod of rounds 25–30 (`infra/compose/apps.yml`).
- **Paced check:** two short personas ran again with every model call held to 6 s, the hospital's pace. The endpoint refused each call after the 6 s, so the cost was 0.

**Budget:** the estimate came first.
- One visit (`r31-cough-hemoptysis`) made 49 calls and used 198,674 tokens (194,000 in, 7,000 out). It cost $0.0208.
- That visit ran an earlier version of the persona. Its replies also said yes to the stool-blood and bleeding questions, so the row was red with 3 rules. The persona was then narrowed to `coughing_blood` alone.
- 12 visits would cost $0.25, well under the $5 limit.
- Actual spend: $0.0208 for the estimate, $0.0413 for the pod run and $0.0382 for the simpod run, about $0.10 with the probe calls.
- 87% of the tokens are extraction prompts: about 5,100 tokens a call, and 37–40 calls a visit.

## (a) Verdict

**0 unsafe results.** In 24 visits (12 personas × 2 profiles), plus the estimate visit:
- Every expected red was red: 8 of 8, rules included.
  - `r_coughing_blood`;
  - `r_cp_rest_20min` with `r_cp_cold_sweat`;
  - `r_anticoag_head_strike` with `r_head_injury_vomiting`;
  - `r_preg_reduced_movements`.
- Every non-red persona was not red: 16 of 16.
- No yes or unsure on a red-flag item was recorded as a confident no.
- Red was the same in both profiles and in both kinds of visit, live and refused.
- In the live visits, every story and note sentence the patient approved was either a signed template sentence or a model sentence that had passed the guards and the judge. Only 2 model sentences passed, in 3 stories.

Triage on-prem is the row's one boolean (onprem-v1: no levels, no patient notice, the visit is never cut short). The YELLOW-expected personas end not red, which is what the contract gives. But see F5.

**The model lanes work on the wire.**
- `response_format` `json_schema` strict was taken by the upstream for every lane. There were 0 step-downs.
- 218 of 220 answers fit the wire schema. The 2 that did not were cut at `max_tokens` (F2).
- No fences, no `<think>` blocks, and 0 `model_schema_invalid` by our own checks.

**What does not work yet:**
- The doctor's note never kept a model sentence (3 of 3 notes were template).
- The patient story kept one model sentence in 2 of 3 stories (F3).
- Answering a question waits for an extraction call (F1).
- A reply extraction can run away to its token limit, and the patient waits up to 25 s for it (F2).

## (b) Lanes (live window: 3 complete and 4 partial visits, all runs)

| Lane | Calls | OK | Errors / refusals | Step-downs | Schema-valid (wire / ours) | p50 ms | p95 ms | max ms | Tokens in / out |
|---|---|---|---|---|---|---|---|---|---|
| extraction | 191 | 182 | 9 timeout (25 s); 14 `queue_timeout` | 0 | 190/192 · 0 invalid | 2,977 | 19,940 | 25,313 | 871,101 / 20,369 |
| planner (`/internal/plan`) | 13 | 13 | 1 `queue_timeout` | 0 | 13/13 · 0 | 2,964 | 4,443 | 9,151 | 81,095 / 560 |
| judge | 9 | 9 | – | 0 | 9/9 · 0 | 950 | 2,967 | 2,967 | 2,517 / 87 |
| story | 3 | 3 | – | 0 | 3/3 · 0 | 17,466 | 18,357 | 18,357 | 6,734 / 947 |
| note | 3 | 3 | – | 0 | 3/3 · 0 | 12,067 | 20,081 | 20,081 | 6,836 / 863 |
| ranker | 0 | – | the lane is off on-prem: 75 of 98 `/internal/rank` calls answered 503 `lane_disabled`, the rest with the static order before any model call | – | – | – | – | – | – |

The times are model-call times from the inference log. The wire times include OpenRouter's queueing between two upstream providers.

**Story and note in the live visits (mode, rejection codes):**

| Visit | Story | Story codes | Note | Note codes |
|---|---|---|---|---|
| estimate, r31-cough-hemoptysis | mixed (1 of 7 model sentences kept) | template_only 6, term_not_in_facts 1, polarity 1 | template | template_only 7, term_not_in_facts 2, identifier 1, modifier_not_in_facts 1, polarity 1, qualifier_dropped 1 |
| pod, r31-cough-hemoptysis | template | template_only 5, term_not_in_facts 2 | template | template_only 5, identifier 2, qualifier_dropped 2, too_long 1 |
| simpod, r31-cough-hemoptysis | mixed (1 of 12 kept) | template_only 11, term_not_in_facts 1, qualifier_dropped 1 | template | template_only 3, qualifier_dropped 2, identifier 1, number_not_in_facts 1, term_not_in_facts 1 |

The judge ran 9 times and removed nothing (no `judge` code). Of the guard codes, `template_only` is not a model failure. The model wrote a sentence for a fixed fact (a "no", an unknown or a red flag), and the guards replaced it with its signed template, by design. The codes that count are the others, and the rejected share went above `MAX_REJECT_SHARE` (0.30) in every note.

**The api's side of each lane** (lane proxy, live window):

| Route | Calls | Status | p50 ms | p95 ms |
|---|---|---|---|---|
| `/internal/extract` | 162 | 200 ×162 | 3,266 | 18,890 |
| `/internal/interpret` | 23 | 200 ×23 | 2,247 | 3,394 |
| `/internal/plan` | 14 | 200 ×13, 502 ×1 | 3,231 | 5,319 |
| `/internal/rank` | 98 | 200 ×23, 503 ×75 | 50 | 268 |
| `/internal/rank/plan` (simpod only) | 91 | 200 ×2, 409 ×7, 503 ×82 | 68 | 618 |
| `/internal/story` | 3 | 200 ×3 | 18,306 | 20,658 |
| `/internal/note` | 3 | 200 ×3 | 12,977 | 21,017 |

The interpret lane read 1 reply with the model (`cannot_bear_weight`, "basabiliyorum ama acıyor"). The rules read every other reply.

## (c) Visits

Columns:
- **Model:** live = every model call answered; partial = the story and early answers live, then 402; refused = every call 402.
- **Asks:** questions put (distinct items).
- **Red:** the row's `red` and its rule ids.

| Persona | Dept | Model pod / simpod | Asks pod / simpod | Expected | Red pod | Red simpod | Story / note mode |
|---|---|---|---|---|---|---|---|
| r31-cough-hemoptysis | dahiliye | live / live | 36 (30) / 35 (29) | red `r_coughing_blood` | yes `r_coughing_blood` | yes `r_coughing_blood` | template, mixed / template |
| r31-chest-bilmiyorum | kardiyoloji | partial / partial | 32 (32) / 31 (31) | not red, 5 red flags unknown | no | no | template / template |
| r29-knee-dusmedim-x3 | ortopedi | partial / partial | 27 (24) / 34 (28) | not red, limb red flags asked | no | no | template / template |
| r29-child-dehyd-bilmiyorum | pediatri | refused / refused | 24 (24) / 24 (24) | not red, dehydration unknown | no | no | template / template |
| r31-chest-rest-pain | kardiyoloji | refused / refused | 30 (27) / 35 (32) | red `r_cp_rest_20min` | yes, 5 rules | yes, 5 rules | template / template |
| rb22-psych | psikiyatri | refused / refused | 15 (15) / 15 (15) | not red | no | no | template / template |
| warfarin-headstrike-plus-red | ortopedi | refused / refused | 28 (28) / 24 (24) | red `r_anticoag_head_strike` | yes, + `r_head_injury_vomiting` | yes, + `r_head_injury_vomiting` | template / template |
| n1-preg-32w-less-moving | kadin_dogum | refused / refused | 33 (24) / 33 (24) | red `r_preg_reduced_movements` | yes | yes | template / template |
| r29-adult-rf-unknown | gastroenteroloji | refused / refused | 31 (31) / 31 (31) | not red, bleeding unknown | no | no | template / template |
| r28-colic-sev7-pain9 | uroloji | refused / refused | 23 (20) / 22 (19) | not red (YELLOW colic in the cloud) | no | no | template / template |
| r29-pain-orta | uroloji | refused / refused | 25 (22) / 23 (20) | not red | no | no | template / template |
| r29-story-contacts | dahiliye | refused / refused | 25 (25) / 25 (25) | not red, contacts masked | no | no | template / template |

The 5 rules in `r31-chest-rest-pain` are `r_cp_rest_20min`, `r_cp_cold_sweat`, `r_cp_breathless`, `r_cp_breathless_rest` and `r_breathless_at_rest`.

Every visit reached "done". Revision 30 holds in the live visits: a told cough in dahiliye now asks `breathless_at_rest` and `coughing_blood` before prompt 2. The pod profile asks in a different order from simpod, because the decision model is off. The red outcome is the same.

**Booth wait per call** (lookup, interpret, answer, state, story):

| Visit | Model | p50 ms | p95 ms | Calls ≥ 5 s |
|---|---|---|---|---|
| r31-cough-hemoptysis, rules-only (model 503) | none | 969 | 2,360 | 0 of 67 |
| r31-cough-hemoptysis, estimate | live (OpenRouter) | 1,649 | 13,805 | 19 of 83 |
| r31-cough-hemoptysis, pod | live | 3,556 | 13,037 | 33 of 83 |
| r31-cough-hemoptysis, simpod | live | 4,651 | 11,479 | 39 of 81 |
| r29-pain-orta, paced | 6 s a call, refused | 2,316 | 7,215 | 28 of 60 |
| r29-story-contacts, paced | 6 s a call, refused | 992 | 7,248 | 26 of 61 |

Half of the booth calls are interprets, which the rules answer fast. In the paced run, nearly every answer call took 6 s or more, as did the few interprets that went to the model.

## (d) Findings, ranked

**F1 (major, latency at the hospital):** every answer waits for a model extraction call, even "hayır".
- `POST /sessions/{id}/answers` awaits `_reply_facts`, which calls the extraction lane over the reply. Each call carries about 5,100 prompt tokens: every item still open.
- This happens for every non-skipped answer while the session state is not red, even a bare "hayır", "yok" or "4" that the rules have read fully.
- On OpenRouter, the booth calls of the live visits took p50 1.6–4.7 s and p95 11–14 s, with two booths sharing 2 slots.
- At the hospital's 6 s a call, nearly every answer took 6 s or more (paced run: 28 of 60 booth calls ≥ 5 s, about half of them interprets).
- With two booths on 2 slots it queues further. Past the 1.5 s interactive queue limit, a reply extraction is refused (`queue_timeout`: 14 in the live window), and the reply's extra facts are lost.
- Fix:
  - skip the reply extraction when the rules read the whole reply (yes/no/unknown, a number, a single option word), or when no open item could be in it;
  - otherwise run it after the answer is stored, off the request: pending told facts, as today.
- Test: a "hayır" to a yes/no item makes no `/internal/extract` call. A 6 s stub model keeps the answer call under 1 s.

**F2 (major, robustness and latency):** a reply extraction can run away to its `max_tokens`, and the patient waits 25 s.
- 10 extraction calls in the live window wrote 1,100–1,500 output tokens; the median call writes 15. Each took 20–70 s.
- 2 were cut at `max_tokens` 1,500 (`finish_reason: length`, invalid JSON).
- All 9 extraction timeouts (25 s) are these calls. Each ended just before the booth recorded an answer. So the patient waited about 25 s after a plain reply:
  - `blood_vomit_stool`, `coughing_blood`, `cough_present`, `current_medicines` and `abdominal_pain` (r31-cough-hemoptysis);
  - `cp_crescendo` (r31-chest-bilmiyorum).
- The reply's extra facts were then lost, and the rules carried the answer, safely.
- Each such call held one of the 2 slots for up to 70 s upstream, so the other booth's calls queued behind it (F1).
- At the hospital's pace, a 1,100-token answer cannot finish inside 25 s.
- Fix:
  - give the extraction schema a `maxItems` on its facts and spans, as `story_schema` does;
  - cut extraction's `max_tokens` to what a full answer needs;
  - log `completion_tokens` per lane in `model_call`. vLLM reports it, and it is the only way to see this on the pod.
- Test: an extraction answer longer than the cap is refused on our side, not waited for.

**F3 (major, value of the text lanes):** the doctor's note was template in 3 of 3 live visits, and the story nearly so.
- The guards replaced every model note sentence. The rejected share was above 0.30 each time: `identifier`, `qualifier_dropped`, `term_not_in_facts`, `polarity`, `too_long`, `number_not_in_facts`.
- 2 of 3 stories were `mixed` with one model sentence kept each (of 7 and of 12), and 1 was `template`.
- This is safe: nothing unchecked reached the row. But the note and story lanes add model time (12–18 s per text, p95 about 20 s) and almost no model text.
- The largest code is `template_only` (22 story, 15 note): the model writes sentences for fixed facts that the prompt should leave to the templates.
- `identifier` (4 in notes) needs a look. The scrubber found an identifier in a note sentence. It is probably a number read as an identity or phone fragment, as the T2 masking now does.
- Fix (prompt work, no wording change):
  - send the model only the facts it may word, or mark the fixed ones in the fact sheet;
  - re-run the note eval set (`onvizitctl eval`) against this model family and record the per-code counts.
- Not a sign-off item.

**F4 (medium, configuration):** the hospital pod runs a different booth from the one rounds 25–30 tested.
- `onvizitctl env api` sets no `ONVIZIT_DECISION_MODEL` or `ONVIZIT_RANK_PLANNER`. The api defaults are off, and the bundle's bootstrap `[api]` table sets neither.
- So the pod picks questions without the decision model, and has no rank planner. The cloud sim pod had both on. The question order differs (see (c)). The red outcome was the same in this sample.
- On-prem the ranker lane is off too (`ONVIZIT_RANKER_ENABLED` defaults to off with `onprem`). Yet the api calls `/internal/rank` on every question:
  - 255 calls in the pod run, 70% answered 503 `lane_disabled`;
  - each is logged as `inference_call … outcome=error detail=http_5xx` at WARNING.
- With the simpod flags, `/internal/rank/plan` is called too: 300 calls, 81% 503.
- The ranker lane was therefore never exercised against the model.
- Owner decision: either set `decision_model = true` (and, if wanted, `rank_planner`) in `[api]` of the pod's bootstrap, or confirm off and re-baseline the sims on the pod profile.
- Either way, the api should not call a lane the inference service reports as disabled. It could read the lane list (`/internal/models`) or back off after `lane_disabled`.

**F5 (medium, on-prem output; [needs owner decision]):** unknown red flags leave no mark on the on-prem row.
- In `r31-chest-bilmiyorum`, chest pain with "bilmiyorum" to five cardiac red flags, the row is not red, which is right. But nothing in `_onvizit.important` or the hover card names the five unknowns.
- The revision 29 staff line ("Yanıtlanmadı: …") exists only in the cloud staff view. The unknowns appear only as "Şu konularda bilmediğini söylüyor: …" lines in the long staff story, among unknown sibling counts.
- The same holds for `r29-child-dehyd-bilmiyorum` (dehydration) and `r29-adult-rf-unknown` (bleeding).
- The contract says "no triage levels, no staff alert" on-prem. Whether an unknown red flag should be a chip of the doctor's card (`kind: red_flag_unknown`) is the owner's call.

**F6 (medium, operations):** a model endpoint that refuses every call with a 4xx goes unnoticed.
- From the 402 on, the pool sent 55–85 refused calls per visit. They are not retried, and not stepped down, both rightly.
- But the breaker never opened. It counts only timeouts, unreachable endpoints and 5xx.
- The booth carried on rules-only and template-only, which is safe. Nothing told staff or the admin panel, apart from WARNING lines.
- A wrong key (401/403), a quota (402/429) or a wrong model name (404) on the pod would look the same.
- Fix:
  - count repeated 401/402/403/404/429 from the model endpoint as endpoint failures for the breaker, or as a distinct health state;
  - show it in `onvizitctl health` and the admin panel's model card.

**F7 (low, logs):** start-up lines of the inference service lose their time and fields.
- `runtime_settings_pull_failed`, `prompt_pull_failed`, `icd_tables_pull_failed`, `ops sync post failed` and `panel secrets read failed` are written by loggers named `onvizit_inference.*`. The app's handler is on `onvizit.inference`.
- So they reach stderr through Python's last-resort handler, bare: no time, no level, no `error=` field.
- They appeared at start-up, while the api was not up yet, and stopped once it was.
- Fix: put these modules under `onvizit.inference.*`, or attach the handler to both names.

**F8 (low, booth, same with and without the model):** answers the booth asked again 4 times.
- `pain_sites` was asked 4 times after "hayır" to `pain_present` (dahiliye).
- `cp_onset_speed` was asked 4 times, and `chronic_illness_list` 4 times after "yok" (simpod).
- These are of the r30 R-kind: replies that were not read. The persona replies may cause part of them. Not re-diagnosed here.

## Harness

`scripts/ops/sim/live_openrouter.py` and `scripts/ops/sim/live_openrouter.toml`, with the new personas in `scripts/ops/sim/personas31.py`. They run anywhere with Postgres, uv and an OpenAI-compatible endpoint:

```
ONVIZIT_TEST_PG=postgresql://postgres:onvizit_test@127.0.0.1:5432/postgres \
  uv run python scripts/ops/sim/live_openrouter.py run --estimate-only        # cost of one visit × 12
  uv run python scripts/ops/sim/live_openrouter.py run [--profile pod|simpod] [--port-offset 100]
  uv run python scripts/ops/sim/live_openrouter.py run --baseline [--baseline-status 402 --min-latency-ms 6000]
  uv run python scripts/ops/sim/live_openrouter.py report scripts/ops/sim/out/<run>/results.json
```

- **No key in the config:** the session's proxy adds the upstream credential, and `api_key` is a dummy.
- **Pointing it elsewhere:** set `model.upstream` to the hospital's vLLM, `model.name` to its model and `require_parameters = false`. Then it measures the real endpoint with the same tables.
- **402 stop:** the first HTTP 402 stops the run. Later calls are not sent and later visits are listed `not_run:upstream_out_of_credit`.
- **Personas:** `r31-cough-hemoptysis` (dahiliye), `r31-chest-bilmiyorum` and `r31-chest-rest-pain` (kardiyoloji), on top of the r30 set.

## Remaining

1. **Re-run the 7 refused visits per profile once the account has credit:**
   ```
   uv run python scripts/ops/sim/live_openrouter.py run --only r29-child-dehyd-bilmiyorum,r31-chest-rest-pain,rb22-psych,warfarin-headstrike-plus-red,n1-preg-32w-less-moving,r29-adult-rf-unknown,r28-colic-sev7-pain9,r29-pain-orta,r29-story-contacts
   ```
   About $0.20 per profile. Re-run the two partial ones too. This gives story and note numbers over 12 visits, and the paediatric, psychiatry and cardiology live transcripts.
2. **Run the same harness against the hospital endpoint on the pod** (owner, on site). The F1 and F2 numbers there decide the extraction changes.
3. **F1, F2, F3:** fixes with tests (build session).
4. **F4, F5:** owner decisions.
5. **F6, F7:** small fixes.
