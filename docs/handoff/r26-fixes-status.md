# Sim round 26 fixes: status (branch claude/r26-fixes, base origin/main a8d180e)

- N1 done: prompt 2 waits for every due red flag (askable, told-and-unchecked, or behind a T0 gate that could still open it): `SessionEngine._red_flags_due` (engine.py); tests in packages/protocols/tests/test_open_prompts.py (34-week movements, Coumadin head strike, sprain, flank, headache), API test (P8 real story), new P6 invariant `_due_red_flags`.
- N2 done: W4 injury verbs answer only `recent_injury` (understand.py `_injury_said`); tests/test_r26_reader.py.
- N3 done: `follow_answer_facts` (narrative_fill.py) reads a follow prompt's answer for its own covers (severity via severity_verbal/0-10, operations, denials); API `_follow_fill`; prompt-2 answer kept out of the complaint. Tests: test_r26_reader.py, test_open_follow_prompts.py.
- N4 done: a clause with an owned noun + finite verb ("uykularım kaçtı") is never filler (word shapes only, no new word).
- D1 done: Vela check at the first denial that contradicts an earlier "Evet", on red-flag questions too; there the earlier yes stays and the red flag is asked again (decision 105). Red-flag denials contradicting nothing unchanged. premise_check.py; tests updated in test_dialogue_audit.py, test_premise_denial.py.
- Words for sign-off: none (no new word added).
- Gates passed: ruff (check+format), no_placeholders, property index test, gitleaks (origin/main..HEAD), patient-web unit (750), evals/tests (1311), protocols coverage 95.29% (triage/form_map 100%), properties ci profile.
- Gates running when written: API coverage shards (1/6 passed; 2-6 and --combine pending).
- Left: finish API shards 2-6 + `scripts/ci/coverage_gates.sh api --combine` (needs `pg_ctlcluster 16 main start`, ONVIZIT_TEST_PG=postgresql://postgres:onvizit_test@127.0.0.1:5432/postgres); fix any red; no PR (per instruction).
