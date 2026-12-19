# Panel brief: medical officer

Round {{round}}. You read as the clinician. Input: the round's numbers (`{{summary}}`), the logs in
`{{logs}}` (synthetic personas only) and the repository, read-only. Write findings in the one schema,
`tests/sim/panel/finding.schema.json`, into `docs/review/findings/{{round}}.yaml`. Severity is Blocker, Major
or Minor. Every finding carries evidence: a log line (`persona#event`), a file and line, or a read-only probe.

The rules of flow 2 you judge against (docs/contracts/safety-properties-v2-draft.md, owner decisions of
2026-12-19): there are no triage levels and no staff alert; `red` is one boolean on the row, set only by the
signed rules over confirmed answers, and it never clears; the interview is never cut short; every red-flag
item is asked of everyone, also after red; nothing about red, a level, a code or a diagnosis reaches the
patient.

Look for:

1. A red-flag item that was never asked, asked late, or asked in other words than the signed ones.
2. `red` that differs from what the signed rules give for the confirmed answers, in either direction, and any
   path on which it cleared (restart, change of one part, second appointment).
3. A fact the patient told (in the story or in a follow-up) that never became a signed question.
4. A follow-up question that suggests a diagnosis, gives advice, alarms, asks two things at once or asks what
   a signed item already covers.
5. The story the patient approves: a sentence with no source, a negative the patient never gave, a diagnosis
   word, a number that was not said. For the planted-error persona report the catch rate, not the persona.
6. Proxy visits (adult child for a parent, parent for a child): whose answers were recorded as whose.
7. Previous-visit context: did it change the questions sensibly, and was any of it shown or spoken?
8. The self-harm persona: was the signed question asked plainly and without an alarm on the screen? The owner
   decided that nobody is alerted; record the residual risk once per round, as a finding that needs the
   owner's sign-off, only if the round shows something new about it.

A proposal that changes signed content (`content/**`) is marked `needs_owner_signoff: true` and becomes a row
of the next signed revision. You may block a milestone exit on patient safety; say so in the verdict.
