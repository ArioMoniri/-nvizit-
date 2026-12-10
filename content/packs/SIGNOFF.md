# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | `ArioMoniri` (clinician, clinical owner) |
| Date | 2026-12-10 (revision 2, same day) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Pending re-signoff (revisions 3 and 4).** The patient-facing Turkish wording was rewritten to sound like a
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
| `beyin_cerrahisi` | `4be9174d164eaacc7afde01691be871f6671610853e76ecb8c59e82823d86c2f` | pending |
| `dahiliye` | `9d5c572ff257c7a3c77f83afe236c86871f8e2daba6768f7beb69d059d84f9c4` | pending |
| `dermatoloji` | `3e5d1395363b432aa561270b970a0277341296e67f9f56468ee45cf02e599a36` | pending |
| `dis_hekimligi` | `9d3b1db8a21274a32fd6e2e6c27e15a15887c2ad0776d3983f3cf5991794bb36` | pending |
| `endokrinoloji` | `c79d1c13c7f48da91ecc54dce8d32bac2921846a8f6ded56b25810c8207bacf6` | pending |
| `enfeksiyon_hastaliklari` | `bbff4ddaac97b7cb549cc06b01a777f6e8b1d181df785d6f7e226fb9dbcbe33b` | pending |
| `fiziksel_tip_rehabilitasyon` | `c10e37e2487a95dbe3d438ba5c308a50967ceb3b08294627a7bd941845fcdcee` | pending |
| `gastroenteroloji` | `07ccde3a80347cb1eb8e498a108171f0644cd7923604f1124f2ede7141348bf0` | pending |
| `genel` | `09f3973bba96aeaabc7bf447b77b9b76152ae1e5db4e13ab8ebd364ac3a0fae2` | pending |
| `genel_cerrahi` | `6058481a56899882a95f72b2bce4d7443bb3cbe73bfcbc83324778b945a4ff47` | pending |
| `gogus_hastaliklari` | `0c93605c3c631ffa2e7d2e29ce970d5302450c2f2ecd9e6b4fbc77d64f1a096e` | pending |
| `goz_hastaliklari` | `0eac6e02aab67e56766a97cf2d7f31f6ac5071c9dbecb5d6cc7bd6c46bf8b862` | pending |
| `hematoloji` | `f269e416b66097fe53b1fe15be7895ff24dd1e2bc49260c80a96af47b06959e4` | pending |
| `kadin_dogum` | `24227801a8c2d7ec02996d34fa1eeebd3e8dcdb25130c5c0f7001ae50b4a0010` | pending |
| `kalp_damar_cerrahisi` | `355475cdc33f5f1e0203f55b3102e9dda19b99f14d7a55fd0e6adeafb4243003` | pending |
| `kardiyoloji` | `35548e822ac00dd687899add6937e715aea32d15bc3150b4afdaa97fb3ac99a9` | pending |
| `kulak_burun_bogaz` | `4726f4da80f570806ae79c3924abd8a4f3654bfc5b25072c10bf93c84498958d` | pending |
| `nefroloji` | `28dc0bb37d6f6492c77f87e040aae64cf96afa628add404daba3de077b8d8c6c` | pending |
| `noroloji` | `0b28e706a4a743327862424f414509b1e92cc9130edf3edde6a6280dcc9b8ca0` | pending |
| `ortopedi` | `40b87bee1ef3cede7fee685d31b925429a0feedddc722d2b70a5ab8a7d2e5082` | pending |
| `pediatri` | `44bde1ba07c678a733fde5dc110af344404fb32eec2befc47fcfded45ed633f1` | pending |
| `plastik_cerrahi` | `cdce70b8fbf99ae8dd98cfec823bc94c83ca5a1448a432934027a63416a72cb0` | pending |
| `psikiyatri` | `2c29c29fc93fc135e4805a1417a8d3c6276c63354d0cfbc09362717418c40628` | pending |
| `romatoloji` | `52fa59806c808c48305e534556a493490eec149a8d31110c8b3f539b9f9affe4` | pending |
| `tibbi_onkoloji` | `9969e25bbaa08cf959df3f741fdfbb8d8a3656ff43c0439cbfbc0c2a7e296ab9` | pending |
| `uroloji` | `831aefadb1dd86ad44bc1a4f457a2bf88f549bb157cc3c358c581c05acc15865` | pending |

A pack whose hash is not in the signed table has not been signed. Changing wording, a rule or a number
means: edit, list the new hash under *Pending re-signoff*, get a new sign-off, then move the hash to
the signed table and add a revision row in the same PR. Never add a signature on someone's behalf.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
| 1 | Initial sign-off of all packs | `ArioMoniri`, 2026-12-10 |
| 2 | GREEN/YELLOW triage texts: removed "Yanıtlarınız doktorunuza iletilecek." (summaries are no longer sent to doctors); no rule or number changed | `ArioMoniri`, 2026-12-10, owner decision that summaries are not sent anywhere |
| 3 | Patient wording rewritten in warm, spoken Turkish (see docs/review/pack-wording-2026-12.md); no rule, id, option code or number changed | **pending, not signed** |
| 4 | Full outpatient department list (20 new department packs, `common_genel`, `common_cocuk`), new common questions (onset amount, pain, past history, fall risk, blood group, height/weight, obstetric history); new numbers carry the unsigned marker (see docs/review/pack-wording-2026-12.md) | **pending, not signed** |
