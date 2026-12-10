# Clinical sign-off: interview limits

| Field | Value |
| --- | --- |
| Scope | The numbers in `narrative.yaml`: the maximum number of narrative turns and the narrative time limit |
| Hash | `NarrativePolicy.hash`: SHA-256 of the numbers only (`{"max_turns":…,"time_cap_s":…}`), so adding a sign-off record keeps the hash |
| Record | Every value carries `signoff: {by, role, at}` once signed |

## Status

**Pending.** The values were proposed by engineering on 2026-12-10 for the narrative-first interview
(see docs/review/question-quality-2026-12.md). Until they are signed, production keeps the single-turn
narrative (the signed behaviour); dev and staging use the proposed values and log a warning.

## Signed policy hashes

| Policy | SHA-256 |
| --- | --- |

## Pending sign-off

| Policy | SHA-256 | Status |
| --- | --- | --- |
| `narrative` | `0597a91b21ce50ea706a47911b7ff186ba237c54051938694a15e351e41b6fa7` | pending: `max_turns` 4, `time_cap_s` 180 |

Signing means: the clinical owner replaces each `signoff` marker in `narrative.yaml` with
`{by, role, at}`, the hash moves to the signed table, and a revision row is added below, in the same PR.
Never add a signature on someone's behalf.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
