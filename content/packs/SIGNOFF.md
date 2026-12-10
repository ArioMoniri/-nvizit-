# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | Revisions 1–2: `ArioMoniri` (clinician, clinical owner). Revisions 3–5: `Vivax Teknoloji` (organisation), on the clinical owner's instruction |
| Date | 2026-12-10 (revisions 1–5, same day) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Signed (revision 5).** Every shipped pack hash is in the signed table, signed off by
`Vivax Teknoloji` on 2026-12-10 on the instruction of the clinical owner (`ArioMoniri`). This covers the
warm Turkish wording (revision 3), the full department list and new questions with their numbers
(revision 4), and the English, Arabic and Russian translations of the packs and UI phrases.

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
| `beyin_cerrahisi` | `fdce7f4b55ac80df0f89bc10e2be99d8cf99b0e2290284c4030294c9b218b2f6` |
| `dahiliye` | `5e0fc07f6699d5df2790976d96cdac94005753242cf1596a95277d071ed674c4` |
| `dermatoloji` | `8275297479ad00727a8dd85a1bae52291745b48f8a99d30f351e0f7154d5e278` |
| `dis_hekimligi` | `3ce01b26f959ae5193a16c6f32f95f9d33a8b9b6d26f113772fe9b2d35a39acd` |
| `endokrinoloji` | `034f728ce890e736ecf85f0436c1e29575adb6c68487f06bd825ce1c7dff48e9` |
| `enfeksiyon_hastaliklari` | `07a6af1c1abd7ba5b536a753a6b38ec0c298b8e481150e70e9518267e7c0af11` |
| `fiziksel_tip_rehabilitasyon` | `17a788bc42d15e5bbf13cb047cffd9a35172fc47a493f622e4a21b778cc466f3` |
| `gastroenteroloji` | `5c2b88cb7eafb42016dec04fd561c9378fdb8489db079830ab25cab3f908e7d2` |
| `genel` | `45ba67317a3dc8376ac2f39ce841571580f9f0de5e4278de5a59593696219c6c` |
| `genel_cerrahi` | `57226cb2a8c28f000d1e0a35fd17b61ac99b35a38d9f2b8b08d07e5f491a8873` |
| `gogus_hastaliklari` | `ca8cd55a1f3f65fb9ae0f7ddc052408db3e03d457f27db60b7350b316586d305` |
| `goz_hastaliklari` | `8b9dc6f0240cb7bb55e45b2e3616424a5a5fb22477a3a100ab587732593c2758` |
| `hematoloji` | `5a052b5c0d69ba0c6800c33129ad2b0bf07c0e9892c9508d57018f67ce0aafd6` |
| `kadin_dogum` | `6fb2a002fb3617ceae98e4a401390dd1efd41282352e5201641b55a3ec60527a` |
| `kalp_damar_cerrahisi` | `9419f9fac082f6cbf5afb33086f916f8d47a87ce10f61a2868febe3a8ed53b41` |
| `kardiyoloji` | `2b7c5298f34707695e09d3bdb0bbad1ca25f8fe68b5a9841090b0aa505a9e026` |
| `kulak_burun_bogaz` | `b22b94b8bb69b1ef040cb55c4b16c7993aa58a2837accf2e9a5f870f1381096f` |
| `nefroloji` | `bdc33c7490dbb5663f65e59fae86257ebccdffe5dcd0e77b0219651a1a14198a` |
| `noroloji` | `53810df013e7f8b38a5bf274abc33205f1602a11ba35b9c1cbdfc170e6e7cea8` |
| `ortopedi` | `546f843b6e474fcb7a5437b2f2523a6f80de4a7a96ca1e8921e0467392791e5c` |
| `pediatri` | `173027f47fc28383cfad6a74bc2a5f589645039f6a43c32e6b49d7769f3d2714` |
| `plastik_cerrahi` | `4572404641451935ee7e210db1ce6b3a20f6d38003192a76dc5beeac038438e3` |
| `psikiyatri` | `bb2f0e9b228a8af756fc7521a7865363ed477d5cfe38db8751d630793b654d15` |
| `romatoloji` | `de3b391728c62034f4cd6021aa242fd7a5aabc49a71ff14e6ef392d87bc98002` |
| `tibbi_onkoloji` | `b1db03d716e3af5a25faf46a21219d7b959a6336dc3c4f0218d4e719c198d58b` |
| `uroloji` | `9a1c1a69ef53d8e4c34950c33232a996202d6fed9a9bc79037486096e1fd8ae8` |

## Pending re-signoff

None.

A pack whose hash is not in the signed table has not been signed. Changing wording, a rule or a number
means: edit, list the new hash under *Pending re-signoff*, get a new sign-off, then move the hash to
the signed table and add a revision row in the same PR. Never add a signature on someone's behalf.

## Revisions

| Revision | Change | Approved by |
| --- | --- | --- |
| 1 | Initial sign-off of all packs | `ArioMoniri`, 2026-12-10 |
| 2 | GREEN/YELLOW triage texts: removed "Yanıtlarınız doktorunuza iletilecek." (summaries are no longer sent to doctors); no rule or number changed | `ArioMoniri`, 2026-12-10, owner decision that summaries are not sent anywhere |
| 3 | Patient wording rewritten in warm, spoken Turkish (see docs/review/pack-wording-2026-12.md); no rule, id, option code or number changed | `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction |
| 4 | Full outpatient department list (20 new department packs, `common_genel`, `common_cocuk`), new common questions (onset amount, pain, past history, fall risk, blood group, height/weight, obstetric history); new numbers carry the unsigned marker (see docs/review/pack-wording-2026-12.md) | `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction |
| 5 | Sign-off of revisions 3–4 and of the English, Arabic and Russian translations (packs and UI phrases); every number that carried the unsigned marker now carries a sign-off record; no wording, rule or number changed | `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction |
