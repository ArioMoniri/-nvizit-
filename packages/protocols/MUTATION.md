# Mutation testing

Tool: mutmut 3.10.0, configured in `pyproject.toml` (`[tool.mutmut]`), mutating
`src/onvizit_protocols/triage.py` and `src/onvizit_protocols/frontier.py` against the full test
suite (unit tests and the P1–P15 property suite).

Command used (property-machine budget lowered to keep the run short; CI uses the default 40):

```bash
cd packages/protocols
ONVIZIT_PROPERTY_EXAMPLES=8 .venv/bin/mutmut run --max-children 4
.venv/bin/mutmut results --all true
```

## Result (2026-12-10)

| Module | Mutants | Killed | Survived | Score |
|---|---|---|---|---|
| `triage.py` | 121 | 120 | 1 | 99.2 % |
| `frontier.py` | 209 | 205 | 4 | 98.1 % |
| **Total** | **330** | **325** | **5** | **98.5 %** |

No timeouts, no suspicious results.

History of the same run: the first pass killed 305/330 (92.4 %). The survivors showed missing
boundary tests (time cap, fatigue cap and T2 coverage target are exclusive), an untested empty
coverage category, a weak assertion on the required set, and no check that the ranker deadline
thread is a daemon. Tests were added for each; the second pass killed 318, the third 325.

## Remaining survivors (judged equivalent)

| Mutant | Change | Why equivalent |
|---|---|---|
| `frontier.x_static_order__mutmut_5` | non-red-flag sort key `1` → `2` | Only the relative order `0 < 1` matters; `0 < 2` sorts identically. |
| `frontier.x_rank_with_deadline__mutmut_15` | `deadline_ms / 1000` → `/ 1001` | Shortens the deadline by 0.1 %; not observable without timing flakiness. |
| `frontier.x_arank_with_deadline__mutmut_7` | same for the async helper | Same as above. |
| `frontier.x_rank_with_deadline__mutmut_17` | `alive or not result` → `alive and not result` | Differs only if the thread stored a result but has not exited at the join deadline, a scheduler race; the worker always stores exactly one result. |
| `triage.x_sanitize_review_code__mutmut_4` | default `""` → `None` | Both end in `"unspecified"`. |
