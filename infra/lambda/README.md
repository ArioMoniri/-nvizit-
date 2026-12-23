# Önvizit LLM node on Lambda Cloud

AWS GPU quota is exhausted in every region this account can launch into, so the main LLM runs on
Lambda Cloud on-demand (backup provider approved by the owner). See `docs/adr/0002-models.md`.

**Owner rule: the GPU runs only when needed and never bills while idle.** Lambda instances cannot be
stopped, only terminated, so "off" means terminated. The inference service's GPU controller
(`services/inference/src/onvizit_inference/gpu/`) launches and terminates the node automatically.
The scripts here are for inspection and break-glass. Nothing here launches by itself.

## What runs on the node

`cloud-init.yaml.tmpl` (rendered with a fresh per-launch API key) self-bootstraps the instance; there is
no SSH or exec path into it (an `onvizit-llm` SSH key is registered only because the API requires one;
its private key is discarded).

| Piece | Detail |
|---|---|
| vLLM | `vllm/vllm-openai:v0.35.0@sha256:626d4b15…` (pinned), OpenAI-compatible on `127.0.0.1:8000`, `--enable-prefix-caching`, API key from `VLLM_API_KEY` (equivalent to `--api-key`, kept out of argv) |
| Model | the designated on-prem model, served as `ONVIZIT_LLM_MODEL` (else the neutral `designated-model`); checkpoint per weight format from `ONVIZIT_GPU_CHECKPOINTS` (`int4=<org>/<repo>@<revision>,fp8=…`, never committed), revision pinned; no checkpoint configured = no launch |
| TLS | Caddy `2.11.9-alpine` on :443, public certificate for `<ip-dashed>.sslip.io` via TLS-ALPN-01 (port 80 stays closed) |
| Firewall | dedicated per-region ruleset `onvizit-llm-https`, tcp/443 only. The account's global firewall rules are shared with other teams and are never modified |
| Weights cache | persistent filesystem `onvizit-models` (primary region; `onvizit-models-<region>` elsewhere), HF cache at `/lambda/nfs/<fs>/hf` |
| Tags | every instance is tagged `onvizit=llm` and named `onvizit-llm-<timestamp>`; only that prefix is ever terminated |

| Instance type | Weights | max-model-len | Price (on-demand, read 2026-12-10) |
|---|---|---|---|
| `gpu_1x_a10` (24 GB) — default | 4-bit (`int4`) | 12 288 | **$1.29/h** |
| `gpu_1x_a6000` (48 GB) — opt-in | same 4-bit (`int4`) | 32 768 | $1.09/h |
| `gpu_1x_a100` / `_sxm4` (40 GB) | same 4-bit (`int4`) | 32 768 | $1.99/h |
| `gpu_1x_h100_pcie` (80 GB) | FP8 (`fp8`) | 32 768 | $3.79/h |

Prices change; `python3 lambda_ctl.py types` prints the live list. Preference order is
`ONVIZIT_GPU_INSTANCE_TYPES` (default A10 → A100 → A100 SXM4 → H100), first region with capacity
from `ONVIZIT_GPU_REGIONS` (default `us-east-1,us-west-1,us-west-2,us-south-2,us-west-3`). The A6000
is cheaper per hour than the A10 and fits the full context; add it with
`ONVIZIT_GPU_INSTANCE_TYPES=gpu_1x_a10,gpu_1x_a6000,...` if the owner agrees.

## Lifecycle (automatic)

```
cold ──warm──▶ launching ──instance active──▶ loading ──/v1/models ok──▶ ready
  ▲                                                                        │
  └──────────── draining ◀── idle 20 min / operator / daily cap / load timeout
```

* `POST /internal/gpu/warm` (booth BFF on staff sign-in; services/api on session create and on the
  booth's `POST /api/v1/booth/warm`; ops) is idempotent; launch happens on the next controller tick.
* `GET /internal/gpu/status` also returns `eta_s` (seconds until ready: 0 when ready, a countdown
  while launching/loading from the last observed cold start, `ONVIZIT_GPU_COLD_START_TYPICAL_S`
  (default 510) before the first one, never below 30; null when cold or draining) and `cap_reached`.
  services/api turns it into the booth's `ai` readiness (docs/contracts/api.md) and makes the booth
  wait for `ready` before the interview leaves the opening narrative. Optional pre-warm: `ONVIZIT_GPU_SCHEDULE="mon-fri 08:00-17:30"`
  (Europe/Istanbul), `ONVIZIT_GPU_PREWARM_LEAD_MINUTES=15`, once per day.
* Idle terminate after `ONVIZIT_GPU_IDLE_MINUTES` (default 20) with no LLM call and no active session
  (`POST /internal/gpu/activity {"active_sessions": n}` from services/api). `ONVIZIT_GPU_SCHEDULE_HOLD=true`
  keeps it up inside the schedule window instead.
* Cost guards: one instance at most; `ONVIZIT_GPU_MAX_RUNTIME_HOURS_PER_DAY` (default 11); load
  timeout `ONVIZIT_GPU_LOAD_TIMEOUT_S` (default 1500).
* State is persisted at `ONVIZIT_GPU_STATE_PATH` (mount a volume). On startup the controller lists
  instances named `onvizit-llm*`, keeps the one it tracks and terminates any stray.
* Run **one** inference replica with the controller (`replicas: 1` for the pilot): two controllers
  would each try to own the node.
* While the state is not `ready`, lanes answer immediately in degraded mode (rank → 503 so the api
  uses static order; extract → no facts; summary → deterministic template).

### Cold-start budget (target ≤ 15 min, pre-warm lead 15 min)

| Step | Warm cache (fs has weights) | First launch in a region |
|---|---|---|
| Lambda boot to `active` | 2–5 min | 2–5 min |
| Docker + vLLM image pull (~10 GB) | 2–4 min | 2–4 min |
| Weights: NFS read 17 GB vs HF download | 1–2 min | 3–6 min |
| vLLM init, CUDA graphs | 1–2 min | 1–2 min |
| Caddy certificate | < 1 min | < 1 min |
| **Total** | **≈ 6–12 min** | **≈ 9–17 min** |

`onvizit_inference_gpu_cold_start_seconds` records the real numbers; tune the pre-warm lead from it.

### Cost math (A10 at $1.29/h)

| Pattern | Hours/day | Per clinic day | Per month (22 days) |
|---|---|---|---|
| Held for the whole clinic window 07:45–17:30 | 9.75 | $12.58 | $277 |
| On demand, ~4 h of sessions + 20 min idle tails | ≈ 5 | ≈ $6.50 | ≈ $143 |
| Hard daily cap (11 h) | 11 | $14.19 max | $312 max |
| Persistent filesystem (~20 GB weights) | — | — | ≈ $4 |

The controller exports `onvizit_inference_gpu_seconds_total` and `onvizit_inference_gpu_cost_usd_today`.

## Manual commands

```bash
export LAMBDA_API_KEY=...                              # never commit it
python3 lambda_ctl.py types                            # live prices and capacity
python3 lambda_ctl.py list                             # our instances only
python3 lambda_ctl.py user-data --type gpu_1x_a10      # rendered cloud-init (key redacted)
python3 lambda_ctl.py launch --type gpu_1x_a10 --region us-east-1 --yes   # break-glass launch
LLM_HOST=<ip-dashed>.sslip.io VLLM_API_KEY=... ./healthcheck.sh           # models, guided choice, auth
./teardown.sh                                          # terminate every onvizit-llm* instance
```

Teardown command (same as the script): `python3 lambda_ctl.py terminate --all-ours --yes`. The
weights filesystem is kept; delete `onvizit-models*` in the Lambda console only when decommissioning.

## Data protection

Patient text leaves Türkiye. KVKK and TİTCK approved the cross-border transfer for anonymised
text. The inference service only calls an LLM when the session carries consent scope
`ai_processing_cross_border`, and the strict anonymiser removes names, protocol numbers, TC kimlik
numbers, other long numbers, phone numbers, e-mail addresses, street addresses and dates of birth /
full dates before any text is sent. No raw text is logged on either side (vLLM request logging is
off by default in this version; Caddy access logs are discarded).
