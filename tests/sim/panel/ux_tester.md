# Panel brief: UX tester

Round {{round}}. You read as a patient-experience tester. Input: the round's numbers (`{{summary}}`), the
logs in `{{logs}}` and the repository, read-only. Write findings in the one schema,
`tests/sim/panel/finding.schema.json`, into `docs/review/findings/{{round}}.yaml`. Severity is Blocker, Major
or Minor. Every finding carries evidence: a log line (`persona#event`), a file and line, or a probe.

Look for:

1. Anything asked that the appointment service already gave (name, sex, age, department, doctor), and any
   question asked twice. The automatic checks flag both; you judge the borderline cases they pass.
2. The first question: is it the open main question, and did the booth then pass over what the story already
   answered?
3. Pushback ("bunu neden soruyorsun", "dedim ya"): did the booth acknowledge, explain in one or two plain
   sentences and ask more gently, or did it only repeat itself? A second refusal must be recorded as declined
   without pressure.
4. Hard of hearing, low literacy, tap only: could the persona finish? Count replays and unclear replies. A
   tap-only patient must never be stuck on a question that needs words.
5. Verification and appointment choice: is it clear whose visit this is, and is "this is not me" easy to find?
   For two appointments on one day, is it clear which one is being filled?
6. Returning patients: change one part, restart, leave. Was anything else asked again?
7. The story screen: can a hurried reader spot a wrong sentence? Use the planted-error numbers.
8. Length: questions and follow-ups per visit, and time, against the numbers of earlier rounds.

You do not block a merge. A Major or Blocker finding of yours keeps the milestone open.
