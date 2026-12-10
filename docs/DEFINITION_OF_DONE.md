# Definition of done

## For any change (one issue → one PR)

- A failing test was written first and is linked in the PR ("red" evidence), then the passing run ("green").
- CI is green: placeholders gate, import boundary, egress allow-list, gitleaks, Semgrep, Trivy, metrics catalogue, coverage floors, axe.
- Coverage did not go down. Floors: api ≥ 85 %, protocols ≥ 95 %, triage rules 100 % branch.
- No skipped or xfail tests.
- Every new metric is in `metrics_catalog.yaml`; every new monitor maps to an SLO in `docs/slo/`.
- No PHI or PII reaches logs, traces, metrics or error reports.
- Patient copy is B1 Turkish, `siz` form, one question per screen, no diagnosis or treatment language.
- CHANGELOG.md has an entry under "Unreleased".

## For the MVP

- [ ] A patient completes an intake by typing and by voice on a mid-range kiosk. Median ≤ 7 min typed, measured on real hospital volunteers under the pilot protocol. No synthetic demo run counts.
- [ ] P1–P15, the safety goldens with near-miss controls, and replay equality are green.
- [ ] The ops console at `ops.` shows only live data and works only through the `ops` realm with WebAuthn. Every monitor maps to a declared SLO.
- [ ] No placeholder, mock or demo artefact exists outside `tests/`, and the CI gate proves it.
- [ ] Every cap, weight and threshold in the content packs carries a physician signature.
- [ ] Hospital approval for where the LLM runs (see issue "Data residency").
