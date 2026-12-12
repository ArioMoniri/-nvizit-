# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | Revisions 1–2: `ArioMoniri` (clinician, clinical owner). Revisions 3–8: `Vivax Teknoloji` (organisation), on the clinical owner's instruction; revision 7 with clinician review; revision 8 signed by the pharmacist, the clinician and Vivax Teknoloji |
| Date | 2026-12-10 (revisions 1–6, same day); 2026-12-11 (revisions 7–8) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Signed (revision 8).** Every shipped pack hash is in the signed table, signed off by
`Vivax Teknoloji` on the instruction of the clinical owner (`ArioMoniri`): revisions 3–6 on 2026-12-10,
revision 7 on 2026-12-11 with clinician review, revision 8 on 2026-12-11 (the round-4 rows signed by the
pharmacist, the clinician and Vivax Teknoloji, see
[docs/review/clinical-signoff-r4-2026-12-11.md](../../docs/review/clinical-signoff-r4-2026-12-11.md)). This covers the warm Turkish wording (revision 3), the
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
| `beyin_cerrahisi` | `4f93b6661d6853ece84bd09ad78d90af05d3a99a64e5eb8740df2beaa5046246` |
| `dahiliye` | `557c3c690156c9a6c5b4ac54298f003604da9fdf74b707a5c70f7cc2a7a53078` |
| `dermatoloji` | `c0ead027e1757b0a1bff1415ad5aebf1014f472a592843709e43ac565edde74b` |
| `dis_hekimligi` | `0b56ae3d702f08ab89213b28ecbe6bcc47d8a7d35badaa9b96790b15e70a0f33` |
| `endokrinoloji` | `82fcea2fd823e0b790cf0c27698744c42216695ca3eecad73b58343d8f5776a0` |
| `enfeksiyon_hastaliklari` | `07fe3d3c67e922e530066c159bbaba5da19cba00f0a8b3647ffb425586345174` |
| `fiziksel_tip_rehabilitasyon` | `47ec17df148a066beb04c6eb5b2e22c4a0d61ed8a9546b34337380572428e884` |
| `gastroenteroloji` | `efac8a0899fa6b857194d94301a87c5bb9cc62188e57eab41299b1b5228b1bc7` |
| `genel` | `23da2b18f724fe2617b8f37a5f222012f3a535af4549a57bd0f26c7bff8a8c9b` |
| `genel_cerrahi` | `50c901d0eab8d953684cd57215ccabbacf057a5d27ae377a5499e609d530e335` |
| `gogus_hastaliklari` | `6f117ce9cb23de2e805f825c9e27fdff42e3005f88bd17e5ff5a4221dffbc3b0` |
| `goz_hastaliklari` | `5b6b148017d2732f194b8de14292a69833a776de359e8e140c851744ec424741` |
| `hematoloji` | `9dc151e61919bcfa8d914fe77e07990c83b67a14d0f333f3545dd26ee01bcff7` |
| `kadin_dogum` | `91e1ad87d4bb6be26a65dc51d977344db34b21276ed6a14f4e153d8cb5ceb7aa` |
| `kalp_damar_cerrahisi` | `4bab9bb2ec44d01d12dd604effc0fefbd2a0de64235a9d4faa93c40998345293` |
| `kardiyoloji` | `522d30feef4f7d6a38ca52fe192dae2e8b1e6375bdf99e4e133969973e7e0af7` |
| `kulak_burun_bogaz` | `5dc1ba688b41cd03b5cf310b9fa267a11c3820d64accb9c9b6aea16bc544cc51` |
| `nefroloji` | `43a5a181667a53d49ca1f962e1a0fb95e7f36698534bc6d5f6269848ce42ddf3` |
| `noroloji` | `fc83396a82a72f188da4356886eafd06a2bad9119f2730b6e22305438051663c` |
| `ortopedi` | `399c1b1272ce13547ce05281f4514ed8fc9874f4d620a81e05e99b285efe01c7` |
| `plastik_cerrahi` | `b2271762a2861d8220a79f84c280f993cc466f7e74df1389f11126e0cb58d9e1` |
| `psikiyatri` | `96a13e2e3cf2132044728ad4352f9c05eee7e743454a6731e9b88630d4291f09` |
| `romatoloji` | `e4e986092238b308012ff70a2346ed831052b658236773e4da32b05898d6c6f7` |
| `tibbi_onkoloji` | `4fd6b4e94a8efe1169d95309f1285780e563550d475f47c5c3bcbf31c791e8c5` |
| `uroloji` | `0736cecd321af2bab7f4c3ea9aaa8e266ce5ea18c1a34f4cd5593092af1c49d7` |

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
| 8 | Round-4 clinical sign-off (docs/review/clinical-signoff-r4-2026-12-11.md). On the clinical owner's instruction (2026-12-11) the pharmacist, the clinician and Vivax Teknoloji signed every row as its "Evidence favours" option; built here are the rows whose favoured option, with the row's proposed text, fully determines what to build: B2 new kardiyoloji item `cp_duration` "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?" (label "Göğüs ağrısının süresi"), `number`, unit `dakika`, `min: 0`, `max: 1440`, T1, module `chest_pain`, section `details`, no rule (favoured T1; the only rule box is none); C4 `pain_sites` options `sag_ayak` "Sağ ayak" and `sol_ayak` "Sol ayak" after the leg options (favoured: two options); English, Arabic and Russian texts as given in the proposal (the unit words "minutes", "دقيقة", "минут" as the signed question texts say them); `kardiyoloji` and `common` version `0.1.1`. Outside the packs: A14 (a) the staff-only handoff prompt "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun" on a RED from dahiliye or gastroenteroloji (see "Staff text and UI strings — revision 8" below). Decided keep as today (favoured option is today's behaviour): A15 (the bleeding screen stays unconditional, P6 unchanged), C2 (the decision-table cover E3 stays the only `pain_score` mechanism). D2 not adopted (unsafe): ortopedi `pain_location` is not covered by `pain_sites`. No triage rule, red flag, tier of an existing item, threshold, decision table or lexicon changed. Rows left open (no favoured option, or the favoured option leaves a choice or a number unmade; each open row's missing choice is written in its Decision line of the proposal): A1 (the clinician's likelihood numbers for the two split items), A2–A13, A16, B1, B3–B22, C1, C3, C3a–C3c, C5, C6, D1, E1, E2, P1–P5, S1–S6, U1–U3; P6 is unchanged | `Vivax Teknoloji`, 2026-12-11, on the clinical owner's instruction (pharmacist, clinician and Vivax Teknoloji) |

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

## Staff text and UI strings — revision 8

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-11 on the instruction of the clinical owner, who
confirmed that the pharmacist, the clinician and Vivax Teknoloji signed the round-4 rows
(docs/review/clinical-signoff-r4-2026-12-11.md) as their "Evidence favours" option. No person's name is
recorded on their behalf.

**Staff text (signed by Vivax Teknoloji, row A14 option (a)).** One static, Turkish-only staff string,
never shown or spoken to the patient and never translated: `services/api/src/onvizit_api/staff_view.py`
`HAEMODYNAMIC_PROMPT_TR` "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun". It is sent in the staff
handoff (`StaffHandoff.prompts`, code `orthostatic`) when the session is RED and its department pack is
`dahiliye` or `gastroenteroloji`, and the RED screen's Turkish staff block shows it verbatim. It never
changes triage, the patient summary or the signed document. Tests: `services/api/tests/test_signoff_r8.py`,
`apps/patient-web/tests/unit/signoff.test.ts`.

**Patient-web catalogue strings.** None added or changed in revision 8; the list of revision 7 above is
still the whole set of signed catalogue strings.

**Lexicons and decision tables.** Unchanged (P1 and P5 are open; A1, A2, B3 and D1 are open; D2 is not
adopted). Every table keeps its revision-7 `signoff` record and version.

Changing the string above needs a new sign-off recorded here.
