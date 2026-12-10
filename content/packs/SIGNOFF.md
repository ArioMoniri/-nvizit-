# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | `ArioMoniri` (clinician, clinical owner) |
| Date | 2026-12-10 (revision 2, same day) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Pending re-signoff (revision 3).** The patient-facing Turkish wording was rewritten to sound like a
kind triage nurse; ids, option codes, rules and numbers are unchanged. The old→new wording is in
[docs/review/pack-wording-2026-12.md](../../docs/review/pack-wording-2026-12.md). The shipped packs
carry the *pending* hashes below, which nobody has signed yet. Production refuses to start while any
shipped pack hash is not in the signed table; staging and dev start and log a warning.

## Signed pack hashes

Hashes of the last signed wording (`PackRegistry.pack_hash`, includes the `common` core):

| Pack | SHA-256 |
| --- | --- |
| `dahiliye` | `dfbe01b9ba90ffc7372b38444f71b85b3ce1cd55e29e6ce61202896d1433881f` |
| `genel` | `b7b82623a537c8fc459dd92ef3b11676c29930c18d229988508d908dbecc5b13` |
| `gogus_hastaliklari` | `f149ef8ac6ddff6e445ff1f6198ebf0c9ba615af6d36b0eaa9d07a3e7d57f7ab` |
| `kardiyoloji` | `ff5101c38edeeab23e0273b25a760e42f3952e949fbfab4d5a6f4dd28d7f928b` |
| `noroloji` | `b58a0d9c2bb3a93b917106110b47b5ad12982c816dcce3ceb4d5f6ce9a88b4e2` |
| `ortopedi` | `74a8e0347799e4afa5e122bc813712c41fab8e306b06fbb514dd5826ad5f531a` |

## Pending re-signoff

| Pack | SHA-256 | Status |
| --- | --- | --- |
| `dahiliye` | `acc29250544c455222e87cbe3442747ac0e2033ceb06d80e8d0c2c83d20498fe` | pending |
| `genel` | `6c3276c204f513020a0c6187389ff727e7e7f9950e9a415b0947a674c964ec76` | pending |
| `gogus_hastaliklari` | `5d6bc793de58995e051b16373967b2303002179830927d89b4632362b1c5e6e7` | pending |
| `kardiyoloji` | `16da7f7af2997f2f7c7632cd9719a1fe3d2d0d8052c6cca514948ec88b0d6954` | pending |
| `noroloji` | `ab84ed9315d880d3ac3c82c856e03e3da1e467b7fd09db9afde6b7c84972cdf0` | pending |
| `ortopedi` | `662b0450dabdd5ea73370921649d0edb295adb831e075a7be59025da4629882b` | pending |

A pack whose hash is not in the signed table has not been signed. Changing wording, a rule or a number
means: edit, list the new hash under *Pending re-signoff*, get a new sign-off, then move the hash to
the signed table and add a revision row in the same PR. Never add a signature on someone's behalf.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
| 1 | Initial sign-off of all packs | `ArioMoniri`, 2026-12-10 |
| 2 | GREEN/YELLOW triage texts: removed "Yanıtlarınız doktorunuza iletilecek." (summaries are no longer sent to doctors); no rule or number changed | `ArioMoniri`, 2026-12-10, owner decision that summaries are not sent anywhere |
| 3 | Patient wording rewritten in warm, spoken Turkish (see docs/review/pack-wording-2026-12.md); no rule, id, option code or number changed | **pending, not signed** |
