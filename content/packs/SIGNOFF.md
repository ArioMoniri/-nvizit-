# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | `ArioMoniri` (clinician, clinical owner) |
| Date | 2026-12-10 (revision 2, same day) |
| Scope | All shipped packs: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

Signed pack hashes (`PackRegistry.pack_hash`, includes the `common` core):

| Pack | SHA-256 |
| --- | --- |
| `dahiliye` | `dfbe01b9ba90ffc7372b38444f71b85b3ce1cd55e29e6ce61202896d1433881f` |
| `genel` | `b7b82623a537c8fc459dd92ef3b11676c29930c18d229988508d908dbecc5b13` |
| `gogus_hastaliklari` | `f149ef8ac6ddff6e445ff1f6198ebf0c9ba615af6d36b0eaa9d07a3e7d57f7ab` |
| `kardiyoloji` | `ff5101c38edeeab23e0273b25a760e42f3952e949fbfab4d5a6f4dd28d7f928b` |
| `noroloji` | `b58a0d9c2bb3a93b917106110b47b5ad12982c816dcce3ceb4d5f6ce9a88b4e2` |
| `ortopedi` | `74a8e0347799e4afa5e122bc813712c41fab8e306b06fbb514dd5826ad5f531a` |

A pack whose hash differs from this table has not been signed. Changing wording, a rule or a number
means: edit, get a new sign-off, update the record and this table in the same PR.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
| 1 | Initial sign-off of all packs | `ArioMoniri`, 2026-12-10 |
| 2 | GREEN/YELLOW triage texts: removed "Yanıtlarınız doktorunuza iletilecek." (summaries are no longer sent to doctors); no rule or number changed | `ArioMoniri`, 2026-12-10, owner decision that summaries are not sent anywhere |
