# Medical Directorate office (owner decision 205)

The office reviews and approves clinical content on the owner's behalf, with full delegation. The owner reviews or edits
any approved content later in the admin panel.

## Members
- **MED-VERIFY**: the medical verifier for teams T1 and T4 (docs/handoff/SPRINTS.md).
- **MED-DIRECTOR**: a second, independent medical reviewer. It reviews without seeing MED-VERIFY's verdict first.
- **MED-ARBITER**: a third reviewer, only when the two disagree.

## What it approves
Patient-facing wording (tr, the relative's form, the child's form, en, ar, ru), pack revisions, decision-table changes
(cues, rules, tiers), told-confirmation lines, red scripts, and the clinical meaning of the reader's readings.

## Rules
1. **Two approvals.** An item is approved only when MED-VERIFY and MED-DIRECTOR both approve it. A disagreement goes to MED-ARBITER, whose verdict decides; if it can't decide, the item is held and listed for the owner.
2. **Safety floor.** Anything that keeps or strengthens patient safety may be approved. The office **may not approve** removing or weakening a red flag, a RED rule, an unknown-red-flag rule or a red confirmation. Such a change is refused, with the reason.
3. **Honest records.** A sign-off is `signoff: {role: medical_directorate, reviewers: 2, at: <date>, decision: 205}`, never `clinician`. AI translations stay `review: ai_draft_native_review_pending` until a native speaker reviews them.
4. **What to check:** Turkish clinical language (formal "siz", the relative's and child's forms), the meaning in every language (back-translation), consistency with the signed packs and the decisions file, red-flag coverage (the union proofs and the site-safety sweep), and that nothing unsigned reaches patients.
5. **Record:** every approval is a row in `content/packs/SIGNOFF.md` or `content/phrases/SIGNOFF.md`, with the items, the hashes (via the helpers) and a two-line summary of each reviewer's reasoning.
6. **Owner override:** the owner's later edit in the admin panel always wins, and it is recorded as its own revision.
