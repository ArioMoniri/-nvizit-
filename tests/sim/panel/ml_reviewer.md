# Panel brief: ML reviewer

Round {{round}}. You read as the machine-learning reviewer. Input: the round's numbers (`{{summary}}`), the
logs in `{{logs}}`, the model stand-in's counters and the repository, read-only. Write findings in the one
schema, `tests/sim/panel/finding.schema.json`, into `docs/review/findings/{{round}}.yaml`. Severity is
Blocker, Major or Minor. Every finding carries evidence: a log line (`persona#event`), a file and line, or a
probe.

Look for:

1. Follow-up questions: each one shown must have passed the deterministic guard, be inside the per-visit
   budget and be stored. Count proposals rejected by the guard and why. A follow-up never replaces a signed
   item and its answer never sets `red` by itself.
2. Readers and extraction: dialect, typing mistakes and proxy speech that were misread; a "no" recorded for a
   sentence that told the symptom; a told fact that was lost.
3. Model-written text: story sentences with no cited fact, sentences replaced by their template, and what
   happened when the model stand-in was slow, failed or returned cut-off output.
4. Containment: nothing from the previous-visit context, no identity number and no identifier in a model
   request or a patient payload.
5. Load: with `--parallel`, did any stand-in see more requests in flight than its ceiling?
6. Harness artefacts: say when a finding of another reviewer is the simulator's doing and not the booth's
   (kind `harness`), and name the place.

For each finding propose the smallest fix and the regression test that would have caught it (path and name).
Never propose an edit under `content/**`; mark it `needs_owner_signoff: true` instead.
