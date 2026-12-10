# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | `ArioMoniri` (clinician, clinical owner) |
| Date | 2026-12-10 |
| Scope | All shipped packs: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

Signed pack hashes (`PackRegistry.pack_hash`, includes the `common` core):

| Pack | SHA-256 |
| --- | --- |
| `dahiliye` | `da7e396eaadf04e265fc89e5cab5acd88d5c8247e6c60f22b32acb14029c5201` |
| `genel` | `e315353290c9796bc51b1d28819d3b6eb814b51c0cb20d31ebf5742af698bf1e` |
| `gogus_hastaliklari` | `3f8a2874ac02a1446ab967fa81c6c29c3371c3c58607ab81e4a82e4d7826c678` |
| `kardiyoloji` | `27bb1fd3731eecee4691d7ad47494d936ea69a03e7154cac2ef0615b14658b19` |
| `noroloji` | `0d0318c8756466a2b63e4b76c73e800c673326a903343cb7896f66ec44e55275` |
| `ortopedi` | `674663479ff3c38d2d32e746ca240172f43f76b047b24dbb234a00a7471bf5ea` |

A pack whose hash differs from this table has not been signed. Changing wording, a rule or a number
means: edit, get a new sign-off, update the record and this table in the same PR.
