# Repository layout and ownership

Monorepo. Python via a `uv` workspace (root `pyproject.toml`), TypeScript via a `pnpm` workspace.

| Path | Language | Import name / package | Owns |
|---|---|---|---|
| `packages/protocols` | Python 3.12+ | `onvizit_protocols` | DSL v2 loader, pack compiler, Turkish number expander, triage rules engine, CAF frontier, stop rule, budget |
| `packages/clinical-schemas` | Python | `onvizit_schemas` | Patient-view summary models |
| `packages/observability` | Python | `onvizit_obs` | One OTel setup, PII-redaction span/log processor, `SafeError`, metrics catalogue loader |
| `services/api` | Python (FastAPI) | `onvizit_api` | Sessions, event store + projections, MEDLOG writer, audit chain, consent ledger, signatures, research records, booth/ops REST |
| `services/inference` | Python (FastAPI) | `onvizit_inference` | Lanes: ranker, planner, extraction, summary; model registry; ElevenLabs STT proxy + TTS clip cache |
| `services/metrics` | Python (FastAPI) | `onvizit_metrics` | Server-side Prometheus/Loki/Tempo queries for the ops console |
| `packages/ui` | TS/React | `@onvizit/ui` | Tokens, components, charts (`@onvizit/ui/charts`), Storybook |
| `apps/patient-web` | Next.js 16 | `@onvizit/patient-web` | Booth app (P1–P10) |
| `apps/clinician-web` | Next.js 16 | `@onvizit/clinician-web` | Clinician worklist and one-screen summary |
| `apps/ops-web` | Next.js 16 | `@onvizit/ops-web` | İzleme merkezi (A1–A9) |
| `content/packs` | YAML | — | Department packs, `text_tr`, red scripts |
| `content/clips` | JSON | — | Clip manifest (hash → object key). Audio lives in object storage, not git |
| `content/proposals` | YAML | — | Drafts for clinical review (pack schema), never loaded by the booth; each file starts with "DRAFT, NOT SIGNED OFF" |
| `infra/` | — | — | compose, k8s, keycloak realms, observability config, aws/lambda deploy |
| `scripts/ci` | bash/python | — | CI gates |
| `tests/` per package | — | — | Tests, fixtures (`tests/fixtures/`), doubles. Never importable from `src/` |

Rules every contributor follows:

- Source lives in `src/<import_name>/`. Tests in `<package>/tests/`.
- No `Mock*`, `Fake*`, `Demo*`, `TODO`, `FIXME`, `XXX`, `NotImplementedError`, bare `pass`, lorem, or commented-out code outside `tests/`. The one allowed marker is the literal string `requires clinical sign-off`, only inside `content/packs/**` (see `scripts/ci/no_placeholders.sh`) and in the unloaded drafts under `content/proposals/**` (written there as `"draft, not signed off: requires clinical sign-off"`, never as a `TODO`).
- No PHI/PII (names, protocol numbers, free text answers, transcripts) in logs, spans, metric labels or error reports. Ids only.
- Every metric emitted must be listed in `metrics_catalog.yaml` at the repo root.
- Every service exposes `/healthz`, `/readyz`, `/metrics`, `/version`.
- Turkish copy for patients: B1 level, `siz` form, no diagnosis or treatment language.
- Do not run `git commit`/`git push`; the lead integrates.
