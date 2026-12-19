# Önvizit sim review {{round}} ({{date}}, main {{commit}})

Mode: {{mode}}. Booth: {{booth}}. Identity seed: {{seed}}. This report holds numbers, ids and findings only:
nothing a persona said and no identifier. Transcripts stay in the git-ignored output folder of the round.

## (a) Verdict

{{panel_verdict}}

Automatic part: {{automatic_verdict}}

## (b) Per-persona numbers

{{persona_table}}

## (c) Automatic checks

{{check_table}}

`not_checked` means the log had nothing to read the rule from (for example no row access, or no follow-up
store). It is never counted as a pass.

## (d) Findings

{{finding_count}} finding(s), {{open_count}} open. The same findings, machine-readable:
`docs/review/findings/{{round}}.yaml`; all rounds: `docs/review/findings/LEDGER.md`.

{{findings}}

## (e) What closes a finding

A finding is `fixed` when its regression test is merged and `closed` when the next round has re-tested it.
`scripts/ci/check_findings.py` refuses a closure that does not name a test that exists in the repository.
A finding that needs the owner's sign-off becomes a row of the next signed revision; it is never fixed by
editing signed content.
