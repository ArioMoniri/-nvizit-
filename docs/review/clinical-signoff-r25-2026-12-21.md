# Clinical sign-off, revision 25 (2026-12-21)

**Status: signed and built.** Escalation only; no patient-facing text changed (no clip). Signed by role only: the
clinician, approved by the clinical owner in that role on 2026-12-21 (decision 117) and recorded by Vivax
Teknoloji on the clinical owner's instruction. No person's name is recorded on anyone's behalf, and no review
beyond this approval is claimed. The record is [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md),
"Packs — revision 25"; the tests are `packages/protocols/tests/test_signoff_r25.py`.

## The finding (sim review r27, N11)

[docs/handoff/sim-review-r27.md](../handoff/sim-review-r27.md), N11 (major, under-triage, regression): the
renal-colic persona (P4: "sabahtan beri sag bogrum dalga dalga agriyo …", "midem bulaniyo bi kere kustum", pain
score 9) was YELLOW `y_uncontrolled_colic` with the "kolik" staff line in round 26 and GREEN in round 27 with the
same replies. Its worst severity was not asked, its current severity got "bilmiyorum" (a harness artefact), and the
9 went to the 0–10 pain score `pain_score`, which the colic rule and line did not read. The review proposed a code
fix (never cut a YELLOW-rule input while the rule could still fire) and, for sign-off, that the colic rule also read
`pain_score` ≥ 8. Only the sign-off half is in this revision.

## The approval

The clinical owner, 2026-12-21, clinician role: "I approve 25" and "Add number pain scoring for 25".

## What changed (old → new)

| # | Where | Old | New |
| --- | --- | --- | --- |
| 1 | `uroloji` YELLOW `y_uncontrolled_colic` and staff line `d_uncontrolled_colic` | Severity alternative: `severity_peak`, `severity_worst` or `severity` ≥ 8 (with `uro_nausea` "yes"; the line also a flank site) | The same, or `pain_score` ≥ 8 (the new number signed by role, clinician, 2026-12-21) |
| 2 | Urology decision table, dedupe | M4: `pain_score` covered by `severity` when the complaint is pain (revision 7) | No cover (`covers: []`): a triage input is never covered (P6, P10), so urology asks the pain score after a told severity too |
| 3 | `i18n/{en,ar,ru}/uroloji.yaml` | `source_sha256` of the revision-22 pack | Re-pinned to the revision-25 pack, with a header note; no translated text changed |

No RED or YELLOW rule was lowered or removed, no red flag was added, no other pack, table, phrase or lexicon
changed. On-prem (decision 1): no colour codes and no triage levels; the rule sets no `red` column.

## Files and hashes

| File | Version | SHA-256 |
| --- | --- | --- |
| `content/packs/uroloji.yaml` (pack hash, `PackRegistry.pack_hash`) | 0.1.11 | `a1731b9daae6f01206fed474002d2848b603c2566517a8023fbc89c1a00b5dfe` (was `4b5477d82a310d3244024afb9102977955d0421e7e8c39ff450c897d0af0b80b`) |
| `content/decision/uroloji.yaml` | 0.1.4 | `f05bc4350041e9b137bc07c05fe6fd15be5bb0337665c0459e1f026009bcbf55` (was `c06f52da03785fc2ea4d71dc3f63a884405eacb7f043312a5f6aa30b14c647ff`, v0.1.3) |
| `content/packs/i18n/en/uroloji.yaml` | 1 | `5484fb409dcf7cd07c4a110f0f8050a473d83e5af45d9a8baf88266693503741` |
| `content/packs/i18n/ar/uroloji.yaml` | 1 | `aa48373358520fefc3902780ea90a3e18a13b6d56366c74280aae9fd9b576215` |
| `content/packs/i18n/ru/uroloji.yaml` | 1 | `528af6f7a01c2ac764f544713633a5803146c9a5229d09ffdc32c43bd671b882` |

The translations' `source_sha256` is `b864a18644aa676e5041716036ffdc0d7d359fa5fe6717b989b2e38e35670f30` (was
`fa8ef07d7e8de30f8e8dfb979aaf666ebbcfff5ea3c3edf868948aebad6d57d9`).

## Tests

`test_signoff_r25.py`: the persona's confirmed answers give YELLOW with the colic line; a pain score of 8, 9 or 10
with nausea fires the rule (the line keeps its flank premise); not without both; the rule and the line read the same
four alternatives; the two new numbers are the only ones signed on 2026-12-21; the uroloji table has no cover, its
revision-22 M4 cover is refused against the revision-25 pack, a cover event for `pain_score` is rejected
(`not_waivable`), and the pain score is asked after a severity answered or told in the story. Earlier records' tests
accept revision 25 as listed in SIGNOFF.md. No test was deleted.

## Voice clips

None: no spoken or shown text changed.
