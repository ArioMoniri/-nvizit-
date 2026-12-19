# Definition of done

The rebuild for the offline pod is planned in [`roadmap/onprem-rebuild.md`](roadmap/onprem-rebuild.md). The
section "For any change" below holds for every pull request, old or new. The section "For a rebuild change" adds
to it. The section "For the MVP" describes the cloud pilot and is superseded by "For the rebuild" where marked.

## For any change (one issue → one PR)

- A failing test was written first and is linked in the PR ("red" evidence), then the passing run ("green").
- CI is green: placeholders gate, import boundary, egress allow-list, gitleaks, Semgrep, Trivy, metrics catalogue, coverage floors, axe.
- Coverage did not go down. Floors: api ≥ 85 %, protocols ≥ 95 %, triage rules 100 % branch.
- No skipped or xfail tests.
- Every new metric is in `metrics_catalog.yaml`; every new monitor maps to an SLO in `docs/slo/`.
- No PHI or PII reaches logs, traces, metrics or error reports.
- Patient copy is B1 Turkish, `siz` form, one question per screen, no diagnosis or treatment language.
- CHANGELOG.md has an entry under "Unreleased".

## For a rebuild change (issues RB-01 to RB-42)

In addition to the list above:

1. The failing test was seen to fail before the change. No existing test is weakened, skipped or deleted; when an
   owner decision conflicts with one, the test keeps running on flow 1 and flow 2 gets a new one.
2. Old event logs still replay to the same state (flow 1 unchanged).
3. `triage.py`, `form_map.py`, the grounding module, the follow-up guard and the output validators stay at 100%
   branch coverage.
4. The PHI canary is clean. A TC number, a name or health data appears only in the named columns of the pre-visit
   row, its revisions and the lookup ticket; never in a log, metric, trace, error report, event, URL path, file
   name, usage row, audit detail or test output. Tests use synthetic identities generated at test time.
5. No patient-facing schema has a key matching icd, diagnos, differential, red, severity or triage; no patient
   screen shows a code, the doctor note or a document id.
6. Every spoken question is either signed pack text or a model-phrased follow-up that passed the guard, is inside
   its budget and is stored in the event log. Red-flag items, RED-rule inputs and required items are always asked
   in their signed wording.
7. `red` is set only by the signed rules, in the same transaction as the answer, and never clears. Nothing calls
   staff and nothing tells the patient.
8. Nothing under `content/**` (packs, decision tables, lexicons, phrases) changes without an owner-approved,
   role-signed revision.
9. The raw examination-form extract, real names, the pod's addresses, hospital host names, secrets and model
   identifiers are absent from the diff. Endpoint examples use a loopback address.
10. Every new value that can change after the move is a key in the settings registry with bounds and a control in
    the admin panel; a secret is write-only.
11. No new Next.js server route; the static export still builds.
12. Stub classes live under `tests/` or in the devtools wheel only.
13. Migrations are additive and linear (0008, then 0009).
14. The contracts document matches the code; CHANGELOG updated.
15. Watchdog review passed; medical-officer review recorded for anything touching red, model-written text,
    follow-up questions, code suggestions or signed content (`roadmap/team-charter.md`).
16. From M1 on: the offline bundle job is green. From M2 on: the simulator's scripted round is green.
17. No paid generation or other spend without the owner's written approval of a quote.

## For the rebuild (milestone and pod acceptance)

- [ ] Every issue of the milestone meets the list above.
- [ ] One simulator round with the live model has no open Blocker or Major finding.
- [ ] The properties of `contracts/safety-properties-v2-draft.md` that the milestone touches have green tests, and
      the P1–P15 tests are still green on flow 1.
- [ ] On the pod: `onvizitctl selfcheck all` passes; each model lane is on only if its eval is above its floor;
      the installer printed two working links and the admin panel shows the same two.
- [ ] A visit runs from TC entry to "işaretlendi" by voice, by tap and by typing, and the row holds valid JSON,
      the HTML page, the story, `red` and the time of writing.
- [ ] The owner's service read that row with SQL and wrote a previous-visit context that changed the next visit.
- [ ] The owner accepted the milestone. Before real patients: the owner's written acceptance of the six rule
      changes in section 2 of the rebuild document, and a physician-role signature on the new signed content.

## For the MVP

- [ ] A patient completes an intake by typing and by voice on a mid-range kiosk. Median ≤ 7 min typed, measured on real hospital volunteers under the pilot protocol. No synthetic demo run counts.
- [ ] P1–P15, the safety goldens with near-miss controls, and replay equality are green. (Still required, on flow 1.)
- [ ] The ops console at `ops.` shows only live data and works only through the `ops` realm with WebAuthn. Every monitor maps to a declared SLO. *Superseded on the pod: the admin panel is reached by IP and port with a local login.*
- [ ] No placeholder, mock or demo artefact exists outside `tests/`, and the CI gate proves it.
- [ ] Every cap, weight and threshold in the content packs carries a physician signature.
- [ ] Hospital approval for where the LLM runs (see issue "Data residency"). *Superseded on the pod: the model runs on the pod itself.*
