# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | Revisions 1–2: `ArioMoniri` (clinician, clinical owner). Revisions 3–7: `Vivax Teknoloji` (organisation), on the clinical owner's instruction; revision 7 with clinician review |
| Date | 2026-12-10 (revisions 1–6, same day); 2026-12-11 (revision 7) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Signed (revision 7).** Every shipped pack hash is in the signed table, signed off by
`Vivax Teknoloji` on the instruction of the clinical owner (`ArioMoniri`): revisions 3–6 on 2026-12-10,
revision 7 on 2026-12-11 with clinician review. This covers the warm Turkish wording (revision 3), the
full department list and new questions with their numbers (revision 4), the English, Arabic and Russian
translations of the packs and UI phrases (revision 5), the single onset question (revision 6), and the
round-3 sign-off rows built as proposed (revision 7, see
[docs/review/clinical-signoff-r3-2026-12-11.md](../../docs/review/clinical-signoff-r3-2026-12-11.md)).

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
| `beyin_cerrahisi` | `3f5851dab01d9695404ec061fada6d72c5618bdabbd51bdc2717d49106aecaaa` |
| `dahiliye` | `b78b332d200c7833d249ece9688a676cb159bcf9d204f4dc0d153d9da8b42d44` |
| `dermatoloji` | `a3e6c71696029a803ecc4ab061b43489afaecec85e3531327787c4f7ed3f06dc` |
| `dis_hekimligi` | `2637043002f8f0f420eda08e9fb516c32b0c8d552f13c59512327e7b5e49ce54` |
| `endokrinoloji` | `06acbb281bce23c32f68ee54fd2f06343b9d9979f1139d70f81e02412454ea8d` |
| `enfeksiyon_hastaliklari` | `06bd8d20ed225f5b1b6f2fe17faf6443aa009b8917d68caf0f9a4e90d8b76fcc` |
| `fiziksel_tip_rehabilitasyon` | `c4c4f8513af5423d3ed835a7093e1f657d4079453ffe3b26f14e9288386045b6` |
| `gastroenteroloji` | `6b625c60c1768c6ba4f7ae5fb0ebce6f09f178bdf22fb190318c620bd427e792` |
| `genel` | `a50d827f1618dfcb160ca842d548ed1a996c85f60954409f735a3ce99ed89c5a` |
| `genel_cerrahi` | `3c536fa16adf7896fe1a3c3f2ae344960182f4b8d8cb20c9bfc282144d34f7af` |
| `gogus_hastaliklari` | `4102fbda9647bacd161651294300588db9920b5016fc4ffade0a9ba4ccd36006` |
| `goz_hastaliklari` | `8a2e4d4169cd002898c0d571f31b028a831b2a9a175acb1dbf24ec1ce8531fbc` |
| `hematoloji` | `53f69571033200e9e0a4fc56806074b913ba63e91286f0a6a3b8662aa7f0e26d` |
| `kadin_dogum` | `9f04fcbf582f35b80ce326f1771a1ed57cbc00ca7c010d16bfc73b8b107845be` |
| `kalp_damar_cerrahisi` | `8f85c2b220f8da23c8c1ce6236ea6e020309686815df83cac2bcf33a4a643a75` |
| `kardiyoloji` | `c66085d7c638a3f6846f1110358a94085c8df13f3c433aa4ee7f48843b198d45` |
| `kulak_burun_bogaz` | `b964f9e85fe873258e6780e3408fc5050e97a785841550503f16fa892337f1a8` |
| `nefroloji` | `0d19f8f82b289196af9680df645fc889e6edec8b2adc95eaa37e54d7da04e66a` |
| `noroloji` | `ab1f975a0353c2f6c196d32d5c3fd727a6cb22aab532eb96a84af89e635d375e` |
| `ortopedi` | `4622876384b1016631aaf0fea98d15eac5b3a174448b9bf6e5d0f48fe61e9f68` |
| `plastik_cerrahi` | `83d2bf91ebb03cb5dafbb471d59b68d9091a597c538884184b1f40616901229a` |
| `psikiyatri` | `9ae54e2ad0613e99ea6b1c0e4a59eda0aa8d6b711015886268d49c7502016da7` |
| `romatoloji` | `2a10c10b96f5c2c787583581ff31c60a163025fc4cf8c216d3bef27fd1d91d8b` |
| `tibbi_onkoloji` | `7f79f8350e926d1cef99823a36ccb9b5fec69f71288599357fd575f7821b7131` |
| `uroloji` | `e22e564ca3e7c29d1d5c66377b71340651a2fa4c2887487039df05f64ed16299` |
| `beyin_cerrahisi` | `c2c96244798b6da39d794d1f0028b9b72b779dcbb30d6dd93e495556e3c48d53` |
| `dahiliye` | `a7b03a22ac8e824518875d2c71791a6f2e894e9ba90ec97f4064551d6b251b70` |
| `dermatoloji` | `32e17d6067d7a639e80565eb69f6688df412a9872f94db1e14cab5151dfbaeb3` |
| `dis_hekimligi` | `faa8c697c3cb5328198ce75c3619141dfb7c2e639eb2ed24b9c8158cb1d87c75` |
| `endokrinoloji` | `fad325afbd47f7ed510cb7dc2cb6e13fcb345449e625cc2ee422147c30ddfb06` |
| `enfeksiyon_hastaliklari` | `c14e92a67cb886156b4a110daa73d962520c6c9581043bcc127c48bc9cea6df9` |
| `fiziksel_tip_rehabilitasyon` | `f9f6de1d43f143ecb711a9d296932f9314f941afc71e43d0e280453995e3223c` |
| `gastroenteroloji` | `f88b933c4578572492f9c05c9c4f9c2f4d362df2ba768f6075c6019dcae9a06c` |
| `genel` | `dfcd489e28947465239ca49672c271c54fb96a20696a62c59665c4281e4e08bc` |
| `genel_cerrahi` | `687cab4fa5e1968316fbfe19e962f49af0c54f4df8eae4870e98f965ff196d02` |
| `gogus_hastaliklari` | `c85fa63643d5d9f5fa11e1031ca4b4b7aa95930ddeb35614c6207954224fbeaf` |
| `goz_hastaliklari` | `641b8d9fa0b5683e18cd08343db861e91a5c4dbbc982fcb347698bf3fb26fba6` |
| `hematoloji` | `e3361ca16c742ff334f5541f27ff6217fea237a5c9ef94f77bbfd50b6c379a05` |
| `kadin_dogum` | `a3350f070698d8a62596f5edaf04c79a4023e4d5fa2eb6ba9f189ccb49213233` |
| `kalp_damar_cerrahisi` | `4449c1972899a6877e2fd898a687e6d21b223dc99d794bc8306865509b69c91c` |
| `kardiyoloji` | `b21d5fa4c74e69602dac88cf4db8d1a71612ec0698a28b91940dc33c60acc292` |
| `kulak_burun_bogaz` | `69be72d51be483999a1949285ccd569ee5e6c48acb8f60b15ab4248e94418c01` |
| `nefroloji` | `7b09d619e42c8ec6a0e2ab88b764cd554b19492221ade649a55bce5ac3303a5d` |
| `noroloji` | `462c66f59ef874b12887dcb58dfde6b65cd6787f8aa5aa1b6975543d83254d04` |
| `ortopedi` | `3ce9ade4685f5d0d683f20f92e7f6ae852bb6ca8a5b6b504199559afedee1583` |
| `pediatri` | `3d75346384e979dc657b761d7a283c548bce1f407f2fba70747fda272f70cdd1` |
| `plastik_cerrahi` | `2c13d211158541d56ce31dcecf75339d651b44629708d8e35238f66dab2f1b09` |
| `psikiyatri` | `9a5710b750a19fa9c8f0fe1f506e7710b745b5807254f7038ea3056c87296363` |
| `romatoloji` | `2f02c8a1735be6db6405e406bfa18d23549ebeba145b346ecb97d2fd436fa223` |
| `tibbi_onkoloji` | `c6678c2a6df1d36a675e49b3553cbc03f9d52d41554218586381962ee278aad0` |
| `uroloji` | `ab38b16d2d2561dc6c85fd4ffd107605f9d89783005a9ae4f07f99d329d8c8c9` |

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
| 6 | One onset question (see docs/review/question-quality-2026-12.md, merge 1): `onset` reads "Şikâyetiniz ne zamandır var?" with the help text "Örneğin: dünden beri, 3 gündür, 2 haftadır." and keeps its four option chips; `onset_unit` and `onset_amount` are no longer asked (`derived_from: onset`) and are filled only from the amount and unit the patient states in the onset answer; module `onset_detail`, trigger `t_onset_detail` and their two precedence rows removed; English, Arabic and Russian translations of the new text and help; no triage rule or number changed; `pediatri` unchanged | `Vivax Teknoloji`, 2026-12-10, on the clinical owner's instruction |
| 7 | Round-3 clinical sign-off (docs/review/clinical-signoff-r3-2026-12-11.md), rows approved as proposed that have a single proposal: A1b `severity` reads "Şikâyetiniz şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek."; A4a the "Derived items" rule of content/packs/README.md amended (a story onset fact carries the unit and amount its own clause states, recorded only when the patient confirms it); A4b `common_cocuk` `onset` reads "Çocuğunuzun bu şikâyeti ne zamandır var?" with the help text "Örneğin: dünden beri, 3 gündür, 2 haftadır." and derives `onset_unit`/`onset_amount`; A5a `chest_pain_present` reads "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile."; A6e/A6f `daily_limits` options `sitting_driving` "Oturmak ya da araç kullanmak" and `other` "Diğer"; A7 `pain_present` label "Şu anda ağrı"; A8 `child_seizure` reads "Bu hastalık sırasında …"; C1a–C1f new item field `why_tr` on `severe_bleeding` (adult and child) and the four child red flags; English, Arabic and Russian texts as given in the proposal. Outside the packs, recorded here at the owner's request: D1–D14 staff labels as they stand; E1–E7 the `dedupe` rules of the decision tables (each whole table is signed too: see "Lexicons, decision tables and UI phrases — revision 7" below); E8 not adopted: the clinical owner decided on 2026-12-11 to keep #58, so the general long-term illness question is always asked and the dahiliye cover stays removed. No triage rule, red flag, tier or number changed. Rows left open (an owner choice the proposal does not make, or a missing value): A1a, A2, A3, A5b, A5c, A6a–A6d, B1a–B7, C1g, C2–C5, F1, F2; P6 is unchanged | `Vivax Teknoloji`, 2026-12-11, on the clinical owner's instruction, with clinician review |

## Lexicons, decision tables and UI phrases — revision 7

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-11 on the instruction of the clinical owner
(`ArioMoniri`), who confirmed that the pharmacist, the clinician and Vivax Teknoloji signed off what this
section lists. No person's name is recorded on their behalf. This section is separate from the pack
hashes above: nothing here changes a pack, a rule or a number.

**Lexicons (signed by the pharmacist).** `content/lexicon/medicines_tr.yaml` and
`content/lexicon/conditions_tr.yaml`, version `1.0.0`, `status: signed`, each with
`signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}`.
Matching is unchanged. Test: `packages/protocols/tests/test_medicines.py`.

**Decision tables (signed by the clinician).** Every `content/decision/*.yaml` (26 tables, version
`0.1.1`; `dahiliye` `0.1.2`), `status: signed`, each with
`signoff: {role: "clinician", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}`,
including their `dedupe` rules. No prior, likelihood, cue, alert or rule changed, and no behaviour
changed. Test: `packages/protocols/tests/test_decision_model.py`.

**Patient-web catalogue strings (signed with their translations).** The strings below in
`apps/patient-web/src/i18n/{tr,en,ar,ru}.ts`, added by #59 (collected-information panel) and #61
(medicine and condition confirm). `staff.handoffLists` is staff-only and Turkish only. Test:
`apps/patient-web/tests/unit/signoff.test.ts`.

- `collected.title`, `collected.progress`, `collected.status.done`, `collected.status.to_check`,
  `collected.status.asking`, `collected.status.upcoming`, `collected.status.skipped`, `collected.fix`,
  `collected.fixLabel`, `collected.readOnly`, `collected.open`, `collected.close`, `collected.empty`,
  `collected.announce`
- `meds.checkIntro`, `meds.voicePrompt`, `meds.heard`, `meds.yes`, `meds.fix`, `meds.typeName`,
  `meds.typeCondition`, `meds.dontKnow`, `meds.save`, `meds.done`, `meds.suggestions`,
  `meds.medicineName`, `meds.conditionName`, `meds.nameUnknown`, `meds.confirmed`, `meds.list`,
  `meds.numberCheck`, `meds.numberType`, `meds.units.mg`, `meds.units.mcg`, `meds.units.g`,
  `meds.units.ml`, `meds.units.unit`, `meds.units.tablet`, `meds.units.capsule`, `meds.units.drop`,
  `meds.units.puff`, `meds.perDay`, `meds.perWeek`, `meds.perMonth`, `meds.daily`, `meds.weekly`,
  `meds.monthly`, `meds.when.morning`, `meds.when.noon`, `meds.when.evening`, `meds.when.bedtime`,
  `meds.food.fasting`, `meds.food.with_food`, `meds.food.before_meal`, `meds.food.after_meal`,
  `meds.asNeeded`, `meds.everyOtherDay`
- `staff.handoffLists`

Changing one of these strings, in any language, needs a new sign-off recorded here.

Also covered by revision 7, on the clinical owner's confirmation (2026-12-11): the full English, Arabic and
Russian patient-web catalogues (`apps/patient-web/src/i18n/{en,ar,ru}.ts`, formerly marked "AI draft
translation") and the Turkish staff-only RED handoff strings (`staff.*` in `tr.ts`, formerly "pending
clinical review, R2-C2").
