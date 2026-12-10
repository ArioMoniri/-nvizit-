# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow SemVer once the first pilot build is tagged.

## [Unreleased]

### Added
- Monorepo scaffold, shared API/UI/safety contracts, and the no-placeholders CI gate.
- Protocol engine: pack DSL and compiler, deterministic triage, question frontier with an 800 ms ranker
  deadline and static fallback, event replay, hash chain, patient summary and clinician note.
- Department packs: common core, kardiyoloji, dahiliye, nöroloji, göğüs hastalıkları, ortopedi, genel.
- Clinical schemas: pre-visit note, patient summary with document hash, FHIR R4 bundle export.
- API: booth sessions, per-scope consent with text hashes, anonymised AI lanes, read-back recording,
  patient and server signatures, hash-chained audit, MEDLOG, ops routes with four-eyes approval.
- Inference: ranker and extraction lanes on vLLM, ElevenLabs STT/TTS, on-demand Lambda GPU with idle
  shutdown, egress allow-list, clip cache.
- 159 pre-rendered Turkish clips, cached in object storage and recorded in `content/clips/manifest.json`.
- Booth UI (P1–P10) and ops console (A1–A9) on a shared design system.
- Keycloak realms for booth, staff and ops; WebAuthn required for ops.
- Observability: OTel to Prometheus, Loki and Tempo; GlitchTip; SLO rules generated from `docs/slo`.
- CI: lint, type checks, coverage gates, property tests, e2e with axe, gitleaks, semgrep, trivy,
  egress and metrics catalogue checks.
- Prod compose profile: on-box S3 (SeaweedFS 4.57, SSE-S3, per-identity credentials) for recordings.
- Ops realm: `ops_break_glass`, and `his_integration` with service account `onvizit-his` (ships disabled:
  no HIS integration in this deployment).
- Clinical sign-off of all shipped packs (2026-12-10), recorded per value and in `content/packs/SIGNOFF.md`
  with the signed pack hashes; CI now fails on any unsigned value.
- Extraction evals: 10 negative cases (other person, hypothetical, questions, admin talk); evals run in CI.

### Fixed
- Single-box pod never served the booth: the API refused filesystem storage in staging and crash-looped.
  The prod profile now uses on-box S3; the pod's status check catches this class of failure.
- Inference image creates its GPU state directory (crash once a Lambda key was set).
- Inference no longer crashes at startup when the Lambda API is unreachable; the GPU loop retries the
  reconcile and launches nothing until stray instances are known.
- GlitchTip worker: v5 removed `run-worker.sh`; it now runs `run-celery-with-beat.sh`.
- Pod bootstrap: the template's 100 GB volume was never mounted, so builds hit ENOSPC on the 8 GB root.
  It is now formatted once and bound under `/var/lib/docker` and `/var/lib/containerd`.
- Pod bootstrap: Docker Hub pulls go through `mirror.gcr.io` (anonymous rate limit), with retries; the
  failure tag names the service that did not become healthy.

### Security
- The inference HTTP client honours `HTTPS_PROXY`/`NO_PROXY` while keeping the egress allow-list.
- Container images drop packages with known HIGH/CRITICAL CVEs.

### Fixed
- A red-flag question could become unanswerable after finish-early or the time cap (P6/P8).
- Booth BFF now relays the API booth cookie; clips and TTS go to the inference service.
- RED takeovers record `red_acknowledged` with the staff identity and the actual RED rule.
- Four-eyes approval from the ops console; GPU warm/stop from ops and the booth.
- Anonymisation catches names typed without Turkish letters, with word boundaries.
- FHIR coded answers follow the signed summary; break-glass export needs WebAuthn.
- Signing requires every summary section approved; fact and summary edits accept typed values.
- tr-TR number entry ("1.000" is one thousand), invalid entries block "Devam", min/max enforced.
- Booth idle handling: 90 s prompt with an explicit new-patient reset; staff screen locks after 2 min.
- Ops console: honest safety status, grouped deltas, chart label collisions, GPU stop confirmation.

### Changed
- Internal service calls use one token per caller; the role comes from the token.
- Booth text is at least 18 px, with a "Yazıyı büyüt" option; primary actions stay on screen.
