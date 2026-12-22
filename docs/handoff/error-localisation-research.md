# Error localisation: where in the visit an error starts (research, 2026-12-22)

The owner's ask: trackers and gatekeeper verifiers that always say at which part or step an error starts.
Six site errors took manual digging because each showed far from its cause:

| Site error | Where it showed | Where it began |
|---|---|---|
| A booth URL that 404s | the api's 404 | the booth screen that built the address |
| `/tts` used the wrong adapter | a cloud call on the pod | the `/tts` lane ignoring `tts.adapter` |
| `engine_rejected_event facts_extracted` after a 200 extraction | the engine's refusal (log line) | the extraction answered a turn that had moved on |
| `late_read` SafeError | `optional_step_failed step=late_read` | the extraction lane's answer did not match its schema |
| The TTS wire added fields the hospital refuses | a 4xx/5xx from the speech service | the adapter's outgoing body |
| `inference.log` went silent | nothing (no lines) | the logger's level/handler: INFO lines had nowhere to go |

The system is offline, on one hospital server, with no SaaS. That rules out hosted APM, error SaaS and any
"AI root cause" service, and it means whatever we add must run in-process, cost little and never log PHI.

## 1. What the state of the art offers

### 1.1 OpenTelemetry traces, span links and the GenAI conventions

- A trace is a tree of spans with one parent each; **span links** record causal relationships that do not
  fit the single-parent model (batches, fan-in, a retry, an error that came from another trace), and can
  cross trace boundaries ([OTel trace data model](https://opentelemetry.io/docs/specs/otel/trace/data-model/);
  [SigNoz on span links](https://signoz.io/docs/traces-management/guides/span-links/);
  [Datadog span links](https://docs.datadoghq.com/tracing/trace_collection/span_links/);
  [New Relic trace best practices](https://docs.newrelic.com/docs/opentelemetry/best-practices/opentelemetry-best-practices-traces/)).
- **Recording errors**: leave status unset on success; on failure set status Error and a low-cardinality
  `error.type`, and keep the message out of the status code
  ([OTel recording errors](https://opentelemetry.io/docs/specs/semconv/general/recording-errors/);
  ["Dude, where's my error?"](https://opentelemetry.io/blog/2024/otel-errors/)). The exception-on-spans
  convention is now deprecated in favour of exceptions in logs
  ([exceptions on spans](https://opentelemetry.io/docs/specs/semconv/exceptions/exceptions-spans/);
  [exceptions in logs](https://opentelemetry.io/docs/specs/semconv/exceptions/exceptions-logs/)).
- **GenAI semantic conventions** (still "Development"): a model call is a span named
  `{gen_ai.operation.name} {model}`, with `gen_ai.operation.name` required and `error.type` when it failed;
  agent spans add `invoke_agent` / `execute_tool`. The definitions moved to their own repository
  ([GenAI spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/);
  [GenAI agent spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans/);
  [semantic-conventions-genai](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-spans.md);
  [Dynatrace overview](https://www.dynatrace.com/news/blog/opentelemetry-genai-semantic-conventions/)).
- **W3C Trace Context** (Recommendation, Level 1; Level 2 a Candidate Recommendation): `traceparent` =
  `version-traceid(32 hex)-parentid(16 hex)-flags`, all-zero ids invalid; `tracestate` carries vendor
  members such as ours ([Trace Context](https://www.w3.org/TR/trace-context-1/);
  [Level 2 CR](https://www.w3.org/TR/2023/CR-trace-context-2-20230418/)).

**For us:** the propagation format and the error vocabulary are the part worth taking. A full OTel backend
(collector, Tempo) exists only in the cloud compose; the pod has no Docker and no collector. So: W3C headers
between booth, api and inference; spans kept in process and in our own bounded table; OTel names where they
fit (`error.type` -> `error_class`, span links -> `links`). The GenAI attributes add nothing a step id and a
lane name do not already say, and model names are banned from our records (owner rule), so we do not emit
`gen_ai.request.model`.

### 1.2 Error fingerprinting and grouping (Sentry / GlitchTip style)

- Sentry groups by fingerprint first, then the in-app stack frames (module and a normalised filename), then
  the exception, then the message, which it calls the least reliable signal; custom fingerprints and rules
  apply only to new events ([Sentry issue grouping](https://docs.sentry.io/concepts/data-management/event-grouping/);
  [grouping and fingerprints](https://docs.sentry.io/product/issues/grouping-and-fingerprints/);
  [SDK fingerprinting](https://docs.sentry.io/platforms/python/data-management/event-grouping/)).
- GlitchTip (MIT, self-hostable, Sentry-API compatible) is already in our cloud compose; third-party reviews
  say it groups on raw message text, so one bug can split into several issues
  ([GlitchTip backend](https://github.com/rh-cssre/glitchtip-backend);
  [GlitchTip vs Bugsink](https://betterstack.com/community/comparisons/glitchtip-vs-bugsink/);
  [Sentry vs GlitchTip](https://betterstack.com/community/comparisons/sentry-vs-glitchtip/)).

**For us:** group on what is stable and PHI-free: **origin step + error class + failing check + normalised
code** (digits folded, free text dropped). A stack trace says where code raised, not which step of the visit
went wrong; a message can hold patient words. GlitchTip stays the optional sink for stack-level detail.

### 1.3 Design by contract between stages

- Pre/postconditions and invariants checked at runtime, with informative violation messages, snapshot of
  inputs for postconditions, and the usual "turn off with -O" ([icontract](https://pypi.org/project/icontract/)).
- Zeller's work frames it well: a cause is something without which the effect would not have happened, and
  the places where a cause-effect chain changes state are likely defects
  ([Isolating cause-effect chains](https://www.st.cs.uni-saarland.de/papers/fse2002/p201-zeller.pdf);
  [Delta debugging](https://www.st.cs.uni-saarland.de/dd?lang=en)).

**For us:** contracts at the **stage boundaries** (not inside every function) are exactly the "gatekeeper
verifiers" the owner asked for: they turn "the engine refused the event" into "the extraction answered an
old turn". They must never raise on the patient's path, so ours record and return a boolean; the existing
safety guards that do block stay as they are. No decorator library is needed: a dozen small functions.

### 1.4 "First failing check" bisection

- Delta debugging narrows the failure-inducing difference by systematic experiments
  ([Zeller, Wikipedia summary](https://en.wikipedia.org/wiki/Delta_debugging)). Across a pipeline the cheap
  online version is: run a check after each stage; the **first** check that fails, in time, bounds the
  origin from both sides (everything before it held its contract).
- The LLM failure-attribution literature measures exactly this ("which agent, which step"): on Who&When the
  best original method found the decisive step in under 9% of hand-crafted cases, later methods around 27-28%;
  the authors and successors note that one decisive step per run is itself an assumption
  ([Who&When, arXiv 2505.00212](https://arxiv.org/abs/2505.00212);
  [error-propagation modelling, arXiv 2610.11600](https://arxiv.org/pdf/2610.11600);
  [MP-Bench, arXiv 2603.25001](https://arxiv.org/html/2603.25001);
  [hierarchical attribution, arXiv 2510.04886](https://arxiv.org/pdf/2510.04886)).

**For us:** an LLM reading logs after the fact is weak at naming the step; a deterministic check at the step
is not. Take "first failing check wins" as the rule, with "the deepest step an exception first surfaced in"
as the fallback when no check fired.

### 1.5 Causal / root-cause analysis on traces

- Trace-based RCA (MicroRank: personalised PageRank plus spectrum analysis over normal vs abnormal traces;
  TraceRCA: a service crossed by more abnormal and fewer normal traces is more suspect) and the surveys
  around them ([Failure diagnosis survey, arXiv 2407.01710](https://arxiv.org/pdf/2407.01710);
  [RCA survey, arXiv 2408.00803](https://arxiv.org/html/2408.00803v1);
  [Goal-driven RCA survey, arXiv 2510.19593](https://arxiv.org/html/2510.19593v1);
  [AD and RCA for microservices, arXiv 2606.09942](https://arxiv.org/pdf/2606.09942)).

**For us:** these methods need many concurrent traces across many services to separate normal from abnormal.
We have three processes and tens of visits a day. The spectrum idea survives as a cheap aggregate: the
error groups count origin steps per day, so a step that starts failing after a change stands out. Nothing
statistical is needed to localise one failure when the check at the step says so.

### 1.6 LLM pipeline guards and per-step structured output validation

- Guardrails AI attaches validators to output fields, with on-fail actions (re-ask, fix, raise); a parse
  failure triggers a re-ask; native structured-output modes guarantee syntax, not field semantics, and a
  pass means only that the configured validators passed
  ([Guardrails AI](https://github.com/guardrails-ai/guardrails);
  [Cohere: validating outputs](https://docs.cohere.com/docs/validating-outputs)).

**For us:** the gateway already checks each lane's answer against its JSON schema and repairs once
(`model/gateway.py`); what was missing is that a schema miss was a metric, not a marked step. The verifier
`lane.output_schema` now records it on the step, so the `late_read` SafeError two hops later links back.

### 1.7 Contract tests between services (consumer-driven)

- Pact: the consumer's tests record the requests it makes and the responses it relies on; the provider
  replays them in its own CI ([Pact: how it works](https://docs.pact.io/getting_started/how_pact_works);
  [provider verification](https://docs.pact.io/implementation_guides/python/docs/provider)).
- Schemathesis derives property-based tests from an OpenAPI schema and checks status, content type and body
  conformance ([checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/);
  [schema conformance](https://schemathesis.readthedocs.io/en/stable/guides/schema-conformance/);
  [arXiv 2112.10328](https://arxiv.org/pdf/2112.10328.pdf)); the api already runs it (`test_schemathesis.py`).

**For us:** the TTS wire error is a consumer/provider contract break with a provider we do not control (the
hospital's speech server), so a broker-based Pact flow does not apply. The useful runtime half is a
**field allow-list per wire**, checked on the body as it leaves; the build-time half is the conformance
suites the adapters already have (`tests/adapters/conformance.py`, Schemathesis for our own API).

## 2. Recommendations, ranked for this system

| # | Recommendation | Why first | Cost | Done here |
|---|---|---|---|---|
| 1 | **One step taxonomy + W3C propagation** (booth -> gateway -> api route -> engine stage -> lane -> adapter -> db write); contextvars in process; spans handed back in a response header | Without a shared step id nothing else can name an origin; header hand-back avoids a collector on the pod | ~20 µs a step | yes (`onvizit_obs.steps`) |
| 2 | **Gatekeeper verifiers at stage boundaries**, never blocking, first failure marks the origin, later errors link to it | Turns 5 of the 6 site errors into a named step and check at the moment they happen | a few µs each | yes (`onvizit_obs.verifiers`) |
| 3 | **First-failing-check origin rule**, fallback to the deepest first-surfaced exception | Deterministic; beats after-the-fact LLM attribution by a wide margin (1.4) | none | yes (`onvizit_obs.origin`) |
| 4 | **PHI-free fingerprint grouping** (step + class + check + normalised code) with counts and first/last seen | Stable groups without messages or stack text | none | yes |
| 5 | **Bounded store, failed traces only**, an admin page and a CLI | The on-site session needs `trace explain` without a browser; the panel needs groups | one table | yes (`step_spans`, 0032; Hata kaynağı; `onvizitctl trace explain`) |
| 6 | Per-wire field allow-lists and adapter-vs-settings checks | The two TTS errors | none | yes |
| 7 | Log reachability check (`log.write`) | The silent log is invisible otherwise | µs | yes |
| 8 | OTel export of the same spans to the cloud collector | Only where a collector exists (cloud) | small | not now: the existing `RedactingSpanProcessor` path can carry them later |
| 9 | Consumer-driven contracts with the hospital's services | Needs the provider's cooperation | high | no: keep conformance suites and the runtime allow-lists |
| 10 | Statistical trace RCA (MicroRank-style) | Needs many services and traces | high | no: the per-day group counts are the cheap analogue |

## 3. What was built (this PR)

- `packages/observability/src/onvizit_obs/steps.py`: taxonomy (`STEPS`, families `booth.*`, `lane.*`,
  `call.*`), `traceparent` / `tracestate` (`onvizit=s:<step>`), `step(...)` context manager and decorator,
  `fail_check`, origin claiming and span links, `onvizit-steps` header, closed-token sanitising (no spaces,
  no five digits in a row, at most 96 characters; anything else is `redacted`).
- `verifiers.py`: `openapi.route_known`, `openapi.request_shape`, `gateway.route_known`,
  `wire.fields_allowed` (OpenAI chat/responses, TTS contract/audio_speech/template), `adapter.matches_config`,
  `lane.output_schema`, `extraction.fact_schema`, `extraction.turn_current`, `merge.accounted`,
  `engine.event_accepted`, `projection.severity_binary` (red / non_red only), `tts.audio`, `log.reachable`.
- `origin.py`: `explain` (origin, chain, downstream, waterfall), `text` (the CLI's output), `group`.
- `step_http.py`: ASGI `StepMiddleware` (request span, contract verifiers, `traceresponse`, header hand-back)
  and `StepTransport` (span per outgoing call, headers, wire check, ingest of the answer's spans).
- api: `step_wiring.py` (engine stage per inference path, appointments adapter, `engine.merge` / `db.write`
  per appended event with the merge/accept verifiers, optional steps, projection), `step_spans.py` (table,
  sink, retention 14 days / 200 000 rows, `python -m onvizit_api.step_spans explain`),
  `routes_admin_steps.py`.
- inference: `step_wiring.py` (lane spans, adapter transport, `log.write`), checks in `/tts`, the model
  gateway and the HTTP TTS adapter.
- gateway: a static 404 logs `step_check_failed step=gateway.static check=gateway.route_known trace_id=…`.
- booth: `src/lib/trace.ts` (one trace id per visit, the screen in `tracestate`).
- admin panel: "Hata kaynağı" (`/hata-kaynagi/`).
- `onvizitctl trace explain <trace-id>`.

## 4. Known limits

- A span is recorded only inside a request (or a step opened by code); background loops without a trace are
  not traced, on purpose (noise).
- Only failed traces are written; a slow but correct trace is not kept. Latency stays the job of the
  conversation traces and the endpoint telemetry.
- On `main` today, `/tts` on the pod speaks through the cloud adapter and the inference logger has no INFO
  handler: the new verifiers flag both (`adapter.matches_config`, `log.reachable`) until the on-prem
  adapter fixes land.
