# Clinical sign-off: interview limits

| Field | Value |
| --- | --- |
| Signed by | Revision 1: `Vivax Teknoloji` (organisation), on the clinical owner's instruction |
| Date | 2026-12-10 (revision 1) |
| Scope | The numbers in `narrative.yaml`: the maximum number of narrative turns and the narrative time limit |
| Hash | `NarrativePolicy.hash`: SHA-256 of the numbers only (`{"max_turns":…,"time_cap_s":…}`), so adding a sign-off record keeps the hash |
| Record | Every value carries `signoff: {by, role, at}` once signed |

## Status

**Signed (revision 1).** The narrative limits proposed by engineering on 2026-12-10 for the
narrative-first interview (see docs/review/question-quality-2026-12.md), 4 turns and 180 s, were signed
off by `Vivax Teknoloji` on 2026-12-10 on the instruction of the clinical owner (`ArioMoniri`). Every
environment, production included, runs the multi-turn narrative with these limits.

## Signed policy hashes

| Policy | SHA-256 |
| --- | --- |
| `narrative` | `0597a91b21ce50ea706a47911b7ff186ba237c54051938694a15e351e41b6fa7` |

## Pending sign-off

None.

Changing a number means: edit `narrative.yaml` with the unsigned marker, list the new hash here as
pending, get a new sign-off (the clinical owner replaces each `signoff` marker with `{by, role, at}`),
then move the hash to the signed table and add a revision row below, in the same PR. Until then
production keeps the single-turn narrative; dev and staging use the proposed values and log a warning.
Never add a signature on someone's behalf.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
| 1 | Narrative limits for the narrative-first interview: `max_turns` 4, `time_cap_s` 180 | `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction |
