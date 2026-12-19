# Repository layout and ownership

Monorepo. Python via a `uv` workspace (root `pyproject.toml`), TypeScript via a `pnpm` workspace.

| Path | Language | Import name / package | Owns |
|---|---|---|---|
| `packages/protocols` | Python 3.12+ | `onvizit_protocols` | DSL v2 loader, pack compiler, Turkish number expander, triage rules engine, CAF frontier, stop rule, budget |
| `packages/clinical-schemas` | Python | `onvizit_schemas` | Patient-view summary models |
| `packages/observability` | Python | `onvizit_obs` | One OTel setup, PII-redaction span/log processor, `SafeError`, metrics catalogue loader |
| `packages/ctl` | Python | `onvizit_ctl` | `onvizitctl`, the pod's command-line tool: renders the bootstrap file, supervises the processes, reports health (on-prem rebuild) |
| `services/api` | Python (FastAPI) | `onvizit_api` | Sessions, event store + projections, MEDLOG writer, audit chain, consent ledger, signatures, research records, booth/ops REST |
| `services/inference` | Python (FastAPI) | `onvizit_inference` | Lanes: ranker, planner, extraction, summary; model registry; ElevenLabs STT proxy + TTS clip cache |
| `services/metrics` | Python (FastAPI) | `onvizit_metrics` | Server-side Prometheus/Loki/Tempo queries for the ops console |
| `services/gateway` | Python | `onvizit_gateway` | Pod gateway: serves a panel's static export, sets the security headers, proxies to the API on loopback (on-prem rebuild) |
| `tools/devtools` | Python | `onvizit_devtools` | Developer stand-in servers, synthetic identities and adapter contract kits. Never part of the pod bundle |
| `packages/ui` | TS/React | `@onvizit/ui` | Tokens, components, charts (`@onvizit/ui/charts`), Storybook |
| `apps/patient-web` | Next.js 16 | `@onvizit/patient-web` | Booth app (P1–P10) |
| `apps/ops-web` | Next.js 16 | `@onvizit/ops-web` | İzleme merkezi (A1–A9) |
| `content/packs` | YAML | — | Department packs, `text_tr`, red scripts |
| `content/clips` | JSON | — | Clip manifest (hash → object key). Audio lives in object storage, not git |
| `knowledge/` | data | — | Code tables read by the pod (on-prem rebuild) |
| `config/` | TOML, systemd | — | Example bootstrap file and service units for the pod (on-prem rebuild) |
| `infra/` | — | — | compose, k8s, keycloak realms, observability config, aws/lambda deploy |
| `scripts/ci` | bash/python | — | CI gates |
| `tests/` per package | — | — | Tests, fixtures (`tests/fixtures/`), doubles. Never importable from `src/` |
| `tests/sim` | Python | — | Simulator: synthetic personas drive the booth; automatic checks read the logs |

Rules every contributor follows:

- Source lives in `src/<import_name>/`. Tests in `<package>/tests/`.
- No `Mock*`, `Fake*`, `Demo*`, `TODO`, `FIXME`, `XXX`, `NotImplementedError`, bare `pass`, lorem, or commented-out code outside `tests/`. The one allowed marker is the literal string `requires clinical sign-off`, only inside `content/packs/**` (see `scripts/ci/no_placeholders.sh`).
- No PHI/PII (names, protocol numbers, free text answers, transcripts) in logs, spans, metric labels or error reports. Ids only.
- Every metric emitted must be listed in `metrics_catalog.yaml` at the repo root.
- Every service exposes `/healthz`, `/readyz`, `/metrics`, `/version`.
- Turkish copy for patients: B1 level, `siz` form, no diagnosis or treatment language.
