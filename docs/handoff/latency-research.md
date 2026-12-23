# Booth latency: measured first, then fixed (state of the art, 2026)

For the pod: one hospital-run, vLLM-style OpenAI-compatible server, the designated on-prem model, **two slots**, text only, about
**6 s a model call**. The booth's own work (rules, engine, database) is about 0.1 s a step.

## 1. What was measured

**On site** (10 scripted visits, server time per booth POST, n=368, typed answers, pre-rendered clips, a kit
without PR #313): p50 0.10 s, p75 0.15, p90 1.8, p95 4.1, p99 13.1, max 13.9 s; 11% over 1 s. About one step
in nine waited on the model: the planner when the story ends (about 1.8 s) and the opening story's extraction
(11–14 s, before #313 capped its output).

**Locally** (`scripts/ops/latency_sim.py --local`, i.e. `services/api/tests/test_latency_sim.py`): the API in
the on-prem profile with the real engine and signed packs, against a model stand-in that behaves like the pod's
server (every model call 6 s, two at a time, a patient's call first, work made ahead on one slot at most; the
note and the story are a draft and a judge each). Visits are driven as `onvizitctl latency-sim` drives the pod,
with 3 s on every screen as a patient reads it. "Before" is this branch with `ONVIZIT_PREFETCH=off` and the
story waiting for the model (PR #313's behaviour); "after" was the defaults of the time, with the story read in
the background. Owner decision 159 (2026-12-23) made the story wait again by default: the site-latency tables
of 1.1 are measured that way.

Two visits (dahiliye, kadın doğum), 67 steps each run, 3 s a screen and 12 s on the end check:

| all steps, seconds | p50 | p90 | p95 | p99 | max | over 1 s | audio p50 | audio p95 |
|---|---|---|---|---|---|---|---|---|
| before | 0.70 | 1.59 | 6.62 | 14.17 | 14.17 | 19% | 1.37 | 8.19 |
| after | 0.62 | 0.93 | 1.09 | 13.67 | 13.67 | 7% | 1.40 | 2.39 |

| step | before | after | why |
|---|---|---|---|
| a story turn | 6.6 / 6.5 s (extraction 6.0) | 0.7 / 0.4 s | streamed: the model reads it while the booth goes on |
| "that's all" (story done) | 7.6 / 6.5 s (planner 6.0) | 0.4 / 0.4 s | the planner runs after the model's reading lands, off the patient's path, or is taken prefetched |
| the end check (row written) | 14.2 / 14.1 s | 13.5 / 13.7 s | see below |

Time by cause over all steps (seconds, before → after): planner 12.2 → 0.1, extraction 12.0 → 0.0, judge (note
and story) 27.3 → 26.3, TTS 23.1 → 23.2, DB 13.3 → 12.2, other 33.4 → 29.4.

**What is left: the end check.** When the questions and the end check are done the row is written with the
doctor's note and the patient's story, a draft and a judge each. The speech service runs them as background
work, which on a two-slot server holds one slot (`model.background_reserve` keeps the other for patients), so
the pair needs about 24 s at 6 s a call, and the write waits `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` (12 s) at most.
*Before*, both were cut at that deadline (`lane-note` and `lane-story` 12.0 s each) and the row was written from
the signed templates; this is the on-site max of 13–14 s. *After*, both were asked ahead from the last question
and the end check and taken by the write (`prefetch-story` 11.5 s): the patient waits about as long, but the
model's texts now arrive in time instead of the templates. Getting this step under a second needs more model
time than a patient's reading gives on two slots: see 2.5 and section 3, item 4.

Local p50 (0.6–0.7 s) is this machine's in-process stack (local PostgreSQL, a thread bridging the kiosk's
calls); the pod measured 0.10 s. Locally there are no clip files, so "audio" is the line spoken live by a 0.4 s
stand-in; on the pod the pre-rendered clip is fetched.

The harness (`onvizitctl latency-sim`, `scripts/ops/latency_sim.py`) logs every step: "answer submitted → next
screen ready", "→ its audio ready" (the clip fetched, or the line spoken live), and the split by cause read from
the booth's `Server-Timing` header (W3C Server Timing [1]): `lane-<lane>` per model lane, `prefetch-<lane>` for
the part of a call made ahead that was still running, `tts`, `db`, and `total`.

### 1.1 The site run of 2026-12-22 and what this PR does about it

253 steps: p50 0.12 s, p90 2.9 s, p95 19.3 s, max 30 s; 17 waits over 10 s, always at two points: after the
story (extraction 17–19 s; calls of 21–25 s with several chunks at once, three cut at 25 s) and after the end
check (about 21 s: the note and the story; the note cut at 20 s). One long ortopedi story failed after 30 s
with no answer from the booth (`no_body`).

| ask | done |
|---|---|
| a long story never fails | owner decision 159: every story turn waits for the model's reading, bounded by the extraction lane's deadline (`model.timeout_ms.extraction` + 3 s, 28 s by default); past it the booth goes on with the rules' reading and logs `narrative_wait_cut ... mode=wait`, and on the pod the model reads the turn again in the background; a red flag that late reading tells is the next question (pinned by the engine, even where its module is not open yet). The booth always answers. With the admin setting `model.story_reading` = `background` (not the default) a turn the rules see no red flag in does not wait at all, and one they see a red flag in waits `ONVIZIT_NARRATIVE_WAIT_S` (8 s) at most. |
| the end summary in the background | `ONVIZIT_PREVISIT_TEXTS=background`: the request that ends the questions and the end check answers at once; the note and the story are made in the background (within `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` of the end check, as before; no transaction is held open meanwhile) and the row is written when they are in; the closing question goes on meanwhile and the read-back answers `story_not_ready`, which the booth already shows as its preparing view with Viva, until they are in. |
| cap the extraction fan-out | `ONVIZIT_EXTRACT_FANOUT_PARALLEL` (speech service, default 2): at most that many chunks of one reading are asked at once; the rest wait their turn in the lane, not in the model server's queue. |
| prefetch the next 2 questions | while the patient answers, the next two questions in the engine's order are played as presented on a copy of the log and their lines made ready as the booth would speak them (a pre-rendered clip is a local file; a live line is then in the speech service's cache), besides the lane calls of the likely answers (2.1). |

The two lanes keep their own work: extraction chunking (`ONVIZIT_EXTRACT_FANOUT_ITEMS`), the reply budget and
the late-fact rules of `claude/facts-accept` (#326, at most two model reads per story turn) are unchanged
here; both touch `reextract_story`, which this PR only lets skip a turn whose streamed reading is running.

The stand-in at the site's latencies (`ONVIZIT_LATENCY_PROFILE=site`: an extraction 22 s, the note and the
story 20 s each, a draft and a judge of 10 s; the planner 6 s; two slots, one for background work), the same two
visits (dahiliye, kadın doğum), 3 s a screen, 12 s on the end check, run 2026-12-23 with the story waiting for
the model in both (owner decision 159). "Before" is PR #313's behaviour (`ONVIZIT_PREFETCH=off`,
`ONVIZIT_PREVISIT_TEXTS=wait`); "after" is the defaults:

| all steps, seconds | p50 | p90 | p95 | p99 | max | over 1 s | audio p95 |
|---|---|---|---|---|---|---|---|
| before | 0.56 | 1.12 | 13.49 | 22.50 | 22.50 | 15% | 7.44 |
| after | 0.55 | 1.51 | 6.55 | 22.50 | 22.50 | 15% | 2.69 |

| step | before | after |
|---|---|---|
| the story turn | 22.4 / 22.5 s (extraction 22.0) | 22.3 / 22.5 s (extraction 22.0): **unchanged by the owner's choice**, the booth waits for the model's reading of the story |
| "that's all" | 6.9 / 6.5 s (planner 6.0) | 3.5 / 3.2 s (the planner asked ahead while the patient read, 2.3–2.9 s left of it) |
| the end check | 14.1 / 13.5 s (note and story, cut at 12 s: the signed templates) | 1.2 / 1.5 s (the texts made in the background) |
| the read-back | 0.9 / 1.0 s | 1.0 / 1.0 s |

The p99 and max (22.5 s) are the story turn in both runs. Over 1 s stays 15% because the model-bound steps are
few and the rest of this machine's in-process stack is 0.3–0.9 s a step (see the note on p50 above).

This run shared its PostgreSQL and CPUs with other test runs: question steps of both runs show seconds of `db`
time (up to 11 s in a step) that the pod does not have, which is what lifts p50–p95 and the last row. The
model-bound rows (sleeps in the stand-in) are not affected by that.

## 2. What the 2026 state of the art offers, ranked for this pod

Ranked by expected gain on the booth's tail (p90–p99) over effort, safety first. "Done" means in this PR.

| # | Technique | Gain here | Effort | Status |
|---|---|---|---|---|
| 1 | **Answer-conditioned prefetch** (speculative next step for the likely answers) | removes the planner wait at the end of the story and most of the note/story wait at the end check (the p95–p99 steps) | medium | **done** |
| 2 | **Streamed / background extraction of the story** (the booth goes on with deterministic questions) | removes the 6–22 s story-turn wait for words the red-flag rules see nothing in | medium | done, **off by default** (owner decision 159; admin setting `model.story_reading`) |
| 3 | **Stable prompt prefix + automatic prefix caching** on the model server | cuts prefill (time to first token) for every lane; largest for long catalogues | low (ours), a flag (theirs) | **done** (ours); hospital: confirm the flag |
| 4 | **Priority for work made ahead** | a patient's own call never queues behind speculative work | low | **done** (pool class + cancel on disconnect) |
| 5 | Small-model routing for the planner | a 1.5–3B model answers the planner in well under 1 s | high (a second model on their server, evals, sign-off) | recommended, not done |
| 6 | Two questions per screen for low-risk T2 items | fewer round trips, but the round trips are not where the time goes | medium (kiosk UI, wording sign-off) | not done; evidence below says not worth it |
| 7 | Speculative decoding (EAGLE/draft model) on the server | 1.5–2.5x decode speed | the hospital's server | recommend to the hospital only |

### 2.1 Speculative / answer-conditioned prefetch

Speculative execution for agents is now an established, *lossless* pattern: a cheap predictor guesses the next
action, the system runs it in parallel and commits only when the guess equals what the agent actually does;
"Speculative Actions" (ICLR 2026) reports up to 55% next-action accuracy and about 20% end-to-end lossless
speed-up, and formalises the trade between the number of speculative branches and cost [2]. Follow-ups
co-speculate actions and observations [3] and reuse memory of past runs [4].

A questionnaire is the easy case: the next answers of a closed question are a known, tiny set ("no"/"yes",
two options, "that's all", "all correct"), and the booth's engine is deterministic, so a future can be played
exactly on a copy of the log. What this PR does (`services/api/src/onvizit_api/prefetch.py`):

* after every step, once its log is committed, the likely answers of the screen the patient now reads are
  replayed through the engine (nothing written); for each future the lane calls it would make on its own
  answer path are started at background priority: the **planner** for "that's all" at the end of the story,
  the **note and story** for "no"/"yes" to the last question and for "all correct" at the end check;
* the actual answer runs the whole flow as always (red-flag rules, engine, triage, every check); a lane call
  whose path and body are byte for byte those of a prefetched one takes that run's answer
  (`InferenceClient.call`), waiting only for what is left of it. Since the input is identical, the answer is
  the one a fresh call would have had (lossless);
* a future with a red flag or another triage level is never played; whatever the step did not take and the
  new screen does not make again is cancelled (and the speech service cancels the model's work with it);
* at most `ONVIZIT_PREFETCH_MAX_INFLIGHT` (4) calls run ahead at once, all kiosks together.

### 2.2 Streamed extraction of the story

Structured-output streaming lets a client act on partial JSON, and agent frameworks routinely move slow reads
off the critical path. Here the simplest lossless form is enough: the booth already has a deterministic
reading of every story turn (alert cues, complaint, onset, site, medicine and age fills) and a reviewed path
for a model reading that comes later (sim review r6, R6-M1, the "late read" used while the GPU warms). Owner
decision 159 keeps this off by default (the story waits for the model, so a red flag only the model reads is
asked before any other question); it is the pod's admin setting `model.story_reading` = `background`. With it, a turn the story's red-flag rules see nothing in is stored with the
rules' reading at once and read by the model while the booth goes on; the model's facts are applied as the
turn's late read when it answers (its own transaction, under the session's log lock), or by the request that
ends the questions, so they are always in the end check (P2). If the story closed meanwhile, the planner then
runs off the patient's path and is merged only if what it was asked still holds. A turn the rules see a red
flag in still waits for the model, as before. Red-flag questions are first in the engine's order either way.

Measured property, not text streaming: the server's tokens are not streamed to the booth (the reading is only
used whole, after its guards), so nothing partial is ever shown or stored.

### 2.3 KV / prefix caching and a stable prompt prefix

vLLM's automatic prefix caching hashes prompt tokens in blocks and reuses the KV of a prefix it has already
computed; in the V1 engine it is on by default (`--enable-prefix-caching`, `--no-enable-prefix-caching` to
turn it off) [5][6]. It only helps when calls share a *token-identical* prefix, so the order of the prompt
matters. This PR puts what is the same across calls first and the patient's words last: the system message is
the lane's signed prompt text only, the department's catalogue (in signed pack order) comes before the text,
the language code before the text, the planner's fixed limit before its context
(`services/inference/tests/test_prompt_prefix.py`); the rank plan already sends its append-only context first
(`test_rank_plan.py`). We only recommend the flag: it is the
hospital's server. In `json_object` mode the schema hint is still appended to the system message (per call for
extraction); the pod uses `json_schema` mode, where no hint is added.

### 2.4 Priority for work made ahead

vLLM has its own priority scheduler (`--scheduling-policy priority` and a per-request `priority` field) [7], but
the hospital's server refuses any field outside the OpenAI chat API (sim review r31), so priority is kept on our
side: the speech service's pool already has an interactive and a background class and keeps a slot for
interactive calls (`model.background_reserve`); a call made ahead is sent with `X-Onvizit-Priority: background`
and is cancelled, with its model request, when the patient answers otherwise
(`services/inference/src/onvizit_inference/ahead.py`).

### 2.5 Small-model routing for the planner

Routers trained on preference data send easy requests to a small model and keep quality at less than half the
cost [8]. For the planner (a short list of item ids from signed labels) a 1.5–3B model would answer in well
under a second on the same GPU. Not done: it needs a second served model on the hospital's server, its own eval
set against `evals/thresholds.yaml` and sign-off. With prefetch the planner's wait is already off the patient's
path in the common case, so the gain left is small.

### 2.6 Two questions per screen

Web-survey experiments mostly favour one item per screen: fewer missing answers and equal or better validity
with one-at-a-time presentation [9]; more items per screen means more respondents with missing values [10];
recent large experiments recommend item-by-item layouts over grids on PCs too [11]. The booth's round trips are
about 0.1 s each, so pairing T2 items would save little time and cost answer quality and a kiosk UI change and
wording sign-off. Recommendation: not now; if wanted, only behind a setting, off by default, for pairs of
low-risk T2 yes/no items of one module.

### 2.7 On the server (the hospital's choice)

Speculative decoding (EAGLE-style draft heads, or a small draft model) speeds up decoding without changing the
output distribution; worth asking the hospital about once the prefix cache is confirmed. Output token caps
(PR #313) already bound the longest answers.

### 2.8 What changes for the patient and staff (owner to know)

* On the pod only (`deployment = onprem`); the cloud product is unchanged (no prefetch, no streaming, no header).
* Owner decision 159: the story turn still waits for the model's reading (about 22 s at the site), so a red flag
  only the model can read in a story (no rule cue, e.g. "sol tarafım bir garip oldu") is caught before any
  other question. Only when the reading passes the extraction deadline (28 s by default) does the booth go on
  with the rules' reading; the model then reads the turn in the background and a red flag it finds is the next
  question. `model.story_reading` = `background` (admin, not the default) trades this for a story turn under 1 s.
* A correction made while the note and the story are being made in the background is written with the next
  pass, so the row may have fewer intermediate revisions; the final row holds every correction.

## 3. Recommendations for the on-site session

1. Run `onvizitctl latency-sim --visits 3 --steps --json-out /root/latency.json` on the pod before and after
   moving this kit (the "before" numbers: `ONVIZIT_PREFETCH=off ONVIZIT_PREVISIT_TEXTS=wait`).
2. Ask the hospital to confirm automatic prefix caching on their vLLM (`vllm serve --help | grep prefix`).
3. Keep `model.background_reserve` at its on-prem default (one of two slots stays interactive).
4. The end check (the remaining p99): ask for a third slot, or route the judge (a yes/no per sentence) to a
   small model on the same server (2.5), or let the end texts of a waiting patient take the interactive class;
   each is an owner decision. Small-model planner routing is not needed: the planner is off the path now.

## Sources

1. W3C, Server Timing. https://www.w3.org/TR/server-timing/
2. Speculative Actions: A Lossless Framework for Faster Agentic Systems, arXiv:2510.04371 (ICLR 2026). https://arxiv.org/abs/2510.04371
3. AOSpec: Action and Observation Co-Speculation for Low-Latency Agent Serving, arXiv:2608.00881. https://arxiv.org/pdf/2608.00881
4. Speculate with Memory: Lossless Acceleration for LLM Agents, arXiv:2607.12236. https://arxiv.org/pdf/2607.12236
5. vLLM, Automatic Prefix Caching (design). https://docs.vllm.ai/en/stable/design/prefix_caching/
6. vLLM, Engine Arguments (`--enable-prefix-caching`: on by default in V1). https://docs.vllm.ai/en/v0.10.2/configuration/engine_args.html
7. vLLM, Implement Priority Scheduling in V1 Engine (PR #19057). https://github.com/vllm-project/vllm/pull/19057
8. Ong et al., RouteLLM: Learning to Route LLMs with Preference Data, arXiv:2406.18665 (ICLR 2025). https://arxiv.org/abs/2406.18665
9. Nosek et al., one-at-a-time vs all-at-once presentation of web survey items. https://pmc.ncbi.nlm.nih.gov/articles/PMC3355147
10. Toepoel, Das, van Soest, Design of Web Questionnaires: A Test for Number of Items per Screen (2009). https://www.bohrium.com/paper-details/design-of-web-questionnaires-a-test-for-number-of-items-per-screen/813348703568920579-16569
11. Item-by-item vs grid layouts on PCs and mobiles (2022). https://journals.sagepub.com/doi/10.1177/08944393221132644
