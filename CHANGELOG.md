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

### Security
- The inference HTTP client honours `HTTPS_PROXY`/`NO_PROXY` while keeping the egress allow-list.
- Container images drop packages with known HIGH/CRITICAL CVEs.
