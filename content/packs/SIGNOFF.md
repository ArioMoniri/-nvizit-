# Clinical sign-off

| Field | Value |
| --- | --- |
| Signed by | Revisions 1–2: `ArioMoniri` (clinician, clinical owner). Revisions 3–14: `Vivax Teknoloji` (organisation), on the clinical owner's instruction; revision 7 with clinician review; revisions 8 and 9 signed by the pharmacist, the clinician and Vivax Teknoloji; revision 11 by the clinician, the pharmacist and Vivax Teknoloji (roles only) on the owner's explicit instruction; revision 12 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 13 by the clinician, the pharmacist and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 14 (lexicons and one UI string) by the pharmacist and the clinician (roles only) on the clinical owner's instruction; revision 15 by the clinician, the pharmacist (medicine and allergen items) and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 16 by the clinician, the pharmacist (medicine items 3, 13 and 15) and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 17 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 18 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 19 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 20 by the clinician, the pharmacist (the medicine check of item 9) and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 21 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 22 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 23 by the clinician and Vivax Teknoloji (roles only) on the clinical owner's instruction; revision 24 (reader words and one body-site line) by the clinician (role only), signed directly by the clinical owner; revision 25 (the colic rule's pain score) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 28 (the pediatric unknown red flags and two reader words) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 29 (the told injury kept and the unanswered red flag staff line) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 30 (the dahiliye cough red flags) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 31 (the open sim findings: child belly red flags, the child core's closing question, the relative's fever line, the FTR back red flags, the at-rest reading, the split dehydration question, reader words, the follow prompt after a story red flag, the family counts and the allergy reason) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 33 (the family history by department, the told red-flag confirmations, the must-add emergency items and the round-4 red rules) by the clinician (role only), signed by the clinical owner (decision 160); revision 34 (hotfix: the pre-eclampsia warning signs red from 20 weeks) by the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction; revision 35 (the pre-eclampsia warning signs red with the week unknown) by the clinician (role only), owner decision 158; revision 36 (the noroloji back-pain screen) by the clinician (role only), signed by the clinical owner (decision 167); revision 37 (the same screen's leg sites) by the clinician (role only), signed by the clinical owner (decision 169); revision 38 (the reconciliation of revisions 31 and 33) by the clinician (role only), signed by the clinical owner (decision 201); revision 39 (the göz sudden vision loss cue) by the clinician (role only), owner decision 195 |
| Date | 2026-12-10 (revisions 1–6, same day); 2026-12-11 (revisions 7–8); 2026-12-12 (revisions 9–11); 2026-12-13 (revisions 12–14); 2026-12-14 (revision 15); 2026-12-15 (revisions 16–17); 2026-12-16 (revision 18); 2026-12-18 (revision 19); 2026-12-19 (revisions 20–23); 2026-12-21 (revisions 24–25); 2026-12-22 (revisions 28–31 and 34); 2026-12-23 (revisions 33 and 35–39) |
| Scope | The packs at the hashes under *Signed pack hashes*: patient-facing wording (`text_tr`, `help_tr`, options, clarify templates, RED scripts, triage texts), every triage rule, every cap, weight and threshold |
| Record | Every `Signed` value carries `signoff: {by, role, at}`; `PackRegistry.unsigned_values()` is empty and CI fails if any value is unsigned |

## Status

**Signed (revision 41).** Every shipped pack hash is in the signed table, signed off by
`Vivax Teknoloji` on the instruction of the clinical owner (`ArioMoniri`): revisions 3–6 on 2026-12-10,
revision 7 on 2026-12-11 with clinician review, revision 8 on 2026-12-11 (the round-4 rows signed by the
pharmacist, the clinician and Vivax Teknoloji, see
[docs/review/clinical-signoff-r4-2026-12-11.md](../../docs/review/clinical-signoff-r4-2026-12-11.md)), revision 9 on
2026-12-12 (the owner approved every proposed default of
[docs/review/clinical-signoff-r4-defaults-2026-12-12.md](../../docs/review/clinical-signoff-r4-defaults-2026-12-12.md)).
The English, Arabic and Russian translations of the nine packs revision 9 changed were signed off by Vivax
Teknoloji on 2026-12-12 on the clinical owner's instruction (see "Lexicons, decision tables, staff text and UI
strings — revision 9" below), revision 10 on 2026-12-12 (the owner approved the round-8 review items F1,
F7, F10, F12, F18 and F19; the English, Arabic and Russian translations of the 21 packs revision 10 changed
were signed the same day, see "Lexicons, decision tables, staff text and UI strings — revision 10" below).
This covers the warm Turkish wording (revision 3), the
full department list and new questions with their numbers (revision 4), the English, Arabic and Russian
translations of the packs and UI phrases (revision 5), the single onset question (revision 6), and the
round-3 sign-off rows built as proposed (revision 7, see
[docs/review/clinical-signoff-r3-2026-12-11.md](../../docs/review/clinical-signoff-r3-2026-12-11.md)).
Revision 11 (2026-12-12) signs the ddx-depth proposal ([docs/proposals/ddx-depth.md](../../docs/proposals/ddx-depth.md))
on the clinical owner's explicit instruction, with the owner's follow-up decisions; see "Lexicons, decision
tables, DDx weights, staff text and UI strings — revision 11" below.
Revision 12 (2026-12-13) builds the clinical owner's decisions on the sim review r11b findings C3, M6, m1,
m3 and m4 in the roles of revision 11 (the clinician and Vivax Teknoloji; no medicine item changed, so no
pharmacist row); see "Lexicons, decision tables, DDx weights, staff text and UI strings — revision 12" below.
Revision 13 (2026-12-13) builds the clinical owner's approved changes from the sim review of 2026-12-13 (headache raised-pressure questions, dermatology likelihoods and wet work, the RED scripts, a medicine brand spelling, the body-site lexicon, an orthopaedic joint-swelling question and a staff pre-alert) in the roles of revision 11 (the clinician, the pharmacist for the medicine lexicon line, and Vivax Teknoloji); see "Lexicons, decision tables, DDx weights, staff text and UI strings — revision 13" below.
Revision 14 (2026-12-13) signs the clinical owner's "full lists + codes" instruction: the TİTCK licensed medicines list with ATC codes, ICD-10 codes on the conditions, and the follow-up for vague answers, in the roles of the pharmacist and the clinician; no pack changed; see "Lexicons, staff codes and UI strings — revision 14" below.
Revision 15 (2026-12-14) builds the consolidated list of 35 items the clinical owner approved on 2026-12-14 ("sign off approved"), in the roles of the clinician, the pharmacist (medicine and allergen items) and Vivax Teknoloji; see [docs/review/clinical-signoff-r15-2026-12-14.md](../../docs/review/clinical-signoff-r15-2026-12-14.md) and "Packs, lexicons, decision tables, staff text and UI strings — revision 15" below.
Revision 16 (2026-12-15) builds the list of 18 items the clinical owner approved on 2026-12-15 ("Approve all 18"), drafted from the simulation reviews of rounds 17 and 18, in the roles of the clinician, the pharmacist (medicine items 3, 13 and 15) and Vivax Teknoloji; see [docs/review/clinical-signoff-r16-2026-12-15.md](../../docs/review/clinical-signoff-r16-2026-12-15.md) and "Packs, lexicons, decision tables and staff text — revision 16" below.
Revision 17 (2026-12-15) builds the list of 18 items the clinical owner approved on 2026-12-15 ("Approve all 18"; item 1 as RED, the owner's choice), drafted from the simulation reviews of rounds 19 and 20, in the roles of the clinician and Vivax Teknoloji; items 1, 11 and 16 partly built, items 13 and 18 not built (reasons in the record); see [docs/review/clinical-signoff-r17-2026-12-15.md](../../docs/review/clinical-signoff-r17-2026-12-15.md) and "Packs, decision tables and staff text — revision 17" below.
Revision 18 (2026-12-16) builds the list of 9 items the clinical owner approved on 2026-12-16 ("Approve all 9"; item 6 as "3 options", the owner's choice), drafted from the simulation review of round 21, in the roles of the clinician and Vivax Teknoloji; items 4, 5, 7 and 9 partly built, item 8 not built (reasons in the record); see [docs/review/clinical-signoff-r18-2026-12-16.md](../../docs/review/clinical-signoff-r18-2026-12-16.md) and "Packs, decision tables and staff text — revision 18" below.
Revision 19 (2026-12-18) builds the list of 12 items the clinical owner approved on 2026-12-18 ("Approve all 12"; item 2 as "YELLOW + staff line", the owner's choice), drafted from the simulation review of round 22, in the roles of the clinician and Vivax Teknoloji; items 6, 7 and 8 partly built, item 10 not built (reasons in the record); see [docs/review/clinical-signoff-r19-2026-12-18.md](../../docs/review/clinical-signoff-r19-2026-12-18.md) and "Packs, decision tables and staff text — revision 19" below.
Revision 20 (2026-12-19) builds the list of 11 items the clinical owner approved on 2026-12-19 (all 11 items, each at its default recommendation; item 1 as option A, item 4 as "do not lower 84", the owner's choices), drafted from the simulation review of round 23, in the roles of the clinician, the pharmacist (the medicine check of item 9) and Vivax Teknoloji; items 5, 6 and 10 partly built (reasons in the record, with the review of the build and the new sign-off items it proposes); see [docs/review/clinical-signoff-r20-2026-12-19.md](../../docs/review/clinical-signoff-r20-2026-12-19.md) and "Packs, lexicons, decision tables, staff text and UI phrases — revision 20" below.
Revision 21 (2026-12-19) builds the new sign-off items N1 to N4 that the review of revision 20 proposed and the seventh RED-core question, approved by the clinical owner on 2026-12-19, in the roles of the clinician and Vivax Teknoloji; N3 partly built (the colic staff line has the flank premise; the YELLOW rule is not narrowed, because that would lower a level; reasons in the record); see [docs/review/clinical-signoff-r21-2026-12-19.md](../../docs/review/clinical-signoff-r21-2026-12-19.md) and "Packs, decision tables and staff text — revision 21" below.
Revision 22 (2026-12-19) builds the sign-off items SC2 to SC9 drafted from sim review r24 and the items P1 to P8 the review of revision 21 proposed, approved by the clinical owner on 2026-12-19 (decisions 81, 83 and 90), in the roles of the clinician and Vivax Teknoloji; SC3, P3 and P6 partly built (reasons in the record); see [docs/review/clinical-signoff-r22-2026-12-19.md](../../docs/review/clinical-signoff-r22-2026-12-19.md) and "Packs, decision tables, staff text and UI phrases — revision 22" below.
Revision 23 (2026-12-19) builds the history items H1 to H9 and the paediatric items P1 to P3 of the revision-23 drafts with the extras O-1, O-2 and O-3, approved by the clinical owner on 2026-12-19 (decisions 84, 85 and 86 item 9; the pregnancy question from 18 to 60, the owner's choice), in the roles of the clinician and Vivax Teknoloji; P3 partly built (reasons in the record); see [docs/review/clinical-signoff-r23-2026-12-19.md](../../docs/review/clinical-signoff-r23-2026-12-19.md) and "Packs, DDx weights and UI phrases — revision 23" below.
Revision 24 (2026-12-21) switches on the round-25 reading words W1 to W6, signed word for word by the clinical owner in the clinician role (decision 114); W7 not added; no pack changed; see [docs/review/clinical-signoff-r24-2026-12-21.md](../../docs/review/clinical-signoff-r24-2026-12-21.md) and "Reader words and body-site lexicon — revision 24" below.
Revision 25 (2026-12-21) lets the uroloji uncontrolled-colic rule and its staff line also read a 0–10 pain score of 8 or more and removes the urology decision table's cover of the pain score by the severity, approved by the clinical owner in the clinician role (decision 117, sim review r27 N11); escalation only; see [docs/review/clinical-signoff-r25-2026-12-21.md](../../docs/review/clinical-signoff-r25-2026-12-21.md) and "Packs — revision 25" below.


Revision 28 (2026-12-22, sim review r28 R2) widens the pediatric YELLOW rule `y_child_red_flag_unknown` (`common_cocuk` 0.1.5 → 0.1.6): a child's dehydration (`child_dehydration`), lethargy (`child_lethargy`), breathing difficulty (`child_breathing_difficulty`) or seizure (`child_seizure`) red flag left `unknown` now raises the YELLOW, like the stiff neck and the rash. It also signs two reader words: L2, "gözyaşı"/"gözyaşları" with "geliyor"/"geliyo"/"akıyor"/"akıyo" denies the tears part of `child_dehydration`; and V1, "incit…" ("incittim") is a recent-injury verb next to "burk", "incin", "sakatlan" and "carp". L1 ("su içiyor" denying the mouth/tears part) was not signed. Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (docs/review/signoff-r28-ped.md, owner decision 128). No RED rule, red flag or patient-facing text changed, so there is no new clip or translation text.

Revision 29 (2026-12-22, sim review r29) signs two changes. S1: when the story told a sprain or blow ("burktum", "incittim", "çarptım" …) and the patient then says "düşmedim" and "Bilmiyorum" at the told-check, the told injury is kept as the answer (booth switch `R29_TOLD_INJURY_KEPT` on), so the limb red flags are asked; a signed denial of the injury itself still clears it, and the patient sees and can correct the value in the end check. Escalation only. S2: the eight YELLOW rules raised by an unanswered red flag (`y_child_red_flag_unknown`, `y_red_flag_unknown`, `y_allergy_reaction_unknown`, `y_self_harm_unknown`, `y_harm_to_others_unknown`, `y_cp_ddx_red_flag_unknown`, `y_ha_ddx_red_flag_unknown`, `y_abd_ddx_red_flag_unknown`) get the staff line `staff_note_tr: "Yanıtlanmadı: {yanitlar}"` (staff only, Turkish, never shown to the patient, never spoken or translated). No rule's `when` or level changed. L1 and the optional read-back line were not signed. Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (docs/review/signoff-r29.md, owner decision 130).

Revision 30 (2026-12-22, sim review r30 T1) signs T1 as listed in docs/review/signoff-r30.md (option A, items A1 to A4; the optional A5 alert rows were not part of the signed T1 and are not built). In dahiliye a told cough is recorded on the signed gogus_hastaliklari item `cough_present` ("Öksürüğünüz var mı?", label "Öksürük", T2, module `cough_told` "Öksürük"), asked only as its told-check; a "yes" (told or answered) fires the trigger `t_cough_breathing`, which asks `breathless_at_rest`, `chest_pain_present` and `coughing_blood` before prompt 2, both red flags before the bleeding screen unless a bleeding was told. A "yes" to coughing blood (`r_coughing_blood`) or to breathlessness at rest (`r_breathless_at_rest`) is RED with the signed RED script; `coughing_blood` left unknown fires `y_red_flag_unknown` ("Yanıtlanmadı: {yanitlar}"). `coughing_blood` and `r_coughing_blood` move unchanged from gogus_hastaliklari to `common` (module `cough_red_flags` "Öksürük", opened by no common trigger; script `s_red_cough`, the signed RED script text, so the same clip), and gogus_hastaliklari keeps it always asked (`tier_overrides`, T0). No new patient-facing wording, no new clip and no new translated text (en/ar/ru moved with the items and re-pinned). Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (owner decision 131).

Revision 31 (2026-12-22, the open findings of sim review r30 (c)) signs the eleven items of docs/review/signoff-r31.md as recommended (owner decision 134). R3.1: pediatri records a told belly ache on "Çocuğunuzun karnı ağrıyor mu?" (`child_belly_pain`, T2, module `child_belly` "Karın ağrısı", asked only as its told-check; trigger `t_child_belly`), which asks the red flags "Çocuğunuz yeşil renkte kustu mu?" (`child_bilious_vomit`), "Çocuğunuzun kakasında kan ya da kapkara renk gördünüz mü?" (`child_stool_blood`, T0 but not a red flag: it is YELLOW, and every red flag has a RED rule) and "Çocuğunuzun karnında belirgin bir şişlik ya da gerginlik var mı?" (`child_belly_distension`) before the bleeding screen, and "Çocuğunuzun ağrısı önce göbeğinin çevresinde başlayıp sonra sağ alt tarafa mı geçti?" (`child_pain_migration`, T1); green vomit or a swollen belly is RED (`s_red_child`), blood in the stool or a migrating pain YELLOW, and the three left unknown join `y_child_red_flag_unknown`. R3.2: the child RED core closes with the signed "Hasta hakkında eklemek istediğiniz başka bir şey var mı?" (`common_cocuk` `red_core_anything_else`). R9: `fever_present` (dahiliye, enfeksiyon_hastaliklari, uroloji) has the relative's line "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?". N18: fiziksel_tip_rehabilitasyon has the signed ortopedi back-pain module (`bladder_bowel_change`, `saddle_anaesthesia`, `leg_weakness`, `leg_numbness`, trigger `t_back_pain` on the pain site "bel", the two RED rules with `s_red_ftr`, the signed RED text, `y_leg_weakness`, and `y_red_flag_unknown`). M2 (option a): a yes to a question asked at rest said with a contradicting place or activity ("evet merdivende") is no answer; the reader abstains and the question is asked again. L1 (option b): `child_dehydration` keeps the urine part ("Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?") and `child_dry_mouth` asks "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?" (red flag, RED as the first, unknown YELLOW); "çişi normal" is a checked "no" to the first. R6: `alcohol_use` `hic` reads "yok", "hayır", "hiç", "kullanmıyorum", "içmiyorum". R10: `severity_verbal` `cok` reads "çok şiddetli", "şiddetli", "kıvranıyorum", "çok kötü". N6: once the story told a red flag a RED rule reads, follow prompt 1 is not offered. D6: the sister, brother and children counts are T2 (still last, `ol_family_block`); the department-form gate waits for the department form map (stream K). M4: `allergies` has its own reason "Size zarar verebilecek bir ilacın ya da yiyeceğin verilmemesi için soruyoruz.". The new Turkish lines need clips; their en/ar/ru translations are AI drafts pending native review (the copied ones are the signed translations). Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (owner decision 134). Amended by owner decision 143 (2026-12-22, clinician role): `child_stool_blood` is an always-asked T0 question and not a red flag, as built (the outcome stays YELLOW); and the child-answer ("sen") forms of the seven new or split paediatric questions are signed in `content/overlays/answerer_wording_tr.yaml` ("Karnın ağrıyor mu?", "Yeşil renkte kustun mu?", "Kakanda kan ya da kapkara renk gördün mü?", "Karnında belirgin bir şişlik ya da gerginlik var mı?", "Ağrın önce göbeğinin çevresinde başlayıp sonra sağ alt tarafa mı geçti?", "Her zamankinden çok daha az çiş yapıyor musun?", "Ağzın çok kuru mu, ya da ağlarken gözyaşın gelmiyor mu?"), each with its hash; they need clips too.

Revision 32 (2026-12-22, examination form) signs P1 to P3 of docs/review/signoff-r31-forms.md with the form rules F1 to F5 (owner decision 140). `common` 0.1.15 → 0.1.16: P1 `smoking` ("Sigara içiyor musunuz?") and P3 `fall_risk` ("Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz.") are asked of every adult again (no longer `doctor_completes`); P2 `alcohol_use` ("Alkol kullanıyor musunuz?") is T1, so the time budget never drops it. Owner decision 141 amends it: the three are asked at the end of the interview and outside the question limit (the family-block approach: the `common` row `ol_habits_fall_risk` and `frontier.HISTORY_BLOCK`), so no complaint question is pushed out. Their signed wording and options are unchanged, so there is no new clip and no new translated text (en/ar/ru `common` re-pinned to the new Turkish pack, `c8f272feb3f63dd1171fa43e6ea47f330901f66f8abd947b0e1bb4dd1d5b283c`). The 25 adult department hashes change with `common` (new rows in the table above; the old rows are kept). `pediatri` is unchanged: smoking, alcohol and similar sensitive topics are not asked of children, and no paediatric fall-risk line is added, so those fields stay empty for children. No RED or YELLOW rule, red flag, threshold or option changed. Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (owner decisions 140 and 141). Merged with revision 31 (2026-12-23): `common` 0.1.16 carries the revision-31 changes and the revision-32 changes and no other edit; the 25 adult rows after the revision-32 rows in the table above are the hashes of the combined packs, and en/ar/ru `common` are re-pinned to the combined Turkish pack (no translated text changed); `pediatri` keeps its revision-31 row.

Revision 33 (2026-12-22, signed 2026-12-23) signs the revision-33 drafts of docs/review/signoff-r33.md as drafted, approved by the clinical owner in the clinician role (owner decision 160; signed by role only). (1) Owner decision 151: the family block (`siblings_sisters`, `siblings_brothers`, `children_any`, `children_daughters`, `children_sons`, `children_health`, `children_health_list`, `family_history`, `family_history_detail`) is `doctor_completes` in `common` and asked, in its signed wording and order, only where a department's `tier_overrides` asks it: the family history in kardiyoloji, kalp_damar_cerrahisi, dahiliye, endokrinoloji, nefroloji, noroloji, tibbi_onkoloji, hematoloji, psikiyatri, gastroenteroloji and kadin_dogum; the children block in kadin_dogum only; the adult sibling counts nowhere. `pediatri` keeps the child's siblings and family history (`common_cocuk`). None of the hospital's 89 department forms has a family-history, sibling or children field, so the examination form loses no field. (2) Owner decision 152: the 47 told red-flag confirmations (`text_told_tr`, the relative's `text_told_proxy_tr`, en/ar/ru `told`/`told_proxy`; en/ar/ru on the AI-draft basis of decision 144, "AI translation, to be reviewed by a native speaker", Arabic in the formal plural), asked in place of the generic told check when the story told "yes"; "Evet" is the told "yes", "Hayır" asks the signed question, so the red-flag check and triage are unchanged. (3) Owner decision 155: the red-flag audit's must-add emergency items, 33 of the 34 (22 new red-flag items with their RED rules, told cues and confirmations, among them goz_hastaliklari `retinal_detachment_signs` of on-site sim item 2; 3 gates; 16 signed items reused in new departments; the rule changes `r_septic_joint` and `r_ectopic_signs`; the trigger `t_fever_confused`); the pre-eclampsia rule ships in its own signed hotfix and `ddx_obgyn` is untouched here. (4) On-site round 4 (issue #338): a fall with hip pain and no weight bearing is RED (`r_fall_hip_cannot_bear`, signed items; it replaces revision 20 item 5's YELLOW for this combination, other sites keep `y_cannot_bear_weight`), and in uroloji fever with rigors and flank pain (`r_uro_fever_colic`) and colic in a single or transplanted kidney (new `single_kidney`, `r_colic_single_kidney`) are RED; blood in the urine with colic alone keeps its signed handling. (5) On-site sim item 6: the psikiyatri path after "Konuşmak istemiyorum" (`onvizit_protocols.declined`): booth switch `R33_DECLINED_PATH` on, the open red flags only, then the staff line "Hasta konuşmak istemediğini belirtti; yalnızca güvenlik soruları soruldu.". Every department hash changes (the 26 rows after the revision-32 rows replace the earlier rows of each department); see "Packs, decision tables and translations — revision 33" below. No RED or YELLOW rule was lowered or removed.

Revision 34 (2026-12-22, hotfix at the hospital, owner decision 155) makes the signed pre-eclampsia warning signs of a pregnant patient RED from 20 weeks. In `kadin_dogum` (0.1.6 → 0.1.7) three RED rules read the signed ddx_obgyn items, wording unchanged: `r_obs_preeclampsia_headache_vision` (`obs_severe_headache_vision`, "Gebelikte şiddetli baş ağrısı ya da görme bozukluğu"), `r_obs_preeclampsia_upper_abdominal_pain` (`obs_upper_abdominal_pain`, "Gebelikte mide üstünde ya da sağ üstte ağrı") and `r_obs_preeclampsia_sudden_swelling` (`obs_sudden_swelling`, "Gebelikte yüzde, elde ya da ayakta ani şişlik"), each with the signed week question `gestation_weeks` ≥ 20 (the threshold signed, clinician, 2026-12-22); the pack had no gestational-age gate before. The items and the week question are asked only once `pregnancy` is "yes", and `pregnancy` is not a leaf of the rules, so it does not become a RED-rule input (the alert-row check of the decision tables, sim review r23 C1). Script `s_red_kadin_dogum`, the signed RED script, so the same clip. The red source's item and label are the symptom's signed label. The three items and the week question are asked after the department's own obstetric red flags (16 precedence rows, `preg_*` before `obs_*` and `gestation_weeks`), so a told obstetric red flag still comes first (sim review r26 N1); ordering only. Before 20 weeks, or with the week not answered, the signed YELLOW rule `y_obs_preeclampsia_symptom` and its staff note still apply (non-red, owner decision 145). Escalation only: no rule lowered or removed, no new patient-facing wording, no new clip and no new translated text (en/ar/ru re-pinned). Numbered 34 because revisions 31 and 32 are taken on other branches and 33 holds the red-flag audit's must-add drafts (owner decision 155). Approved by the clinical owner in the clinician role in this session and recorded by Vivax Teknoloji (owner decision 155).

Revision 35 (2026-12-23, owner decision 158, clinician role) extends revision 34: a pregnant patient who says yes to any of the signed pre-eclampsia warning signs and answers the week question `gestation_weeks` "Bilmiyorum" is RED, the same as from 20 weeks. In `kadin_dogum` (0.1.7 → 0.1.8) the three RED rules `r_obs_preeclampsia_headache_vision` (`obs_severe_headache_vision`), `r_obs_preeclampsia_upper_abdominal_pain` (`obs_upper_abdominal_pain`) and `r_obs_preeclampsia_sudden_swelling` (`obs_sudden_swelling`, which stays among the red warning signs) now read `gestation_weeks` ≥ 20 (the signed threshold, unchanged) or `gestation_weeks` = "unknown". Only a real "Bilmiyorum" answer counts: a week never asked (not pregnant, or the question not reached) is no answer, so the signed YELLOW rule `y_obs_preeclampsia_symptom` still applies there and before 20 weeks (non-red, owner decision 145). The red source keeps the revision-34 label (the sign's signed label, then "Gebelik haftası"). Script `s_red_kadin_dogum` (same clip). `pregnancy` is still not a leaf of the rules, so it does not become a RED-rule input (sim review r23 C1). Escalation only: no rule lowered or removed, no new patient-facing wording, no new clip and no new translated text (en/ar/ru re-pinned). Approved by the clinical owner in the clinician role (owner decision 158).

Revision 36 (2026-12-23, owner decision 167, clinician role; it amends decision 160) changes one trigger of revision 33: noroloji's back-pain screen `t_back_pain_screen` reads the pain sites only for a pain in the back or lower back (`pain_sites` contains `sirt` or `bel`; revision 33 read `bel`, `sag_bacak` and `sol_bacak`), and carries `told_opens_only: true`, so a told site that opens nothing (the "Baş" a headache implies) waits for the end check instead of a check at once: a headache visit gets no extra pain-site check. `noroloji` 0.1.9 → 0.1.10 (the new row in the table above; revision 33's rows are kept); en/ar/ru re-pinned, no translated text changed. No wording, option, RED or YELLOW rule or other trigger changed, so there is no new clip. Revision 35 is the kadin_dogum pre-eclampsia hotfix (its own branch).

Revision 37 (2026-12-23, owner decision 169, clinician role; it amends decision 167) opens noroloji's back-pain screen `t_back_pain_screen` on a right or left leg pain again (`pain_sites` contains `sag_bacak` or `sol_bacak`, as in revision 33), besides the back and lower back (`sirt`, `bel`). `told_opens_only: true` stays, so a told site that opens nothing (the "Baş" a headache implies) still waits for the end check. `noroloji` 0.1.10 → 0.1.11 (the new row in the table above; the rows of revisions 33 and 36 are kept); en/ar/ru re-pinned, no translated text changed. No wording, option, RED or YELLOW rule or other trigger changed, so there is no new clip.

Revision 38 (2026-12-23, owner decision 201, clinician role; signed by role only) reconciles the signed revisions 31 (decisions 134 and 143) and 33 (decision 160, with revisions 36 and 37), which were drafted apart, as proposed in docs/review/signoff-r38.md (PR #420). (1) The family counts follow decision 151: `siblings_sisters`, `siblings_brothers` and `children_any` are `doctor_completes` in `common` (revision 31's D6 tier T2 kept as their default tier), the children block is asked, required (T1), in kadin_dogum only, and the adult sibling counts nowhere. (2) `common_cocuk`: revision 31's split dehydration question stays (`child_dehydration` "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?", `child_dry_mouth` "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?", each RED), each half with its own told confirmation (decision 152): "Çocuğunuzun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı?" and "Çocuğunuzun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı?", the relative's lines with "Çocuğun", en/ar/ru `told`/`told_proxy` on the AI-draft basis of decision 144 (Arabic in the formal plural); revision 33's line for the old two-part question is gone. The pediatri decision table (0.1.3, sha256 `d3d7299b2dd42ad0985e65c27e9672af658130cc6ad6b33acde87fa5d525d016`) names `child_dry_mouth` for the told cue "gozyasi yok". (3) fiziksel_tip_rehabilitasyon: the union of both back-pain screens: one module `back_pain_screen`, one trigger `t_back_pain_screen` (a back or a right or left leg pain), `bladder_bowel_change`, `saddle_anaesthesia`, `weakness_progressive` (RED) and `leg_weakness`, `leg_numbness` (`y_leg_weakness`), each RED rule once with one RED script `s_red_fiziksel_tip_rehabilitasyon` (revision 31's `s_red_ftr` had the same signed text) and one `y_red_flag_unknown` for the three red flags; decisions 167 and 169 stay noroloji-only. (4) pediatri: green vomit is asked once, by revision 33's always-asked `child_green_vomit` ("Çocuğunuz yeşil renkli kusuyor mu?", RED `r_child_green_vomit`); revision 31's after-belly-ache duplicate `child_bilious_vomit` and its rule are retired (its unknown is in `y_child_r33_red_flag_unknown`, its told cue "yesil kus" names the kept item), and the told belly ache `child_belly_pain` is T1 (was T2) so its check comes first. Versions: `common` 0.1.18, `common_cocuk` 0.1.9, `dahiliye` 0.1.13, `enfeksiyon_hastaliklari` 0.1.6, `fiziksel_tip_rehabilitasyon` 0.1.3, `pediatri` 0.1.4, `uroloji` 0.1.14; every department hash changes (the 26 rows after revision 37's noroloji row). The en/ar/ru translations are re-pinned; their only new text is the four confirmation lines. No RED rule, red flag or threshold was lowered or removed: every red flag and RED rule of revisions 31 and 33 fires on the same answers (`test_signoff_r38`; `r_child_bilious_vomit`'s answers fire `r_child_green_vomit`). Clips: on the hospital line the four Turkish told confirmations and their en/ar/ru lines are spoken live by Vida with the pod's voice (decision 202; `verify_manifest.py --profile onprem` exempts them), not pre-rendered.

Revision 40 (2026-12-23, owner decision 212, clinician role; signed by role only; reviewed by the Medical Directorate, decision 205) widens one red flag's question: pediatri `child_green_vomit` asks the past and the present, "Çocuğunuz yeşil renkli kustu mu ya da kusuyor mu?" (it was "Çocuğunuz yeşil renkli kusuyor mu?"), so a green vomit this morning still counts. The told confirmation "Çocuğunuzun yeşil renkli kustuğunu söylediniz. Doğru anladım mı?" is unchanged, and so are the RED rule `r_child_green_vomit`, the unknown rule `y_child_r33_red_flag_unknown`, the precedence row and the told cue "yesil kus". The child form is "Yeşil renkli kustun mu ya da kusuyor musun?" (answerer overlay; source and approved sha256 via `onvizit_protocols.answerer`). en "Has your child vomited green, or are they vomiting green?", ar "هل تقيأ طفلكم شيئًا أخضر اللون، سابقًا أو الآن؟", ru "Была ли у ребёнка рвота зелёного цвета — раньше или сейчас?" (on the AI-draft basis of decision 144, to be reviewed by a native speaker). `pediatri` 0.1.4 → 0.1.5 (the new row in the table above). The new lines need clips.

Revision 41 (2026-12-23, owner decision 214, clinician role; signed by role only; reviewed by the Medical Directorate, decision 205; #445, decision 210) puts the children questions on one screen. The common pack's `children_any` ("Çocuğunuz var mı?", Evet / Hayır) carries the page `p_children`: after "Evet", on the same screen, "Kaç kız, kaç erkek?" with two counters "Kız" / "Erkek" starting at 0, one "Tamam", and "Yoksa sıfır diyebilirsiniz." under them; each count is recorded as its own answer of `children_daughters` / `children_sons`. "Hayır" leaves the counts unasked, as before (`t_children_detail`). Items, ids, tiers, options, rules and records are unchanged; a child who died is not a yes to the gate; a child answerer never sees the page. en "How many daughters, how many sons?" / "Daughters" / "Sons" / "If none, you can say zero."; ar "كم ابنةً وكم ابنًا؟" / "بنات" / "أبناء" / "إن لم يوجد، يمكنكم قول صفر."; ru "Сколько дочерей и сколько сыновей?" / "Дочери" / "Сыновья" / "Если нет, можно сказать «ноль»." (on the AI-draft basis of decision 144, to be reviewed by a native speaker). The neutral ar/ru lines serve patient and relative sessions alike; no relative-only line is signed. `common` 0.1.18 → 0.1.19; every department that includes it has a new row in the table above (25 rows). The new lines need clips.

Revision 43 (2026-12-24, signed by the clinical owner on the hospital line, #271; C-MED medical gate on commit `cd7a3285`) puts one urine screen before the frequency, burning and night urination questions in `dahiliye`. `urine_change_screen` "Son zamanlarda idrarınızla ilgili bir değişiklik oldu mu? Örneğin her zamankinden çok daha sık idrara çıkma, gece idrara kalkma ya da yanma." (relative: "Son zamanlarda hastanın idrarıyla ilgili bir değişiklik oldu mu? …"; Evet / Hayır / Bilmiyorum; T1, no red flag, no triage input): "Hayır" leaves `polyuria`, `urination_change` and `nocturia` unasked (not needed, never a "no"); `nocturia` only after `polyuria` "yes". The red flag `low_urine` is unchanged and asked first; `polydipsia`, `t_hyperglycaemia` and `y_hyperglycaemia_pattern` are unchanged. C-MED's replays (104 runs): 4 change, all `dahiliye`, triage unchanged, no red flag lost; `rapid_breathing` comes one question later in 2 runs (accepted: the screen now opens `polyuria`). en/ar/ru on the AI-draft basis of decision 144 (native review pending). `dahiliye` 0.1.13 → 0.1.14 (the new row in the table below). The new lines need clips.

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
| `beyin_cerrahisi` | `e9211e69bb3b1acd33a854970a619e9edc7524a639fee544b055cd90e9e39198` |
| `dahiliye` | `356ce0f9e116010a07bfa0131d30b63c1a7671ae98a407803efd52e325df5b21` |
| `dermatoloji` | `26f94b5e8b6f2819b8ecbd7fe487d8437c9ecd7bb44f7ef00b5766117dbbf529` |
| `dis_hekimligi` | `70b6ce709378aa69ae4b69674d1452e2b6f4d7701cd7c86469f505dc277c299b` |
| `endokrinoloji` | `b6cecad33f0e512b3f3b503baa16221f5698ce4b3a5d73fb7dd27f1d38d30dde` |
| `enfeksiyon_hastaliklari` | `a171234ee6b2312028c102d414706fb5836ecc1af0e2d279f2f3598f0b815ab7` |
| `fiziksel_tip_rehabilitasyon` | `1b636150efa6b2811af22429a8d475ab03e683398f2d9b8eab1a3739458c9ff2` |
| `gastroenteroloji` | `d0dfe8a5b55de65128c5ce303ae5b26a13f4dd4c0b361bcba999afc7d07236d8` |
| `genel` | `3bac043c2cfa0d62d5efdc9951ef9ac1f44f2aacf6128322ced0d24d92f3cb47` |
| `genel_cerrahi` | `b7976507f3c1f7509e8f8233c478f5e627955af37de913f56ea9550e7e279754` |
| `gogus_hastaliklari` | `8e684bb20297aba710b2f4ec779ad38758cceda267352313c397bae7767b57c2` |
| `goz_hastaliklari` | `2b94a14f467d2b67b6addaef361d9ef1ed72bb1762dc48c6f20b3473f2af5c7b` |
| `hematoloji` | `acb42ac672b5a1e42dcb4e28d2651f615a24f3c93618e93628d76b42fe94dd76` |
| `kadin_dogum` | `c2a5eaede87affb4a81dc31a05f7948129697ce31b1c105be64c84ec3a826929` |
| `kalp_damar_cerrahisi` | `49c5a884f2c6eab9e2d0cc19e5e4bafd724367fb98ed8a736083cafa1a287133` |
| `kardiyoloji` | `26c227e6d315162d49eb46391d6a2db02edd83cacf56d3b65fa41b018619643f` |
| `kulak_burun_bogaz` | `915819e4d659e5af458d14d8c2d8437ce897367853675abecb18ae9cdc074eab` |
| `nefroloji` | `a958fadfa1255eab23b09fa0908294bf953f471fa341d8b19c173b5f11be6265` |
| `noroloji` | `6d6a808cfca1c7716cf705ed42a41d0dadc80f5b0d118b8bdf8cd16c6a9bb77d` |
| `ortopedi` | `0708da472014444bff836ceb1ffded517114ac1da240bf707f9f1bd2bbfd312a` |
| `pediatri` | `54b5a7e9cc3c620eccbd67407dd6f2a903777196fd5d077065e94e2e005a0252` |
| `plastik_cerrahi` | `eb4acbe34c457347d6cbd474fec868d37e5bd48fdb2ce501e5e96173c3c31ba1` |
| `psikiyatri` | `ae8008bab4d6e1169b0ddfcdb14163ebab18f27ecbd057d93cf9130e5e0c267e` |
| `romatoloji` | `d8f71e136c0a9722415ecd42f3ff2ef92862361c99ec97ac10becacb6144f8e2` |
| `tibbi_onkoloji` | `1c34ee0f9b48cc5ce5e898f9ba932655eea4ae580365a5d9abd5ae60b9e580ee` |
| `uroloji` | `74e539b1cebc99a47902504a9a06559032d7e58939fe442d3d69d3de6b57f6c8` |
| `beyin_cerrahisi` | `b03c6a8414e74ff9215a597c34dd6d7a3b6e92b909c18ff2c143e18a74c40b66` |
| `dahiliye` | `8147a81803ee9cdd68b22263ee2abc66e1190a97605bc0aa268794a7fbfb81a0` |
| `dermatoloji` | `cc623873ac15d8d0df1412853ff20972da61402f82cd2e122430b3372cc9644e` |
| `dis_hekimligi` | `87c140df6f8b23ac88f3206d89bb61b273456137de9e3d45ec563e1c7fbfd68a` |
| `endokrinoloji` | `9391cbbeb74b2879ccb89e03f2ff6de07af400601055013fc603cc2cf03ae99c` |
| `enfeksiyon_hastaliklari` | `f5622c58feadf6cf8687ce2e4fa34eb41e9a244c12686e13d4ec2853eead82d0` |
| `fiziksel_tip_rehabilitasyon` | `7c2dc9a31be286a3d82dede4b068b9d04013a49929a625087ca54ffa128c921d` |
| `gastroenteroloji` | `b02f138b0acbc2d9968571bacafc3f6ca528cb38d33f5f2f4c306b9a329b578b` |
| `genel` | `c45fc4b5eebb5182c0db8fb3163ee30fd8ccd2518122777d5393a5e39ab2d4a0` |
| `genel_cerrahi` | `75ab9f928a80579cc7cc2de4e673c943c991e01ca3729e527cd3a9c21f5471df` |
| `gogus_hastaliklari` | `b2c2d1cfc59da5f40efbf25a6cd27cba4b9b0b18afa4445a6f7eb631fdf28478` |
| `goz_hastaliklari` | `89d1661564c14e21b5504c63db88e144e95a8e2b7b0d40060773c8a2f090da2f` |
| `hematoloji` | `cd9e0ba10c55ca5b0c0b2acd693008aa766d6887a515b129b31a39da6acdf6a8` |
| `kadin_dogum` | `efd6d085ade550078c3155636a6943f44039c7dc474514ec437d4eeebe2c1d8a` |
| `kalp_damar_cerrahisi` | `fed0c98dd446ca792c2e3c8ddf96e9590c7c1f42920a9bebf945b73b992d8c33` |
| `kardiyoloji` | `a267738c325d93af0f951f00bf1ad6a8ebd7643f90e92c72c16701d477056614` |
| `kulak_burun_bogaz` | `ec629e51bb533deb1be9995d30528fa83dacd91b72e267062b19c6aac2471de3` |
| `nefroloji` | `a90235d7f777892cafda8f0ecd7b90f03b79465d2d5a85d2761fefc56f604e22` |
| `noroloji` | `c58189c3fa439e7420e07568a9e44121dab56086d76ae22aec91204219345178` |
| `ortopedi` | `a71e32fcc5b4452d6747c0aa39ca0627ec88c9d2d30962e166c0f920d8ae6c73` |
| `pediatri` | `c772078685bf89685c81aa14e72940e273509965e4e0b7238c04846e8d923542` |
| `plastik_cerrahi` | `b23a503e228f3552671d99cd8b6c1828138526e8dc95a7c54c46a84ede811b7d` |
| `psikiyatri` | `9c5311ce14b8cf40b436cb63de73d00db246457e493194aecefd2552cbc801bb` |
| `romatoloji` | `9da9d276b83211003a46e8b04d0cb0596eb3357ccd71d07a5ba03c2e25dd649a` |
| `tibbi_onkoloji` | `b56ed98519c773e90ab8c55be8b41ba691a24e078daef723cf151a0259d5c0e9` |
| `uroloji` | `53bae7654d6377f922f4a32c0bb6be6728c279865ae20a913f350a6a647b1739` |
| `beyin_cerrahisi` | `32dce29df03558f8c79b579685e6b037928bdabcb19bb28365d5ea8f6278180b` |
| `dahiliye` | `cac5a8a7608b65944527fa4af87f6811899be4d9620120f798af5e69d8419d53` |
| `dermatoloji` | `5f71e14a2eda103f1510b681a6ae851131afb3d0e1f20462167182d46293776a` |
| `dis_hekimligi` | `72a6bf904d84a991f40ef3732aadf615f2f01b7b1d6f7eb8bec4bac4f57f4409` |
| `endokrinoloji` | `cd10e13f3bae23ac8c90c684a94c613148e50d4a97b176e94e5bd97f9f9745de` |
| `enfeksiyon_hastaliklari` | `e49d6f16596c686dc59e89e1d48b0509d0ad530905966a9fb35061d1a09edc3a` |
| `fiziksel_tip_rehabilitasyon` | `16de056b725483e1dda49caf8560970f0d0bd630b7f3f07abdb45119a67d8fc6` |
| `gastroenteroloji` | `3fa47fa11b0701579445bb4233cd2ec0c9e49d4261a615416cbf23fb191f170a` |
| `genel` | `1248609130bf41118e0ae7bd84180d9c3476b65873ae4610294156a5e3bb8d34` |
| `genel_cerrahi` | `2fcd3310aa39e2a83727c8a1ff12cd2f6362f428da3c0740c44f75ac157067ad` |
| `gogus_hastaliklari` | `8b79a7259731c4b68526a19d0cd418c9af97d0902b7857401725301f5737e457` |
| `goz_hastaliklari` | `58245951b732c72e7f05db662022760c12240646437e95e2b15d5714ab881219` |
| `hematoloji` | `3f7932103f6541343d3fe80e6c936f077ffac242517d61d29544f32c84efd47c` |
| `kadin_dogum` | `e3c19a5ef26b26104878d9833cff7573b48dad28fda200d3828bc89477e4b5b5` |
| `kalp_damar_cerrahisi` | `7fb8dd482d1812f7a8f696e04c40e1d48487c04efa308f44daa503f612214fa9` |
| `kardiyoloji` | `4e6e2ae82341c3e07f9dcb72f198aaeb1b95847c9b04c67178d114f36c2a6698` |
| `kulak_burun_bogaz` | `dfa6a83b5b0edee55d43dd8371195c7ceac85460156561ff868c951837a55bbc` |
| `nefroloji` | `e74562fe62a2cfd8d3e918e5f41873b0ddfb02b53f70fc5052a8903983a266ec` |
| `noroloji` | `7b620f5d506c4038a040ff2f14bc62b27358cee83d600c5f1aad20cd79967469` |
| `ortopedi` | `45060446796ec01e5dc7091d8f4db85eea364a5389fe5a56b84cd58d7343e72e` |
| `plastik_cerrahi` | `314b3f8b57760ef2eb477a660a72e09d4ad912e53ac2a3e2c8961236f2adf577` |
| `psikiyatri` | `8e770843cf56c1cc9aa67ad05a9a43a5f8918b6157ca8bf165284a5011dd11e4` |
| `romatoloji` | `fdac7cf1588a575a2fd047179c696eaea4647f43d9e066d3ba3f932bffe32ac5` |
| `tibbi_onkoloji` | `857471973ccd94aaa8c1033db53b40043871efe3043cbd5ed9499c97b5b6eb77` |
| `uroloji` | `7b77ca2b7c38e218d37ff9073acdc76253d7adcb1d6de66bf241aa15a27581a4` |
| `beyin_cerrahisi` | `9cb293d0b8d418c4d250095597da81636e47135598a2a624a8e2458c55794749` |
| `dahiliye` | `67537377d79d15918ae846302ff93c753be63afe0ff7fb7dbd019e7a56cd9053` |
| `dermatoloji` | `7954e23ab801b418c6195d3ec3c82daba404cadaa2eaf507b8c311fbfc667292` |
| `dis_hekimligi` | `6cddf8ed6a10d29b5a76cf3f6c542b7af50564e50c6fa64bede2dc62ddf311bf` |
| `endokrinoloji` | `0b63a368b4776d6c4e3337883e7bca72de63cb9ea2b53ee391156f925fc61dad` |
| `enfeksiyon_hastaliklari` | `6010bc08c72fc2de55862702b85d3daa682cefe3749d88c90bc0de8cb3d6ab83` |
| `fiziksel_tip_rehabilitasyon` | `60167801f4b32f7064225ecf64349155eda0b2fb8d1678fc9884821faf09b6eb` |
| `gastroenteroloji` | `1b8642217764bf2401587b01533047eb4b403454a5fac810b47e3538ace7be67` |
| `genel` | `f492cbab4d50a2b514d4e65ec9f365337034cf941d01803af98c974aa881feda` |
| `genel_cerrahi` | `eba958fd3dbae0e1e9eba8243d2427abe9c9f54ca086bff04356e2c6d50689ea` |
| `gogus_hastaliklari` | `6fd314b458ffaef02656002330e8bae1b64c8ba4ea253ed304e7c0d657eca995` |
| `goz_hastaliklari` | `69ac1518044d7c587346cb724a722a603291d39498028955eb24aa1b013f5efc` |
| `hematoloji` | `9b5712c8dfd5150083a9792e84f4281ad1117d68438a14a2e1588d2604f92d4b` |
| `kadin_dogum` | `5772272fcf961746b6af93874a00c8eb1ec0e7013f6e7e7afb365df8024624e2` |
| `kalp_damar_cerrahisi` | `6d2d8548ee0c3a477abb2090edc5f7959c42e5ee33e7a1ee17a1f7dd56245c4c` |
| `kardiyoloji` | `2eab0d0f454165a57dd7cb06d0e9e3c94a06c14c32013b4fcd2d9a9719d7f3bb` |
| `kulak_burun_bogaz` | `1ce57ec4059daabe2cd5e6bd69134873acfc182e0e78c1bb9edbefc79986c9ee` |
| `nefroloji` | `a0a53d147ed00ab1302090a3ec4f990d4508b600c8681d2ae8fbab089c8b0280` |
| `noroloji` | `e79930cfb66ef8679c350d7a916867636f0cd855d5d4b03f2051f4f1bab97ea2` |
| `ortopedi` | `323fbc1593c94b287759715c2c772d2aae5b71f66dde02b21a445f2c59f44806` |
| `pediatri` | `c5c854560bdab5957a42a89f35a86ecf6ef8443ab4972cb6b77c7e905bfb322b` |
| `plastik_cerrahi` | `f7ab0a36ceb66831533f39b3554b122c152136156650bdc3633638e1f925519b` |
| `psikiyatri` | `a2c61435c29d56cf39cd40d884e7772696edb35d30fed17322dad7dc06a5ad57` |
| `romatoloji` | `ad42e557e6115583cfb03cbe25d99f8b2e3cf1af91420517a5e4aa96687c1cd9` |
| `tibbi_onkoloji` | `93185ac2435abb84d48153f4b1c9fcc5a30ccadf764682b28218316136883266` |
| `uroloji` | `08081d1e25e6415a7e83d2e5c6d534b84849d89b067b011ba23c49d5619295d1` |
| `beyin_cerrahisi` | `eb270793d0381c48aedba02d0addb0ccc6c763788ace803aba835b4a0f20cfdc` |
| `dahiliye` | `c20df8e4093fe8dbb82e78b691d1d78980f5b8de56630b7a7158abe0643afd13` |
| `dermatoloji` | `fa75da09a2e0eb795a94bf3ab7f4199f6aa2dc9d9f5471c78d754f237407138a` |
| `dis_hekimligi` | `7e5c31a0d662d9fa6eaf9fce9c0d7f90d4ea3ba23f1d8eddbd3cd8c0f25ebf86` |
| `endokrinoloji` | `3b3e879b604de342c74bd4e65cfa38d7d78be22647abe10a7a38adfa32453f0c` |
| `enfeksiyon_hastaliklari` | `f6bb3add0f11592aa97e6012823e23736cf1d60e07b28c8fcdfbafce96cbd56a` |
| `fiziksel_tip_rehabilitasyon` | `0bc6e8c6c1cf07749a794e0bd7893508a1d0672e566698d17c5caa27ad8951a4` |
| `gastroenteroloji` | `d06d2740e47d5c10b1cc247bcefc13518cb03fda0b7c9522f957f934e992f6cd` |
| `genel` | `7587608cbcda61125cded69657a22c8c47ca04c81c541715e468b22ddbb1c06b` |
| `genel_cerrahi` | `f996de8b09484ba356a98d978a2999a0cc4a8ce8f9a836efb288fa40f471daf6` |
| `gogus_hastaliklari` | `09fea1afe4cb5851934684695b7426ada05f1e3c198c48cbc9e3b4fe21e9e775` |
| `goz_hastaliklari` | `d8ff840ccc6850d155b312a484c4324a115af482b257814be55cf084c25a6b56` |
| `hematoloji` | `e9929fc114299a8fbd9a0f3b235919ca002ce9085b6b84a9ae90c865902c2a87` |
| `kadin_dogum` | `3c9bf00b6f543dbf323edca07bf30054f6cbf1d95b7505a1cf81b3d9f1d640f0` |
| `kalp_damar_cerrahisi` | `cd0ceaaa9b6afb310d2749eca6edf55bb538c29bcce60198840f999ef5f8908d` |
| `kardiyoloji` | `f56db793e073b7208c4ac36fee34becef0b9a82a47b6a7bb5fdb8186dbd1fb18` |
| `kulak_burun_bogaz` | `08c19a97e47f36e6b78bea5929a4f95b7409e1699cbed19b1dbf1d7847f09295` |
| `nefroloji` | `911b14c244b85e78b2440b7a7326e429568776a5fd5d964dc7303aa0e365020d` |
| `noroloji` | `6cd75e77b5636f00804cc2029373e92dbe48c6cbc8a94b93961523b065862f8d` |
| `ortopedi` | `51f751f3d0454060558a8a717c0ffc22adbaf6d442edb980cb6f72faf9ce831c` |
| `plastik_cerrahi` | `16a42efd8c7c01d009c1c5be6ab691b431075e2485d27218c6f50eebcaac021d` |
| `psikiyatri` | `53e41caf1b123a44fa572a2e4d5b6f957f16f118c7486a99ed8dae923b341785` |
| `romatoloji` | `f6052451c25bd033fccac92f0387ee3667185a89922754b1e3bb701e1aa4d0ec` |
| `tibbi_onkoloji` | `b30de973486652bdff45d6731f74e75edcc6fe920ca8efd20d754132c6d51f7c` |
| `uroloji` | `fca1a6d36256bee78582656cfa97b6b00b5fa083ac08588f285414c560a47b34` |
| `beyin_cerrahisi` | `9562d7848e9f9662ba441ccf3e9d134b1e9606ca06eb53b309235c3bcb43370f` |
| `dahiliye` | `c4390dbaba7659acec76c478d1871db47f7cc60a90ae44025eb56e9ce6666f3d` |
| `dermatoloji` | `8451476bb7a2924235a53e46fe166593a3d243ade0a6fa35de39eaae2fb8406c` |
| `dis_hekimligi` | `4fd220892b082b7d219fdf730057cc096ca445bc9cea994dc4881a54941efc02` |
| `endokrinoloji` | `439360bec5af27cb0ff9333c66b2106906bdb1dfcbeafe8d5e715344d99829de` |
| `enfeksiyon_hastaliklari` | `64d0b5c3b4269ed7f75949145c82f44fca8ac2a663f37b4af5a4bed945f7574d` |
| `fiziksel_tip_rehabilitasyon` | `4e35328e6ba57c376e62f84c3d353bdbccaa56e84fc1f97e05fb9b3a9f59a0a2` |
| `gastroenteroloji` | `8e2ad428067463603737f514e4931e9a1dab4c17ce269006aba351a416609556` |
| `genel` | `d97299a0cff26102ef8f448ed83e72f93d5d5b42187b1059f0e56b373a205a37` |
| `genel_cerrahi` | `373ab556ae259ab25536ad1c8d591b39d982331fa06effffbdf9baadecb67bdb` |
| `gogus_hastaliklari` | `9ad330692efdea16fd24a2138f9dca819bae445f516c2fc5b47998d55e7efabd` |
| `goz_hastaliklari` | `c57423e25f19226cc5cfc32e711e397f03bd47fb81adb955e1c0359e7a329153` |
| `hematoloji` | `4d04ae484d9b3458e787b71e84cfbead83c8934f4c7be152e6533c22f2b99004` |
| `kadin_dogum` | `52988e5374d3e15ebede804df1433d6d2a91ad9ad4eba46de5d7509676926f16` |
| `kalp_damar_cerrahisi` | `39acb58f868c578e2050013ac82cd7f2b03b9eeefde4ee2cd7fab774f67ac197` |
| `kardiyoloji` | `9bbe4758f7d323065c9dc7e08776e72eb7e896006d3dcfb8d57dfd32a2af05f4` |
| `kulak_burun_bogaz` | `efc0323e4fba74cc7bedf7649b37e166655511fd89941ebec6e3e0f491fb3bf8` |
| `nefroloji` | `e9874c0b3a6c282264348e14caeef0c61cabac73b3549069281e0bb0fcbfa3e2` |
| `noroloji` | `f99c9cb670a78b7d366f2eccb2a9821ff484ab7fc24a4cbd41ba2336ae481d25` |
| `ortopedi` | `579363502b95635050db51aa540306fe3688218bf963c604505562170c7b8033` |
| `pediatri` | `2f99dec6eb5d8c36a2bf1d95c6a9098621bd1e39394ed4c2bc7e4e7c419387b8` |
| `plastik_cerrahi` | `d55025bb7def4b9fb38a44e823348147ef816b2eaea3adbea61133397586e7f7` |
| `psikiyatri` | `195581a8bda88f5b3f029f0c9241cc309526955e8e0be8763e8db290fa67ff33` |
| `romatoloji` | `4d3def15e2bc02eebd97b30963ae96b1b358edfd337e0fee4bf6bdcb2eb0c361` |
| `tibbi_onkoloji` | `bec190592f235fb37a0afe0909a19e38d7c737681bc33aec7d2be81b755a9e0c` |
| `uroloji` | `cab1293634cbc35cbfb301ecfe7ddb68c0065bda4189b9f55ec11a202e504f02` |
| `beyin_cerrahisi` | `fb1fc810a2550587c0194df29249130d90e27852e41e8fcadfc2abe7ff87e60b` |
| `dahiliye` | `11b487bf64b7326fb81f0141507572c79663c995f9acb8bdb68490640bfbffb1` |
| `dermatoloji` | `f9146f3d7fafebbf3d1616877f7f932babf23fdc172119b34787e410d8f5a4d0` |
| `dis_hekimligi` | `0a9013a445c06e513b3519146dc5193504a47065b1fc76baf426e2bae6cb5d4c` |
| `endokrinoloji` | `f7b23c7832b21ca57216af2e987d2a35504552be9127a2469a32be9ac4f0c634` |
| `enfeksiyon_hastaliklari` | `6c2ce2be2fd468be35e3e97e3407d1e10ad948c9fa8a5e4a54153dac31862849` |
| `fiziksel_tip_rehabilitasyon` | `3ca0f263b5be33026e7e50ebe6add083e5ac195e628532325dc5f2e5e7e09537` |
| `gastroenteroloji` | `492f27610ce897353167cc67c4802ac5940ab7c4e19dd17bd4aa3431dcc115fa` |
| `genel` | `0589a433ea9595b03fc32ebfceb9cd34478a1368caac336a6bb8c51053d4e76a` |
| `genel_cerrahi` | `cdeb36e90fe186542dc70808355b7fa22f3593422e19c7392ae68b90d17f77fa` |
| `gogus_hastaliklari` | `9b3dab7c3fee1b4bb49b00ea63258a4575a1731c3ebb4b7f8947a15c4d1c0e7b` |
| `goz_hastaliklari` | `b9e1e363f3108b261d11c5fa6867e3156090ef597c33266874dc56ffeb5e72e0` |
| `hematoloji` | `c432737dc494937799eaf48f15c4988ceef29c1cb9d297fc875edc59f84d769d` |
| `kadin_dogum` | `14ec659a3224b9d151c578248a52354d8fe8b5cc9986b358de05f6f03fff8dc3` |
| `kalp_damar_cerrahisi` | `ab3009f4ff85c2e6ec2d38d60e7741c9ebc4398ce0e7839a8278f49c30c620d8` |
| `kardiyoloji` | `eb589d0d3f156b1b44a5aba2612b405fdaf52276dfbb36f816893bdf4dc18c46` |
| `kulak_burun_bogaz` | `8329166a122d75223456f5c83a21e27c9412688043080f72fbd3cae08d86ed27` |
| `nefroloji` | `4469f3cfbef01f47fc4b1f30fc1457b36d939773551d1823684fac286a9cf24b` |
| `noroloji` | `7e2aae55c65ba069fc726e092b88223cd95a5e8b8d573b8f998feb469b4d8f2d` |
| `ortopedi` | `39dfe9705a6674cc7f8b48530e5fa5232306fcd142024f05d67c6e9dd4281973` |
| `plastik_cerrahi` | `d82452b94dc8b6ef78cd5d4e0353731d40bb6a511d665717945687659185acf9` |
| `psikiyatri` | `a0225f2ded08fc87c5921f466b9f902a59974c242cae512158d5c76f49c95ef0` |
| `romatoloji` | `32d08774aae30b995b34515ba4d0dc89d74db7a82ce771c138402cd94b078a1f` |
| `tibbi_onkoloji` | `a20cca723bb11895cc2aec59a26c62b569d18068e7e89aca9f62485e0c540e7c` |
| `uroloji` | `29ec66e326c63e740b2a74801f99a2bf8ad4b1433088c59796db89fd37e3cd9f` |
| `beyin_cerrahisi` | `ffa5e364547ff55a8f9701343a03523cb8b83801e237c5f2ef61bf8125bfcfa4` |
| `dahiliye` | `85655cbbf5862e191aa266d4e5e8485d4834c1ee83b66e5eb1491cbaaa645786` |
| `dermatoloji` | `ad549c34bfec115ef893d5ef912ff18ceacdd7128dcda2bc1bad0b088f095675` |
| `dis_hekimligi` | `37595e2298df5c9edef20bf179dd4efd5db7b448c8a4bae822410190aa6e08e8` |
| `endokrinoloji` | `1f431987042a62af80152d1c338021f7f9e81900823ebd432068934555117867` |
| `enfeksiyon_hastaliklari` | `1964dfc9557dc2a4fb2c1d15d065920df1513d879818516f55ec6b877e8e5263` |
| `fiziksel_tip_rehabilitasyon` | `87f65334ed694f4fee993dd52fad791eebb4a9b6cbd083900163c7ab67dd785b` |
| `gastroenteroloji` | `b3bd40569adeea67e0e800166c365167ae59ea354acd06e1d32a7dda7aedbe64` |
| `genel` | `9958d18ab17ccb9a68d16fe7c34c690e86b0ca108716ae293619a21d84815e2f` |
| `genel_cerrahi` | `7d4e0e722672b792f3286eb9591e820e0a4595b6f7918d08eb414547c3582cdc` |
| `gogus_hastaliklari` | `4afb7f4d6017ebbda6699bc4d6f0a92e4e815c854a2455faa7d40cd1e4b2089f` |
| `goz_hastaliklari` | `cd30808b2201d8ea62385c27da51bc9ebd09e768a2ea371726e11f8841ff3f13` |
| `hematoloji` | `148dfb9f173dbea6273c5654834b9155c594d723e7e88e7b2348cb9d63c0c3f4` |
| `kadin_dogum` | `bdbbc01979d292801e7a586ccbd3b1d726748b9f52c2bc5903e801cd658110ec` |
| `kalp_damar_cerrahisi` | `c05b90d0320ec0804d10c0c3c0a5cc5227039d7fa6bcf0ce125bd2002e8036ed` |
| `kardiyoloji` | `658e210fc01ca50874a67dc482dc61a92af9a55c573aeb878df05036fff1b4ea` |
| `kulak_burun_bogaz` | `e18dd2536861a43162de934d22b32e13e4bb5dd61e68d737bf3ebfd4dce3326a` |
| `nefroloji` | `e7e7558686ec255b22a9afc76bd7a87a011af7f5e729dc9f5bb8aac56097e848` |
| `noroloji` | `6b7392cb82706ae9432ca0fb67568995b25c8c2c1742ecd7656b6a8a228fc29d` |
| `ortopedi` | `f6ad4e9dc08fc5cf93d98bd8884a6cb399a2c908d541b7705df00c32c9cc60fb` |
| `plastik_cerrahi` | `dae7ab970e45a92756ac3d11771bada13adadd8feead61648c8c9cc18eca19fe` |
| `psikiyatri` | `5db512305c9666d3c20bdae58137c7c8296015ae4679adaf795a4d767187fbf5` |
| `romatoloji` | `002b6b22aa28ee41d718333efef3a163fe237260cc7b62cb1472f6bf331d82f9` |
| `tibbi_onkoloji` | `6bd95043a420eb285d3d03df88a5361aa1d65cc3218afed19f2c62cab5231851` |
| `uroloji` | `b0e839a861b213b7de72c3c820556a73c6bd4b8d23797bade3b3852c02fcdb1d` |
| `gogus_hastaliklari` | `e59df2cb9f0818fcf76d5322d339b8fd0c752a8fa20e299cec76adbbf7266b1d` |
| `kardiyoloji` | `adf94afb0c9e2129c551a783ee8e48a04878375f2dd9b67c8c53248f9c819f3f` |
| `ortopedi` | `923286e4f70bb00345dd7798f74ee4430a63c55abe32dc20d3e45989f74df3c7` |
| `uroloji` | `f0efea05cc9fa516c37cf7100ff53272e4692e13b8b2492924e0e15d17791a5b` |
| `beyin_cerrahisi` | `287ad98f7e9781c5e51d811c0999d0e7ff19a0a8d30d76050965aa19b5e21625` |
| `dahiliye` | `f9b478c8fe402aab9638050ad066edc7be94734b8144310b686fe035d7825b61` |
| `dermatoloji` | `2ea78312fe27b3547d0fa5fed87b907bd83d5c5a6a79471945e0070b20747521` |
| `dis_hekimligi` | `cbd9d5efc46f89d31dc83887ce93f4b6620d8cbcf6e31b7b0f8c3c6194cd9f5d` |
| `endokrinoloji` | `2c187039d51566143eb612152914c06cff01ff8efbec25cb0e6d261038130ac5` |
| `enfeksiyon_hastaliklari` | `091098fc8aea9a05b571d914b24135a8bd113a7c14f8ca049602883e989a92a6` |
| `fiziksel_tip_rehabilitasyon` | `bf9c6b4e02f50dd8d2a1929df4deab3d40ddb49c52214635718c1f098d95d88f` |
| `gastroenteroloji` | `3f3a729f3845d38b6265f4eeeed2d235dd2f78cd98667b22d472957eeb568715` |
| `genel` | `5a0f8a5ff0791ceedc2b8c850c586d0a0e7bfd8c486c3e911d23cc17ae6ffd79` |
| `genel_cerrahi` | `150bbd8f6f5e76be45921c07fdd8c5a049bf1e348a5cd8595ffc154ca82289ca` |
| `gogus_hastaliklari` | `89834fb29c649260fa92ff3a1d910e8a2656b2ee70bc261ccd58f2fa05bc5eaa` |
| `goz_hastaliklari` | `c05dab426e2f4983499cd592455142037b3e8a582d6f5f11b874b3b7107db52b` |
| `hematoloji` | `eb0dbc02a4ee9464c59e0cf1070bbbb305b4d1b45ff1592fd05ba4a807b9ec63` |
| `kadin_dogum` | `6ad2b0936d46c0699a2e134c985f67006863e86d19d1980302c27dcb95fcf13d` |
| `kalp_damar_cerrahisi` | `d2568e018718d29761958689d7f55f57a49bf83f46315a6c33444bd212dfe59f` |
| `kardiyoloji` | `cc83da31f6d26fd68b2c48fd29b3318e98ac45560efe4113d9ee3bde580dba01` |
| `kulak_burun_bogaz` | `e18eca759c419287139f7cf190c33a8fed39da0fbb32ce785f95eef7c0756b0e` |
| `nefroloji` | `0015b3b7aa1e7dd7a93baa1d064141204b57b62d657584cb78fec186fe54f62f` |
| `noroloji` | `5af99e017b661aa4f5dbcde8f51cf2f4621d0dd3cda7a2f25d4d2288eda058bd` |
| `ortopedi` | `dbaff8f3b9fe7b03bb2344a2336c8487d7245b59b59d971e918a7918f7ba6620` |
| `plastik_cerrahi` | `bf14fb232d7b734e69ef22407cd2ead1837673cdbdd85e378874caca1d636055` |
| `psikiyatri` | `5a0a7246f53b3ef5e2724861f311d068ccc38e38c1059cb49376d4f8cf7266c4` |
| `romatoloji` | `3ded3ed1135c98d3e00cda70392aff2a5fc773d052a87fe2ef4a4d114e8b5524` |
| `tibbi_onkoloji` | `b7f8d3f0d21ae224426a80e4e953acc32e8b3b4469a29ed24f4970d6d70fbe6e` |
| `uroloji` | `b0f099806c78a93f025d816491bf367dc6d59784f472a1fcdc60e48ec428c61c` |
| `beyin_cerrahisi` | `09bbcc863860fa6fc65217c85975010f6fbca0457ac7ec8b2833abdafd0d62ae` |
| `dahiliye` | `f0f73eeb21b014d63706ae649264cecba3220387a5dd49cc41eec310d42522a7` |
| `dermatoloji` | `ea17869f86eaecdfaf13b7220529eb72a30665c6241c43ac23080252e69be90d` |
| `dis_hekimligi` | `c68492d6f3d9c5057888e945b8d0000ff7087d861b84dce24aebc407790be446` |
| `endokrinoloji` | `527a6d08e3dc49e49ca72a193529e4b7250706ade7f6a88814c9cb6347814da2` |
| `enfeksiyon_hastaliklari` | `22320a460806c983563df2139d79e3cfb962b7bd563e030847cf300997571585` |
| `fiziksel_tip_rehabilitasyon` | `ddab253621e007c2b7d74c492f3c0f7b247c398fdfc7113e521867df102fa2c6` |
| `gastroenteroloji` | `22893432e6da337719864255be0d5f6fca152d4a2d3e8cb6e19be91c1aee5a78` |
| `genel` | `25b14ae6fbe85b856ba40253d3a39a0ccd69ac6a3cc935c0caf448c1888d37b9` |
| `genel_cerrahi` | `e3ecd7dd695156645a34066fa07a7d37333b3998e6f8a24b7100d82076a357e7` |
| `gogus_hastaliklari` | `d4e94b0b621427587f767b557050137ac86060d87ca611be9ab09a785215df9a` |
| `goz_hastaliklari` | `b47f0c9009e5b817438b634fcc1857040fa7962cedc2599c8f9d1222a32ab407` |
| `hematoloji` | `e7e2841c6cdd975f0dea1eb9f004a9c9414b6d1234813b61708f81aeb2a9e691` |
| `kadin_dogum` | `f1ac3550c7bc2202f71645b54db530315b24314b1d3ff41df31abf10ddd7ff78` |
| `kalp_damar_cerrahisi` | `33695d346c52bc844080e1fbb8a6d8ff1e323bd4674cdb2a69affb09e2af09e1` |
| `kardiyoloji` | `e1450c68dd0ea665d0f0b9706d7aae6b8a12522bf291ca5f61928beebb1e86a8` |
| `kulak_burun_bogaz` | `df68e21ddc957a6e7dbf24020017386f1980b711e65eb358c6cd19beae117edc` |
| `nefroloji` | `e4fd7ec299b183c6fe54f68a56854136dea752adf39ff4b545b65f0464b1a3ff` |
| `noroloji` | `4572f2a510e25dfa3deac35f9113d6823837ba4223a7c3ef4c892a9d7bbc76df` |
| `ortopedi` | `315472ead221c02e593325464a297b042a376613fb2aae6c1bc331e4444605f9` |
| `plastik_cerrahi` | `b67e226f3ac5875fbe3283e8f54df0b6a6560b1bb79bb7aea472b06fc5d2dc07` |
| `psikiyatri` | `f5dd89263f457d61cc7b1f9139ff9d27237b3d4f7373c86f2699f8697ea7df70` |
| `romatoloji` | `e03fb6bdbfdf5c9c43bb7d0865cb315a1d3fc7c90567ffbd61006604712841b8` |
| `tibbi_onkoloji` | `db900036bf298140241d024b83b8afc6a45308f1332b6da2ecf1a131d421b9a6` |
| `uroloji` | `d3c07464576cb24a18feeee925d99f369cd9777c2bb01411abd4012b393173c3` |
| `uroloji` | `870d9b189411b987ff22d45ad3c047bfb4da3412a4d1a4bd01f5b3eb9bc8d9c4` |
| `beyin_cerrahisi` | `9bef9e4f2a4cb62412df6cac35aaf8077e6b16a30ba265f926ccca396576176e` |
| `dahiliye` | `29b0021e8e066dfaf80b2848c48eeb2632676f83bd57201b43a7a6ab63c197fd` |
| `dermatoloji` | `569206fc70e8d1666db6259698e6cbc73c3c996cbe591f43a126ef006551f85d` |
| `dis_hekimligi` | `f7c8009445cc3d77c0e5243b6b756cae6c4259afc06c5fdd2544c4946369409a` |
| `endokrinoloji` | `2e37881d2c586ea320dcf4d75c8a040abc774c2acdf459596acc9ddd184d2486` |
| `enfeksiyon_hastaliklari` | `9d18fba17ca8860bdbd8e57ca3d5d955bb9862a93cac3a298fb3f6f1ed879917` |
| `fiziksel_tip_rehabilitasyon` | `534fc741230e860ad4075f51b5249ed0506373e7291439347ab4c0a7c3bcff80` |
| `gastroenteroloji` | `a4f09f795cc061bf6dd1c6d4d68463a0fd88b4ab5634880ea4ede5083206a14e` |
| `genel` | `13e090e2becad3c68fa89dca7750eb6b08ad342f41a6abf7d921e4144e6560ed` |
| `genel_cerrahi` | `d71ac786d4451860217283d6e2a2d560bc353777c613aee71dde7c016a59c60c` |
| `gogus_hastaliklari` | `8c9f8bccc837bddc7b86a6613cabaf998c1bfa1fd269823bc17d1aecb9402a8b` |
| `goz_hastaliklari` | `ee3eec61b11aabd33e4074ea9748d2df3154ec448b3bc7d4503bb866014e291e` |
| `hematoloji` | `716656601c0cf161789fcd2c80cfbbb132d06ea153ee24db26c91752152349a7` |
| `kadin_dogum` | `e32daefb61b6c858c3f21eaa8057dfe8fd1fa01c793b993932cdfa4287c4bb9c` |
| `kalp_damar_cerrahisi` | `a196e7946431821aad7b22a040c26169a9cabc9e491b2ee0bc19eb1d08c969ab` |
| `kardiyoloji` | `800df83f7e2d153563e5364df626c1899fd098a08ec7bd75ac801a76e98e1b7a` |
| `kulak_burun_bogaz` | `6d54ba921589fc21221655b88c370f4a67c7afd8ca104826cbf97ea902fa7936` |
| `nefroloji` | `5761e8aba370d4426ee418d8e4f23d2564b0f713ea1f8fcd7627f5f9254ff19f` |
| `noroloji` | `b6d3303e8fc3464d92206c8823eec494affe5546bcc05fb7d315bf779e4b4d43` |
| `ortopedi` | `3f1a260c42976c06634182a1b3af145dad6871a62138865c58fd6e7ab15d9e50` |
| `pediatri` | `2f99dec6eb5d8c36a2bf1d95c6a9098621bd1e39394ed4c2bc7e4e7c419387b8` |
| `plastik_cerrahi` | `b0aefccf52912b588f7592065cb7a024f763abd8eeaf2c21b1dfa969ef8c3a59` |
| `psikiyatri` | `e9188c9e5ef22a6a0ba97258a2a1e0ec45108327a3fcbba6ebb4f3769b331b85` |
| `romatoloji` | `2132dae2760675f450693c64b5a88324522b02528f35c59c5edacf69dd3d27aa` |
| `tibbi_onkoloji` | `0598e91a324a5e2fd60932c152b0668f4a758697443713a83c29f4615f92bdc9` |
| `uroloji` | `4727606205ad2fe8f33ffd48714bc6d72f901bdeb9cdb08b637cd177d8e80da9` |
| `beyin_cerrahisi` | `60cf0ab16c483a7f3c1d5665c874cd4c2a731801cd258d234ace18922deccea6` |
| `dahiliye` | `27cbdc7803cfc52ae0d4898a18b554473584498df28defbfd91453e98eeea91f` |
| `dermatoloji` | `a07af1c0e828f79114494d991f115c5d4f1e2589d13c193f1e3a9aeaf879f745` |
| `dis_hekimligi` | `0bd430cc023a9c34d0e545b6bf841bda13f45db95524c2c9aaf864c3542c32b3` |
| `endokrinoloji` | `ba55b5b8ccdbdf221997dd04a3abcedb6230407523690a61923e7aee9ec26c81` |
| `enfeksiyon_hastaliklari` | `b60b0b8494070cc8261948fa0f4a4bd5c21fa3e03dc745104f7d03404e968bd5` |
| `fiziksel_tip_rehabilitasyon` | `0bdf6b1c350ccc83e1cfe58db6d131a959ade1f0ff50473c87e3cd19b44aa933` |
| `gastroenteroloji` | `b6a411fcce5d9032773f581fd53ace52b8c6a36aa6686c494aceb47152f43d11` |
| `genel` | `abb6fa9c5ef3d263ce0318cbe77e41fccb992b2c73fe404c8783582d0bc1ab04` |
| `genel_cerrahi` | `48048fae27f3adb492505eb3b3aa40c371810b48a4d8557c570a62fc2f927efc` |
| `gogus_hastaliklari` | `1381e7c20c9f4c2490d093e197e4ac722caf5e4990090abd9bec24c715fa36aa` |
| `goz_hastaliklari` | `04c8836a6d6b552bf7613889d0ab86084e6d6dcf0e81aedc0ac089142621cf32` |
| `hematoloji` | `28aa1c28ad7d40de0dc69457a23d277fde609e76bf2f2ba61d17a02c8b4e227b` |
| `kadin_dogum` | `f444c753cc5996634ceca1a5b8531fb19cfbbbbfe57946af314f6f8244bf89d1` |
| `kalp_damar_cerrahisi` | `a6a2c814bb225bc5cce54d6db23bfc4bf029ebdbc51ad68970ab9acd7a32865d` |
| `kardiyoloji` | `531d1c958fd8c9e183ee19008ca999da134ac4207d949bd44b1f439deb0c7d31` |
| `kulak_burun_bogaz` | `ad682471d0890dc98975eb2ca6925924cba9fd6175d6f7ce5bdac3aa8f3c4456` |
| `nefroloji` | `dde808f36868e1418282893d72fa65ffc13a4b4ff81b3c399dd39b6f15484cea` |
| `noroloji` | `057f41c436f6ad9de6d1c2bb6a077f3305889b20163f8cbb745e3da4611d95db` |
| `ortopedi` | `36e49b377e3496831e5ce4f976ca796840554f9d5f66881eeeff068fc4d59a98` |
| `pediatri` | `3cf4fd73712b7a4447f765ec859819c837cde14882ba369fdf2e2cfaca18d74d` |
| `plastik_cerrahi` | `0003431d7d2d26bcb8515564363ca5ce95c7a09f1b3c3f812c304b5d0665b042` |
| `psikiyatri` | `b1ce545a7e32a3a7e8564a68ca35e4de3fd700ebdae7557a9ba87c1a34500a38` |
| `romatoloji` | `86be0e5538c622b6fd1abf55b250f1cb5c54f4bef4ee22b4252688838b9c977d` |
| `tibbi_onkoloji` | `ca223ad9a7d9b7477aa120e61edd75c0520894d8f6e87bebed38b53513688af4` |
| `uroloji` | `4b5477d82a310d3244024afb9102977955d0421e7e8c39ff450c897d0af0b80b` |
| `uroloji` | `a1731b9daae6f01206fed474002d2848b603c2566517a8023fbc89c1a00b5dfe` |
| `pediatri` | `f7a8a22c4577efb0c0ef67add89ac6f78aee78c49cb187d535bbdef078fc1e6d` |
| `beyin_cerrahisi` | `067c8832d4e4d7ddb54fde15bd18b63e2040400e2e14e22e12e342bbd7ee22d2` |
| `dahiliye` | `dbae5d0f200e1f5bd2e9f119e10b9abe0d4e7d4ac32fe7f9428b81915de5d89e` |
| `dermatoloji` | `3f826b44be5e8c958b15131ce3f85bd50fd4d9bdac10d10922d51d66127146bd` |
| `dis_hekimligi` | `99680f2536e509aca7dbc36ee4206447e1b73b6cd5ff258a718768a7b7bbb682` |
| `endokrinoloji` | `f06b685e9ba0a75ae7d05e44a55e1b75e3b3d47cbfa2de76dec008ab10dffde1` |
| `enfeksiyon_hastaliklari` | `00c1a2b28fc4bf6a04300234848e603a1e84a2c129e6496291f4db710c89ae1e` |
| `fiziksel_tip_rehabilitasyon` | `2f511afaa5429f2b254a1349283cc026b9535cdf250c673a53d052289c1f68b2` |
| `gastroenteroloji` | `11510440cfd2b85f503385895e61bff492c2959fcffc0d3f659f66ec92785b35` |
| `genel` | `ecff6f60c4a10dda52f54df1a49b7d3c7d282021bbab4c16631aafb5a402e065` |
| `genel_cerrahi` | `9a5c60d8248a5086cec9ddd339e06ac34c146d203b9d96c50e6f4ee3d15df194` |
| `gogus_hastaliklari` | `42719e79428a972dcff6ee4c243ad978cb37a8bec41b977a3154c201999ab74e` |
| `goz_hastaliklari` | `27cabc01812cc5070be81f0da26d9a55b9a20d532b680440148b2a630a28bb33` |
| `hematoloji` | `89bc2b3185e9a624c61344a32521b27f6e46488c296b1e65b1fa9cf44e9b8ab5` |
| `kadin_dogum` | `65d16c7648e105a9251e6caa2e9da8bbae98c250df3e9ed023b0b0a53e6194c7` |
| `kalp_damar_cerrahisi` | `ed4cf290194d23f1a9c019667574bf2bcdf0f49cf4c0a7919ce05aa8a87af743` |
| `kardiyoloji` | `fef7adb545249003acd56d3b83b64f189974f0bf5088671c423ebb8f8e4ab0b5` |
| `kulak_burun_bogaz` | `0f517058e726e3c982b80096d7e92a74ba4af100f0536aa9586de252a11724c0` |
| `nefroloji` | `b3ff8f02d62acb532e2398c0a27ae4c58635709475a316b5f44beffff23cb00d` |
| `noroloji` | `c709e96bb5c4b5dd6849c0b0cc0771c7dc7adeb546e48feb13eb0b434fbadc31` |
| `ortopedi` | `3ae61fd04ba742ae5a6bf86711894cf3ce1e95b73ec1a667dca890365bbbb55c` |
| `pediatri` | `9009f9b75388a344ec7d7db4643311fad404df5b9bc668f9b4cbe7404c7fc7cd` |
| `plastik_cerrahi` | `1c258213caca83ac2547e2de3b69747536d9003a8ab4e38fb3988ef033161933` |
| `psikiyatri` | `00d02c32274cb6f84b8fc9d08efb97b6b7f4097a26f268ff3880cfbff6908f1b` |
| `romatoloji` | `5f8a16ae1c2ed2c6688076afc4a1eeec2082eaaa6f610111e9a414ab2d2e5b17` |
| `tibbi_onkoloji` | `1b5976df81630c6fd609e538f93ea42553cd517a6fe2111e420ffd10197daba5` |
| `uroloji` | `1458cf34f76f18e28ab8d3b2228bbfb10734b505025a4b0d498ff88f16f98545` |
| `beyin_cerrahisi` | `b6e97b2bf33ade39d05ca3a42233b35a53eb6c1d4a92ca5eb6121bb424c1fb5b` |
| `dahiliye` | `f55fb60598ba4843ac3320b7db4d651e63a69cbfa34757dfc121aa2cea7a5220` |
| `dermatoloji` | `0d004c059d4788342a87801aba40466aa7b57fc8f4756d72834244e4dda11422` |
| `dis_hekimligi` | `7e4df2208813f55fbcdf5c68a497b26f8faf8c1c94d1379732414de5294b72bd` |
| `endokrinoloji` | `4c20fef004c3516a93bce432fc5184a2056043f73fe8a0cc786a9fe99467b9d0` |
| `enfeksiyon_hastaliklari` | `c39e535ba327cb117b32a1d1d7a9b8974362281487815bb088e117d2aa718e9f` |
| `fiziksel_tip_rehabilitasyon` | `9ed2d978df55a113d1f9805b83407d97317787e0483da44859d4ab24db26d897` |
| `gastroenteroloji` | `ef2cb404dcb72b462e3a3a04c47e786b571f66666300571d423f6fc014cee18f` |
| `genel` | `f8b572037e7d8dbba1415c45c1e7a782bc66e08c7d54bac92e41b82c867b6c98` |
| `genel_cerrahi` | `503638c894b0b716c90d396558ac1781239f8f4119e78ffa1d8b5827a32747e6` |
| `gogus_hastaliklari` | `b5b6c13d83896a6034236e17e4636c62a2f97e0b31e91ec9104c251e81ffcf38` |
| `goz_hastaliklari` | `c36b5989679095718dc177efbca6783224dcfd74ca398ca8b96e2335a8ff2936` |
| `hematoloji` | `105c383694a215db907ef7bae6a6c69090c7eaf94416361b6d541e0c6cfddef7` |
| `kadin_dogum` | `a527eb50fae0b38c4ff3b2d92777df0da4ba490338b292d88d7ac480f7065abf` |
| `kalp_damar_cerrahisi` | `b98ead3af7822993e7d985a5697d4b2ba77a5e56e511c1b8a55b8b94144b669e` |
| `kardiyoloji` | `ca38c49a153fe79bd786e209c2bf74cc09becfda1dfc4f6c6cdd2e10649ab9cf` |
| `kulak_burun_bogaz` | `1fbd0c1a6c73e29a27929c267d18696b00193aff0b370436ab94c6f2ab1dc22d` |
| `nefroloji` | `1206a26fe20f1502318a39bd5ed290aaf3d62cc71a40ba0633a40fc3f1806fed` |
| `noroloji` | `4beae8efee25b0ff4b350081afbb4bdb099a1d64ce6052e3ebb8660a05048b50` |
| `ortopedi` | `4304a593c32130c16e4973998f9e9a0a5a5508d7df6451b82507d4336ecbf7a3` |
| `plastik_cerrahi` | `01d8ebc8d8b3180bb3e00531bf86a69c7097cb2060aca3d0a91a18f8dd420626` |
| `psikiyatri` | `d43cd1f4182a8f39d9910a8924cfb82115ccd217c1c45abc758fc2e5a42fff73` |
| `romatoloji` | `2e5897c2bd2db33e58fb9c22254e574199e61b5d8a6d9a2fd93735c32915d3db` |
| `tibbi_onkoloji` | `100e9febfdfedf42fc8b94c8a33ec54f407a835b767247d608e50d409896a6a2` |
| `uroloji` | `d2427c4df5ffddd32208623d23339f32b1a8ec93590a823a28967342140002fc` |
| `kadin_dogum` | `c4a0dcaee2413ad509d6d752ad340f23e09996527098db4acbd1f7d43bcabfde` |
| `kadin_dogum` | `378155c8c5eeda5b1e4f43f98ed0235a7179bfd39219a9432092987959ed5ea6` |
| `beyin_cerrahisi` | `d43fa62e5c6ba90266d45f0e22aaa1fe4c1a7a2114b0c12072c637603c7b94d4` |
| `dahiliye` | `494f5f2232d99b572300e2bf037aba31195adae40f3184d7104420f7dc321558` |
| `dermatoloji` | `8e463122fbead0a5b16704918a0dcf464e361edd6e7fc7d16d5d4c4d572cb083` |
| `dis_hekimligi` | `8530544bf8932e66a8f7fd2edc4c8f0860c4c2444034946102e6f527c06a8bb7` |
| `endokrinoloji` | `4fd32ff3ca1d03b752154f10e5eaa2cf62ffd89fa93d3be95ff526cd3a17d010` |
| `enfeksiyon_hastaliklari` | `824faeba6de3d3d51ef3d42e4a783a20cc5c4e2f1c15abf1dd37e6810b0ed8c6` |
| `fiziksel_tip_rehabilitasyon` | `b162bb384d3e3ea93ea18206c2639f8b549e57c7fbd21d28d481ad2a3154eb28` |
| `gastroenteroloji` | `c83834b27e7694290aa844b22ad90aeebcc696aaa2168181c48124802dd2fb92` |
| `genel` | `2d9cadcdf93c762c02f865e6673deb8029d230437f2cde22c232c416c447475e` |
| `genel_cerrahi` | `b29351bce03193be6ca3d7f3a13d1b7cb0aa60823887b4d89a5554c64d171305` |
| `gogus_hastaliklari` | `24022d6aa412f3eb6689c157077c4cdb36ad8f6c497b432c36e963eedc3c2b66` |
| `goz_hastaliklari` | `ca85cd2d0dfbee184427a1e0040f35a46e6673961543e42263c08111f2189eb2` |
| `hematoloji` | `1c1e280a6fa35269f36ed51c905829d6e4979bf5cf3bea750f65fac8652e8fe2` |
| `kadin_dogum` | `8896092caed5d19d4b5eb0ef7e1e87272b93a466aca1160b32b64b0e5354906f` |
| `kalp_damar_cerrahisi` | `c44bdbda010f4e4399128a8e02a9182c9c5ff9675b028e71251511533f08efa8` |
| `kardiyoloji` | `b63d895539415252237d1c6ad3f321d0a5cff9b7838875558821c045bf599051` |
| `kulak_burun_bogaz` | `617acef7c929789a3467b1fc05eeb1b8a7dcbb184c209df0a14d299b1843b4a6` |
| `nefroloji` | `169f01faaa7c2b5260227515cf8cfd74f8bef22472828c9981ee7cfffa93aa71` |
| `noroloji` | `9dde0f063aece2f2b4306ce996c1abf9572ede8ce129260360b2be1b3f4accbd` |
| `ortopedi` | `6ee5ca7953bc80959c6448617b799d449cb962647959787b60711337b21b1baf` |
| `pediatri` | `46540cde05bbefb8bd820d607ce35aa784ef5ef717dda469e3ebae4c570058fb` |
| `plastik_cerrahi` | `0e5c1a5a6858671ba31bffb6a589bfe966cd2ded2fb5dbdc1e04b987e0f8986c` |
| `psikiyatri` | `97d475ece73f0b2c5873f9baa721cd51202c7b5c41a5935b8b9194ce959a9d06` |
| `romatoloji` | `e9413ff8e7c9fd9bb381836366edd54aade5591e12a66409b7431ae0499e3579` |
| `tibbi_onkoloji` | `00e1bbb29fe72a1ead9426f4882d8045dd5db8498c918f5cbf83ea5bdd242733` |
| `uroloji` | `b49b5d92c1e9b8b4aa1624eed6f1ef474d1451823f563cdf16f5ca73b575a9d2` |
| `beyin_cerrahisi` | `6ed6861e34394f02c07d16e182b91d73ed4ae193796b7ad0af6660f75c46dbc2` |
| `dahiliye` | `406cbe95812950505013dbf5d9ccf957b26a99879611d155cea493708002aea0` |
| `dermatoloji` | `512b1ef429ab8ac9f0c056bf07c41173c6e909c6742d213a0d120f452f8a7ba6` |
| `dis_hekimligi` | `8a923f029e2203eb5e5964c1594a2a510d786fa4314531accb68b7abe78e1120` |
| `endokrinoloji` | `956ded05207789159152579e65b4d941e8cf92a5e7736c46691facb2bb45ec04` |
| `enfeksiyon_hastaliklari` | `de23b4c8208f61a39846a084a8037f4bdf48fd0103f4c9e885cd975e5259251e` |
| `fiziksel_tip_rehabilitasyon` | `f27d8829510696c2299956dda848e2f1f201811c04a8ae37c9793494e52e87c1` |
| `gastroenteroloji` | `aefab75dc6b86ea2532658a280ba75a346e2bd6159e023d9617ccfea06af0955` |
| `genel` | `3accd813e62056dbcaca3dbcd6525fba5cc0b1f1b3dfc3fb6694c2eba214889c` |
| `genel_cerrahi` | `4ae3c56ead2d28d5e832ff1526291c9835275759fb1b4395d65995b6664ed66e` |
| `gogus_hastaliklari` | `c074011c7db727714e5c6a6585a70fb0fb15ecf53952dd4bb643a1d9e7cc454d` |
| `goz_hastaliklari` | `405a31d5300ec75b90141b4cf6152a34ca15e3d40d8336e2a824e16666a34ca8` |
| `hematoloji` | `be33e52140d01ee4712486b8c51e534d23524ebd646e2d762806bda1e8c06486` |
| `kadin_dogum` | `165702bee40cabdb1c3e9f2c15eb88444b167c5c121bc6841e5d899b1cd66183` |
| `kalp_damar_cerrahisi` | `7e303190d6b7409de6d7bd7e695b4f4c653f7af6ad7e8753d0bd71dc1db6542c` |
| `kardiyoloji` | `a263cc11b838fca882c46459d9a707e8532c3f929ffa3207ce17ada4910faca7` |
| `kulak_burun_bogaz` | `d6b31c33dd071c33274ba4ba99d3253715783b8780be6ed90457fffb95fe2a2d` |
| `nefroloji` | `af8fd2394b5a3bd634ae7d20eaa99808a702b6d639684f2c9ddad75521501b64` |
| `noroloji` | `b2290bc24cce70cdc19bc67f107a0f91a5479ce9bfcc94b9cb95de56b8f70909` |
| `ortopedi` | `1ea4b46a90b0244a64c6b6e8e8ca6f19b73e2e3fb26d027a42dcf0fbf991afdd` |
| `plastik_cerrahi` | `76a556d10f438deb34022ef777d31658a0c760400e0636c0b44f8b7306aeabde` |
| `psikiyatri` | `083b28603f3b6a88ba2916d120189f48a837e36c732f2b5b2f325307eb2b5dc0` |
| `romatoloji` | `66f9d214729b947a9a52fb1b2a301dde2c53516f1bd4fd599ef0f13f72bc7f4f` |
| `tibbi_onkoloji` | `3170735401dfba67b2fd65491bbf971d094f25035433df96a7c0c0aa6bd2f267` |
| `uroloji` | `f152e5b8c764e2ca4c08c75464846ad5fa193af7325134a236d0b41901840d7b` |
| `beyin_cerrahisi` | `45c47c2986a4bc77d56982f5cc101488a63126fc7979fa42a615c961f8fa346d` |
| `dahiliye` | `a64fc775c1e9ac7f2b8e4f0f0786d05f6b69e1eb97b8e879cb7f427df5579ea1` |
| `dermatoloji` | `b2c4dd99d73ecd6a9952686653c9eb23f6af2392d61bcd747f168387c711dc97` |
| `dis_hekimligi` | `6459e960f85280bc9526badf018e3479288e23f086fb340f53789a668819f257` |
| `endokrinoloji` | `6c22615dd3e81a7673a4bc1dac2c540204d151a9974ff8c85940500d518e5778` |
| `enfeksiyon_hastaliklari` | `40918f19c89ff4aebaaacb34c3275f8ac63281a4842c0605bc4cbb20ee27de5b` |
| `fiziksel_tip_rehabilitasyon` | `7d4718ece6cba9377ef613524fa1e1517885729017fa969cca9a2c4a104fae0a` |
| `gastroenteroloji` | `2531f8258140e21738edeccef18cceb175dd65c62441598540443942b3cad0b8` |
| `genel` | `11470eac1ab99569fb9ba9d76ec2a972d8d1c8b366a01203b0e38745df2749af` |
| `genel_cerrahi` | `4fcb9b54c672adf319ff65d479af9c258c697687c873d4a27477ec9827b08f67` |
| `gogus_hastaliklari` | `f4b9501ad15b00658d993903ea58bc96bcd5ea53b50f737de1f306e272da6baa` |
| `goz_hastaliklari` | `9e28c38c5e56f8468480750f9ecacbd01fe88272900cb9c648b2cf32893259f7` |
| `hematoloji` | `03d98a1196dc950c227412e45fd8ef2197018ad6afd46513bc8d1a5966ddfc9f` |
| `kadin_dogum` | `9f9d6ceaf0813cab7851ecea05dfc3c3a6399ed5f1148a2ec1305ef3be83cac2` |
| `kalp_damar_cerrahisi` | `d9daaba8cdc738830f91f99cb621abf40d218e8099aaf5480cc8270b917e8ce9` |
| `kardiyoloji` | `c44d2fca2f0b8d823ce57b19eb92bf6c54c34a3ce78bd610c8cccfccc1a7165c` |
| `kulak_burun_bogaz` | `98cca4e3b15bb520606ccd710c9796fc7b2015e7769ce9009b3084c3e355ea49` |
| `nefroloji` | `ca1baabdca746242892ac791652f8d69b100f4c9aa9e947ff6c6f48d47ba5919` |
| `noroloji` | `4e744475b1b4043854a98a6729c917131e78d4053d9e04bf8530cab22634f91f` |
| `ortopedi` | `91142bc62bf92fee53a950b2ba6ed5921e23d96fd594e53a19958e1e3e0c8935` |
| `plastik_cerrahi` | `51cb0db084d79420d137bacf2da3882a5e643ca23f10fe1c27df8f109f9feac7` |
| `psikiyatri` | `be32fd88dde25ac7029711066c2040c8da33ae25d498e7608e07b054cfa5614c` |
| `romatoloji` | `2ad384ee29b8ee9557da8e78db0246925eb9213166194ef3fdb2fbf0f453bd8a` |
| `tibbi_onkoloji` | `1bbdec82efe3105ded0f7e7cb4964e3a8c25b474956ca1e8688dc2a0b94d7d40` |
| `uroloji` | `4d841ecff08d51ffc2a664dba360512390a0139e1ad55d2062b71c00314a8a20` |
| `kadin_dogum` | `4ea9173aef65c26674fdbc53b84ff1cc24f9f5af2958ad6658eb75fade86f417` |
| `kadin_dogum` | `edd893dede472f0b364b128090b0740756973dca4687a2a81932b414504abeff` |
| `beyin_cerrahisi` | `d4b9d732588660cf8a02b0b629ba8e32b482931a92648f712835a6373c3370a6` |
| `dahiliye` | `0688ca50adb4878eb91d686d099c438d07e0d1cf48469b48195a485abc16f9c4` |
| `dermatoloji` | `d159e814918a2a306b6d3d5abdba9cb79fe2148f9541d70f95066957ecd68fb5` |
| `dis_hekimligi` | `d7a4973b13aada92654b4c9d77b608d154cef3168795ff2a0736dc90982cb448` |
| `endokrinoloji` | `f04e3043a770710766c0e0440c7c7f73baecdfa9ad036364b26fabc7568305ba` |
| `enfeksiyon_hastaliklari` | `75de16311888c3de2609016565b7d029e3e519853e38b9c9c24111d7a3e32b8a` |
| `fiziksel_tip_rehabilitasyon` | `57c7483a47bf554168201ab6e53a8e2aafb8a0f34494ed457e67090d531cc689` |
| `gastroenteroloji` | `4ad91cc3e183e1b511aa752ca16bf2303d7a5a98e3388ebed7c7f44b7cafa914` |
| `genel` | `6c3b91409f3b676bee8b27e2b16e04370a99f6926234b090383eb11f9d0e11f9` |
| `genel_cerrahi` | `1931e70ff7b498a7217cc5df295613ef1fa92fd3d719e6332a22f1e84a2750fa` |
| `gogus_hastaliklari` | `6824261b2cac513370456f74da3b3554e71a80ad81cf8f1078d9c1d5804429c6` |
| `goz_hastaliklari` | `a599159412d3cbe11eb2c90ab054645a2500e01660cc605e5ee89c5cbf53a1a8` |
| `hematoloji` | `a25013ec8d94ad96f62ed8dd3a42e67c80d28095b497b9265ea049cad9279d92` |
| `kadin_dogum` | `6a62e9ab50155717a45507328e1efe5ca587c2eca2ed9acb0efb692e1717bdb4` |
| `kalp_damar_cerrahisi` | `48a244f86f8581af35237712eb09a6f33d6d048ac5b772720b3878a7d2628573` |
| `kardiyoloji` | `1bccfe91cbdc5c4289c8bf9009d6b02225e910d20ef704ec3078a61d18c62d9d` |
| `kulak_burun_bogaz` | `599c15003b10fde0d44d48f7b252590157e8b1e90f5cbf851e686e291bdac881` |
| `nefroloji` | `1c78924d2a8069b50b975192b54a6cb39aeaaa0d5aab541e0e2fd9bfd48fdb49` |
| `noroloji` | `bba081b7ccf792e4555e16b4d84d594422e6a80b4eed27a434b707ebd391ae1d` |
| `ortopedi` | `5103d6fc13ab8ceda68dcda41f693e676e5b225a7b117a562a4138cbcf14ed65` |
| `pediatri` | `6e13d76f44f2194141169d02c1e42ef6ffa063285b55e2095669f841e4c1dd21` |
| `plastik_cerrahi` | `3a85229bae0d4cc47fad87834e281e4ef7c330a69525b04f3ffe43516f10da7e` |
| `psikiyatri` | `21c4d84e14a0e37eaf92d4b6c32a6c2f1c98db102599ed6fe828a88d67761a62` |
| `romatoloji` | `9ee3e8e4ca2bcf1039ac107b407bb88ace00db798c80b91f1933401b89c90e0f` |
| `tibbi_onkoloji` | `ab74ecda3b83545382ca35685e460bb6b5deb33ad090ecb14d3b35254fd82df3` |
| `uroloji` | `a87424420e62a82aa92b3a8ef8a3ebf1bac33243e505cf443be9ff43a9bf245c` |
| `noroloji` | `037c05c89a102a530957f036afccad20c53c5872d5e3dfe0146c79e29cdf4ae4` |
| `noroloji` | `511d7f8896baf2dc0b09b77d66d9e0e1114c2cf8d5eb093bc4a522b79d96b0e9` |
| `beyin_cerrahisi` | `5f339d0e012799ee15dec99245e8dfb44fd02a8e0e38b80f7aa83b6aea598192` |
| `dahiliye` | `2d3c5c0cde1736af48d0b6e24a365cbe12cb374f2beecd522513de67cd48e353` |
| `dermatoloji` | `369c95133f59a117f6ff4b12533f13992a7102935f748eec67981e5893bb699c` |
| `dis_hekimligi` | `3a3cc24697e0b381735195c88fb9dcf1aa2032c50c8f79ca484222554b720317` |
| `endokrinoloji` | `b32dd5f799ae8f48a3670ef9ae2610540649d503830e46eb7f5bb72fed178775` |
| `enfeksiyon_hastaliklari` | `35f055e2d051707289cf2fcd6f19d66aa3bd77da64c060d655100b866cf2bca1` |
| `fiziksel_tip_rehabilitasyon` | `74cc4cb1e966d0d6e60199fe40814a464cfeaae2fc2ed3a5a6538c2091a934b7` |
| `gastroenteroloji` | `478b9fd3e3388d63208b870d9527cd33cb6590fec7bce215e08464b840c75308` |
| `genel` | `231437b1c7e1992a0c5cc54a0bb61dffdfe6e244777b433d17764c939174044b` |
| `genel_cerrahi` | `093dbcbdeb214cac498ebfb81636db7e201e4bb347762a11549082b1950df239` |
| `gogus_hastaliklari` | `443e1a7f251a72b9ee7e75831aa51a0891e9c2c0bc743fc6a6b11bbaceb1e527` |
| `goz_hastaliklari` | `71b45a6f44d89530899af721ca9582562aa63dce2449e3f04585fd5ae96cb6f9` |
| `hematoloji` | `0328b441e804935cafd3b24d06a8aa36ebe7356d9b67410315a1e8b156fabc3f` |
| `kadin_dogum` | `c8ecf97f78dccff85b388ce5c6e61e35d05ced2807002e06a9d19f25ef394bc6` |
| `kalp_damar_cerrahisi` | `5f0d6405b32536a23555fd717301c15d94b5209bad447fc227f26564aac631ce` |
| `kardiyoloji` | `1b5a007c58951a545b140be2669d313502ee637ec9d841990d0ac44d5379315f` |
| `kulak_burun_bogaz` | `5044b0370befaadc2ae1aea2429e8c7cb7b846dda14400bbce82c071c52354c8` |
| `nefroloji` | `5e5d04d69fd1b6cf9abdc979566d836decea4454572a6673d24e98cd0b9ad018` |
| `noroloji` | `42671c00d63eafb8e773e2c377d2e6d87059f866ceb35e774b56f0df33cd788e` |
| `ortopedi` | `db3aa5e9a452bafe3e12aa88137026d1e6042e90d9e3083d70f5f467b1676cb4` |
| `pediatri` | `3fbfb38388ffed2ff95520009bc549479a55ca571232189958197b824650d7aa` |
| `plastik_cerrahi` | `282039726dddb3b5ad4b47ebda7f0ad839be2b52176954254484b1ff9ba0b456` |
| `psikiyatri` | `512d60efff66db12b7dbcc65f5ec5ef4e897b89127d76ad3eb9157adfc909b2c` |
| `romatoloji` | `e64d529ca8c28215cedaedaf4c50b6df5f4e8ad0fdb284cb1fa54be622b90c6a` |
| `tibbi_onkoloji` | `51cb0cb13f1994be088d3eeea825a2825e7beacddcb3d72a74687ece6b20b13f` |
| `uroloji` | `caccc96e64d86ecfcc8409b09a119876e47a200f5e4aa1babb0d92af31bbcb58` |
| `kadin_dogum` | `e59ec9b4d82d24b8d62ea6a401e488b8027ec40e12dd7182187fb5826d24ebd7` |
| `pediatri` | `dd90c4eee305d1ec15c20defb184c55e9d3c497ec080c03ec44415822a1db7dc` |
| `beyin_cerrahisi` | `260286267d2b99a39be449b7464d986297d9ea86cf88b92dbf9b3d58564a63d1` |
| `dahiliye` | `ce8ab3c682346ff26a0afcdc8c1cec6d2d201750d0cbc1860a1040197155bfbd` |
| `dermatoloji` | `d622d9988083b47d2801b68559ffcab17be03a713b2419746e8fee9666ae1f03` |
| `dis_hekimligi` | `f6e8dcfa3322aa0107cf3325354072b80aa849960405d45f17990f8c5d2bc276` |
| `endokrinoloji` | `7ddaf7d333844047341eaa46c1947dadf3120918c94c3840dff9420d3118ec7c` |
| `enfeksiyon_hastaliklari` | `e0905a14de999bc413934076317207bbef0e3f9eed68bd5243938bb1110737f6` |
| `fiziksel_tip_rehabilitasyon` | `b54a5654e09633ba85e28f2acecc6b4432b042bd245aceb38fd870d467fdf505` |
| `gastroenteroloji` | `48a12ea17edc4866ef32c58f8154f087030d22ad17e844784fd5e26a69e3c385` |
| `genel` | `a00d3092db1acb4369ecc92505b3e1666b499853350e08cbd2a23f85f575e695` |
| `genel_cerrahi` | `b7a01960f4257add2652216b01ba81d4155888eab432e0bc07efb25f7ea062b1` |
| `gogus_hastaliklari` | `db59eaee2f4f056582c034579361b2d4340db923e289ede91ad43ef1ff89ed8a` |
| `goz_hastaliklari` | `f0eb28a6f891a77f515cbc59fbfdd73be82412a73598e86e7d8a4bf05af99dd0` |
| `hematoloji` | `ae110dad06c9c777e6aa44003d81adb403a719e6a6b6198d77b83e3e8096ee38` |
| `kadin_dogum` | `89fabeea6fa31ed8beddf2e4504cc95aff9e22b47509aa81b290299cad08ee95` |
| `kalp_damar_cerrahisi` | `f39fd5404e8b81da06dd24180b6a696e3bc17a73553c34b3268a5f5d6140f52b` |
| `kardiyoloji` | `05b12db3b5ddef4d5a711b505ac0bdd90601ee51cc1c5e57cf34673da0b2f812` |
| `kulak_burun_bogaz` | `ce3c396c655674b66351956fbba231558515b308fd0f7efd2eebc8c4ff40ae2b` |
| `nefroloji` | `bedd26ef2b7b5b92de12103efcb258108a8e24d75cb06f45ab44b09abb80fd05` |
| `noroloji` | `bdc37416d7444656c82f2fd9a60d19dc5980b768e0386c5bd060e4a6e821bc13` |
| `ortopedi` | `75cebd0fc0a6a60038cc8e22759f53a662b7eb0d652d925c9328392a1730fc5c` |
| `plastik_cerrahi` | `79ae76c05c03eab12073dfe6bb82d30d2b2f819ccdf90f19019f5b96ee8cb033` |
| `psikiyatri` | `216ac9b771bd3fe594c607500faef6c81f301404fab32d26c64c2b42fb61be47` |
| `romatoloji` | `bd468647aa343524aaba96221ee4b3e41491a7cde03fe2e116b58928eeb42570` |
| `tibbi_onkoloji` | `563da722483e386110b0045457a192c377dd9faa07ea64dbc2519f0c2e25295d` |
| `uroloji` | `1350b9323862a97ef4d1e1e903db50d9a550fad5d1c1d50114e3f72028d82bf0` |
| `dahiliye` | `cb7ec55e29fa255faf2e77652e2d715c4c1b27d32e192076fa3183bc7d53784d` |

Combined at integration, no wording change (release train toward v1.0.0): the last two `kadin_dogum` rows are revision 35's `kadin_dogum` (decisions 155, 158) built with the common packs of revision 31 (decision 134), then with those of revisions 31 and 32 (decisions 134, 140, 141); each is `PackRegistry.pack_hash` of that combination. No text, rule or number differs from what revisions 31, 32, 34 and 35 signed.

Combined at integration on the hospital line, no wording change (kit 3f, 2026-12-23): the last `kadin_dogum` row is revision 35's `kadin_dogum` (decisions 155 and 158, version 0.1.8) and revision 33's (decision 160, 0.1.7) in one pack, `kadin_dogum` 0.1.9, with the common packs of revision 38 (decision 201); it is `PackRegistry.pack_hash` of that combination. The göz decision table `content/decision/goz_hastaliklari.yaml` is 0.1.3 (sha256 `f57682593785fb209645136a32888fca56c9b91511fc4921e8e5226e31e014c5`): revision 33's 0.1.2 (the `retinal_detachment_signs` alert row and likelihood, decision 160) and revision 39's 0.1.2 (the "gorme kayb" cue, decision 195) in one table, recorded with revision 39's signature. No text, rule, cue or number differs from what revisions 33, 34, 35, 38 and 39 signed. The hospital line gains revisions 31, 32, 33, 36, 37 and 38 here (it had 34, 35 and 39).

## Overlay translations en/ar/ru — owner decisions 144 and 147 (2026-12-22)

Signed by the clinician role (recorded by role only) on the AI drafts of `docs/review/signoff-r34-languages.md`,
each an AI translation to be reviewed by a native speaker (`review: ai_draft_native_review_pending`). The
Turkish words and their hashes are unchanged; the packs' translation pins (`source_sha256`) are unchanged.

- Decision 144: the open prompts (RB-22) of 22 departments × en, ar, ru and the parent and child wordings
  (RB-47) of 28 items × en, ar, ru (Arabic child lines in a masculine and a feminine form), each item and
  language with its own `approved_sha256` in `content/overlays/answerer_wording_tr.yaml`.
- Decision 147: the open prompts of `dis_hekimligi`, `genel_cerrahi` and `plastik_cerrahi` × en, ar, ru,
  re-drafted from the Turkish of decision 125, each with its own `signoff` in the translations block.
- Decision 189 (2026-12-23): the decision-144 translations of the old two-part `child_dehydration` child form,
  split by revision 31, are removed; decision 191 (2026-12-23): the en/ar/ru child forms of the seven revision-31
  child questions (`child_dehydration`, `child_dry_mouth`, `child_belly_pain`, `child_bilious_vomit`,
  `child_stool_blood`, `child_belly_distension`, `child_pain_migration`), Arabic masculine and feminine, Russian
  with no gendered past form, each item and language with its own `approved_sha256` and
  `signoff: {role: clinician, at: 2026-12-23, decision: 191}`.
- `content/overlays/open_prompts_tr.yaml` `translations.approved_sha256` (the words of 144 and 147):
  `98c6165efdece74183c9345606d94d9d19cc9e561d76a32436d2bdb600b954ba`.

## Booth Arabic UI strings in the formal plural — owner decision 157 (2026-12-22)

The booth's Arabic patient strings (`apps/patient-web/src/i18n/ar.ts`) address the patient in the formal plural
("يمكنكم", "لا تقلقوا", "معلوماتكم") instead of the singular, on the AI-draft basis of decision 144
(`review: ai_draft_native_review_pending`); meanings unchanged. The patient's own words (the voice word lists,
the first-person buttons and attestations) stay as a patient says them. A unit test fails on a singular
second-person marker in those strings.

## Pending re-signoff

Revision 44 (told duration check, SIGNOFF row 44): C-MED ruled option (a) on C-SIM verify-5 finding 13 (#271). The
owner signed the Turkish wording, the en/ar/ru lines, the new RED rule and the removal of `y_chest_pain_exertion` on
2026-12-26 (relayed by the orchestrator in chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); the pack hash moves to the signed table once
revision 45 and the relative's en/ar/ru lines are signed (the hash is shared).

Revision 45 (pre-eclampsia signs first, SIGNOFF row 45): C-SIM verify-5 finding 10 (#271); ordering only. C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3);
waiting for the owner's sign-off.

Revision 46 (a pregnancy stated after a "no", SIGNOFF row 46): C-MED ruled (c) on C-SIM verify-5 finding 12 (#271);
`common` gains the re-ask wording and a staff-only item, so every pack built on it moves (`pediatri` is not; the hashes below include revisions 44
and 45). The owner signed the Turkish wording and the en/ar/ru lines on 2026-12-26 (relayed by the orchestrator in
chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); the hashes stay pending with revision 45 and the relative's en/ar/ru lines.

Revision 47 (exertional chest pain, SIGNOFF row 47) is on top of revision 44 in the same `kardiyoloji` hash: the owner
approved the wording exactly as drafted on 2026-12-26 (relayed by the orchestrator in chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); its hash stays pending with revision 44's.

C-FLOW v1.0.1 proxy wording (C-MED drafts 1, 2 and 4): the relative's question (`text_proxy_tr`) for the 64 adult
first-tier red-flag entries that had none (`self_harm_thoughts` and `harm_to_others` get none: they are asked of the
patient), and the relative's confirmation (`text_told_proxy_tr`) of `saddle_anaesthesia`, `weakness_progressive` and
`fever_after_chemo` in every pack that has them. The owner signed every text "Sign as drafted", relayed by C-MED on
2026-12-29 (drafts 1, 2 and 4; the drafts' own headers still read UNSIGNED). Recorded here on that instruction, not
signed by C-FLOW. `common` changed, so every pack built on it moves (`pediatri` is not); the hashes below include
revisions 44 to 47. No rule, order, option or patient text changed. The en/ar/ru lines of the 49 relative questions and
3 relative confirmations are AI drafts on the basis of decision 144 (AI translation, to be reviewed by a native
speaker), not yet signed: they wait for the owner's sign-off with these hashes. C-MED ruling (i), 2026-12-29: they
are not in the live translation files (each is its signed content, re-pinned to these packs with no translated line
new or changed) but in `content/packs/i18n_drafts/proxy.yaml`, never shown; until signed, a relative's
session in en/ar/ru shows that language's signed patient wording, as in v1.0.0.

| Pack | sha256 | Status |
| --- | --- | --- |
| `beyin_cerrahisi` | `aa7002e2fa56696fec9183bb1e926192575615eb2d0ffca604abf9785796c2fc` | pending |
| `dahiliye` | `8857722b8b7d9f70b9886f56a186eed7315221e7c5ad3e94c412840744bc0c81` | pending |
| `dermatoloji` | `7802c5d23a350d839071b077082542c0b06616320dd61e36c0cf2ec1f4b73c02` | pending |
| `dis_hekimligi` | `c2b929c94691dac8fae5a2bd89b354260f571c784954afb50078f37b74ed5505` | pending |
| `endokrinoloji` | `3def4b831f388066db2e85c99d00d7d266f3257139f3756307a7fac6ab713eba` | pending |
| `enfeksiyon_hastaliklari` | `6d68cb6554d2a050db2260f2f126631b6c494d593e7810bc660b59273cf004bd` | pending |
| `fiziksel_tip_rehabilitasyon` | `b47700d638b43bb248d314c7ecc719b91e13c432c6bd7193548c47a71ff3230e` | pending |
| `gastroenteroloji` | `d491af6d48c9580ccbcb8ca558a73537997a1717b98cfbea8de5ec283648e056` | pending |
| `genel` | `68b3ed5dcd5dad3b846665583459d21482e21a794f19cc888bd2dc3c6d5f01ec` | pending |
| `genel_cerrahi` | `7eafe807ccd621a45d74cc4e0edaba6fa5c7ca70bd8770ff1e73991805aeaf0e` | pending |
| `gogus_hastaliklari` | `4637a3216b0c2ad7745b4f6c4718b44f4bcc1cc078afbf3a1c9ab836b13aae9a` | pending |
| `goz_hastaliklari` | `0769e47ef3a5cbb691bfd068f1890abd65b12dbd09952d385b1547211f877d07` | pending |
| `hematoloji` | `66f91740b8f208d17017a6d36878f99427659264fa6c6ba72b3feaef71f5f778` | pending |
| `kadin_dogum` | `a0eeb6894363b54e6b651c6897673f3e4ffd304c650544d8dba19beb79bc4e9c` | pending |
| `kalp_damar_cerrahisi` | `12f09e4320fb648f1811e0a38089c4bf57d5fe73677bc92378beaa952033332f` | pending |
| `kardiyoloji` | `4e4ddc827d400c64306c97e808104a1f2f0983facc8ae7957674323d7f7e6522` | pending |
| `kulak_burun_bogaz` | `d9cdf7504e592f26b6e76ec9f3cc4d66c0d12b0f3f8b2f67f8d115a5bd11156d` | pending |
| `nefroloji` | `4bc84b6e3969c7e5bcccc4aa783f55d00e08cd2f5f3523d44ab2d4c1c07b678b` | pending |
| `noroloji` | `1fc8410881a9ea4f71f97abd5295edd159d8dcfa5342d3309fa2406a416ffedf` | pending |
| `ortopedi` | `8188d3682c598f615fd4687ae3a26acdd1e8560f11c17557351a78cca6a47bd5` | pending |
| `plastik_cerrahi` | `c16d05d3159653d24fde24e50f33c927e32be01c29a9e9a980229747d8a87246` | pending |
| `psikiyatri` | `71240d80917ef1a6e4f62dbf3f308a85ddac7ccbc31267b1a3e766d8b41099f9` | pending |
| `romatoloji` | `57b08885366e1b2f9f7632f42885eb2ba19d5bf3ed3abb306c861198bb4bf525` | pending |
| `tibbi_onkoloji` | `5ce527c9aac77a19dc3d1575928501102a4d480a4e012a80a8d33d0cb8e1b919` | pending |
| `uroloji` | `d137c547773de7fc38bb982fad5dcda3b56d353f14051d342e3a183b1ba5dd72` | pending |

C-FLOW v1.0.1 harm-word tables and the 8 decision tables that carry the first-person self-harm cues: recorded in
revision 50 (section "Harm-word tables and decision tables — revision 50"); nothing of them is pending.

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
| 9 | Owner-approved defaults (docs/review/clinical-signoff-r4-defaults-2026-12-12.md, "Approve all" on 2026-12-12, with the researched values of A1, B3, B5, B9 and B18). Built: A1 `cp_cold_sweat` and `cp_breathless` (T0, RED, in `y_red_flag_unknown`, the combined item removed); A3 `child_stiff_neck`, A4 `child_non_fading_rash` (`common_cocuk`, T0, RED `s_red_child`, asked when `child_fever` is yes or unknown, new YELLOW `y_child_red_flag_unknown`; no glass-test help); A5 `rapid_breathing`, `drowsy_confused` (T0, RED) and `dka_vomiting` (T0, YELLOW `y_dka_vomiting`) in module `hyperglycaemia` (dahiliye and endokrinoloji, new script `s_red_endokrinoloji`); A6 `saddle_anaesthesia` (T0, RED); A7 `weakness_progressive` (T0, RED, after `leg_weakness`); A8 `leg_weakness` split, `leg_numbness` (T1), `y_leg_weakness` on either; A9 `fever`, A10 `weight_loss`, A11 `cancer_history` (T1, YELLOW each, help text added) in ortopedi; A12 `cp_crescendo` (T0, RED); A13 YELLOW `y_hyperglycaemia_pattern` with staff note "Kapiller kan şekeri" (any two of polyuria, polydipsia, weight_loss; endokrinoloji has no `weight_loss`, so polyuria and polydipsia); A16 `aura_present`, `aura_type` (T1, YELLOW `y_aura_sensory_speech`); B1 `cp_relief_rest` (T1, after exertional pain, no rule); B3 `cp_radiation` left_arm, right_arm, both_arms; B4 `smoking_years`, `smoking_per_day` (T2, pack-years for staff); B5 as the B11 option `early_heart`; B6 `polyuria`, B7 `polydipsia` (T1, `urination_change` narrowed to burning); B8 `hyperglycaemia_symptoms` (T2, with `agiz_kurulugu`); B9 `known_glucose` (T2, mg/dL 20–600, skippable, staff prompt below 70 or from 300); B10/B11 `family_history` (T2); B12–B17, B19 pediatri `ear_pain`, `ear_discharge`, `ear_side`, `cough`, `rash`, `vomiting_diarrhoea`, `child_vaccines`; B18 `child_fever_max` (T1, °C 34–43) and YELLOW `y_infant_fever_39`; B20 `headache_side` (T1, label drafted); B21 option aliases; B22 `aura_minutes`; C1 `severity_peak` (derived, no rule, also in `common_cocuk`); C3 option field `aliases_tr`; C6 `why_tr` for `self_harm_thoughts`; D1, R7-1, R7-2 and A2 decision-table rows; E1 review code `red_flag_story_conflict`; P1/S4 bleeding-risk line; P2 `analgesic_days_month`; P3 `antipyretic_given`, `antipyretic_hours_ago`; P4 `hormonal_contraception`; P5 lexicon phrase; R7-3 back questions before the joint questions; R7-4 severity wording; S3 not-asked age and sex. Recorded, not built (keep as today): C5, E2, S6. Not built: S1, S2, S5, U1, U2, U3, the B9 HI/LO answers and read-back below 40 (see the revision-9 section below). No existing RED or YELLOW rule was lowered. P6: every new red flag is in an unknown-answer YELLOW | `Vivax Teknoloji`, 2026-12-12, on the clinical owner's instruction (pharmacist, clinician and Vivax Teknoloji) |
| 10 | Round-8 review items (booth transcript review, 2026-12-12) approved by the clinical owner on 2026-12-12: F1 chest pain: `cp_breathless` is no longer a red flag by itself (still T0, still in `y_red_flag_unknown` through its follow-up); `r_cp_breathless` fires when breathlessness comes with pain at rest for over 20 minutes (`cp_rest_20min`), pain now (`pain_present`) or a crescendo pattern (`cp_crescendo`); new T0 red flag `cp_breathless_rest` "Bu nefes darlığı, durup dinlendiğiniz halde devam etti mi?" (module `cp_breathless_detail`, asked when `cp_breathless` is yes, RED `r_cp_breathless_rest`, unknown in `y_red_flag_unknown`); new YELLOW `y_cp_exertional_breathless` (breathless with exertion, clears with rest) with staff note "Efor dispnesi, istirahatle geçiyor: acil kardiyoloji değerlendirmesi önerilir"; clarify templates for `cp_breathless` and `cp_cold_sweat`; `cp_crescendo` asked before `cp_breathless`, and the breathlessness follow-up before `cp_trigger`. F7 the told-confirm template "Anlattığınıza göre: {label}: {value}. Doğru mu?" (UI phrase `told_confirm`, English, Arabic and Russian) asked instead of the question when the story already told the item: yes confirms the told value, no or an edit re-asks the question as usual; no model-generated text. F10 ortopedi `back_pain_aggravating` (multi_choice, T2) and dahiliye `weight_loss_kg` (number, kg 0–50, T2, after `weight_loss` yes; endokrinoloji has no `weight_loss`). F12 `why_tr` for `previous_surgery`, `family_history`, `fall_risk` and `blood_group` (`common_cocuk` `severe_bleeding` already had one). F18 `severe_bleeding` asked after the department's own red flags (and the T0 questions that open them) unless the story told bleeding (or, in ortopedi, an injury): new precedence field `unless_told`; it is still asked in every department (P6). F19 staff note "Belirtilerin başlama saati / son normal görülme: hastaya sorun" on `r_sudden_weakness`, `r_speech_difficulty` (noroloji) and `r_sudden_one_side_weakness` (beyin_cerrahisi). Every other RED rule is unchanged; the only narrowed RED is `r_cp_breathless`: breathlessness with chest pain stays RED unless the patient says it clears with rest (an unknown answer is YELLOW `y_red_flag_unknown`; clears with rest is YELLOW `y_cp_exertional_breathless`). P6 holds | `Vivax Teknoloji`, 2026-12-12, on the clinical owner's instruction |
| 11 | The ddx-depth proposal (docs/proposals/ddx-depth.md, content/proposals/ddx-depth, removed now that it is signed): every drafted item, red flag, RED/YELLOW rule, script, change C1–C13, decision-table row and DDx weight as written, moved into `content/packs` (`ddx_chest_pain`, `ddx_headache`, `ddx_abdominal_pain`, `ddx_obgyn`, new items in `common` and the department packs), `content/decision` and `content/ddx` (`weights.yaml`, `ehr_map.yaml`). The core is shortened (C12) and the hidden DDx scorer is on. Owner follow-up decisions of the same day: the beyin_cerrahisi bladder/bowel red flag only with back or leg pain ("only with back pain", narrows P6 coverage for that item); the chest-pain, headache and abdominal-pain sets follow the told complaint into every adult department ("follow the complaint"); the signed items are a question bank, the next question chosen by the hidden differential across tiers after red flags. No differential, score or "relevant features" list is shown, returned, logged or measured. Owner decision "shorten the core": a signed question budget of 20 (empty story) and 25 (complaint) for every chooser, examination-page items left to the doctor ("Doktor tamamlar"), the complaint discriminators optional, an adaptive stop once the hidden differential is separated, told facts checked early; red flags, RED-rule inputs and T0/T1 always asked. No existing RED or YELLOW rule was lowered; every new red flag has a RED rule, a script and an unknown-answer YELLOW (P6) | `Vivax Teknoloji`, 2026-12-12, on the clinical owner's explicit instruction (clinician, pharmacist and Vivax Teknoloji, roles only) |
| 12 | Sim review r11b findings, owner decisions of 2026-12-13: C3 the headache raised-pressure questions (`ha_wakes_from_sleep`, `ha_positional`, `ha_valsalva`) are never cut by the budget, the time cap, fatigue or the adaptive stop once a progressive or changed headache is confirmed (new DSL field `protected`, row `p_ha_raised_pressure` in `ddx_headache`) and are T1 in noroloji and beyin_cerrahisi; the DDx headache set is also written for beyin_cerrahisi (weights unchanged). M6 dermatology: new T0 red flag `rash_fever_widespread` (RED `r_rash_fever_widespread`, script `s_red_dermatoloji`, unknown in `y_red_flag_unknown`, clarify template) and seven optional T2 skin items (`skin_sites`, `skin_appearance`, `skin_spreading`, `skin_itch`, `skin_new_contact`, `skin_wet_work`, `atopy_history`; site, appearance and contact protected from the adaptive stop, `p_skin_core`). m3 `periods_stopped` T2, required from age 40 (`p_periods_from_40`), in kadin_dogum, gastroenteroloji, dahiliye and hematoloji (`tier_overrides`) and with a confirmed abdominal pain (`p_periods_abdominal_pain`). m4 `severe_bleeding` stays T0, asked after dermatology's new red flag too. m1 `pain_sites` gains shoulder, hand or wrist, hip and knee by side. A told check is not a new question against the budget. No RED or YELLOW rule was lowered or removed; P6 holds | `Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 13 | Sim review of 2026-12-13, changes approved by the clinical owner: (1) headache: new T2 items `ha_morning_worse`, `ha_vomiting`, `ha_visual` in `ddx_headache`, asked after `ha_progressive` and `ha_pattern_change`, added to the protected row `p_ha_raised_pressure`; `ha_progressive` T1 in noroloji and beyin_cerrahisi; new YELLOW `y_ha_new_pattern_raised_pressure` (a changed headache with any raised-pressure answer yes or unknown); DDx features for the new items. (2) Dermatology decision table likelihoods for the seven skin items; `skin_wet_work` required when `skin_sites` names a hand (`p_skin_wet_work_hand`). (3) Every RED script opens with "Görevliye haber verildi." (the staff are already told) in all four languages. (4) Medicine lexicon: "glukofen"/"glikofen" read as Glucophage (metformin), signed by the pharmacist. (5) Body-site lexicon v0.4.0 (draft): "iki elde de", "parmak arası". (6) ortopedi: new T2 `joint_swelling` with decision-table likelihoods. (7) Staff pre-alert for an unconfirmed red flag told in the story (staff wording only). No RED or YELLOW rule was lowered or removed; P6 holds | `Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction (clinician, pharmacist and Vivax Teknoloji, roles only) |
| 14 | The clinical owner's "full lists + codes" instruction of 2026-12-13: (1) the public TİTCK licensed medicines list (Ruhsatlı Beşeri Tıbbi Ürünler Listesi, published 2026-12-11) imported as `content/lexicon/medicines_titck_tr.yaml` by `scripts/gen_titck_medicines.py`, brands only, the hand lexicon authoritative; (2) WHO ATC codes on every medicine (`medicines_tr.yaml` 1.1.0) and WHO ICD-10 categories on every condition (`conditions_tr.yaml` 1.1.0, new common chronic conditions); (3) a follow-up for vague answers: the class words ("kalp ilacı", "tiroit ilacı", ...) offer medicines by ATC class, the organ words ("kalp", "tiroit", "böbrek", "karaciğer", "romatizma", "akciğer") ask "Hangisi? Bilmiyorsanız da olur." with the signed condition names; (4) staff see the ATC and ICD-10 codes, the patient never does. No pack, question, RED or YELLOW rule changed; P6 holds | `Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction (pharmacist and clinician, roles only) |
| 15 | The consolidated list of 35 items approved by the clinical owner on 2026-12-14 ("sign off approved"; docs/review/clinical-signoff-r15-2026-12-14.md, one row per item with the exact default), built as proposed, a question read as its "yes" answer. Safety: an allergy-group clash between a medicine and an allergy asks the current-reaction red flags (`allergy_hives`, `sudden_face_swelling`, `breathless_at_rest`, RED, script `s_red_allergy`) and is YELLOW at least (`y_allergy_group_clash`); a T1 input that would complete a half-armed RED rule is asked first (`red_completion`); exertional chest pain relieved by rest protects `cp_radiation` and `cp_duration` (`p_cp_exertional_core`). Gating: the bleeding screen only with injury, bleeding or a blood thinner (staff view keeps it; asked always in hematoloji), the cardiometabolic screen last under 40 outside kardiyoloji, endokrinoloji and nefroloji (`order_last`), `periods_stopped` from 45 or with a gynaecological complaint, four `why_tr` lines. New questions: `ha_nausea`, the asthma-control items, `nocturia`, `dry_mouth`, `polyphagia`, `wheeze`, `severity_worst`, `allergy_more` (adds to the allergy list), `chronic_cough`, `aggravating_activity`. Wording, options, lexicons, decision tables, staff notes and UI strings as listed in the revision-15 section. No RED or YELLOW rule was lowered or removed; every new red flag has a RED rule and a script; P6 holds for every red flag (the bleeding screen's narrowing is the owner's approved item 4) | `Vivax Teknoloji`, 2026-12-14, on the clinical owner's instruction (clinician, pharmacist and Vivax Teknoloji, roles only) |
| 16 | The list of 18 items approved by the clinical owner on 2026-12-15 ("Approve all 18"; docs/review/clinical-signoff-r16-2026-12-15.md, one row per item, old → new), drafted from the simulation reviews of rounds 17 and 18. Escalation only: YELLOW `y_asthma_uncontrolled`, `y_joint_fever`, `y_uro_fever_flank`, `y_abd_rlq_pattern`, `y_abd_rlq_fever`, `y_injury_blood_thinner`, `y_allergy_drug_reaction`; `y_ha_new_pattern_raised_pressure` also on `ha_progressive` and `ha_nausea`. New questions: `joint_fever`, `fall_head_strike`, `fall_fainted`, `allergy_drug_reaction`, `chills`, `fever_present` in uroloji, and record-only department history (KBB, kardiyoloji, uroloji). Staff text: `{yanitlar}` in the raised-pressure note, the GI-bleed × bleeding-risk medicine check (`medicine_checks_tr.yaml` 1.2.0). Reader: help to bear weight is a checked no, "sızlama" is a pain quality, gradual-onset deny cues. Options, labels and wording as listed in the revision-16 section; item 9 kept as is (owner decision). No RED or YELLOW rule was lowered or removed; no red flag was added or changed | `Vivax Teknoloji`, 2026-12-15, on the clinical owner's instruction (clinician, pharmacist and Vivax Teknoloji, roles only) |
| 17 | The list of 18 items approved by the clinical owner on 2026-12-15 ("Approve all 18"; item 1 decided as RED; docs/review/clinical-signoff-r17-2026-12-15.md, one row per item, old → new), drafted from the simulation reviews of rounds 19 and 20. Escalation only: RED `r_anticoag_head_strike` (a blood thinner with a blow to the head), RED on each of the four urology fever severity questions (`uro_confused`, `uro_faint_standing`, `uro_no_fluids`, `uro_low_urine`, each a new red flag with its unknown in `y_red_flag_unknown`), RED on each half of the split genel_cerrahi and noroloji questions (`rigid_abdomen` new; `worst_headache` now the worst-ever half), YELLOW `y_hf_pattern`, `y_reliever_failing`, `y_pregnancy_known` (a stated pregnancy, the level kept); `y_uro_fever_flank` also on the sided flank sites. New questions: the head-injury questions, `pnd`, `weight_gain`, `breathless_at_rest` in kardiyoloji, `reliever_failing`, `fever_max` in uroloji, `gestation_weeks`, `aggravating_activity_arm`. Order: `leg_swelling` T1 in kardiyoloji, a told pregnancy before age and sex, no inflammatory-joint questions after an injury, stairs and walking only for a non-arm site. Options: onset "Dün", flank sites, wrist aliases, arm and grip options. Decision tables: alert cues (kardiyoloji, kadin_dogum, dahiliye), implies (noroloji, ortopedi). Staff text: "Gebe olduğunu belirtiyor.". Items 1, 11 and 16 partly built, 13 and 18 not built. No RED or YELLOW rule was lowered or removed; every new red flag has a RED rule, a script and an unknown-answer YELLOW (P6) | `Vivax Teknoloji`, 2026-12-15, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 18 | The list of 9 items approved by the clinical owner on 2026-12-16 ("Approve all 9"; item 6 decided as "3 options"; docs/review/clinical-signoff-r18-2026-12-16.md, one row per item, old → new), drafted from the simulation review of round 21. Escalation only: RED on each of the three head-injury danger signs (`head_injury_loc`, `head_injury_drowsy`, `head_injury_vomiting`, now red flags, each unknown in `y_red_flag_unknown`), RED `r_reliever_failing_severe` (a reliever that no longer helps with night waking or use every two hours; `y_reliever_failing` kept). Options: the injured-limb question has three answers, YELLOW only on "Hiç basamıyorum ya da kullanamıyorum" (the former "no", help included). Decision tables: kardiyoloji cold-sweat and duration cues name `cp_cold_sweat` and `cp_rest_20min` (story only); ortopedi reads its signed weight-bearing row through `yes_codes`. Staff text: four pack "Doktor dikkatine" lines (`staff_lines`), "Yakınının sözleri", the composite pre-alert wording. Items 4, 5, 7 and 9 partly built, 8 not built. No RED or YELLOW rule was lowered or removed; every new red flag has a RED rule, a script and an unknown-answer YELLOW (P6) | `Vivax Teknoloji`, 2026-12-16, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 19 | The list of 12 items approved by the clinical owner on 2026-12-18 ("Approve all 12"; item 2 decided as "YELLOW + staff line"; docs/review/clinical-signoff-r19-2026-12-18.md, one row per item, old → new), drafted from the simulation review of round 22. Escalation only: YELLOW `y_uncontrolled_colic` (uroloji: the worst pain 8 or more with nausea or vomiting). Order: a T2 input that would complete a half-armed RED rule is asked first too (`red_completion` `rc_t2_too`; a failing reliever opens the asthma-control questions); the kardiyoloji RED core asks the signed radiation and nausea items after age and sex. Options: the sided ankle aliases of the foot sites. Wording: the relative's (third-person) wordings `text_proxy_tr` of the RED-core, head-injury and confusion questions, signed and translated, not yet shown. Decision tables: uroloji stone cues, dahiliye dialect confusion cues (story only), ortopedi `aggravating_activity` / `daily_limits` covers. Staff text: "Doktor dikkatine" lines for an uncontrolled colic (uroloji) and a fever with confusion (dahiliye), "Geçirilmiş kalp krizi.", the stopped-controller wording (not wired). Items 6, 7 and 8 partly built, 10 not built. No RED or YELLOW rule was lowered or removed; no red flag was added | `Vivax Teknoloji`, 2026-12-18, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 20 | The list of 11 items approved by the clinical owner on 2026-12-19 (all 11 items, each at its default recommendation; item 1 as option A; item 4 as "do not lower 84"; docs/review/clinical-signoff-r20-2026-12-19.md, one row per item, old → new), drafted from the simulation review of round 23. Escalation only: YELLOW `y_high_severity_verbal` ("Çok" to the verbal severity question); uroloji `y_uncontrolled_colic` also on the current severity of 8 or more. Decision tables: the kadin_dogum obstetric alert row is three rows, each naming its own red flag (`preg_vaginal_bleeding`, `preg_reduced_movements`, `preg_fluid_leak`; read by the reply reader too), and a gogus_hastaliklari row for a reliever that no longer helps (`reliever_failing`, asked first). New questions: the verbal severity question `severity_verbal` (asked only when the 0–10 answer is "Bilmiyorum") and the open closing question of the RED core `red_core_anything_else`. Wording: the relative's wordings `text_proxy_tr` are shown in a relative's session; the read-back of a yes/no answer names the fact with the item's label ("yok, doğru mu?" / "var, doğru mu?"); one bridging sentence before the RED-core questions. Staff text: "Doktor dikkatine" lines for hip pain with no weight bearing after an injury (ortopedi) and a weight gain on a diuretic (`medicine_checks_tr.yaml` 1.3.0); the colic line also on the current severity. The reliever threshold of 84 a week is kept ("N saatte bir" is read over 24 hours in code). Items 5, 6 and 10 partly built (the hip line needs the injury and the hip confirmed, so it does not show in a RED session reached from the story; the closing question is inside the six questions, so a core that uses them all does not ask it; 28 yes/no labels, 10 of them red flags, keep the old read-back by the build's choice until the owner's read-through of the 198 labels). Four gate-only alert rows of other tables stay exempt from the new table check. No RED or YELLOW rule was lowered or removed; no red flag was added | `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician, pharmacist and Vivax Teknoloji, roles only) |
| 21 | The new sign-off items N1 to N4 proposed by the review of revision 20 and the seventh RED-core question, approved by the clinical owner on 2026-12-19 (docs/review/clinical-signoff-r21-2026-12-19.md, one row per item, old → new). Decision tables: N1 ten more fluid-leak cues on the kadin_dogum `preg_fluid_leak` row ("sularim geldi", "suyum bosaldi", "suyum patladi", "kesem patladi", "alttan su geliyo", …; read by the reply reader too); N2 a second gogus_hastaliklari reliever row of 109 cues (`reliever_failing`, asked first) and, on both reliever rows, a deny list for the sprays that are no inhaler ("burun spreyi", "bogaz spreyi", "sinek spreyi", "sac spreyi"); N4 the kadin_dogum movement row, in the story, needs the baby in the cue's sentence and never reads its four verb cues in a first-person verb (no cue text changed; the reply reader is unchanged). Staff text: N3 the uroloji colic line `d_uncontrolled_colic` also needs a flank pain (the sites `y_uro_fever_flank` reads). Flow: the open closing question of the RED core is always asked last and may be a seventh question; the clinical slots stay at most six. N3 partly built: the YELLOW rule `y_uncontrolled_colic` is NOT narrowed, because with the flank premise a worst pain of 8 or more with vomiting and no flank site would fall from YELLOW to GREEN (`y_high_severity` reads the current severity only), which the proposal said would not happen; the owner decides. No RED or YELLOW rule was lowered or removed; no red flag was added; no patient-facing text changed | `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 22 | The sign-off items SC2 to SC9 drafted from sim review r24 and the items P1 to P8 proposed by the review of revision 21, approved by the clinical owner on 2026-12-19 (decisions 81, 83 and 90; docs/review/clinical-signoff-r22-2026-12-19.md, one row per item, old → new). New red flag: dahiliye `low_urine` (the signed urology question), RED with a fever or a confusion (`r_low_urine`), YELLOW alone (`y_low_urine`), unknown in `y_red_flag_unknown`. Escalation: `y_hf_pattern` also on a known heart failure. Decision tables: dahiliye reduced-urine cues; uroloji likelihood rows for blood in urine, nausea and stone history; gogus_hastaliklari speech-limiting breathlessness cues (`story_subject: ["nefes"]`), 20 more reliever cues, 11 more deny phrases; kadin_dogum more subject words of the movement row, 30 more fluid-leak cues and the guard `not_after`. Packs: uroloji `protected` rows; kardiyoloji the kilos and period of a weight gain and "Kalp yetmezliği"; common the "içmem" and narrow "hep aynı" aliases and the sided flank aliases. Staff text: two lines may read told values in a RED session (`told_in_red`). Phrases: the relative's RED script and bridge, the check of a told "no". Flow: the fever slot of the RED core after a confusion RED. On-prem only the red column (decision 1). SC3, P3 and P6 partly built. No RED or YELLOW rule was lowered or removed | `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 23 | The history items H1 to H9 and the paediatric items P1 to P3 of the revision-23 drafts with the extras O-1, O-2 and O-3, approved by the clinical owner on 2026-12-19 (decisions 84, 85 and 86 item 9; docs/review/clinical-signoff-r23-2026-12-19.md, one row per item, old → new). Adult core (`common` 0.1.13): sisters and brothers (`siblings_sisters`, `siblings_brothers`), from 18 whether there are children, then daughters, sons and a child's ongoing health problem with its list (`children_any`, `children_daughters`, `children_sons`, `children_health`, `children_health_list`), the family history asked (was `doctor_completes`) with "Yüksek tansiyon", "İnme (felç)" and "Kanser" and its detail (`family_history_detail`), the family block last (`ol_family_block`); the pregnancy question for women from 18 to 60 (was 12 to 55). Paediatric core (`common_cocuk` 0.1.5): the child's sisters and brothers, long-term illness, surgery and family history, last. `ddx_abdominal_pain` 0.1.6: the gynaecology module to 60 (O-2). DDx weights 0.1.2: the ectopic exclusion over 60 (O-3). Phrase `family_bridge` (O-1). Record items only: no RED or YELLOW rule reads them; no RED or YELLOW rule was lowered or removed. P3 partly built (a child who answers is asked the history in the signed words: P16). On-prem only the red column (decision 1) | `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 24 | The round-25 reading words, signed word for word (decision 114; docs/review/clinical-signoff-r24-2026-12-21.md). Code-level reader words: W1 "başım dönüyo / döndü / dönmesi" in the story is dizziness told; W2 "midem ağrıyo / sancı" is abdominal pain told; W3 "dalga dalga" to the pain-frequency question is "Gelip gidiyor" (checked); W4 an affirmed "burkuldu / incindi / sakatlandım / çarptım" to the recent-injury question is a checked yes; W5 "ağzı (da) ıslak" denies "ağzı çok kuru" in `child_dehydration` (a checked "no" for that part). Body-site lexicon `body_sites_tr` 0.5.0: W6 "mide" is the abdomen (karın) as a pain site. W7 (a bare "dönüyo") is not added. No pack, decision table, phrase or translation changed; no RED or YELLOW rule lowered, removed or added | The clinician (role only), 2026-12-21, decision 114 |
| 25 | Sim review r27 N11, owner decision 117 (docs/review/clinical-signoff-r25-2026-12-21.md). Escalation only: the uroloji YELLOW `y_uncontrolled_colic` and its staff line `d_uncontrolled_colic` also read a 0–10 pain score of 8 or more (`pain_score`), beside `severity_peak`, `severity_worst` and `severity` (uroloji 0.1.11). Decision table `uroloji` 0.1.4: the M4 cover of `pain_score` by `severity` is removed (a triage input is never covered), so urology asks the pain score after a told severity too. Translations en/ar/ru re-pinned (`source_sha256`); no translated text changed. No patient-facing text changed (no clip); no RED or YELLOW rule lowered or removed; no red flag added | The clinician (role only), 2026-12-21, decision 117; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 28 | Sim review r28 R2, owner decision 128 (docs/review/signoff-r28-ped.md). P1: the pediatric YELLOW `y_child_red_flag_unknown` also reads `child_dehydration`, `child_lethargy`, `child_breathing_difficulty` and `child_seizure` = `unknown` (`common_cocuk` 0.1.6; `pediatri` hash above, it replaces `3cf4fd73712b7a4447f765ec859819c837cde14882ba369fdf2e2cfaca18d74d`). Reader words: L2 "gözyaşı"/"gözyaşları" with "geliyor"/"geliyo"/"akıyor"/"akıyo" denies the tears part of `child_dehydration`; V1 "incit" is a recent-injury verb. L1 not signed. Translations en/ar/ru of `common_cocuk` re-pinned (`source_sha256`); no translated text changed. No patient-facing text changed (no clip); no RED or YELLOW rule lowered or removed; no red flag added | The clinician (role only), 2026-12-22, decision 128; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 29 | Sim review r29, owner decision 130 (docs/review/signoff-r29.md). S1: the booth switch `booth_service.R29_TOLD_INJURY_KEPT` is on: after a sprain or blow told in the story and at least one unread "düşmedim" at the recent-injury told-check, a "Bilmiyorum" keeps the told injury as the answer (`recent_injury` = `yes`, marked `told_kept`, checked again in the end check); never after a signed denial of the injury itself (revision 24 W4 / revision 28 V1 verbs in the negative), never without a told injury verb, never for a told fall. S2: the staff line `staff_note_tr: "Yanıtlanmadı: {yanitlar}"` (staff only, Turkish) on the eight YELLOW rules raised by an unanswered red flag: `y_child_red_flag_unknown` (`common_cocuk` 0.1.7), `y_red_flag_unknown` (beyin_cerrahisi 0.1.6, dahiliye 0.1.10, dermatoloji 0.1.7, dis_hekimligi 0.1.4, endokrinoloji 0.1.7, enfeksiyon_hastaliklari 0.1.4, gastroenteroloji 0.1.6, genel_cerrahi 0.1.6, gogus_hastaliklari 0.1.9, goz_hastaliklari 0.1.4, kadin_dogum 0.1.6, kalp_damar_cerrahisi 0.1.4, kardiyoloji 0.1.11, kulak_burun_bogaz 0.1.5, noroloji 0.1.8, ortopedi 0.1.12, tibbi_onkoloji 0.1.4, uroloji 0.1.12), `y_allergy_reaction_unknown` (`common` 0.1.14), `y_self_harm_unknown` (`common_genel` 0.1.3), `y_harm_to_others_unknown` (psikiyatri 0.1.4), `y_cp_ddx_red_flag_unknown` (`ddx_chest_pain` 0.1.3), `y_ha_ddx_red_flag_unknown` (`ddx_headache` 0.1.6), `y_abd_ddx_red_flag_unknown` (`ddx_abdominal_pain` 0.1.7); every department hash above changes (the 26 rows after the revision-28 `pediatri` row replace the earlier rows of each department). L1 and the optional read-back line not signed. Translations en/ar/ru of the 25 edited packs re-pinned (`source_sha256`); no translated text changed. No rule's `when` or level changed; no patient-facing text changed (no clip); no RED or YELLOW rule lowered or removed; no red flag added | The clinician (role only), 2026-12-22, decision 130; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 30 | Sim review r30 T1, owner decision 131 (docs/review/signoff-r30.md, items A1 to A4; A5 not built). A1 `dahiliye` 0.1.10 → 0.1.11: module `cough_told` "Öksürük"; item `cough_present` (the signed gogus_hastaliklari label "Öksürük" and text "Öksürüğünüz var mı?", T2, module `cough_told`); trigger `t_cough_breathing` (`cough_present` = yes → module `cough_told`, items `breathless_at_rest`, `chest_pain_present`, `coughing_blood`); precedence `breathless_at_rest` and `coughing_blood` before `severe_bleeding` unless told; `y_red_flag_unknown` also reads `coughing_blood` = unknown. A2 `common` 0.1.14 → 0.1.15: `coughing_blood` moved from gogus_hastaliklari (same id, label, wording, tier and red flag; module `cough_red_flags` "Öksürük", opened by no common trigger) with `r_coughing_blood` (same `when`; script `s_red_cough`, the signed RED script text "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin.", same clip). A3 `gogus_hastaliklari` 0.1.9 → 0.1.10: the item and rule removed (from common now); `tier_overrides` `{item: coughing_blood, tier: T0, ask_always: true}`. A4: translations en/ar/ru of the three packs moved with the items (no new translated text) and re-pinned (`source_sha256`). Every department hash but `pediatri` changes (the 25 rows after the revision-29 `uroloji` row replace the earlier rows of each department). Escalation only: no rule lowered or removed, no new patient-facing text (no clip) | The clinician (role only), 2026-12-22, decision 131; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 31 | Sim review r30 (c), owner decision 134 (docs/review/signoff-r31.md, all eleven items as recommended). `pediatri` 0.1.2 → 0.1.3: module `child_belly`, items `child_belly_pain`, `child_bilious_vomit`, `child_stool_blood`, `child_belly_distension`, `child_pain_migration`, trigger `t_child_belly`, RED `r_child_bilious_vomit` and `r_child_belly_distension` (`s_red_child`), YELLOW `y_child_stool_blood` and `y_child_pain_migration` (R3.1). `common_cocuk` 0.1.7 → 0.1.8: `child_dehydration` urine part only and `child_dry_mouth` with `r_child_dry_mouth` (L1), `red_core_anything_else` (R3.2), `y_child_red_flag_unknown` reads the four new red flags. `dahiliye` 0.1.11 → 0.1.12, `enfeksiyon_hastaliklari` 0.1.4 → 0.1.5, `uroloji` 0.1.12 → 0.1.13: `fever_present` `text_proxy_tr` (R9). `fiziksel_tip_rehabilitasyon` 0.1.1 → 0.1.2: the ortopedi back-pain module, `t_back_pain`, `r_bladder_bowel_change`, `r_saddle_anaesthesia` (`s_red_ftr`), `y_leg_weakness`, `y_red_flag_unknown` (N18). `common` 0.1.15 → 0.1.16: `alcohol_use` and `severity_verbal` aliases (R6, R10), `allergies` `why_tr` (M4), `siblings_sisters`, `siblings_brothers`, `children_any` T2 (D6). Booth code: M2 abstain, L1 "çişi normal", N6 no prompt 1 after a story red flag, the belly ache told in the story. Every department hash changes (the rows after the revision-30 `uroloji` row). Escalation only for every RED and red flag; new patient-facing lines need clips. Decision 143: `child_stool_blood` T0, not a red flag; the seven child forms in the answerer overlay | The clinician (role only), 2026-12-22, decisions 134 and 143; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 32 | Examination form, owner decision 140 (docs/review/signoff-r31-forms.md P1 to P3, with the general form map `muayene-2`, F1 to F5). `common` 0.1.16: `smoking` and `fall_risk` asked of every adult (no longer `doctor_completes`), `alcohol_use` T2 → T1, the three asked last and outside the question limit (`ol_habits_fall_risk`, decision 141); signed wording and options unchanged; en/ar/ru re-pinned, no translated text changed. `pediatri` unchanged: no smoking, alcohol or fall-risk question for children. | the clinician (role only), recorded by Vivax Teknoloji on the clinical owner's instruction, 2026-12-22, decisions 140 and 141 |
| 33 | Owner decision 160 (docs/review/signoff-r33.md, as drafted): decision 151 family block by department (`common` `doctor_completes`, department `tier_overrides`); decision 152 told red-flag confirmations (`text_told_tr`, `text_told_proxy_tr`, en/ar/ru `told`/`told_proxy` on the AI-draft basis of decision 144); decision 155 the red-flag audit's must-add items (33 of 34, with goz_hastaliklari `retinal_detachment_signs`; pre-eclampsia in its hotfix); the round-4 RED rules `r_fall_hip_cannot_bear` (replaces revision 20 item 5's YELLOW for a fall with hip pain and no weight bearing), `r_uro_fever_colic` and `r_colic_single_kidney` with the new `single_kidney`; the psikiyatri path after "Konuşmak istemiyorum" (switch `R33_DECLINED_PATH` on). 17 decision tables re-signed (revision 33). Every department hash changes. No RED or YELLOW rule lowered or removed | The clinician (role only), 2026-12-23, decision 160; signed by the clinical owner |
| 34 | Hotfix, owner decision 155 (red-flag audit item 1). `kadin_dogum` 0.1.6 → 0.1.7: RED rules `r_obs_preeclampsia_headache_vision`, `r_obs_preeclampsia_upper_abdominal_pain` and `r_obs_preeclampsia_sudden_swelling` on the signed ddx_obgyn items `obs_severe_headache_vision`, `obs_upper_abdominal_pain` and `obs_sudden_swelling` (wording unchanged), each with `gestation_weeks` ≥ 20 (asked only after `pregnancy` = yes); script `s_red_kadin_dogum` (same clip). Precedence: the four `preg_*` red flags before the three items and `gestation_weeks` (ordering only, so a told obstetric red flag still comes first). `y_obs_preeclampsia_symptom` unchanged (before 20 weeks or with no week: non-red staff note). Translations en/ar/ru re-pinned (`source_sha256`), no translated text changed. Only the `kadin_dogum` hash changes (the row after the revision-30 `uroloji` row). Escalation only | The clinician (role only), 2026-12-22, decision 155; recorded by `Vivax Teknoloji` on the clinical owner's instruction |
| 35 | Owner decision 158 (extends decision 155). `kadin_dogum` 0.1.7 → 0.1.8: the RED rules `r_obs_preeclampsia_headache_vision`, `r_obs_preeclampsia_upper_abdominal_pain` and `r_obs_preeclampsia_sudden_swelling` also fire with `gestation_weeks` = "unknown" (a real "Bilmiyorum"; a week never asked never counts), the same as `gestation_weeks` ≥ 20; sudden swelling stays red. Same script, same red-source label, wording unchanged. Translations en/ar/ru re-pinned (`source_sha256`), no translated text changed. Only the `kadin_dogum` hash changes (the row after the revision-34 `kadin_dogum` row). Escalation only | The clinician (role only), 2026-12-23, decision 158 |
| 36 | Owner decision 167 (amends decision 160): noroloji `t_back_pain_screen` reads `pain_sites` only for `sirt` or `bel` and has `told_opens_only: true` (a told site that opens nothing waits for the end check); `noroloji` 0.1.10; en/ar/ru re-pinned, no translated text changed; no wording, rule or other trigger changed (no clip) | The clinician (role only), 2026-12-23, decision 167; signed by the clinical owner |
| 37 | Owner decision 169 (amends decision 167): noroloji `t_back_pain_screen` also opens on `sag_bacak` or `sol_bacak` (with `sirt`, `bel`); `told_opens_only` kept; `noroloji` 0.1.11; en/ar/ru re-pinned, no translated text changed; no wording, rule or other trigger changed (no clip) | The clinician (role only), 2026-12-23, decision 169; signed by the clinical owner |
| 38 | Owner decision 201 (docs/review/signoff-r38.md, PR #420): revisions 31 and 33 reconciled. Family counts by decision 151 (children T1 in kadin_dogum only, revision 31's T2 the default); revision 31's split dehydration question with a told confirmation per half (tr, relative's, en/ar/ru); the pediatri table 0.1.3 cue "gozyasi yok" → `child_dry_mouth`; fiziksel_tip_rehabilitasyon the union of both back-pain screens; green vomit asked once (`child_green_vomit`, `child_bilious_vomit` retired); `child_belly_pain` T1; versions `common` 0.1.18, `common_cocuk` 0.1.9, `dahiliye` 0.1.13, `enfeksiyon_hastaliklari` 0.1.6, `fiziksel_tip_rehabilitasyon` 0.1.3, `pediatri` 0.1.4, `uroloji` 0.1.14 | The clinician (role only), 2026-12-23, decision 201; signed by the clinical owner |
| 39 | Owner decision 195. Decision table `goz_hastaliklari` 0.1.1 → 0.1.2: the sudden vision loss alert row (`sudden_vision_loss`) also says "gorme kayb" ("görme kaybı", "görme kaybım", "aniden görme kaybı oldu"; as a word start also "görmemi kaybettim"), so a story that tells it is a told red flag (asked first; told then denied, the decision-148 staff line). Read by the reply reader too. No pack, prior, likelihood, other cue, alert or dedupe rule changed; no pack hash and no translation changes; no patient-facing text changed (no clip). Escalation only | The clinician (role only), 2026-12-23, decision 195 |
| 40 | Owner decision 212 (reviewed by the Medical Directorate, decision 205): pediatri `child_green_vomit` asks the past and the present ("Çocuğunuz yeşil renkli kustu mu ya da kusuyor mu?"), its child form and en/ar/ru; RED rule, unknown rule, precedence and cue unchanged; `pediatri` 0.1.5 | The clinician (role only), 2026-12-23, decision 212; signed by the clinical owner |
| 41 | Owner decision 214 (reviewed by the Medical Directorate, decision 205; #445): the children questions on one screen (`children_any`'s page `p_children`: "Kaç kız, kaç erkek?", "Kız" / "Erkek", "Yoksa sıfır diyebilirsiniz."), en/ar/ru; items, rules and records unchanged; `common` 0.1.19 | The clinician (role only), 2026-12-23, decision 214; signed by the clinical owner |
| 42 | Owner test on the pod, kit 3f.2e (cardiology visit; #271): ONE onset question that names the complaint. Turkish runtime wording (`onset_subject.SIGNED_TR`, 54 strings; pack texts unchanged): "<Konu> ne zaman başladı?" with the first told or confirmed complaint ("Göğüs ağrınız", "Karın ağrınız", "Baş ağrınız", "Kulak ağrınız", "Bel/Boyun/Omuz/Diz/Kalça ağrınız", "El ya da el bileği ağrınız", "Ayak ya da ayak bileği ağrınız", "Çarpıntınız", "Öksürüğünüz", "Kusma ya da ishal şikâyetiniz", "Döküntünüz", "Ateşiniz", "Ağrınız"), else "Şikâyetiniz ne zaman başladı?" (was "Şikâyetiniz ne zamandır var?"); a paediatric pack "Çocuğunuzun <göğüs ağrısı …> ne zaman başladı?" / "Çocuğunuzun şikâyeti ne zaman başladı?"; a relative typing "Hastanın <…> ne zaman başladı?" / "Hastanın şikâyeti ne zaman başladı?". The child's own signed wording, the plain rephrase after "Anlamadım" and the options are unchanged. en/ar/ru: unchanged, those sessions keep the signed `onset` translations (the naming is Turkish only): en "How long have you had this complaint?" / child "How long has your child had this problem?"; ar "منذ متى تعانون من هذه الشكوى؟" / child "منذ متى يعاني طفلكم من هذه الشكوى؟"; ru "Как давно Вас беспокоит эта жалоба?" / child "Как давно ребёнка беспокоит эта жалоба?". An answer in hours ("3 saat önce") is read as 3 hours and stored as the option "Bugün" (the form has no hour unit); when unsure the picked option and the patient's words are kept. Removed: `onset_days_count`, `onset_weeks_count`, `onset_months_count` are never asked (waived; ids kept for the form map); the count and unit come only from the one onset answer (`onset_amount`/`onset_unit`), else the option text. No triage rule, red flag, tier or number changed (no RED rule reads the count items). | C-MED medical gate, 2026-12-24 (#271; wording fix "Kusma ya da ishal şikâyetiniz"); signed by the owner, 2026-12-24, via ON-SITE (#271 comment 8028348956) |
| 43 | Owner approval of C-MED's urine proposal (Dahiliye visit report; #271): one urine screen `urine_change_screen` (yes/no/unknown, T1, complaint; no red flag, no triage rule), label "İdrar değişikliği (sıklık, gece, yanma)", text "Son zamanlarda idrarınızla ilgili bir değişiklik oldu mu? Örneğin her zamankinden çok daha sık idrara çıkma, gece idrara kalkma ya da yanma.", relative's text "Son zamanlarda hastanın idrarıyla ilgili bir değişiklik oldu mu? Örneğin her zamankinden çok daha sık idrara çıkma, gece idrara kalkma ya da yanma."; "Hayır" leaves `polyuria`, `urination_change` and `nocturia` unasked (not needed, never a "no"), "Evet"/"Bilmiyorum" asks `polyuria` and `urination_change` (module `urine_detail`); `nocturia` only after `polyuria` "yes" (module `nocturia_detail`, no longer with polydipsia alone); a told "yes" of one of the three skips the screen and is confirmed as before (`engine.URINE_SCREEN`); `low_urine` unchanged and asked before the screen; polydipsia, `t_hyperglycaemia` and `y_hyperglycaemia_pattern` unchanged; module titles reuse the signed labels; en/ar/ru are AI drafts on the decision-144 basis (native review pending); `dahiliye` 0.1.14 | C-MED medical gate on `cd7a3285`, 2026-12-24 (#271; replays 4/104 changed, no red flag lost); signed by the clinical owner, 2026-12-24, on the hospital line (#271) |
| 44 | C-SIM verify-5 finding 13 (#271 comment 8034890471; C-MED ruling (a)): a chest pain the story told lasting 20 minutes or more with no word of rest ("yarım saattir") makes `cp_rest_20min` due at once as before, but its check states only what was said and asks the rest: `text_told_duration_tr` "Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?", relative's `text_told_duration_proxy_tr` "Hastanın göğüs ağrısının 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?"; "Evet" is the told "yes" (RED `r_cp_rest_20min`, unchanged). A story that also said rest keeps the signed check of revision 33. en/ar/ru `told_duration`/`told_proxy_duration` are AI drafts on the decision-144 basis (native review pending). No threshold or other wording changed, and no rule lowered or removed; `kardiyoloji` 0.1.12 → 0.1.13. C-MED's ruling on the answers (2026-12-26): «Hayır» to that check records `cp_rest_20min` no; «Bilmiyorum» is RED by a new rule `r_cp_told_20min_onset_unknown` (`cp_told_20min` = yes and `cp_rest_20min` = unknown, script `s_red_cardiac`). `cp_told_20min` ("Anlatımda 20 dakikadan uzun göğüs ağrısı") is a new staff-only derived item, never asked, recorded from the story's words when the check is answered (whatever the answer), so the told duration stays in the staff summary after a «Hayır»; en/ar/ru drafted. The direct question's «Bilmiyorum» keeps `y_red_flag_unknown` only. No RED rule lowered or removed. The YELLOW rule `y_chest_pain_exertion` (cp_trigger exertion/both) is removed: severity is RED or not-red only, and no RED rule reads it (C-MED (a)). | Owner signed 2026-12-26 (relayed by the orchestrator in chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); its pack hashes stay pending with the revision-45 order and the relative's en/ar/ru drafts |
| 45 | C-SIM verify-5 finding 10 (#271 comment 8034890471): in a pregnancy the pre-eclampsia warning signs `obs_severe_headache_vision`, `obs_upper_abdominal_pain`, `obs_sudden_swelling` and the week question `gestation_weeks` (the inputs of the revision-34/35 RED rules) come before `severity`, `allergies`, `current_medicines` and the history block (`chronic_illness`, `previous_surgery`, `lmp_days_ago`, `pregnancy_confirmed`, `periods_stopped`): 32 precedence rows in `kadin_dogum`, tiers unchanged. Revision 34's rows keep the obstetric red flags first; replayed against the base, no RED-rule input is asked later and none is added or lost (red at answer 12, was 19). Ordering only: no wording, option, rule, threshold or translated text changed (en/ar/ru re-pinned); the items still open only once `pregnancy` is "yes"; `kadin_dogum` 0.1.9 → 0.1.10 | C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); pending: the owner's sign-off |
| 46 | C-SIM verify-5 finding 12 (#271 comment 8034890471; C-MED ruling (c)): a pregnancy answered "no" and stated in a later reply ("Hamileyim, 26 haftalığım") is put once again at once as a check (`pregnancy` `text_told_restated_tr` / `text_told_restated_proxy_tr`); "Evet" opens the obstetric red flags and the told week's check, "Bilmiyorum" opens the obstetric red flags (`t_obstetric`, `t_kd_warning`), "Hayır" keeps "no"; once per visit. New staff-only `pregnancy_stated_later` (derived, never asked) keeps the patient's words whatever the answer. No RED or YELLOW rule changed; `common` 0.1.19 → 0.1.20. C-MED gate of e712bc1ff: every statement keeps its words on the staff line (joined «1. kez: "…"; 2. kez: "…"»), also after RED; a relative's «kızım hamile» is the patient's; a statement outside the pregnancy gate (age outside 18–60, a man) goes to the new staff-only `pregnancy_stated_outside` and opens nothing. Owner rulings of 2026-12-26 (relayed by the orchestrator): a woman's own statement opens the obstetric red flags at any age, under 18 and over 60 included (a told fact checked like the story's, never the re-ask); in a man's session (the appointment's sex or his answer «Erkek») the pregnancy question, its re-ask and every question only a pregnancy opens are never asked, checked or answered (engine `sex_gate`: every item whose openers can never hold for a man, read from the pack; at the booth, where the sex is asked, the sex comes first when such an item would be next, so a woman's told red flag waits one question at most; this changes revision 17 item 17 at the booth: a told pregnancy now comes after the sex question, still before the age; someone else's pregnancy, «kızım gebe, 20 haftalık», never fills the patient's week), and any words of a pregnancy, anyone's («eşim hamile»), go to `pregnancy_stated_outside` only, reworded for men: «Gebelikten söz etti; kayıtlı cinsiyeti erkek, gebelik soruları sorulmadı» (en/ar/ru drafted; wording pending the owner). | Owner signed 2026-12-26 (relayed by the orchestrator in chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); its pack hashes stay pending with the revision-45 order and the relative's en/ar/ru drafts |
| 47 | C-MED ruling (b) on C-SIM verify-5 finding 13 (#271): a new `kardiyoloji` T0 red flag `cp_exertion_20min`, label «Eforla başlayıp dinlenmeyle 20 dakikada geçmeyen göğüs ağrısı», text «Yürürken ya da merdiven çıkarken başlayan göğüs ağrınız, durup dinlendiğiniz halde 20 dakikadan uzun sürdü mü?», relative's `text_proxy_tr` «Hastanın yürürken ya da merdiven çıkarken başlayan göğüs ağrısı, durup dinlendiği halde 20 dakikadan uzun sürdü mü?»; en/ar/ru texts as approved, their labels AI drafts. «Evet» is RED (`r_cp_exertion_20min`, script `s_red_cardiac`); a direct «Bilmiyorum» is the staff line `y_red_flag_unknown` only (RED there is an owner question). Opened by `t_cp_exertion_20min` (module `cp_exertion_20min_detail`, the signed title «Göğüs ağrısı») only with `chest_pain_present` yes and any of: `cp_trigger` exertion or both; `cp_trigger` «Bilmiyorum»; the told 20-minute check answered «Hayır» (`cp_told_20min` yes and `cp_rest_20min` no). Precedence: before the severity, the allergies, the medicines and the history block (finding 10's order). Asked once; never kept over a told chest pain the patient denied (nor is `cp_trigger` then; C-MED ruling 8020546853's kept gates are unchanged for the other flags); never filled from the story or a reply (no signed told check states only what was said). No other item, rule, option or threshold changed; `kardiyoloji` 0.1.13 → 0.1.14. C-MED yes (2026-12-26): `cp_exertion_20min` is asked before the bleeding screen while the story told no bleeding, like every other `kardiyoloji` red flag (round-8 F18; ordering only). | Owner approved the wording 2026-12-26 (relayed by the orchestrator in chat); C-MED medical gate passed 2026-12-30 (replays, proxy-child c60ee8bd3); its pack hash stays pending with revision 44's |
| 48 | Decision 218 (new exertional chest pain is RED; owner signed the wording and the rule 2026-12-26 via the orchestrator; C-MED gate): `kardiyoloji` 0.1.15. RED `r_cp_exertion_new` when `chest_pain_present` is yes, `cp_trigger` is exertion or both and `onset` is today, yesterday or a few days ago. Begun weeks ago: two new T0 items (inputs of the RED rule, not red flags by themselves; never skippable) in module `cp_exertion_recent_detail` (trigger `t_cp_exertion_recent`), `cp_exertion_lt2wk` «Bu ağrı başlayalı iki haftadan az mı oldu?» (relative «Hastanın bu ağrısı başlayalı iki haftadan az mı oldu?», staff label «Efor ağrısı iki haftadan kısa süredir») and `cp_exertion_ongoing` «Bu ağrı son günlerde de oluyor mu?» (relative «Hastanın bu ağrısı son günlerde de oluyor mu?», staff label «Efor ağrısı son günlerde de oluyor»), with the signed EN, AR and RU texts; RED `r_cp_exertion_recent` (owner decision on 218, reading A, signed by the owner 2026-12-26, relayed by the orchestrator): for exertional chest pain begun weeks ago (or onset unknown), RED when each of Q1 (under two weeks) and Q2 (still happening lately) is «Evet» or «Bilmiyorum»; a «Hayır» to either is not RED by 218. All 9 answer combinations tested (onset weeks and «Bilmiyorum»); a hedged «hayır galiba» reads «Bilmiyorum» (RED); neither question can be skipped, and one left unanswered when the visit ends is empty, not RED by 218 (decision 221). Longer is not RED. Both asked in the next batch (before severity, allergies, medicines and the history block). No RED rule lowered or removed; fits with `cp_exertion_20min` (revision 47) and the removal of `y_chest_pain_exertion` (revision 44). The en/ar/ru texts and staff labels are signed as drafted. The told-gate filters read a `TOLD_DENIED_RED` rule over the told values too, so `cannot_bear_weight`, `chills`, the reliever counts and `joint_fever` stay kept as before; only `cp_trigger` after a denied told chest pain is dropped. Replays (104 runs): the 4 `kardiyoloji` runs change (red-relevant list only; ask order and triage unchanged). Tests: `test_decision_218.py`. | Owner signed the Turkish texts, relative forms, staff labels, en/ar/ru and the RED rule as drafted, 2026-12-26 (relayed by the orchestrator in chat; owner as signer); pending: C-MED medical gate (replays) on the commit |
| 49 | Decision 224 (the told check of `cp_exertion_20min`; owner signed the Turkish 2026-12-26 via the orchestrator; C-MED gate): `kardiyoloji` 0.1.16. A story that told an exertional chest pain lasting more than 20 minutes despite rest is checked with `text_told_tr` «Anlattığınıza göre yürürken ya da merdiven çıkarken başlayan göğüs ağrınız, durup dinlendiğiniz halde 20 dakikadan uzun sürdü. Doğru mu?» (relative's `text_told_proxy_tr` «Anlattığınıza göre hastanın yürürken ya da merdiven çıkarken başlayan göğüs ağrısı, durup dinlendiği halde 20 dakikadan uzun sürdü. Doğru mu?»); «Evet» is the told "yes" (RED `r_cp_exertion_20min`, unchanged), «Hayır» asks the signed question. Revision 48's two RED rules keep reading the confirmed chest pain (so a told exertional trigger never fires them after a «Hayır» to the chest pain, verifier D1), and that input leaves the chest-pain gate's answer reading as it was before decision 218 (`answer_support.READER_NEUTRAL_INPUTS`). C-MED ruling P1 (A, 2026-12-26): outside the answer reading the gate is more careful than before decision 218, accepted as the safe side: (i) an «Evet» to the chest pain later denied in words is not offered the one-time premise check (decision 105) and the chest-pain questions are asked again; (ii) an «evet» to the check of a told «hayır» chest pain goes through the read-back; (iii) the chest pain is passed over as not applicable only strictly, and no relief line is said after it. A told `onset` is asked first only while its told value can still complete a RED rule (`engine.VALUE_GATED_URGENT`; a told «birkaç aydır» keeps its place at the end check). `cp_trigger`, now a RED-rule input, is passed over as not applicable only with the chest pain denied. C-MED rulings on revision 48 (2026-12-26): (a) an exertional chest pain with onset «Bilmiyorum» asks the two follow-ups like «Birkaç hafta önce» (`t_cp_exertion_recent` and `r_cp_exertion_recent` read `onset` in weeks or unknown), never RED by itself; (b) review edits of the two follow-ups get the red flags' edit protection (`edit_reading.EDIT_PROTECTED_RED_INPUTS`: an unread edit never leaves their «Hayır» standing, a «Bilmiyorum» never weakens their «Evet»). C-MED ruling P2: a told exertional trigger with a told onset that could complete a 218 rule (today, yesterday, a few days, weeks or «Bilmiyorum»; never months) asks the chest pain first (`frontier.TOLD_ARMED_GATES`), then the told onset; the told trigger follows the chest-pain red flags the signed precedence puts before it, before the history block (ordering only). C-MED ruling P3: the two follow-ups are read as carefully as a red flag (`answer_support.CAREFUL_RED_INPUTS`, also in the API reader): a hedged «hayır galiba» is «Bilmiyorum», a clear «Hayır» is the patient's correction. In the API they are also checked like red flags (`booth_service.careful_spec`: the end check and the explicit read-back, no model follow-up or varied line), never shown as red flags; a red flag the story told «Evet» is still asked before the armed chest pain. `cp_exertion_20min` is no longer asked-only (`engine.ASKED_ONLY_ITEMS` is empty); its opening and `ANSWERED_GATE_ONLY` (never kept over a denied told chest pain) are unchanged; it now also comes before the bleeding screen `severe_bleeding` like every other kardiyoloji red flag (sign-off r10 F18, missed in revision 47). No RED rule lowered or removed. en/ar/ru `told`/`told_proxy` are AI drafts pending review. The new lines need clips. | Owner signed the Turkish 2026-12-26 (relayed by the orchestrator in chat; owner as signer); pending: C-MED medical gate (replays) on the commit; en/ar/ru drafts pending |
| 50 | C-FLOW v1.0.1 harm words; no pack changed (every pack keeps its version and hash). The patient's own first-person harm-word table `content/decision/harm_words/firstperson_selfharm.yaml` and the relative's table `content/decision/harm_words/proxy_selfharm.yaml` (owner ruling (B): the relative's self-harm statement in every department, its harm-to-others guard «kendimi»/«kendini»); decision tables `endokrinoloji`, `fiziksel_tip_rehabilitasyon`, `hematoloji`, `nefroloji`, `psikiyatri`, `romatoloji` 0.1.2 → 0.1.3 and `genel`, `plastik_cerrahi` 0.1.1 → 0.1.2: the signed first-person self-harm cues in a second, story-only row (placement per C-MED ruling (a), 2026-12-29; no phrase change) and psikiyatri's harm-to-others guard «kendimi»/«kendini». The en/ar/ru drafts of the relative's wording stay pending | Signed by the clinical owner 2026-12-29, relayed by the orchestrator (first-person content sha256 `2cecd54c…d319`; relative's table signed sha256 `5b9ed525…e9fb` and owner ruling (B), 2026-12-29, relayed); recorded by C-FLOW, not signed by C-FLOW or C-MED |
| 51 | C-FLOW v1.0.1 re-ask lexicon (proposal on `claude/flow-v101-reask-lexicon-proposal`); no pack changed (every pack keeps its version and hash). Decision tables, versions unchanged and each `signoff` record the one signed before (the files are byte for byte the signed ones): `beyin_cerrahisi` 0.1.2 and `noroloji` 0.1.5, alert rows of one-sided numbness («kolum uyuştu», «bacağım uyuşuyor», «yüzümde uyuşma»; 18 cues) for `sudden_one_side_weakness`; `dahiliye` 0.1.7, `kardiyoloji` 0.1.6 and `noroloji` 0.1.5, the signed gogus_hastaliklari cue "nefes alamiyor" for `breathless_at_rest` (in dahiliye, one cue of revision 30 option A5's breathless row). Not "nefesim kesil" in these rows. Owner ruling "Leave it": gogus_hastaliklari keeps its signed "nefesim kesil" cue and its over-reading (no change to that table). The signing note's known gaps are accepted. For v1.0.1 only | Signed by the clinical owner 2026-12-29 ("Sign as drafted"), relayed by the orchestrator via C-MED; signing note sha256 `970412bc8be6c4c5364bf39eda80afc246fcf8fdbf685dde92e737ca427155b8`; owner ruling "Leave it" (gogus_hastaliklari «nefesim kesil»), 2026-12-29, relayed; recorded by C-FLOW, not signed by C-FLOW or C-MED |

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

## Lexicons, decision tables, staff text and UI strings — revision 9

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-12 on the instruction of the clinical owner, who
approved every proposed default of docs/review/clinical-signoff-r4-defaults-2026-12-12.md ("Approve all")
and the researched values of A1, B3, B5, B9 and B18. The pharmacist (P1, P5), the clinician (decision tables,
clinical rows) and Vivax Teknoloji sign. No person's name is recorded on their behalf.

**Decision tables (signed by the clinician; `signoff.revision: 9`, version 0.1.2).**

- `content/decision/kardiyoloji.yaml`: A1 rows `cp_cold_sweat` {stable_angina 0.15, acs 0.5, arrhythmia
  0.2, heart_failure 0.2, risk_followup 0.03, non_cardiac_chest_pain 0.15} and `cp_breathless` {0.3, 0.45,
  0.3, 0.65, 0.04, 0.2} replace the combined row; B3 `cp_radiation` outcomes left_arm, right_arm,
  both_arms, jaw, back, none; A2 `deny_cues` for `cp_rest_20min` ("durunca gec", "dinlenince gec",
  "oturunca gec", "dinlenince azal", "durunca azal"; not "merdivende") with the four approved semantics
  and the findings that still make the reply abstain.
- `content/decision/noroloji.yaml`: R7-1 `deny_cues` for `worst_headache` ("hep boyle", "hep ayni",
  "her zamanki gibi", "her zamanki agri", "yillardir boyle"); any finding word ("birden", "aniden",
  "en kotu", "en siddetli", "patlar gibi", "ilk defa", "ilk kez", "hic boyle"), negated or not, keeps the
  abstention. D1 (a): `pain_qualities` covered by `headache_features`.
- `content/decision/ortopedi.yaml`: R7-2 a told or answered non-empty `pain_sites` implies a pending
  `pain_present = yes`, checked at the end (P2).

Sources added to the kardiyoloji table (A1, B3): Panju AA et al., JAMA 1998;280:1256-63 (PMID 9786377);
Swap CJ, Nagurney JT, JAMA 2005;294:2623-9 (PMID 16304077); Body R et al., Resuscitation 2010;81:281-6
(PMID 20036454); Fanaroff AC et al., JAMA 2015;314:1955-65 (PMID 26547467). Other revision-9 citations:
B5 ESC 2024 Guidelines for the management of chronic coronary syndromes (Vrints et al., Eur Heart J
2024;45:3415), Figure 4 legend (premature coronary disease: men under 55, women under 65); B9 ADA Standards of
Care in Diabetes 2025 (hypoglycaemia below 70 mg/dL), Umpierrez et al., Diabetes Care 2024 (PMID 39052901),
meter range 20–600 mg/dL (OneTouch Verio, Contour Next); B18 NICE NG143 1.2.11–1.2.13 (age in whole years
over-includes 6–11 months on purpose: `y_infant_fever_39` fires at 39.0 °C for every child under one year
who is not under three months; the under-three-months RED is unchanged); A2 ESC 2024 CCS and ESC 2023 ACS.

**Lexicon (signed by the pharmacist).** `content/lexicon/medicines_tr.yaml` 1.0.1: P5 phrase
`{phrase: "ateş düşürücü", class: analgesic}`.

**Staff text (Turkish only, never patient-facing, never changes triage;
`services/api/src/onvizit_api/staff_view.py`, sent as `StaffHandoff.prompts`).**

- A13 the YELLOW rule's `staff_note_tr` "Kapiller kan şekeri" when `y_hyperglycaemia_pattern` fired (code
  `yellow_note`).
- B9 `GLUCOSE_PROMPT_TR` "Ev şeker ölçümü: {value} mg/dL — hastaya sorun" when `known_glucose` is below 70
  or 300 and above (code `glucose`).
- B4 `PACK_YEARS_TR` "Paket-yıl (hastanın yanıtlarından): {value}", years × cigarettes a day ÷ 20 (code
  `pack_years`).
- P1/S4 `BLEEDING_RISK_TR` "Kanama riskini artırabilecek ilaç (doğrulanmadı)" and the names, on every RED,
  from the lexicon classes antiplatelet, anticoagulant and nsaid (no `analgesic` entry is an NSAID; not
  steroid) (code `bleeding_risk`).
- S3 `NOT_ASKED_TR` "Sorulmadı, lütfen hastaya sorun" as the age or sex value of a RED handoff when it was
  not asked.
- E1 the triage review code `red_flag_story_conflict` when a red flag the story told ("yes" extracted from
  the narrative) is answered "no" (a review code: never the level).

**Pack translations (signed).** Every English, Arabic and Russian file of the nine
packs revision 9 changed was drafted by an AI with the new `source_sha256` and is signed: `draft: false`, `signoff: {by: "Vivax Teknoloji", role: "clinical sign-off (organisation)", at: "2026-12-12"}`, recorded on the clinical owner's instruction of 2026-12-12 (as in revisions 5, 7 and 8):
`i18n/en/common.yaml`, `i18n/en/common_cocuk.yaml`, `i18n/en/common_genel.yaml`, `i18n/en/dahiliye.yaml`,
`i18n/en/endokrinoloji.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`,
`i18n/ar/common.yaml`, `i18n/ar/common_cocuk.yaml`, `i18n/ar/common_genel.yaml`,
`i18n/ar/dahiliye.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/noroloji.yaml`,
`i18n/ar/ortopedi.yaml`, `i18n/ar/pediatri.yaml`, `i18n/ru/common.yaml`, `i18n/ru/common_cocuk.yaml`,
`i18n/ru/common_genel.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/endokrinoloji.yaml`,
`i18n/ru/kardiyoloji.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/pediatri.yaml`.
Texts are the round-4 rows' drafts; new wording is drafted (B20 label, R7-4, the labels of
`smoking_years`, `smoking_per_day`, `dka_vomiting`, `antipyretic_hours_ago`, the `hyperglycaemia` module).
A native-speaker review is still welcome and would be recorded here; no person's name is recorded on anyone's behalf.

**Recorded, not built (keep as today).** C5 (the general "no" stays a "no"), E2 (a correction intent keeps
today's record), S6 (not needed: A1 split the combined item).

**Not built (open).** S1 and S2 (the handoff has no attached alert clause or abstained-reply record yet),
S5 (the implied negative's label lives in the engine's summary, which is shared with the patient's end check),
U1 (it replaces the pack question by a confirmation, a booth-flow change), U2 (the end-check card shows a
list, not a per-fact line), U3 (the API has no concern signal to the patient UI), and for B9 the HI/LO answers
(a number item has no non-numeric answers in DSL v2) and the read-back of a value below 40.

**Clips (Turkish, rendered 2026-12-12).** The 64 new or changed Turkish texts below were rendered with the
pinned voice and added to `content/clips/manifest.json` (no prune); `services/inference/scripts/verify_manifest.py`
passes. Translations are not gated. The `s_red_endokrinoloji` script and the `cancer_history` help reuse texts that already have clips.

| Pack | Item / option | Text |
| --- | --- | --- |
| `common` | `severity` | Şikâyetiniz şu anda sizi ne kadar rahatsız ediyor? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. |
| `common` | `severity_peak` | Şikâyetiniz en kötü olduğunda ne kadar şiddetli? 0 hiç yok, 10 ise olabilecek en kötü demek. |
| `common` | `family_history` | Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını seçebilirsiniz. |
| `common` | `family_history.early_heart` | Anne, baba, kardeş ya da çocuklarınızdan birinde erken yaşta kalp krizi, stent ya da bypass (erkeklerde 55, kadınlarda 65 yaşından önce) |
| `common` | `family_history.other` | Başka bir hastalık |
| `common_cocuk` | `severity` | Gördüğünüz kadarıyla, çocuğunuzun şikâyeti şu anda onu ne kadar rahatsız ediyor? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. |
| `common_cocuk` | `severity_peak` | Sizce çocuğunuzun şikâyeti en kötü olduğunda ne kadar şiddetli? 0 hiç yok, 10 ise olabilecek en kötü demek. |
| `common_cocuk` | `child_stiff_neck` | Ateşiyle birlikte çocuğunuzun ensesi sertleşti mi, yani başını öne eğmekte zorlanıyor mu? |
| `common_cocuk` | `child_non_fading_rash` | Ateşiyle birlikte çocuğunuzda, üzerine bastırınca solmayan morumsu bir döküntü var mı? |
| `dahiliye` | `urination_change` | Tuvalete çıkarken yanma oluyor mu? |
| `dahiliye` | `polyuria` | Son zamanlarda her zamankinden çok daha sık idrara çıkıyor musunuz? |
| `dahiliye` | `polydipsia` | Son zamanlarda her zamankinden çok daha fazla su içiyor musunuz? |
| `dahiliye` | `rapid_breathing` | Son günlerde hızlı hızlı ya da derin derin nefes aldığınız oldu mu? |
| `dahiliye` | `drowsy_confused` | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiniz mi? |
| `dahiliye` | `dka_vomiting` | Son bir iki günde kustunuz mu? |
| `dahiliye` | `hyperglycaemia_symptoms.bulanik_gorme` | Bulanık görme |
| `dahiliye` | `hyperglycaemia_symptoms.karincalanma` | Ellerde ya da ayaklarda karıncalanma |
| `dahiliye` | `hyperglycaemia_symptoms.sik_enfeksiyon` | Sık sık enfeksiyon geçirme |
| `dahiliye` | `hyperglycaemia_symptoms.agiz_kurulugu` | Ağız kuruluğu |
| `dahiliye` | `known_glucose` | Kan şekeriniz son zamanlarda ölçüldüyse, kaç çıktı? |
| `dahiliye` | `known_glucose.mg_dl.unit` | miligram desilitre |
| `kardiyoloji` | `cp_cold_sweat` | Göğüs ağrınızla birlikte soğuk soğuk terlediğiniz oldu mu? |
| `kardiyoloji` | `cp_breathless` | Göğüs ağrınızla birlikte nefesiniz daraldı ya da kesildi mi? |
| `kardiyoloji` | `cp_crescendo` | Son haftalarda göğüs ağrınız eskisinden daha sık ya da daha az zorlanınca gelmeye başladı mı? |
| `kardiyoloji` | `cp_relief_rest` | Göğüs ağrınız durup dinlenince birkaç dakika içinde geçiyor mu? |
| `kardiyoloji` | `cp_radiation.left_arm` | Sol kola |
| `kardiyoloji` | `cp_radiation.right_arm` | Sağ kola |
| `kardiyoloji` | `cp_radiation.both_arms` | İki kola da |
| `kardiyoloji` | `smoking_years` | Toplam kaç yıl sigara içtiniz? Bıraktıysanız içtiğiniz yılları sayın. |
| `kardiyoloji` | `smoking_years.yil.unit` | yıl |
| `kardiyoloji` | `smoking_per_day` | Günde yaklaşık kaç sigara içiyorsunuz? Bıraktıysanız, o zamanki miktarı söyleyin. |
| `kardiyoloji` | `smoking_per_day.tane.unit` | tane |
| `noroloji` | `headache_side` | Baş ağrınız başınızın tek tarafında mı oluyor? |
| `noroloji` | `aura_present` | Baş ağrınızdan önce ya da sırasında, gözünüzde zikzak ışıklar ya da bir yerinizde uyuşma gibi geçici bir şey oluyor mu? |
| `noroloji` | `aura_type` | Bunlardan hangileri oluyor? Birden fazlasını seçebilirsiniz. |
| `noroloji` | `aura_type.gorme` | Gözümde ışıklar ya da zikzak çizgiler |
| `noroloji` | `aura_type.his` | Bir yerimde uyuşma ya da karıncalanma |
| `noroloji` | `aura_type.konusma` | Konuşmakta zorlanma |
| `noroloji` | `aura_type.diger` | Başka bir şey |
| `noroloji` | `aura_minutes` | Bu belirtiler genellikle kaç dakika sürüyor? |
| `noroloji` | `analgesic_days_month` | Bir ayda kaç gün ağrı kesici alıyorsunuz? |
| `noroloji` | `hormonal_contraception` | Doğum kontrol hapı, bandı ya da halkası gibi hormon içeren bir ilaç kullanıyor musunuz? |
| `ortopedi` | `saddle_anaesthesia` | Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma var mı? |
| `ortopedi` | `leg_weakness` | Bacaklarınızda güçsüzlük var mı? |
| `ortopedi` | `leg_numbness` | Bacaklarınızda ya da ayaklarınızda uyuşma var mı? |
| `ortopedi` | `weakness_progressive` | Bacağınızdaki güçsüzlük gittikçe artıyor mu? |
| `ortopedi` | `fever` | Bel ağrınızla birlikte ateşiniz var mı, ya da son günlerde ateşlendiniz mi? |
| `ortopedi` | `cancer_history` | Daha önce size kanser olduğu söylendi mi? |
| `pediatri` | `ear_pain` | Çocuğunuzun kulağı ağrıyor mu, ya da kulağını sık sık çekiyor mu? |
| `pediatri` | `ear_discharge` | Kulağından akıntı geliyor mu? |
| `pediatri` | `ear_side` | Hangi kulağı? |
| `pediatri` | `ear_side.sag` | Sağ kulağı |
| `pediatri` | `ear_side.sol` | Sol kulağı |
| `pediatri` | `ear_side.iki` | İki kulağı da |
| `pediatri` | `cough` | Çocuğunuz öksürüyor mu? |
| `pediatri` | `rash` | Çocuğunuzun vücudunda yeni çıkan bir döküntü var mı? |
| `pediatri` | `vomiting_diarrhoea` | Çocuğunuzda bunlardan hangileri var? Birden fazlasını seçebilirsiniz. |
| `pediatri` | `child_fever_max` | Ölçtüyseniz, çocuğunuzun ateşi en yüksek kaç dereceydi? |
| `pediatri` | `antipyretic_given` | Bu hastalık sırasında çocuğunuza ateş düşürücü verdiniz mi? |
| `pediatri` | `antipyretic_hours_ago` | En son kaç saat önce verdiniz? |
| `pediatri` | `antipyretic_hours_ago.saat.unit` | saat |
| `pediatri` | `child_vaccines` | Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı? |
| `pediatri` | `child_vaccines.tam` | Evet, tam |
| `pediatri` | `child_vaccines.eksik` | Eksik aşısı var |

**Patient-web catalogue strings.** None added or changed in revision 9.

Changing anything above needs a new sign-off recorded here.

## Lexicons, decision tables, staff text and UI strings — revision 10

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-12 on the instruction of the clinical owner, who
approved the round-8 review items F1, F7, F10, F12, F18 and F19 on 2026-12-12 and instructed that Vivax
Teknoloji signs them as pack revision 10, as for revisions 7–9. No person's name is recorded on anyone's behalf.

**Decision tables and lexicons.** Unchanged. `cp_breathless_rest` is a red flag, so it is asked before any
decision-table ordering; `cp_crescendo` before `cp_breathless` and the breathlessness follow-up before
`cp_trigger` are pack `precedence` rows.

**Pack mechanisms (DSL v2, optional fields, old hashes unaffected).**

- `precedence[].unless_told` (F18): the row holds its `after` item back only while none of the listed yes/no
  items was told or answered "yes". 20 packs order `severe_bleeding` after their own red flags and the T0
  questions that open them, `unless_told: [severe_bleeding]` (ortopedi `[severe_bleeding, recent_injury]`).
  A bleeding cue from the department's decision-table alert in the story is recorded as a told
  `severe_bleeding = yes` (confirmed like any told fact), which lifts the hold.
- `red_rules[].staff_note_tr` (F19): a staff-only note shown on the handoff when that RED rule fired.
- Answer reading (F1): an item a RED rule reads whose "yes" opens a red-flag question (`cp_breathless`; also
  pediatri `child_fever`) is read as carefully as a red flag (a mixed or episodic reply abstains and the clarify
  text is shown), so a misread "no" cannot close the red-flag follow-up.

**Staff text (Turkish only, never patient-facing, never changes triage;
`services/api/src/onvizit_api/staff_view.py`, sent as `StaffHandoff.prompts`).**

- F19 "Belirtilerin başlama saati / son normal görülme: hastaya sorun" on a RED from `r_sudden_weakness`,
  `r_speech_difficulty` (noroloji) or `r_sudden_one_side_weakness` (beyin_cerrahisi) (code `red_note`).
- F1 the YELLOW note "Efor dispnesi, istirahatle geçiyor: acil kardiyoloji değerlendirmesi önerilir" when
  `y_cp_exertional_breathless` fired (code `yellow_note`).

**UI phrase (signed with its translations).** F7 `told_confirm` (kind `confirm`, `template: true`):
"Anlattığınıza göre: {label}: {value}. Doğru mu?"; English "From what you told me: {label}: {value}. Is that
right?", Arabic "حسب ما ذكرتموه: {label}: {value}. هل هذا صحيح؟", Russian "По Вашим словам: {label}: {value}.
Это верно?". The slots take the pack's signed item label and the told value's signed option text (or the
patient's own number and unit); a yes/no item is confirmed this way only when the told value is "yes". The
filled-in text is spoken with on-demand TTS: a template phrase is never pre-rendered (`clipbuild` and
`verify_manifest.py` skip it).

**Pack translations (signed).** Every English, Arabic and Russian file of the 21 packs revision 10
changed was drafted by an AI with the new `source_sha256` and is signed: `draft: false`, `signoff: {by: "Vivax
Teknoloji", role: "clinical sign-off (organisation)", at: "2026-12-12"}`, recorded on the clinical owner's
instruction of 2026-12-12 (as in revisions 5, 7, 8 and 9):
`i18n/en/beyin_cerrahisi.yaml`, `i18n/en/common.yaml`, `i18n/en/common_cocuk.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/dis_hekimligi.yaml`, `i18n/en/endokrinoloji.yaml`, `i18n/en/enfeksiyon_hastaliklari.yaml`, `i18n/en/gastroenteroloji.yaml`, `i18n/en/genel_cerrahi.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/goz_hastaliklari.yaml`, `i18n/en/kadin_dogum.yaml`, `i18n/en/kalp_damar_cerrahisi.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/kulak_burun_bogaz.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/pediatri.yaml`, `i18n/en/psikiyatri.yaml`, `i18n/en/tibbi_onkoloji.yaml`, `i18n/en/uroloji.yaml`, `i18n/ar/beyin_cerrahisi.yaml`, `i18n/ar/common.yaml`, `i18n/ar/common_cocuk.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/dis_hekimligi.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/enfeksiyon_hastaliklari.yaml`, `i18n/ar/gastroenteroloji.yaml`, `i18n/ar/genel_cerrahi.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/goz_hastaliklari.yaml`, `i18n/ar/kadin_dogum.yaml`, `i18n/ar/kalp_damar_cerrahisi.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/kulak_burun_bogaz.yaml`, `i18n/ar/noroloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/psikiyatri.yaml`, `i18n/ar/tibbi_onkoloji.yaml`, `i18n/ar/uroloji.yaml`, `i18n/ru/beyin_cerrahisi.yaml`, `i18n/ru/common.yaml`, `i18n/ru/common_cocuk.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/dis_hekimligi.yaml`, `i18n/ru/endokrinoloji.yaml`, `i18n/ru/enfeksiyon_hastaliklari.yaml`, `i18n/ru/gastroenteroloji.yaml`, `i18n/ru/genel_cerrahi.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/goz_hastaliklari.yaml`, `i18n/ru/kadin_dogum.yaml`, `i18n/ru/kalp_damar_cerrahisi.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/kulak_burun_bogaz.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/psikiyatri.yaml`, `i18n/ru/tibbi_onkoloji.yaml`, `i18n/ru/uroloji.yaml`.
Most of these files change only their hash (the F18 precedence rows and the F19 staff notes carry no patient
wording); new texts are in common (the four `why_tr`), dahiliye, kardiyoloji and ortopedi.

**Drafted wording for clinician review.** The round-8 review gave only the `cp_breathless` clarify text and
the told-confirm template; the rest was drafted for this revision and is signed on the owner's instruction,
with clinician review welcome: `cp_breathless_rest` text and label "Dinlenince geçmeyen nefes darlığı",
module `cp_breathless_detail`, the `cp_cold_sweat` clarify text, the four `why_tr` texts, `weight_loss_kg`
text, label "Verilen kilo" and module `weight_loss_detail`, `back_pain_aggravating` text, label "Bel ağrısını
artıran durumlar" and its options, and the English, Arabic and Russian texts of all of these.

**Recorded, not built.** F1 exertion and rest-relief cues in `narrative_fill` (the precedence rows order the
questions without them); F19 the told text span in the handoff; F10 storing facts volunteered in any reply
(only the two new questions are built).

**Clips (Turkish, rendered 2026-12-12).** The 9 new Turkish texts below (347 characters) were rendered with the pinned voice on the owner's approval and added to `content/clips/manifest.json` (no prune); `services/inference/scripts/verify_manifest.py` passes.

| Pack | Item / option | Text |
| --- | --- | --- |
| `dahiliye` | `weight_loss_kg` | Yaklaşık kaç kilo verdiniz? |
| `kardiyoloji` | `cp_breathless_rest` | Bu nefes darlığı, durup dinlendiğiniz halde devam etti mi? |
| `kardiyoloji` | clarify `cp_breathless` | Ağrı sırasında nefesiniz o kadar daraldı mı ki, dinlendiğiniz halde geçmedi? |
| `kardiyoloji` | clarify `cp_cold_sweat` | Bu terleme ağrıyla birlikte, soğuk soğuk ve dinlenince geçmeden mi oldu? |
| `ortopedi` | `back_pain_aggravating` | Bel ağrınız en çok ne zaman artıyor? Birden fazlasını seçebilirsiniz. |
| `ortopedi` | `back_pain_aggravating.sitting` | Otururken |
| `ortopedi` | `back_pain_aggravating.standing` | Ayakta dururken |
| `ortopedi` | `back_pain_aggravating.walking` | Yürürken |
| `ortopedi` | `back_pain_aggravating.bending` | Öne eğilirken |

**Patient-web catalogue strings.** None added or changed in revision 10.

Changing anything above needs a new sign-off recorded here.
## Patient summary wording — told facts (2026-12-12)

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-12 on the instruction of the clinical owner
(`ArioMoniri`), who chose this wording in answer to the round-8 simulation review (F2). No person's name is
recorded on anyone's behalf. Nothing here changes a pack, a rule or a number.

- `summary.TOLD_PATIENT_TEXT`: the patient-summary value prefix of a fact the patient told and has not
  confirmed (status `told_unconfirmed`): tr "Anlattınız, kontrol edilmedi", en "You told us; not checked",
  ar "ذكرتم ذلك، ولم يُتحقق منه", ru "Вы рассказали, не проверено". The staff text "Hasta anlattı
  (doğrulanmadı)" is unchanged and never shown to the patient.

## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 11

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-12 on the clinical owner's explicit instruction ("sign
all as before"): every drafted item, rule, weight and change of the ddx-depth proposal is signed as written, in
the same roles as revisions 7–10 (the clinician, the pharmacist and Vivax Teknoloji). No person's name is
recorded on anyone's behalf. The owner's follow-up decisions of the same day, given directly through the
main session after live-booth sessions, are recorded below as decisions, not as defaults.

**Packs.** New common packs `ddx_chest_pain`, `ddx_headache`, `ddx_abdominal_pain` (included by every adult
department) and `ddx_obgyn` (kadin_dogum), with the new red flags `cp_abrupt_tearing`, `ha_thunderclap`,
`ha_fever_stiff_neck` and `abd_faint` (each with a RED rule, a script and an unknown-answer YELLOW) and the
YELLOWs `y_abd_obstruction_pattern`, `y_abd_possible_pregnancy`, `y_obs_preeclampsia_symptom`,
`y_gyn_postmenopausal_bleeding` and `y_gyn_bleeding_symptomatic`. `common` gains the EHR core: onset in days,
weeks or months, `pregnancy_confirmed`, `periods_stopped`, `periods_regular`, `diabetes_treatment`,
`high_cholesterol`, `alcohol_use`, `anti_d_received`, and `smoking` with its detail (moved from kardiyoloji and
gogus_hastaliklari, C6). Department lists `heart_history` and `chronic_conditions` gain "Başka uzun süreli bir
hastalık", which opens the open illness question, so the list covers the long-term-illness yes/no (C12, E8: no
illness is lost). Tiers as first drafted (narrowed by "shorten the core" below): C1–C3 `fall_risk`, `height_cm`, `weight_kg` T1; C4/C5 `blood_group` (and kadin_dogum's
obstetric history) T1 where surgery or obstetrics needs it (DSL `tier_overrides`); C8/C9 the chest-pain and
headache features T1; C12 `pain_frequency`, `pain_qualities`, noroloji `dizziness` T2 (the core shortened; red
flags and T0/T1 are never dropped, P6, P8).

**Owner decision: "only with back pain".** beyin_cerrahisi's `bladder_bowel_change` ("Bel ağrınızla birlikte
idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı?") is asked only when a back or leg pain was told
or answered (`pain_sites` bel, sağ bacak or sol bacak; module `back_pain_screen`); ortopedi already asked it
with back pain only and now also opens it on a told or answered back pain site. This narrows P6 coverage for
that item: it is no longer universal in those departments. Whenever its condition holds it is asked (a told
pain site is asked directly first, as it opens a red-flag question), and the P6 property checks it.

**Owner decision: "follow the complaint".** The chest-pain, headache and abdominal-pain sets, with their red
flags, open on the complaint the patient tells in any adult department, not only the booked one. The complaint
items `chest_pain_present`, `headache_present` and `abdominal_pain` live in those sets: asked always in their
home departments (kardiyoloji; noroloji; dahiliye, gastroenteroloji, genel_cerrahi; DSL `tier_overrides`
`ask_always`) and elsewhere recorded from the story (rules-only story fill) and checked directly first. A told
fact plans; triage reads confirmed answers only (P2). pediatri keeps the child core (no adult sets).

**Owner decision: "shorten the core".** Sessions grew with the deeper questions, so the owner chose to shorten
the core in every department (2026-12-12, signed in the same roles):

- *Hard question budget.* Every department pack signs `budget.max_questions_plain` 20 (an empty story) and
  `budget.max_questions_complaint` 25 (a complaint set open). It covers every chooser (static order, planner,
  ranker, DDx): an optional (T2) question is asked only while the answered questions plus the required ones still
  open stay under the limit. Red flags, RED-rule inputs, T0/T1 items and the told-fact check are exempt and always
  asked (P6, P8).
- *Doktor tamamlar.* Examination-page items filled at the visit are never asked (DSL `doctor_completes`, never a
  red flag or a rule input; the compiler refuses one): `fall_risk`, `height_cm`, `weight_kg`, `blood_group`,
  `father_blood_group`, `family_history`, `smoking` with `smoking_years` and `smoking_per_day` (still asked in
  kardiyoloji, gogus_hastaliklari and kalp_damar_cerrahisi), and kadin_dogum's `dc_count`, `ectopic_count` and
  `living_children`. The staff handoff lists them under "Doktor tamamlar". C1–C5 T1 overrides are withdrawn.
- *Discriminators optional.* The chest-pain, headache and abdominal-pain discriminators and the kardiyoloji and
  noroloji feature items are T2: the hidden DDx asks them when they separate the differential, inside the budget.
  Their red flags stay T0 (C8/C9 narrowed to the red flags).
- *Adaptive stop.* Once the hidden differential is well separated (`stop_margin` 0.5 after at least
  `stop_min_answers` 3 feature answers, in `content/ddx/weights.yaml`) the optional questions end and only the
  required items are finished (`finish_early_requested`, reason `ddx`, never while a red flag, a RED-rule input or
  a told fact is open). Not patient fatigue.
- *Told facts early.* A told fact the differential needs may be checked as soon as it helps
  (`told_check_requested`, behind `ONVIZIT_DDX_TOLD_CHECKS`, default off since lean confirm), not at the
  end check; it counts only once confirmed (P2). Flow switch only: no signed value.
- *Nothing of the differential is stored.* The decision-model trace keeps the model id and the table reference only
  (no hypotheses), and the ranker plan keeps only its source and sequence (P15); hypotheses and diagnosis names are
  never in an event, a staff or ops view, the API or a log.

**Owner decision: a question bank, not a sequence.** After the red flags that apply (universal ones and those
opened by the told or answered complaint), the next question is chosen by the hidden differential among every
eligible item, across tiers (tiers set the budget, P8, not the order); a RED-rule input comes first when it is
T0 or its rule is half armed. Items whose opening condition does not hold are not asked.

**Hidden DDx scorer (`content/ddx/weights.yaml`, sha256 `eca4053c36e4fc3642680bcdd8c97a7dc43b05e1d58474c3143d6365ff77653d`).** Signed, on by default
(`ONVIZIT_DDX_SCORER=off` disables it), updated from confirmed answers after every step and used only to choose
the next question (P2, P3, P9). The differential, its scores and any "features relevant to the differential"
list are never shown to the patient or to staff, never returned by the API, never logged and never measured;
the staff-label path was removed. A question it picked records `chosen_by: "ddx"` with the scorer model and the
weights' sha256 only (P15). The end of the flow is unchanged: the summary, the read-back and the signature.
`content/ddx/ehr_map.yaml` (sha256 `76e9761aa84ec7e8bb2251e1eeae323f2ee481e367254582cbca0f4dcb1c1c1d`) is signed as the EHR mapping of the new items; the staff-view
projection is a follow-up.

**Decision tables.** kardiyoloji, dahiliye, gastroenteroloji and genel_cerrahi (revision 11): the history list
covers `chronic_illness`, `diabetes` and `hypertension` (C12); gastroenteroloji and genel_cerrahi cover the pain
score with the severity when the complaint is abdominal pain, and a confirmed abdominal pain implies the pain
site "karın" and present pain (pending until confirmed, P2). Every other table keeps its revision.

**Engine (no rule or number).** Implied facts no longer pull whole optional sections ahead; a told item that
opens red-flag questions is asked directly even where its own module is closed; rejecting an implied condition
also removes the follow-up answers it opened (P7).

**Translations.** The English, Arabic and Russian translations of every pack revision 11 changed were drafted by
an AI and signed off by Vivax Teknoloji on 2026-12-12 on the instruction of the clinical owner: `i18n/ar/beyin_cerrahisi.yaml`, `i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_chest_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/ddx_obgyn.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/dis_hekimligi.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/enfeksiyon_hastaliklari.yaml`, `i18n/ar/fiziksel_tip_rehabilitasyon.yaml`, `i18n/ar/gastroenteroloji.yaml`, `i18n/ar/genel.yaml`, `i18n/ar/genel_cerrahi.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/goz_hastaliklari.yaml`, `i18n/ar/hematoloji.yaml`, `i18n/ar/kadin_dogum.yaml`, `i18n/ar/kalp_damar_cerrahisi.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/kulak_burun_bogaz.yaml`, `i18n/ar/nefroloji.yaml`, `i18n/ar/noroloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/pediatri.yaml`, `i18n/ar/plastik_cerrahi.yaml`, `i18n/ar/psikiyatri.yaml`, `i18n/ar/romatoloji.yaml`, `i18n/ar/tibbi_onkoloji.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/beyin_cerrahisi.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_chest_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/ddx_obgyn.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/dis_hekimligi.yaml`, `i18n/en/endokrinoloji.yaml`, `i18n/en/enfeksiyon_hastaliklari.yaml`, `i18n/en/fiziksel_tip_rehabilitasyon.yaml`, `i18n/en/gastroenteroloji.yaml`, `i18n/en/genel.yaml`, `i18n/en/genel_cerrahi.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/goz_hastaliklari.yaml`, `i18n/en/hematoloji.yaml`, `i18n/en/kadin_dogum.yaml`, `i18n/en/kalp_damar_cerrahisi.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/kulak_burun_bogaz.yaml`, `i18n/en/nefroloji.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/pediatri.yaml`, `i18n/en/plastik_cerrahi.yaml`, `i18n/en/psikiyatri.yaml`, `i18n/en/romatoloji.yaml`, `i18n/en/tibbi_onkoloji.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/beyin_cerrahisi.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_chest_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/ddx_obgyn.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/dis_hekimligi.yaml`, `i18n/ru/endokrinoloji.yaml`, `i18n/ru/enfeksiyon_hastaliklari.yaml`, `i18n/ru/fiziksel_tip_rehabilitasyon.yaml`, `i18n/ru/gastroenteroloji.yaml`, `i18n/ru/genel.yaml`, `i18n/ru/genel_cerrahi.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/goz_hastaliklari.yaml`, `i18n/ru/hematoloji.yaml`, `i18n/ru/kadin_dogum.yaml`, `i18n/ru/kalp_damar_cerrahisi.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/kulak_burun_bogaz.yaml`, `i18n/ru/nefroloji.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/pediatri.yaml`, `i18n/ru/plastik_cerrahi.yaml`, `i18n/ru/psikiyatri.yaml`, `i18n/ru/romatoloji.yaml`, `i18n/ru/tibbi_onkoloji.yaml`, `i18n/ru/uroloji.yaml`.

**Voice clips.** No clip was generated: the new and changed Turkish texts are listed for the clip build
(`python -m onvizit_inference.clipbuild --dry-run`), to be built when the owner approves the spend.

**Open (not built).** Complaint sets for fever, child fever, breathlessness, back pain and urinary symptoms.

## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 12

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-13 on the clinical owner's instruction, in the roles of
revision 11 (the clinician and Vivax Teknoloji). No medicine item changed, so there is no pharmacist row. No
person's name is recorded on anyone's behalf. The evidence is the sim review r11b (findings C3, M6, m1, m3 and
m4); every new patient-facing text is in the packs below and signed here; no text is generated by a model.

**New DSL field: `protected` (any pack).** A row `{id, items, when}`: while `when` holds on confirmed answers
(P2; a told value never protects), its items are treated as required: never cut by the question budget, the
time cap, fatigue or the hidden differential's adaptive stop (P8). An item still needs its own module open to
be asked. Rows: `p_ha_raised_pressure` (`ddx_headache`: `ha_wakes_from_sleep`, `ha_positional`, `ha_valsalva`
when `ha_progressive` or `ha_pattern_change` is yes), `p_periods_from_40` (`common`: `periods_stopped` when
`age_years` ≥ 40, a signed number) and `p_periods_abdominal_pain` (`ddx_abdominal_pain`: `periods_stopped` when
`abdominal_pain` is yes).
`p_skin_core` (`dermatoloji`: `skin_sites`, `skin_appearance`, `skin_new_contact` once the chief complaint is
answered): the dermatology decision table holds no likelihoods for the new skin items, so its adaptive stop
would otherwise end the visit before them; they still count against the question budget.

**C3 headache.** Besides the protected row, the three raised-pressure questions are T1 in noroloji and
beyin_cerrahisi (`tier_overrides`), so a headache patient there is always asked them once the headache set is
open. The DDx headache set (`content/ddx/weights.yaml`, now sha256 `fb2470547963ac35b2b605f55120780d7f44220f5d4a61469725d54ef2e7e2e9`, signoff revision 12) names
beyin_cerrahisi beside noroloji; `ddx.validate_model` passes there (the noroloji-only items it reads never fire
in beyin_cerrahisi). No prior, weight, source or can't-miss flag changed.

**M6 dermatology.** New red flag `rash_fever_widespread` "Vücudunuzun birçok yerine yayılan bir döküntüyle
birlikte ateşiniz var mı?" (T0, RED `r_rash_fever_widespread` with the department's script, unknown answer in
`y_red_flag_unknown`, clarify template "Hem vücudunuzda yaygın bir döküntü hem de ateşiniz var mı?").
Rationale for RED (conservative): a rash spreading over much of the body together with fever can be the start of
a rapidly serious illness that should not wait in the queue; the patient is not told why, only to tell the staff
(the existing script). Optional T2 items, no module, asked inside the question budget (20 empty story / 25
complaint) and read by no triage rule: `skin_sites` (where; face, scalp, neck, trunk, each arm, each hand, each
leg, each foot, genital area, whole body, other), `skin_appearance`, `skin_spreading`, `skin_itch` (none, yes,
worse at night; a told itch in the story is a told fact checked at the end), `skin_new_contact` (detergent,
cream or cosmetic, metal or jewellery, gloves, plants, other, none), `skin_wet_work` and `atopy_history` (the
patient or the family). The body-site lexicon (draft, not signed; `content/lexicon/body_sites_tr.yaml` v0.3.0,
sha256 `f5711c2c2682ed35dcd9b53e95e6c88e514a1189a9ac8cf2ff400e6786c5f579`) fills `skin_sites` from a told rash site ("iki elimde" → both hands) as a pending told fact.

**m3 `periods_stopped`.** T2 in every department, required (T1) in kadin_dogum, gastroenteroloji, dahiliye and
hematoloji, and protected from age 40 or with a confirmed abdominal pain. It is still asked only of a woman who
is not pregnant (`t_ddx_menstrual`, unchanged). Gynaecological and anaemia complaints are covered by the
department overrides (their items are only in kadin_dogum and hematoloji) and by the abdominal-pain row
(`abd_vaginal_bleeding` is in that module). Known gap, not changed: the menstrual module opens only up to age 55
(pregnancy module), as before.

**m4 `severe_bleeding`.** Still T0 and asked in every department (P6). The revision-10 precedence (after the
department's own red flags, unless the story told bleeding) now also puts dermatology's new red flag before it;
no general row after the onset was added (it would delay the screen for everyone).

**m1 `pain_sites`.** New options by side: "Sağ omuz", "Sol omuz", "Sağ el ya da el bileği", "Sol el ya da el
bileği", "Sağ kalça", "Sol kalça", "Sağ diz", "Sol diz". The draft lexicon fills a told shoulder, hand, hip or
knee with its side (both sides: both options; no side: nothing filled, the question is asked), no longer
"Diğer". The decision tables' likelihoods for `pain_sites` are unchanged (they name only generic codes; new
numbers would need the clinician, follow-up).

**Engine (no rule or number).** A told check (the item the story already told, asked as "Anlattığınıza göre …")
is not a new question against the budget: `questions_answered` counts a reply only when no told fact was pending
for the item.

**Translations.** The English, Arabic and Russian translations of every pack revision 12 changed were drafted
by an AI and signed off by Vivax Teknoloji on 2026-12-13 on the instruction of the clinical owner: `i18n/ar/beyin_cerrahisi.yaml`, `i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/gastroenteroloji.yaml`, `i18n/ar/hematoloji.yaml`, `i18n/ar/kadin_dogum.yaml`, `i18n/ar/noroloji.yaml`, `i18n/en/beyin_cerrahisi.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/gastroenteroloji.yaml`, `i18n/en/hematoloji.yaml`, `i18n/en/kadin_dogum.yaml`, `i18n/en/noroloji.yaml`, `i18n/ru/beyin_cerrahisi.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/gastroenteroloji.yaml`, `i18n/ru/hematoloji.yaml`, `i18n/ru/kadin_dogum.yaml`, `i18n/ru/noroloji.yaml`.

**Voice clips.** No clip was generated: the new Turkish texts are listed for the clip build
(`python -m onvizit_inference.clipbuild --dry-run`), to be built by the owner.

## Packs, decision tables and translations — revision 33

Signed by the clinical owner on 2026-12-23 in the clinician role (owner decision 160): pack revision 33 as drafted in docs/review/signoff-r33.md (PR #350), with no wording change. Signed by role only: the clinician. No person's name is recorded on anyone's behalf. No medicine lexicon or medicine check changed, so no pharmacist row.

**Packs.** `beyin_cerrahisi` 0.1.6 → 0.1.7; `common` 0.1.16 → 0.1.17; `common_cocuk` 0.1.7 → 0.1.8; `common_genel` 0.1.3 → 0.1.4; `dahiliye` 0.1.11 → 0.1.12; `ddx_abdominal_pain` 0.1.7 → 0.1.8; `ddx_chest_pain` 0.1.3 → 0.1.4; `ddx_headache` 0.1.6 → 0.1.7; `dermatoloji` 0.1.7 → 0.1.8; `dis_hekimligi` 0.1.4 → 0.1.5; `endokrinoloji` 0.1.7 → 0.1.8; `enfeksiyon_hastaliklari` 0.1.4 → 0.1.5; `fiziksel_tip_rehabilitasyon` 0.1.1 → 0.1.2; `gastroenteroloji` 0.1.6 → 0.1.7; `genel_cerrahi` 0.1.6 → 0.1.7; `gogus_hastaliklari` 0.1.10 → 0.1.11; `goz_hastaliklari` 0.1.4 → 0.1.5; `hematoloji` 0.1.3 → 0.1.4; `kadin_dogum` 0.1.6 → 0.1.7; `kalp_damar_cerrahisi` 0.1.4 → 0.1.5; `kardiyoloji` 0.1.11 → 0.1.12; `kulak_burun_bogaz` 0.1.5 → 0.1.6; `nefroloji` 0.1.1 → 0.1.2; `noroloji` 0.1.8 → 0.1.9; `ortopedi` 0.1.12 → 0.1.13; `pediatri` 0.1.2 → 0.1.3; `psikiyatri` 0.1.4 → 0.1.5; `romatoloji` 0.1.1 → 0.1.2; `tibbi_onkoloji` 0.1.4 → 0.1.5; `uroloji` 0.1.12 → 0.1.13. The 26 department hashes are the last rows of each department in the signed table above.

**Decision tables** (told-flag alert rows and the likelihoods of the new items only; `signoff` revision 33, decision 160). `content/decision/dermatoloji.yaml` v0.1.4 (sha256 `b3f26f79cc7dbb2788314efa4455887839aefe419e5a4067055e3e52ed530c09`; it replaces v0.1.3, sha256 `d80417f87caae2dc19a394f5d87ea42428d234891a8f313017be52a776ea4774`); `content/decision/endokrinoloji.yaml` v0.1.2 (sha256 `322b34bf1f6d5e4dc270b9df5a1f6cead2fce7093ab09a55427fd073761b4656`; it replaces v0.1.1, sha256 `4b63b450f28b6ca54186a51617ec327da772ebd551cbe391310ab91f43759476`); `content/decision/fiziksel_tip_rehabilitasyon.yaml` v0.1.2 (sha256 `1e2bc2f9bd2fb62ae5dd44a2db2f27e5ac25ec65c4b046d2c5d01f5453862492`; it replaces v0.1.1, sha256 `0b5d0b8d9b63b255b67a516ca9af18dd2ea3248f9973aadb75bc10ab6ed140f7`); `content/decision/genel_cerrahi.yaml` v0.1.3 (sha256 `6325c0a4b42ffba64030879958eef86f565c699340a972dd601b2e62f3aa1ffd`; it replaces v0.1.2, sha256 `1925b528c58d173d6df2a22c7b66d7029e7ce6c86fdfef33a360da539f11ea80`); `content/decision/gogus_hastaliklari.yaml` v0.1.5 (sha256 `b79041c2c3b5a4ba45edfd02d4686ebe82de6f233b9b0a5951ed5f2837a58b76`; it replaces v0.1.4, sha256 `eaa7ceda890a06fc9c4f69d50a3e4a5578553f25a31048d3f81593b8e7abf523`); `content/decision/goz_hastaliklari.yaml` v0.1.2 (sha256 `203cd56584d73e1edf6f72de6425aba6de17a9ef5ea354b817511ce007219acb`; it replaces v0.1.1, sha256 `9b69ac98fdfd04262a55772ff9b69077b4965233aa10d48a71443345e156e3df`); `content/decision/hematoloji.yaml` v0.1.2 (sha256 `d32aa9faf14cf0245c47c59de144543521c27ad73ef557493c6f78a369deb964`; it replaces v0.1.1, sha256 `9b54351f0b08d2bed08511ec8b0aa16ae236ee3581e4b4786c199d92c65bf157`); `content/decision/kalp_damar_cerrahisi.yaml` v0.1.2 (sha256 `9d7e8485460d8104f2c42a3c2e29f0af498162d037e00e4e42a5101177debf0e`; it replaces v0.1.1, sha256 `af9c4a7daaf92dd366f3de51e555bca78c0e6495544751c8e7086c20b3092574`); `content/decision/kulak_burun_bogaz.yaml` v0.1.2 (sha256 `f4a4029fb080b95abdaae7a818d7dbe99efbb8105eabdb45c804e94d609b068e`; it replaces v0.1.1, sha256 `caf413b5ba58c921e2668c0d1baf87ef7e58f74ca1fc8c8b60b50ea74d5e430c`); `content/decision/nefroloji.yaml` v0.1.2 (sha256 `64d6c947c4ae5352ed1b1b0723d10f967b60590c51fa2d58916cf876946ffc32`; it replaces v0.1.1, sha256 `9fac722bb190cd6179debd283480d663328c8541f8daee02dca06890b6cd225e`); `content/decision/noroloji.yaml` v0.1.5 (sha256 `5045d80c1d83c87fb16eb3876d7e31bd4d0979a93a6a46cf2f4fad7da7ce5d03`; it replaces v0.1.4, sha256 `c3d3347159a5e89985b270787cc0914e283932728341776d6e7cd4f3334d2830`); `content/decision/ortopedi.yaml` v0.1.7 (sha256 `266ce18f943d2b507f28da28782bf22e4c71592b1e514d69a3389cf0dc577a25`; it replaces v0.1.6, sha256 `5c7f66c688aad61b026d197a92ed6c8e763f3ce4cc2908492591acf33f90bec4`); `content/decision/pediatri.yaml` v0.1.2 (sha256 `e799e391e62e3b6a83653e6e8d9d85428f69e6bf4e1ac28cda08171ac722ec31`; it replaces v0.1.1, sha256 `108043f19c3f8c718d65783338b63fbb355e34b6112795bbc44fc10e685705bd`); `content/decision/psikiyatri.yaml` v0.1.2 (sha256 `940c28331363d2302f44faae81191ec8685da9f5cb7f08295463dcc64572081b`; it replaces v0.1.1, sha256 `07c279d2931fd04bdd80c3b8baecac7a315ae07c119b5c54837c959b0a6d84b4`); `content/decision/romatoloji.yaml` v0.1.2 (sha256 `1ac3e57496f4d96abdb36747e43cdb14f0b27c0caa965ec57756ee7dd374a460`; it replaces v0.1.1, sha256 `4094dfc3f603af5daf7669d1c4d62f8e872ef64cc3a918710a3df326a83b6db6`); `content/decision/tibbi_onkoloji.yaml` v0.1.2 (sha256 `a1818238233ae14feaa1a19ee20540b823a23bbffac009d42cfff5ae4fbaf0d9`; it replaces v0.1.1, sha256 `7c42eedc525063f1cef7f3cfa926132117430ec310b1bf1ed7901c56defe4d04`); `content/decision/uroloji.yaml` v0.1.5 (sha256 `57a6231d006cd40bc5bbbd5f0e136a86defa6b4475468d83c23da9711ee332da`; it replaces v0.1.4, sha256 `f05bc4350041e9b137bc07c05fe6fd15be5bb0337665c0459e1f026009bcbf55`). No prior, other likelihood or dedupe rule changed.

**Translations.** The en/ar/ru translations of the 30 changed packs are re-pinned (`source_sha256`) to the revision-33 Turkish packs (genel, plastik_cerrahi and ddx_obgyn are unchanged). Their new text, the `told`/`told_proxy` lines and the new items, is signed on the AI-draft basis of decision 144 ("AI translation, to be reviewed by a native speaker"; Arabic in the formal plural, Russian "Вы"), noted in each file's header; no other translated text changed.

**Booth.** `booth_service.R33_DECLINED_PATH` is on: in psikiyatri a story that only declines to talk ends the story, only the open red flags are asked, and the handoff carries the staff line (staff only, Turkish, never spoken).

**Not part of this signature.** The child ("sen") forms of the new pediatri red flags and of the confirmations (docs/review/signoff-r33.md) are not in the answerer overlay, so a child answering keeps the generic check; the booth lines `declined_ack` and `declined_close` of the psikiyatri path are not in content/phrases yet (the path runs without them). The owner choices marked "(?)" in the review are not built.

**Clips.** The new Turkish wording needs pre-rendered clips (P11); `verify_manifest.py` lists the missing ones until they are rendered, and the booth uses on-demand speech meanwhile.

## Decision tables — revision 51 (C-FLOW v1.0.1 re-ask lexicon, 2026-12-29)

Signed by the clinical owner 2026-12-29 ("Sign as drafted"), relayed by the orchestrator via C-MED; signing note
sha256 `970412bc8be6c4c5364bf39eda80afc246fcf8fdbf685dde92e737ca427155b8` (measured before its header line was changed to SIGNED). Recorded by
C-FLOW on that instruction; not signed by C-FLOW or C-MED. No person's name is recorded on anyone's behalf. For
v1.0.1 only. The note's known gaps are accepted by the owner.

**Decision tables.** The four files are byte for byte the ones the owner signed: the signed content sha256 of each is
its file sha256. No version moved and no `status` or `signoff` line changed (C-MED ruling, 2026-12-29: the files stay
at the signed hashes), so each table's `signoff` record is still the one signed before, and its version is the
version of its last signed file. The tables' own comments still call the rows a proposal "NOT signed"; they are part of
the signed bytes and this section supersedes them. Old → new sha256 (old: the last signed file):

| Table | Version | Signed content sha256 = file sha256 | Replaces (last signed) |
| --- | --- | --- | --- |
| `content/decision/beyin_cerrahisi.yaml` | 0.1.2 (unchanged) | `8e3d38da34a64eb64d3b36d3356b3de082eb321b4be8cec3300def57e65c0e1f` | `87e6693026ee4b75a183a7aa360a7a78bed22b066e517d9f1e03919991c592d4` (revision 16) |
| `content/decision/dahiliye.yaml` | 0.1.7 (unchanged) | `3bebbb91d3c622d1701c732f134e96c15a18e65408cdea3b5f84125c98b6891c` | `11a009429f221e4252c907e8d9500bdd8d8c9e61f050926e785f2664fe33c8fb` (revision 22) |
| `content/decision/kardiyoloji.yaml` | 0.1.6 (unchanged) | `d70672931020e41aa8ab7dac78a184a3057eaccbab54e4bbf36dd8ab2197b0c9` | `8eee8bf6c96204e2ce193f1672ee9e07e119dad64261a7f407b848c69819a987` (revision 18) |
| `content/decision/noroloji.yaml` | 0.1.5 (unchanged) | `0c8cf4a85185ab439bca052519f906522b8ad1d8d81a4667128e9031c059bf5d` | `5045d80c1d83c87fb16eb3876d7e31bd4d0979a93a6a46cf2f4fad7da7ce5d03` (revision 33) |

**Rows.** `beyin_cerrahisi` and `noroloji`: one alert row for `sudden_one_side_weakness` with 18 cues of one-sided
numbness said in plain words («kolum uyuştu», «bacağım uyuşuyor», «yüzümde uyuşma»: "kolum/bacagim/yuzum" with
"uyustu", "uyusuyor", "uyusuyo", "uyusmus", "uyusuk", and "kolumda/bacagimda/yuzumde uyusma"). `dahiliye`,
`kardiyoloji` and `noroloji`: one alert row for `breathless_at_rest` with the signed gogus_hastaliklari cue "nefes
alamiyor", reused as it is (in dahiliye, one cue of revision 30 option A5's breathless row, without A5's other cues or its version bump;
A5's cough row stays unbuilt). "nefesim kesil" is not in these rows (C-MED ruling: it also says breathlessness on exertion). No other
row, cue, guard, prior, likelihood or dedupe rule changed; no pack, no translation and no patient-facing text changed
(no clip).

**Owner ruling "Leave it" (gogus_hastaliklari «nefesim kesil»), 2026-12-29, relayed.** The signed gogus_hastaliklari
`breathless_at_rest` row keeps its cue "nefesim kesil" and so its over-reading («merdiven çıkınca nefesim kesiliyor»
read as breathlessness at rest) is accepted. No change to `content/decision/gogus_hastaliklari.yaml`.

## Harm-word tables and decision tables — revision 50 (C-FLOW v1.0.1, 2026-12-29)

Recorded by C-FLOW on the instruction relayed by the orchestrator; not signed by C-FLOW or C-MED. No person's name is
recorded on anyone's behalf. No pack changed: every pack keeps its version and hash. Only rows that match the signed
documents word for word, and owner ruling (B), are in the signed list below.

**The patient's own first-person table.** `content/decision/harm_words/firstperson_selfharm.yaml` (sha256
`d7daf7e618f40abe7afbd2fec9760a5a178e52a340a2491d83106d678316c50b`): signed by the clinical owner 2026-12-29, relayed by the orchestrator; content sha256
`2cecd54c8108d5312a4edcb313aa4f22203e1f427052cdebcbd3ef7edd23d319` (the C-FLOW first-person draft as re-signed: 49
self-harm cues, 17 harm-to-others cues with the guard «kendimi»/«kendini», no «kendim»; the negation rule; the
accepted false REDs). Read in every department, pediatri included, while the patient holds the device.

**The relative's table.** `content/decision/harm_words/proxy_selfharm.yaml` (sha256
`3b09fcd3ea3c20d9cac4ec438b1ee5c96f9dee4686e3b9cca2423991382fac2e`): the cues, the negation rule and the accepted false REDs as signed by the owner on
2026-12-29, relayed by the orchestrator (C-FLOW draft 2, note sha256
`5b9ed52516828ab205b00084e0a0010dd8df797bd8cf9ea0783b09fb7d3ae9fb`); the scope change and the guard by
owner ruling (B), 2026-12-29, relayed ("Self-harm label everywhere"): the relative's self-harm statement gives the
`self_harm_thoughts` RED (signed label, red script, staff alert) in every department, pediatri included (it replaces
the signed scope (a)); the relative's harm-to-others row has `not_after: [kendimi, kendini]`. Read while a relative
holds the device (a proxy visit not handed over, or the parent answering in a child pack).

**Decision tables (signed by the clinical owner with the first-person table, 2026-12-29, relayed).** The row signed
before (`self_harm_thoughts`, five cues) is unchanged in each table; psikiyatri's harm-to-others alert row gains the
signed guard `not_after: [kendimi, kendini]` (the first-person document's guard, word for word). Each table's
`signoff` record stays the one signed before; its version moves. Old → new version:

| Table | Version | sha256 |
| --- | --- | --- |
| `content/decision/endokrinoloji.yaml` | 0.1.2 → 0.1.3 | `2d15fe98a021d9f8540e218b6fedb207cb9c121b52529fbba6ea820b7d156bfd` |
| `content/decision/fiziksel_tip_rehabilitasyon.yaml` | 0.1.2 → 0.1.3 | `dd356b5ffb2229a8d7af186443df91afaeca85adaead5f89673ab54de05e7726` |
| `content/decision/genel.yaml` | 0.1.1 → 0.1.2 | `d5370f0fd19e2835c1bdaec7bb90eedf276eb8a6dcb6cf52b0c36ae7d32c5c61` |
| `content/decision/hematoloji.yaml` | 0.1.2 → 0.1.3 | `5d3b725405297bb836551ee7502b28af3b41fb2ab7423b92ee04ce091251dcf6` |
| `content/decision/nefroloji.yaml` | 0.1.2 → 0.1.3 | `5709b080449e1e2898ca368107b00c0034d8a8b08cef7116328bec55bd418092` |
| `content/decision/plastik_cerrahi.yaml` | 0.1.1 → 0.1.2 | `7eb21a604c300a3237cf70d63c986d373ae355b5b6221216dd2ba2c85722bf50` |
| `content/decision/psikiyatri.yaml` | 0.1.2 → 0.1.3 | `8709ee76f620cf62ef5552ea68e7cda92464305d065dfe064a9a159286d075b4` |
| `content/decision/romatoloji.yaml` | 0.1.2 → 0.1.3 | `f65ce155fdad13dcd56d5f0005ac12a0ad8224626f1b7ef78317f25c21f0ab1d` |

**Placement per C-MED ruling (a), 2026-12-29; no phrase change (listed separately, not part of the owner's
signature).** In each of the 8 tables above, the other 44 of the 49 signed first-person self-harm cues sit in a second
`self_harm_thoughts` alert row with `reader: false` (read from the story, not by the reply reader, which keeps the
five; the first-person table reads every recorded reply). The cues are the signed document's, word for word; only
where they sit was ruled by C-MED. C-MED ruling (b) (the reply reader reads the guard for `harm_to_others` only) is a
reading rule in code, no table text.

**Not in this revision.** The en/ar/ru drafts of the relative's wording stay pending (Pending re-signoff;
`content/packs/i18n_drafts/proxy.yaml`), as do the child forms, the handover texts and the pack hashes of
the relative's wording.

## Decision table — revision 39 (owner decision 195, 2026-12-23)

Signed by the clinician (role only) on 2026-12-23 on the clinical owner's instruction (owner decision 195): "görme
kaybı" (loss of sight) joins the göz department's sudden vision loss alert cues, so a story saying "aniden görme
kaybı oldu" is recognised as told. No person's name is recorded on anyone's behalf.

**Decision table.** `content/decision/goz_hastaliklari.yaml` v0.1.2 (sha256 `c2484e2e735a6af5fd91411d8508d1e1395d5408737d7329cc6c56e9a3ed2147`; it replaces the revision-7 file
v0.1.1, sha256 `9b69ac98fdfd04262a55772ff9b69077b4965233aa10d48a71443345e156e3df`): the `sudden_vision_loss` alert row gains the cue "gorme kayb" (folded word stems, each a word
start). The row's four signed cues are unchanged. A denied clause ("görme kaybı olmadı", "görme kaybı yok") or someone
else's ("annemde görme kaybı oldu") is no told fact, as for every alert cue. No pack changed: `goz_hastaliklari` keeps
its version and hash; no translation is re-pinned. The en/ar/ru readers have no alert cue lists, so nothing is added
for them. `validate_table` is clean.

## Packs — revision 25

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-21 on the clinical owner's instruction. The simulation
review of round 27 found the renal-colic persona under-triaged (N11: YELLOW in round 26, GREEN in round 27 with the
same replies; its worst severity was not asked and its 9 went to the 0–10 pain score, which the colic rule did not
read). The clinical owner approved the sign-off half of its fix on 2026-12-21 in the clinician role ("I approve 25",
"Add number pain scoring for 25"; decision 117). Nothing else was approved, and no other signed text changed.
Signed by role only: the clinician. No person's name is recorded on anyone's behalf, and no review beyond this
approval is claimed. No medicine lexicon or medicine check changed, so no pharmacist row.

**Packs.** `uroloji` 0.1.11 (hash `a1731b9daae6f01206fed474002d2848b603c2566517a8023fbc89c1a00b5dfe` in the table above; it replaces `4b5477d82a310d3244024afb9102977955d0421e7e8c39ff450c897d0af0b80b`). The YELLOW rule
`y_uncontrolled_colic` and the staff line `d_uncontrolled_colic` read, in their severity alternative, also
`pain_score` ≥ 8 (the new number signed by role: `{by: "Vivax Teknoloji", role: "clinician", at: "2026-12-21"}`),
beside `severity_peak`, `severity_worst` and `severity` ≥ 8; each still needs `uro_nausea` "yes", and the staff line
still needs a flank site (revision 21, N3). No other pack changed: `common` and every other department pack keep
their version and hash.

**Decision table.** `content/decision/uroloji.yaml` v0.1.4 (sha256 `f05bc4350041e9b137bc07c05fe6fd15be5bb0337665c0459e1f026009bcbf55`; it replaces the revision-22 file
v0.1.3, sha256 `c06f52da03785fc2ea4d71dc3f63a884405eacb7f043312a5f6aa30b14c647ff`): the M4 cover of `pain_score` by `severity` is removed (`covers: []`). An item a
triage rule reads is never covered (P6, P10), so urology asks the pain score after a told severity too. No prior,
likelihood, cue, alert or other dedupe rule changed.

**Translations.** `i18n/en/uroloji.yaml` (sha256 `5484fb409dcf7cd07c4a110f0f8050a473d83e5af45d9a8baf88266693503741`), `i18n/ar/uroloji.yaml` (sha256 `aa48373358520fefc3902780ea90a3e18a13b6d56366c74280aae9fd9b576215`) and
`i18n/ru/uroloji.yaml` (sha256 `528af6f7a01c2ac764f544713633a5803146c9a5229d09ffdc32c43bd671b882`): `source_sha256` re-pinned to the revision-25 Turkish pack (`b864a18644aa676e5041716036ffdc0d7d359fa5fe6717b989b2e38e35670f30`, was
`fa8ef07d7e8de30f8e8dfb979aaf666ebbcfff5ea3c3edf868948aebad6d57d9`) with a header note; no translated text changed, and their sign-off (Vivax Teknoloji, 2026-12-19) stands.

Escalation only; no patient-facing text changed (no clip). No RED or YELLOW rule was lowered or removed; no red flag
was added. On-prem (decision 1): no colour codes and no triage levels; the rule sets no `red` column.

**Not built here.** The [code] half of N11 (never cut an input of a department's YELLOW rule while the rule could
still fire) is code, not sign-off, and is not part of this revision.

**Existing tests changed.** Where the approved item changes the expected value: the colic rule's and line's
alternatives are four, with `pain_score` last (`test_signoff_r20.py::test_item_3_the_same_three_alternatives_in_the_rule_and_the_line`,
`test_signoff_r21.py::test_n3_the_colic_line_needs_a_flank_pain`; every other assertion kept); every table but
pediatri and uroloji keeps its M4 cover, and uroloji has none (`test_dedupe.py::test_the_dedupe_rules_validate_against_the_packs`).
Record bookkeeping only (the "Signed (revision N)" line, the uroloji pack version 0.1.11 and table version 0.1.4 and
revision 25 accepted as "this revision or later"): `test_signoff_r8.py`, `test_signoff_r9.py`, `test_signoff_r11.py`,
`test_signoff_r12.py`, `test_signoff_r13.py`, `test_signoff_r15.py` to `test_signoff_r24.py`, `test_rev14_lexicons.py`,
`test_decision_model.py`. New: `packages/protocols/tests/test_signoff_r25.py`. No test was deleted.

## Reader words and body-site lexicon — revision 24

Signed by the clinician (role only) on 2026-12-21: the clinical owner signed the round-25 reading words word for
word in the clinician role (decision 114). No person's name is recorded on anyone's behalf, and no review beyond
this approval is claimed. No pack, decision table, UI phrase or translation changed, so no pack hash and no pack
version changed, no Vivax Teknoloji translation row and no pharmacist row. The words are never shown or spoken:
they only read replies and stories. The old and new reading of each word, with its tests, is in
[docs/review/clinical-signoff-r24-2026-12-21.md](../../docs/review/clinical-signoff-r24-2026-12-21.md).

**Reader words (code, `onvizit_protocols.item_vocab`).** The flag `R25_WORDS_SIGNED` is removed: W1 and W2 are
story cue stems (`R25_CUE_STEMS`), W3 the "dalga dalga" reading of the pain-frequency question, W4 the injury
verbs (`R25_INJURY_VERBS`), W5 the opposite "ıslak" of the dry-mouth part (`R25_PART_OPPOSITES`).

**Body-site lexicon (draft file; the W6 line signed; `content/lexicon/body_sites_tr.yaml` v0.5.0, sha256
`a3da2aa2336aceec19aaec050dfdf5af08f0806674e77efe3ab169dd8d77a235`; it replaces v0.4.0, sha256 `ea2be6b54cd59fd4b577881a60f1bfb0041405289a3e0ed20d91a9fa9f84ffb9`).** W6: "mide", "midem", "midemde", "midemin", "midemi" are the site
`stomach` (label "Karın", pain only), filled as `karin` in `pain_sites`, `other` in `pain_location` and "yes" in
`abdominal_pain`, as "karnım" is; "midem bulanıyor", "midem bozuldu" are never a site. "kursak" and "göğsümün
altı" stay the ambiguous `epigastrium` and are asked. The rest of the file is still a draft.

**Not added.** W7: a bare "dönüyo" in a clause after "başım kötü" ("başım kötü, dönüyo") is not read as dizziness
(it would need a guard against "eve dönüyorum").

On-prem (decision 1): no colour codes and no triage levels; none of these words raises an alert or sets the `red`
column by itself. `child_dehydration` stays a red flag read as before; W5 only lets a wet mouth deny its dry-mouth
part. No RED or YELLOW rule was lowered, removed or added.

## Packs, DDx weights and UI phrases — revision 23

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-19 on the clinical owner's instruction. The clinical
owner approved, on 2026-12-19 in the clinician role (decisions 84, 85 and 86 item 9), the revision-23 drafts in
full: the history items H1 to H9, the paediatric items P1 to P3 and the extras O-1, O-2 and O-3, with the
pregnancy question for women from 18 to 60 (the owner's band). The options O-4 to O-7 were not approved. Nothing
else was approved, and no other signed text changed. Signed in the roles of the clinician and Vivax Teknoloji
(the translations); no medicine lexicon or medicine check changed, so no pharmacist row. No person's name is
recorded on anyone's behalf, and no review beyond this approval is claimed. The old and new text of every item,
one row per item, with its status, what it does on-prem and the code built with it, is in
[docs/review/clinical-signoff-r23-2026-12-19.md](../../docs/review/clinical-signoff-r23-2026-12-19.md).

On-prem (decision 1, decision 86 item 9): no colour codes and no triage levels, only red or not red in the
database. Every new item is a record item: no RED or YELLOW rule reads it and it sets nothing in the `red`
column. No RED or YELLOW rule was lowered, removed or added.

**Packs.** `common` 0.1.13 (sha256 `87ee199dafb2e151b281b0f811a713acc8dcd11986be13abba0e882c3a3d6822`; H1 to H8
items, modules, triggers, precedence and `ol_family_block`; `family_history` asked with three more options; H9
`t_pregnancy` 18 to 60), `common_cocuk` 0.1.5 (sha256 `65e39b0e8ef02b215e86bfacfa299c5d0b94d0a3660becffd4a8c99778146918`;
P1 to P3 and `ol_child_history_block`), `ddx_abdominal_pain` 0.1.6 (sha256
`5f8f10f5a5eeeed45112018a0773dee43bffe9b4b9eaa12e6e360e977457ee2c`; O-2 the gynaecology module to 60). Every
department's hash changed (the `common` or `common_cocuk` core is in each); the new hashes are in the table
above. The new numbers (the pregnancy band 18 and 60, the children from 18, the one-child and no-sibling
variants' 0 and 1, the gynaecology module's 60) are signed by role: `{by: "Vivax Teknoloji", role: "clinician",
at: "2026-12-19"}`.

**DDx weights.** `content/ddx/weights.yaml` v0.1.2 (sha256 `f31a5523ea9fb4d0bb89576d43fa7c14412d7bf39601c5823edc0468a76d8561`;
it replaces v0.1.1, sha256 `352a2e2eb7f8ff1703b04c18dd0d474d1d866e453ecd45af4172d0cb56b6c4f1`): O-3
`abd_f_age_over_60` (ectopic −6.0 over 60; was `abd_f_age_over_55`). Ordering only, never triage.

**UI phrase (O-1).** `family_bridge`: recorded in [content/phrases/SIGNOFF.md](../phrases/SIGNOFF.md)
(`ui_phrases_tr.yaml` sha256 `1f5195988fbea8035666611b8a8c4feeb67b6409c422e39f16132e8afeec2a91`).

**Translations.** The English, Arabic and Russian translations of every pack revision 23 changed were drafted by
an AI and signed off by Vivax Teknoloji on 2026-12-19 on the instruction of the clinical owner:
`i18n/ar/common.yaml`, `i18n/ar/common_cocuk.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/en/common.yaml`,
`i18n/en/common_cocuk.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/ru/common.yaml`,
`i18n/ru/common_cocuk.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`. The new wording is the drafts' (labels, help
and why-lines the drafts left out were drafted in this build); `ddx_abdominal_pain` is rehashed only.

**Code built with the items.** Listed under "Built with this revision (code)" in the review record: the
family block outside the question budget, no health question for no children, the relative's wording before a variant, the count and family-history replies, the story's three new
family codes, the paediatric RED core without the long-term illness, the bridge line in the booth.

**Voice clips.** New Turkish spoken text: 1,418 characters in 30 texts (H1 to H8 892, P1 to P3 471, O-1 55);
approved by decision 85 (1,610). Not rendered here: `uv run python services/inference/scripts/verify_manifest.py`
lists the 29 pack texts as missing clips and the phrase as awaiting review.

## Packs, decision tables, staff text and UI phrases — revision 22

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-19 on the clinical owner's instruction. The clinical
owner approved, on 2026-12-19 in the clinician role, the eight items SC2 to SC9 drafted from sim review r24
(decisions 81 and 83: a known heart failure added to `y_hf_pattern`; only "hep aynı şekilde" and "hep aynı
şiddette" signed, the bare "hep aynı" read in code; 486 ElevenLabs characters) and the items P1 to P8 that the
review of revision 21 proposed (decision 86 item 9, read in decision 90: P4 "dil altı spreyi" set aside as no
inhaler, P6 option (i), P7 a relative's report counts, P8 the F8 readings signed and "evet hareket ediyor" an
abstention). Nothing else was approved, and no other signed text changed. The texts of SC2 to SC9 are the
drafts, word for word; the cue texts of P1, P2 and P5 were drafted in this build from the sentences each
proposal named and tried on them. Signed in the roles of the clinician and Vivax Teknoloji (the translations);
no medicine lexicon or medicine check changed, so no pharmacist row. No person's name is recorded on anyone's
behalf, and no review beyond this approval is claimed. The old and new text of every item, one row per item,
with its status, the build decisions, what it does on-prem and the limits the owner should check, is in
[docs/review/clinical-signoff-r22-2026-12-19.md](../../docs/review/clinical-signoff-r22-2026-12-19.md). SC2, SC4
to SC9, P1, P2, P4, P5, P7 and P8 are built; SC3, P3 and P6 are partly built.

On-prem (decision 1, decision 86 item 9): no colour codes and no triage levels, only red or not red in the
database; no staff alert, no staff view, no RED script, no RED core and no staff line on the pod (those are the
cloud flow's). In this section a "story alert" is a red flag told by the story before its question is answered:
in the cloud flow it sends the staff alert (cloud flow only); on the pod it orders the question first. Triage
reads confirmed answers in both (P2).

**Packs.** `common` 0.1.12 (SC9 aliases; P6 sided flank aliases), `dahiliye` 0.1.9 (SC2 the red flag
`low_urine`, its trigger, precedence, RED `r_low_urine`, YELLOW `y_low_urine`, `y_red_flag_unknown`; SC6
`told_in_red`), `kardiyoloji` 0.1.10 (SC5), `ortopedi` 0.1.11 (SC6 `told_in_red` and the `fall_head_strike`
premise), `uroloji` 0.1.10 (SC3 `protected` rows, the colic severity 8 signed by role). Every department's hash
changed (the `common` core is in each); the new hashes are in the table above. One red flag was added, with its
RED rule, its YELLOW and its unknown-answer YELLOW; no RED or YELLOW rule was lowered or removed.

**Decision tables.** `content/decision/dahiliye.yaml` v0.1.7 (sha256 `11a009429f221e4252c907e8d9500bdd8d8c9e61f050926e785f2664fe33c8fb`; it replaces the revision-19 file v0.1.6, sha256 `897b92dd4a7824921eca8eefae297e7fd04f1b7f7d64b4c721e1225e3a0f65f6`): SC2: the reduced-urine row, with the two cues the independent review added ("idrar da az", "cis de az"; exact words pending the owner's confirmation). `content/decision/gogus_hastaliklari.yaml` v0.1.4 (sha256 `eaa7ceda890a06fc9c4f69d50a3e4a5578553f25a31048d3f81593b8e7abf523`; it replaces the revision-21 file v0.1.3, sha256 `fdf842d6b151e35d4ceb8c21d264541dbf6073e4834ee70eeee04f2910b782ba`): SC4: the speech-limiting breathlessness row; P4: 11 more deny phrases on both reliever rows; P5: 20 more cues on the second reliever row. `content/decision/kadin_dogum.yaml` v0.1.5 (sha256 `d54737b32fd305d94c3a8b98260eb78ba448e008b9788395f7eadaba725c856e`; it replaces the revision-21 file v0.1.4, sha256 `a95da09bef022f0441a59b7076a98ab0de3b2f34a6c77378f8b2eaa6391546b7`): P1 and P7: the movement row's subject words; P2: 30 more fluid-leak cues; P3: the guard `not_after: ["safra", "burn", "agz", "goz"]`. `content/decision/uroloji.yaml` v0.1.3 (sha256 `c06f52da03785fc2ea4d71dc3f63a884405eacb7f043312a5f6aa30b14c647ff`; it replaces the revision-19 file v0.1.2, sha256 `9149faa3e2f8c34b8ebb9d79ffa9cec74ae2c74127bb55f81c39890c113a1849`): SC3: the likelihood rows of `abd_red_urine`, `uro_nausea`, `kidney_stone_history`. No prior, other likelihood or dedupe rule changed; `validate_table` is clean for every table.

**Staff text (SC6).** `d_fever_confusion` (dahiliye) and `d_fall_hip_no_weight` (ortopedi), wording unchanged,
may in a RED session hold with told, unconfirmed values of items that have no confirmed answer and then end
"(doğrulanmadı: <signed labels>)"; never a value in conflict, a "no" or an "unknown"; never in a GREEN or YELLOW
session. Staff lines are Turkish staff text, shown as "Doktor dikkatine: …": never shown or spoken to the
patient, never translated, never triage; cloud flow only.

**UI phrases (SC7, SC8).** `red_script_proxy`, `red_core_bridge_proxy`, `told_confirm_absent` (template) and its
clip piece `told_confirm_absent_opening`: recorded in [content/phrases/SIGNOFF.md](../phrases/SIGNOFF.md).

**Flow (SC2).** `red_core.RED_CORE_RULE_SLOTS`: in dahiliye the signed `fever_present` right after age and sex
when `r_drowsy_confused` decided the RED (cloud flow; the plan goes into `red_core_started`, P15).

**Translations.** The English, Arabic and Russian translations of every pack revision 22 changed were drafted by
an AI and signed off by Vivax Teknoloji on 2026-12-19 on the instruction of the clinical owner:
`i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/ortopedi.yaml`,
`i18n/ar/uroloji.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/kardiyoloji.yaml`,
`i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`,
`i18n/ru/kardiyoloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`. The new wording is SC2's item (the
label and question reuse the signed urology translations; the relative's wording is new) and SC5's module, two
questions, three options and the history option; the rest is rehashed.

**Code built with the items.** Listed under "Built with this revision (code)" in the review record: the
low-urine reply readings (urology's signed question too) and `low_urine_named`; the told fever with "ölçmedik";
`RED_CORE_RULE_SLOTS`; the RED-core reply alert (`_core_reply_flags`, F4); the kilos told in the story;
`told_in_red`; the proxy RED script and bridge; `told_confirm_absent`; the bare "hep aynı" and the "içmem" read-back;
the alert row field `not_after`; a cue with "ama"; a relative's report of the baby and of the waters; the sided
flank words, the bare "böğrüm" in urology and the quote never respelled to another organ; "evet hareket ediyor".

**Voice clips.** New Turkish spoken text: 486 characters (SC2 65, SC5 136, SC7 267, SC8 18), approved by decision
83; P1 to P8 add none. Not rendered here: `uv run python services/inference/scripts/verify_manifest.py` lists the
ten texts awaiting render (seven pack texts as missing clips, three phrases as awaiting review).

**Existing tests changed.** Listed by item in the review record ("Existing tests changed"): SC2 `test_content_packs.py::test_every_red_flag_has_a_red_rule_and_script`, `test_collected.py` (two), `test_understand.py` (seven dahiliye fever readings now checked), `test_signoff_r20.py::test_item_7_…`, `test_signoff_r20_wiring.py::test_item_10_…`, `tests/properties/test_p10_red_same_turn.py`, `services/api/tests/test_signoff_r21_api.py::test_rc_round_23_p1_…`, `test_signoff_r20_wiring_api.py` (two), `test_r23_flow.py::test_m6_…`, `test_panel_live_plan.py`; SC5 `test_r23_flow.py::test_m8_…`; P6 `test_signoff_r21_api.py::test_n3_known_limit_…` (renamed: the limit is fixed); SC3 `test_signoff_r20.py::test_new_numbers_are_signed_by_role`; SC4, P4, P5 `test_signoff_r20.py::test_item_2_the_reliever_row`, `test_signoff_r21.py::test_n2_…`, `tests/properties/test_p06_reliever_reply_reading.py`; P1, P2, P7 the revision-20 and revision-21 obstetric row tests and the two N4 API tests. Record bookkeeping only: `test_decision_model.py`, `test_rev14_lexicons.py`, `test_signoff_r8.py` to `test_signoff_r21.py`. Eval gold labels: `evals/datasets/CHANGES.md`. No test was deleted.

**Review of the build (2026-12-19).** No independent reviewer could be started from the build session; the builder
ran a clinical-safety pass (408 sentences against revision 21) and a rule-compliance pass itself. Fixed in code
(R1 to R5 in the review record): little urine said with "az" or "tuvalete gitmedim" is a checked yes, never a no;
"nefesim yetmiyor" beside the speech cue no longer hides the told red flag; "gözümün suyu geldi" is no leak
(`not_after` + "goz"); "var gibi, ölçmedik" is a checked yes and "ölçmedim" alone an "I don't know". Proposed for
the next revision: Q1 to Q9 in the review record.

## Packs, decision tables and staff text — revision 21

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-19 on the clinical owner's instruction. The review of the
build of revision 20 proposed four new sign-off items with their texts (N1 to N4 under "New sign-off items
proposed" in [docs/review/clinical-signoff-r20-2026-12-19.md](../../docs/review/clinical-signoff-r20-2026-12-19.md));
the clinical owner approved them on 2026-12-19 in the clinician role and decided that
the closing question of the RED core is always asked last and may be a seventh question (the core's clinical slots
stay at most six). Nothing else was approved, and no other signed text changed. What the approval covers: the
N1 and N2 cue texts as proposed, word for word; the four proposed deny phrases of N2 (the proposal said they
"cancel the row"; the build sets aside only the phrase's own words, a build decision on the safer side); for N3
the proposal offered one of (a) a flank premise or (b) the line worded without "kolik", and the owner chose (a);
for N4 the proposal's text lists only the first-person exclusion of four verb cues, and the condition that the
cue's sentence names the baby is the owner's decision of 2026-12-19 beyond that text, with the stem list
`story_subject: ["bebe"]` chosen by the build. Signed in the roles of the
clinician and Vivax Teknoloji (the translations); no medicine lexicon or medicine check changed, so no pharmacist
row. No person's name is recorded on anyone's behalf, and no review beyond this approval is claimed. No
patient-facing text was added or changed: no text is generated by a model, and no clip is needed. The old and new
text of every item, one row per item, with its status, the build decisions and the limits the owner should check,
is in [docs/review/clinical-signoff-r21-2026-12-19.md](../../docs/review/clinical-signoff-r21-2026-12-19.md). N1,
N2, N4 and the seventh question are built; N3 is partly built.

In this section a "story alert" is a red flag told by the story before its question is answered. In the cloud
flow it sends the staff alert (cloud flow only); the on-prem product has no personnel alert, only the red value
in the database (decision 1). Triage reads confirmed answers in both (P2).

**Packs.** `uroloji` 0.1.9 (hash in the table above). No new number: the flank premise of the colic line reads
option codes. No other pack changed: `common` 0.1.11, `ortopedi` 0.1.10 and every other department pack keep
their revision-20 version and hash.

**1. Decision tables (N1, N2, N4).** `content/decision/kadin_dogum.yaml` v0.1.4 (sha256 `a95da09bef022f0441a59b7076a98ab0de3b2f34a6c77378f8b2eaa6391546b7`; it replaces the
revision-20 file v0.1.3, sha256 `feb5721bdf3e6817e22e4ed57e8422ab750dcb7b2ce7a3046b2d019105ca1c0a`). N1: the
`preg_fluid_leak` row keeps "suyum geldi", "suyum akti", "suyum geliyo", "suyum akiyo" and adds "sularim geldi",
"sularim geliyo", "suyum bosaldi", "suyum patladi", "kesem patladi", "alttan su geliyo", "alttan su geldi", "suyum
gelmeye", "suyum hala geliyo", "suyum cok geldi" (ten cues, as proposed; read by the reply reader like the four).
N4: the movement row keeps its 19 cues word for word and gains `story_subject: ["bebe"]` (in the story the cue's
sentence must say a word that starts with "bebe": "bebek", "bebeğim", "bebeğin") and `third_person_cues`
("kipirdami", "hic kipirdami", "oynami", "hic oynami", "hareket etmi", "hic hareket etmi", "tekme atmi", "hic tekme
atmi": never said by a first-person verb, "kıpırdamıyorum", "hareket etmiyom", "oynamadım"). Both are read in the
story only; a reply to the flag's own question, which names the baby, is read with the 19 cues as in revision 20.
`content/decision/gogus_hastaliklari.yaml` v0.1.3 (sha256 `fdf842d6b151e35d4ceb8c21d264541dbf6073e4834ee70eeee04f2910b782ba`; it replaces the revision-20 file v0.1.2, sha256
`d140832331c69bb3a0ef58d2d5db8159514454c35570fddfd4f468f87f27e3f0`). N2: a second row of 109 cues →
`reliever_failing`: "fisfis", "pompa", "inhaler", "salbutamol" with "ise yarami", "etki etmi", "fayda etmi", "acmi",
"yetmi", with or without "pek" / "artik" (60); "sprey", "ventolin", "nefes acici" and those four with "hic" before
the verb (35); and "sprey ise yaramadi", "ventolin ise yaramadi", "sprey rahatlatmi", "ventolin rahatlatmi",
"spreyin etkisi azaldi", "ventolinin etkisi azaldi", "spreyin faydasi olmu", "ventolinin faydasi olmu", "sprey
fayda vermi", "ventolin fayda vermi", "spreyden fayda gormu", "ventolinden fayda gormu", "sprey etkisiz",
"ventolin etkisiz" (14). On both reliever rows `deny: ["burun spreyi", "bogaz spreyi", "sinek spreyi", "sac
spreyi"]`: a cue said with one of its own words inside one of these phrases is not said. `reliever_failing` is a
RED-rule input, not a red flag: the rows close the story and the signed question is asked first; no story alert
from the row alone. No prior, likelihood, dedupe rule or other alert row changed in either table.

**2. Staff line (N3).** uroloji `d_uncontrolled_colic` "Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
(wording unchanged): beside a severity of 8 or more (`severity_peak`, `severity_worst` or `severity`) and
`uro_nausea` "yes", also a flank pain, the sites `y_uro_fever_flank` reads: `pain_sites` `bel`, `sag_yan` or
`sol_yan`, or `abd_location` `yan_bel`. Staff lines are Turkish staff text, shown as "Doktor dikkatine: …": never
shown or spoken to the patient, never translated, never triage. **Not built, for the owner:** the same premise
on the YELLOW rule `y_uncontrolled_colic`. The proposal read "the level is unaffected (YELLOW by `y_high_severity`
already)". That holds for the current severity only: `y_high_severity` does not read `severity_peak` or
`severity_worst`, so with the premise a patient with a worst pain of 8 or more, vomiting, a current severity under
8 and no flank site told ("kasığım", "karnım", or no site) would go from YELLOW to GREEN. That lowers a signed
level, so the rule is as signed in revision 20 and the patient who gets no colic line is still YELLOW.

**3. RED core (the seventh question).** No signed content: the question `red_core_anything_else` and its
relative's wording are those of revision 20. Flow policy in code: the closing question is always the core's last
question and may follow six slot questions as a seventh (`red_core_started.closing_beyond_max`); the clinical
slots stay at most six (`red_core.RED_CORE_MAX_QUESTIONS`); never after the patient stops, the staff take over or
the time limit. A revision-20 log has no such field and replays with its closing question inside the six.

**Translations.** The English, Arabic and Russian translations of uroloji were signed off again by Vivax Teknoloji
on 2026-12-19 on the instruction of the clinical owner, for the new pack hash only (no translated text changed; a
staff line is not translated): `i18n/en/uroloji.yaml`, `i18n/ar/uroloji.yaml`, `i18n/ru/uroloji.yaml`.

**Code built with the items.** N2: `decision_model.Alert.deny`, read by `match_alerts`,
`narrative_fill.alert_fact_from_narrative` (with `decision_model.alert_rows`) and, for the story reader's own
reading of a failing reliever, `narrative_fill.cue_facts_for_table` (the deny words are written over,
`decision_model.mask_alert_deny`); `validate_table` rejects a deny list on a row that names a red flag; a cue stem
in the negative "mu" ("faydasi olmu", "fayda gormu") is not said by the affirmative past ("faydası olmuştu",
"fayda görmüştüm": `normalise_tr.stem_said`, as revision 20 did for "mi"); the item of a row that names no red flag
and is a RED-rule input is told from the row's cues, so the forms only the signed rows say ("spreyin etkisi
azaldı") are asked first. N4: `Alert.story_subject` and `Alert.third_person`, read in the story by `match_alerts`
and `alert_fact_from_narrative`; the reader's own second layer of revision 20 (`item_vocab.STORY_SYMPTOM_CONTEXT`)
also counts the baby named anywhere in the story, so "bebeğim 32 haftalık. dünden beri hiç oynamıyo" keeps its
story alert. The seventh question: `events.RedCoreStarted.closing_beyond_max`, `engine._core_item`. Found while
building, a fault of the revision-20 review fixed: `narrative_fill` defined `_FIRST_PERSON` twice, and the second
definition replaced the one `_child_named` uses for "kızım" said to the listener (sim review r10 M10); the second
is now `normalise_tr.FIRST_PERSON_VERB` and the first is back in use.

**Limits, for the owner.** N4: the row field `story_subject: ["bebe"]` and its one stem are the build's reading
of the owner's "need the baby in the sentence". Its cost (a consequence of the build's reading, which the first
build's records called "the approved cost"): a story with neither a word that starts with "bebe", the pregnancy
nor "karnımda" ("34 haftalığım. dünden beri hiç kıpırdamıyor", "bebiş hiç kıpırdamıyo", "ikizlerden biri
hareket etmiyor", "sabahtan beri hic kipirdamiyo, kontrole geldim") no longer closes on the movement cues;
revision 20 closed it. The full list, with the cases the reviewers found and the code fixed, is under "N4, the
cost in full" in the review record. The flag's question is still asked once
the pregnancy is confirmed, and there the same words are a checked yes. N3: the line needs a site the body-site
reader gives as `bel`, `sag_yan` or `sol_yan`; "sol yanım çok ağrıyor" is read as "Diğer" today, so that colic
patient gets no colic line (still YELLOW). N1: a leak taken back by a later verb or clause ("suyum gelmeye
başlamadı", "alttan su geldi sandım ama gelmemiş") still gives a story alert; "su kesem açıldı" is not a cue. N2:
"nazal sprey" and "burnuma sıktığım sprey" are not on the deny list and still say the row; the deny list is not
read for a fact told in a reply to another question.

**Review of the build (2026-12-19).** Two independent reviewers ran this build against revision 20. What code
could fix is fixed, with no signed text changed (the table and pack hashes above are unchanged); the findings,
the reviewers' counts and the items proposed for the next revision (P1 to P8) are in the review record under
"Review of the build". Fixed in code: N4, a story that says the pregnancy and calls the unborn baby "çocuğum",
"oğlum" or "kızım" lost its close (a regression on a red flag; revision 20 closed the story on it): the reader's
own layer now tells the flag there, and where "karnımda" stands beside the verb
(`narrative_fill.story_symptom_fact`), and reads "gıpırdamıyo", "tekmelemiyor", "çok az tekme atıyor" (`item_vocab`).
N1: the approved cue "suyum gelmeye" is not said by "gelmeyecek" or "gelmeyebilir" (`normalise_tr.stem_said`); a
leak said with another symptom denied beside it ("suyum geldi sancım yok", the waters broken with no contraction
yet) is the flag in the story and a checked yes as a reply (`answer_support.denial_of_another`); a wetness after
a no is a checked yes, never a no. N2: the reliever question's reply reader read the signed rows' own words
("yetmiyor", "hiç etki etmiyor", "işe yaramıyor") as a confident no; it reads them as a checked yes
(`item_vocab.REPLY_SYMPTOM_CUES`), and only a bare or plain no is a confident no; the deny phrases are read in
the forms a patient says ("burun sprey", "burun spreyleri": `normalise_tr.compound_stem`). N4, the movement
question's replies: "hiç yok" and "yok ama bugün biraz az gibi" are a checked yes, "fark etmedim" and "dikkat
etmedim" a checked "I don't know", "hareket ediyor" and "normal hareket ediyor" a checked no
(`item_vocab.REPLY_UNSURE`). N1's mechanism on the other two obstetric rows: "hamileyim kanama var ağrım yok" and
"bebeğim kıpırdamıyor kanamam yok" tell their flag (`answer_support.cue_stands`). N3: a "böğrüm" typed with its
letters is never respelled "göğsüm" in the quote staff read (the normaliser is code; the site the signed lexicon
fills is unchanged). Round 24 S2 at the alert reader: "nefes alamiyorum kizim", "kizim kakam kapkara cikiyo"
tell their flag again ("kızım" said to the listener; `narrative_fill._child_named`). Not fixed, because it
needs signed text or the owner: more subject words for N4 (P1), more fluid-leak cues (P2), the false alerts that
remain on the fluid row (P3), the name "pompa" and more deny phrases (P4), more reliever cues (P5), the
body-site reading the colic line depends on (P6: of the reviewers' 45 true flank colics 39 had the line in
revision 20 and 19 have it now; the level is unchanged), what remains of N4 in the story (P7) and in the reply
reader (P8).

**Voice clips.** None: no spoken text was added or changed.
`uv run python services/inference/scripts/verify_manifest.py` is as it was.

**Existing tests changed.** Where an approved item changes the expected value, each a test that pinned the old
signed text of that item. Review of the build: `test_signoff_r21.py::test_n4_the_approved_cost_no_baby_word_and_no_pregnancy_in_the_story`
is renamed `test_n4_the_cost_no_baby_word_and_no_pregnancy_in_the_story`; its sentence "yavrum hiç hareket etmiyor
karnımda" pinned a lost close that is told again (now in `test_signoff_r21_review.py`), and "ikizlerden biri
hareket etmiyor" takes its place. N1: `test_signoff_r20.py::test_item_1_the_three_rows_name_their_own_red_flag` and
`::test_item_1_option_a_all_three_rows_are_read_by_the_reply_reader` (the fluid row has 14 cues, was 4). N2:
`test_signoff_r20.py::test_item_2_the_reliever_row` (two reliever rows and five alert rows, were one and four; the
45 cues of the first row are checked as before). N3: `test_signoff_r19.py::test_item_2_uncontrolled_colic_is_yellow_with_the_staff_line`,
`test_signoff_r20.py::test_item_3_the_current_severity_fires_the_colic_rule_and_line` and
`::test_item_3_the_same_three_alternatives_in_the_rule_and_the_line` (the line needs a flank site; the YELLOW
assertions are kept as they were), `services/api/tests/test_signoff_r20_api.py::test_item_3_p4_nine_with_vomiting_fires_the_colic_rule`
and `services/api/tests/test_signoff_r19_api.py::test_item_2_uncontrolled_colic_reaches_the_staff_and_stays_off_the_patient_page`
(the story of each says "sol bogrumde", read as the left flank, was "sol yanimda", read as "Diğer"; every
assertion is kept). N4: `test_signoff_r20.py::test_item_1_the_known_cost_is_one_question_not_a_staff_alert` ("cocugum parkta
oynamiyo" no longer matches the cue; it matched and alerted nobody). The seventh question:
`services/api/tests/test_red_core.py::test_core_questions_then_red_screen_with_core_answers` (six slot questions,
then the closing question; `asked` 7, was 6) and, in `services/api/tests/test_signoff_r20_wiring_api.py`,
`test_p1_a_relatives_session_is_asked_in_the_third_person` (round-23 P1 is asked the closing question as its
seventh, was not asked it) and `test_the_closing_question_in_the_patients_own_session` (at most six slot
questions before it, was at most six in all). `packages/protocols/tests/test_signoff_r20_wiring.py` is unchanged:
its "never a seventh question" case is a revision-20 log, which still replays inside the six. Strengthened, not
weakened: `evals/tests/test_story_alerts.py` reads each alert row with its own conditions. Eval rows:
`evals/datasets/CHANGES.md`. Record bookkeeping only (revision numbers, versions, dates and the "Signed (revision
N)" line): `test_decision_model.py` (the tables of revision 21), `test_signoff_r8.py`, `test_signoff_r9.py`,
`test_signoff_r10.py`, `test_signoff_r11.py`, `test_signoff_r12.py`, `test_signoff_r13.py`, `test_signoff_r15.py`,
`test_signoff_r16.py`, `test_signoff_r17.py`, `test_signoff_r18.py`, `test_signoff_r19.py`, `test_signoff_r20.py`,
`test_rev14_lexicons.py`. No test was deleted.

## Packs, lexicons, decision tables, staff text and UI phrases — revision 20

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-19 on the clinical owner's instruction. After seeing the
list of 11 items drafted from the simulation review of round 23, the clinical owner approved all 11 items on
2026-12-19, each at its default recommendation: item 1 as option A (all three obstetric alert rows are read by the
reply reader), item 3 as the added line, item 4 as "do not lower 84" (the number stays; "N saatte bir" is read over
24 hours in code, and the tests that fix 16 waking hours change with the owner's approval), item 5 as the line as
worded with the ortopedi RED-core slot for the weight-bearing question, item 8 with the YELLOW for "Çok", and item
11 as the bridging sentence only (the RED scripts are unchanged). Signed in the roles of the clinician, the
pharmacist (the medicine check of item 9, a file signed in both roles) and Vivax Teknoloji (the translations). No
person's name is recorded on anyone's behalf, and no review beyond this approval is claimed. Every new
patient-facing text is in the files below and signed here; no text is generated by a model. The old and new text of
every item, one row per item, with its status, is in
[docs/review/clinical-signoff-r20-2026-12-19.md](../../docs/review/clinical-signoff-r20-2026-12-19.md). Items 4, 5,
6, 7, 10 and 11 have a code part beside their signed content: it is built with this revision and listed under
"Code built with the items" below, with the build decisions and limits the owner should check. Items 5, 6 and 10
are partly built. The build was reviewed on 2026-12-19; what the review fixed (code and records only, no signed
content), the open points for the owner and the new sign-off items it proposes (not built, not signed) are under
"Review of the build" below and in the record.

**Packs.** `common` 0.1.11, `ortopedi` 0.1.10, `uroloji` 0.1.8. Every new number carries
`signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-19"}`: the current severity of 8 in the colic
YELLOW and its staff line (two signed values). Every department pack that includes `common` has a new hash (the
two new questions, the trigger and the YELLOW rule); `pediatri` is unchanged. `dahiliye` and `endokrinoloji` change
in comments only (item 7): their versions and their own content are unchanged.

**1. Decision tables (items 1, 2).** `content/decision/kadin_dogum.yaml` v0.1.3 (sha256 `feb5721bdf3e6817e22e4ed57e8422ab750dcb7b2ce7a3046b2d019105ca1c0a`):
the alert row that named `pregnancy` alone is three rows: "hamileyim kanama", "gebeyim kanama", "hamileyken kanama"
→ `pregnancy`, `preg_vaginal_bleeding`; the 19 negated or reduced movement cues ("kipirdami", "hic kipirdami",
"oynami", "hic oynami", "hareket etmi", "hic hareket etmi", "tekme atmi", "hic tekme atmi", "hareketi yok",
"hareketleri yok", "hareketi azaldi", "hareketleri azaldi", "hareketi azaliyo", "hareketleri azaliyo", "hareketini
hissetmi", "hareketlerini hissetmi", "az kipirda", "az oynuyo", "az hareket ed") → `pregnancy`,
`preg_reduced_movements`; "suyum geldi", "suyum akti", "suyum geliyo", "suyum akiyo" → `pregnancy`,
`preg_fluid_leak`. Owner choice A: all three rows are read by the reply reader. The positive stems "bebegim
hareket" and "bebek kipirda" are removed. Known cost, accepted: the verb stems carry no "bebek" word, so a story
such as "çocuk parkta oynamıyo" closes the story in this department. `content/decision/gogus_hastaliklari.yaml`
v0.1.2 (sha256 `d140832331c69bb3a0ef58d2d5db8159514454c35570fddfd4f468f87f27e3f0`): one alert row of 45 cues ("sprey", "ventolin" or "nefes acici" with
a negated "ise yara", "etki et", "fayda et", "ac" or "yet", with or without "pek" or "artik") → `reliever_failing`
(a RED-rule input, not a red flag: asked first, no staff pre-alert of its own; the staff view lists the told item). No prior, likelihood or dedupe rule
changed. With item 1, in code: "bebeğim" beside a fetal-movement cue is the patient's own baby
(`onvizit_protocols.narrative_fill`), so the told red flag reaches the staff pre-alert.

**2. Rules and staff lines (items 3, 4, 5, 9).** uroloji YELLOW `y_uncontrolled_colic` and staff line
`d_uncontrolled_colic`: also `severity` ≥ 8 (beside `severity_peak` ≥ 8 and `severity_worst` ≥ 8), with `uro_nausea`
"yes". gogus_hastaliklari `reliever_per_week` ≥ 84 in `r_reliever_failing_severe` and `y_reliever_failing`:
unchanged (item 4; the 24-hour reading of "N saatte bir" is code, built). ortopedi staff line `d_fall_hip_no_weight`
"Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin" (`recent_injury` "yes"; `pain_location` `hip` or
`pain_sites` `sag_kalca` or `sol_kalca`; `cannot_bear_weight` `hic`); also approved, flow policy in code (built): an ortopedi
RED-core slot for the signed `cannot_bear_weight` question after the head-injury slots.
`content/lexicon/medicine_checks_tr.yaml` v1.3.0 (sha256 `5eb4725b67a93232a842d9f1fe65ae2705d0c5a0a3f15609525968d0a4f6a15e`; it replaces the
revision-16 file v1.2.0, sha256 `817b955ce228d79be6daf670b6d644ff3c5a318721bc767ea29e5844f98aabe9`): symptom
check `hf_weight_gain_diuretic` (`weight_gain` "yes" with a medicine of class `diuretic`) "Diüretik kullanırken kısa
sürede kilo artışı: kalp yetmezliği açısından değerlendirin". Staff lines are Turkish staff text, shown as "Doktor
dikkatine: …": never shown or spoken to the patient, never translated, never triage.

**3. New questions (items 6, 8).** common `red_core_anything_else` (free text, T2, label "Hastanın eklediği"):
"Eklemek istediğiniz başka bir şey var mı?", relative's wording "Hasta hakkında eklemek istediğiniz başka bir şey
var mı?"; an item of the RED core alone (`onvizit_protocols.red_core.RED_CORE_ONLY_ITEMS`: never asked, planned,
filled from the story or shown as "not asked" outside it); no rule reads it. common module `severity_verbal` "Şikâyetin şiddeti" and item
`severity_verbal` (single choice, T1, label "Şikâyetin şiddeti (sözle)"): "Sayı vermek zor gelirse şöyle sorayım:
şikâyetiniz sizi az mı, orta derecede mi, yoksa çok mu rahatsız ediyor?" with "Az", "Orta", "Çok" (reader aliases
"biraz", "hafif", "çok değil"; "orta derecede", "idare eder"; "epey", "çok fazla", "fena", "dayanılmaz"; never
shown or spoken); trigger `t_severity_verbal` (`severity` "unknown"); YELLOW `y_high_severity_verbal` (`cok`). No
number is invented: the verbal answer is never turned into 0–10.

**4. Wording (items 7, 10, 11).** The relative's wordings `text_proxy_tr` (17 of revision 19 and item 6's) are
shown and spoken in a relative's session; no wording changed (the pack comments say so; the selector is code, built).
`content/phrases/ui_phrases_tr.yaml` (sha256 `45eac936551a99df88864babc2021bbda3d9879987919911ef3fd30db5083622`): `red_core_bridge` "Görevli gelene kadar
size birkaç kısa soru soracağım. Cevaplarınız size daha hızlı yardım edilmesini sağlar. İstemezseniz
durabilirsiniz."; `confirm_absent_ending` "yok, doğru mu?" and `confirm_present_ending` "var, doğru mu?", the two
fixed endings of the read-back of a yes/no answer after `confirm_prefix` "Yani" and the item's signed label, first
letter in lower case (content/phrases/SIGNOFF.md). The RED scripts are unchanged.

**Translations.** The English, Arabic and Russian translations of every pack revision 20 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-19 on the instruction of the clinical owner: `i18n/ar/common.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/common.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/common.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`. The new wording is the two questions of items 6 and 8 (with the module title and the relative's wording of item 6); the rest is rehashed for the rules and staff lines. The three new phrases are translated in `ui_phrases_en.yaml`, `ui_phrases_ar.yaml` and `ui_phrases_ru.yaml`. The approved read-back frame of item 10 is the Turkish one; the English, Arabic and Russian endings are "no" / "yes" forms of the current read-back.

**Code built with the items.** Item 4: a rate said per hours ("N saatte bir") is counted over the 24 hours of a
day in the reply reader and in the story (`onvizit_protocols.understand`, `narrative_fill`): "2 saatte bir" is 84 a
week. Item 5: `red_core.RED_CORE_AFTER_FOLLOW_UP_SLOTS` (ortopedi `cannot_bear_weight`, after the head-injury slots,
inside the six questions; asked once an injury is confirmed or told, or the item itself is told:
`red_core_started.told_open_slots`). Limit: the line reads confirmed answers only, so in a RED session reached from
the story it shows only where the injury and the hip are confirmed too; the weight-bearing answer itself always
reaches the staff (partly built). Item 6: `red_core_started.closing_item`: asked once after the core's slots are
done, as its last question and inside its six questions, as approved; never after the core ended early; the reply
is stored and shown to the staff word for word. Limit: a core that uses its six questions on the slots (round-23
P1 as typed) does not ask it; asking it always needs the owner's decision (partly built). Item 7: `narrative_submitted.informant`
(written by the API when the story reads as a relative typing, outside pediatri); the engine then asks every item
with its `text_proxy_tr`; the clip build and the manifest gate read `text_proxy_tr`. Item 10: patient-web
`readBack`, Turkish; 28 of the 198 yes/no labels (10 of them red flags) keep the old form by the build's own
choice, because they do not read as a sentence in the frame. The owner's read-through of the labels, which the
approved item asks for, has not happened: the record lists all 198 in the frame for it (partly built). Item 11:
said once on entering the RED core. With item 1 (sim review r23 C1): `decision_model.validate_table` rejects an
alert row that names no red-flag item and no RED-rule input; four signed gate-only rows of other tables (dahiliye
`abdominal_pain`, enfeksiyon_hastaliklari `fever_present`, noroloji `headache_present`, tibbi_onkoloji
`recent_chemotherapy`) are exempt by name until their next sign-off (`decision_model.STORY_CLOSE_ONLY_ROWS`); no
signed table was changed for it. Older session logs carry none of the new event fields and replay as they were.

**Voice clips.** No clip was generated. Texts to render, as written: the 9 new Turkish texts of 381 characters
(item 6: 41 + 56; item 8: 110 + 2 + 4 + 3; item 10: 14 + 14; item 11: 137) and the 17 relative's wordings of
revision 19 (1011 characters), 1392 characters in all. Until they are rendered, the three new phrases carry
`review: pending` (the clip gate waits for them, as for the other signed phrases), and
`uv run python services/inference/scripts/verify_manifest.py` lists the 23 pack texts as missing (the 5 texts of
items 6 and 8 and the 18 relative's wordings, which the gate reads since this revision).

**Existing tests changed.** Where an approved item changes the expected value:
`test_r23_reader.py::test_c2_a_denial_beside_other_words_is_unchanged` and
`test_understand_r5.py::test_r5_c1_without_cues_a_mixed_red_flag_reply_abstains` (item 1: the reduced-movements
flag has reader cues now, so "azalmadı, normal oynuyor" and "yok, hareket ediyor" are a checked no and "yok, bebek
az oynuyor bugün" a checked yes; each was "asked again" while the flag had no cue),
`test_signoff_r17.py::test_item_5_a_clot_is_a_pregnancy_bleeding_cue` (item 1, option A: the three "kanama" cues of
`preg_vaginal_bleeding` are read by the reply reader; "pihti" stays story only),
`test_signoff_r16.py::test_item_3_gi_bleeding_with_a_bleeding_risk_medicine_is_a_staff_line` (item 9: the medicine
checks file is 1.3.0 of revision 20). Item 4, the 16-waking-hours expectations the owner approved changing:
`test_r22_reader.py::test_c4_a_rate_is_read_as_a_weekly_count` ("2 saatte bir" and "2 saatte bi sikiyorum" 56 → 84,
"4 saatte bir" 28 → 42; "her saat" stays the item's maximum, 100),
`test_r22_story.py::test_c14_the_r22_reliever_and_night_counts_are_told` (56 → 84) and
`test_r22_story.py::test_c14_reliever_rates_are_counts_a_week` ("2 saatte bi" 56 → 84, "4 saatte bir" 28 → 42,
"2 saatte bir, gunde 10 kere" 70 → 84, the higher of the two), and
`services/api/tests/test_r23_ops.py::test_m9_a_trigger_item_shows_the_patients_words_once` (its story says "3
saatte bir", 56 a week, the count the live session had for "2 saatte bir": with 84 the session is RED before the
night-waking question whose words the case checks; every assertion is kept). Item 5: the reply helper of `test_r23_flow.py`
answers the new weight-bearing slot with one of its options, and
`test_red_core.py::test_core_plan_uses_only_signed_non_red_flag_items_of_the_pack` allows the department's slot
after its follow-ups. Item 10:
`apps/patient-web/tests/unit/guide.test.tsx`, the Turkish case of "the yes/no read-back names the item" ("Yani
aşırı uyku hâli ya da kafa karışıklığı — Hayır, doğru mu?" → "… yok, doğru mu?"). The table check:
`test_r23_flow.py::test_c1_an_alert_row_without_a_red_flag_red_rule_input_is_a_warning`, renamed `…_and_now_an_error`
(the row that names `pregnancy` alone was accepted with a warning; it is rejected). Eval rows:
`evals/datasets/CHANGES.md`. Record bookkeeping only (revision
numbers, versions, dates and the "Signed (revision N)" line): `test_decision_model.py` (the tables of revision 20),
`test_signoff_r8.py`, `test_signoff_r9.py`, `test_signoff_r10.py`, `test_signoff_r11.py`, `test_signoff_r12.py`, `test_signoff_r13.py`,
`test_signoff_r15.py`, `test_signoff_r16.py`, `test_signoff_r17.py`, `test_signoff_r18.py`, `test_signoff_r19.py`,
`test_rev14_lexicons.py`.

**Review of the build (2026-12-19).** Two reviewers read the build; the fixes below are code and records only,
inside the 11 approved items. No signed cue, question, rule, number or wording changed: the decision tables keep the
hashes above and the pack hashes are unchanged. Tested with the reviewers' sentences in
`packages/protocols/tests/test_signoff_r20_review.py` and `services/api/tests/test_signoff_r20_review_api.py`.
Item 1: the fetal-movement forms the signed present-tense cues do not say ("bebek hiç kıpırdamadı", "bebeğin
hareketleri çok azaldı", "bebekte hareket yok", "bebek kımıldamıyor", "bebeğim hareketsiz") are read by the reader's
own second layer in the story (`narrative_fill.story_symptom_fact`: the clause names the baby or the story says the
pregnancy; never the patient's own movement) and in the reply (`item_vocab.NEGATED_SYMPTOM_CUES`,
`REPLY_SYMPTOM_CUES`: "kımıldamıyor", "hissetmiyorum", "durdu", "yok azaldı" are a checked yes, each was a "no"); an
affirmative "-mış" past ("oynamış", "hareket etmişti", "işe yaramıştı") matches no cue stem that ends in the
negative "mi" (`normalise_tr.stem_said`, every table). Item 4: only the patient's use now is a rate (a doctor's
advice, the past, a condition or the relief said with "N saatte bir" tells no count, no failing reliever and no
staff pre-alert); a range is read on its frequent end ("2-3 saatte bir" is 84); hours with no "bir" are no rate.
Item 6: the closing question is inside the six questions (it was a seventh; the contracts say at most six). The
records: item 10 claims no owner read-through; `signoff.at` of `ui_phrases_en.yaml`, `ui_phrases_ar.yaml` and
`ui_phrases_ru.yaml` is 2026-12-19, the date of their newest signed phrases. No test was weakened or deleted for the
review: `services/api/tests/test_red_core.py` is as it was before revision 20 (six questions, no seventh), and the
item-6 cases of `test_signoff_r20_wiring.py` and `test_signoff_r20_wiring_api.py`, written with this revision, now
expect the closing question inside the six. Proposed as new sign-off items, not built and not signed (texts in the
record): N1 the fluid-leak cues of kadin_dogum ("sularım geldi", "suyum patladı", …), N2 the reliever row's coverage
and a deny list for sprays that are no inhaler, N3 a flank premise or a wording without "kolik" for the colic rule
and line, N4 the movement cues and the patient's own movement ("yerimden kıpırdamıyorum").

## Packs, decision tables and staff text — revision 19

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-18 on the clinical owner's instruction. After seeing the
list of 12 items drafted from the simulation review of round 22, the clinical owner answered on 2026-12-18:
"Approve all 12", and chose "YELLOW + staff line" for item 2 (an uncontrolled colic in uroloji, the worst pain 8 or
more with nausea or vomiting, is YELLOW with the staff line "Kontrolsüz kolik ağrısı: erken analjezi/antiemetik").
Signed in the roles of the clinician and Vivax Teknoloji (the translations); no medicine lexicon or medicine check
changed, so no pharmacist row. No person's name is recorded on anyone's behalf, and no review beyond this approval
is claimed. Every new patient-facing text is in the files below and signed here; no text is generated by a model.
The old and new text of every item, one row per item, with its status, is in
[docs/review/clinical-signoff-r19-2026-12-18.md](../../docs/review/clinical-signoff-r19-2026-12-18.md). Items 6, 7
and 8 are partly built and item 10 is not built; the reasons are in that record.

**Packs.** `common` 0.1.10, `dahiliye` 0.1.8, `endokrinoloji` 0.1.6, `gogus_hastaliklari` 0.1.8, `ortopedi` 0.1.9,
`uroloji` 0.1.7. Every new
number carries `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-18"}`: the worst pain of 8 in the
colic YELLOW and its staff line (four signed values, two per rule). Every department pack that includes `common` has
a new hash (the `red_completion` row, the ankle aliases and the relative's wordings); `pediatri` is unchanged.

**1. Escalation and order (items 1, 2, 12).** common `red_completion` row `rc_t2_too` (tiers `[T2]`, beside
`rc_t1_first`): a T2 input that would complete a half-armed RED rule joins the urgent pool (after a failing
reliever, `night_waking_per_week` and `reliever_per_week`; ordering only, P2). gogus_hastaliklari trigger
`t_asthma_control` also opens on `reliever_failing` "yes" (it opened on a wheeze or chest tightness only), so those
two inputs are open to ask when the failing reliever is told before any wheeze (round-22 P5). uroloji YELLOW `y_uncontrolled_colic`
(`severity_peak` ≥ 8 or `severity_worst` ≥ 8, and `uro_nausea` "yes"). The kardiyoloji RED core asks the signed
`cp_radiation` and `cp_nausea` after age and sex (`onvizit_protocols.red_core.RED_CORE_DEPARTMENT_SLOTS`, flow
policy copied into `red_core_started`, so an older log replays as it was).

**2. Options and wording (items 6, 7).** `pain_sites` `sag_ayak` and `sol_ayak` reader aliases "sağ/sol ayak
bileği", "sağ/sol ayak bileğim", "sağ/sol ayak bileğimde" (never shown or spoken). New item field `text_proxy_tr`
(`onvizit_protocols.dsl.Item`; translations `proxy`; clip key `item:<id>:proxy`): the signed third-person wordings
of the RED-core, head-injury and confusion questions (17 texts, listed in the record), for a relative who types.
Partly built: not yet shown (the selector needs the relative signal in the session log).

**3. Decision tables (items 4, 5, 11).** `content/decision/uroloji.yaml` v0.1.2 (sha256 `9149faa3e2f8c34b8ebb9d79ffa9cec74ae2c74127bb55f81c39890c113a1849`): the
`urolithiasis` cues "bogr", "kasiga in", "kasiga vur", "dalga dalga", "sanci". `content/decision/dahiliye.yaml`
v0.1.6 (sha256 `897b92dd4a7824921eca8eefae297e7fd04f1b7f7d64b4c721e1225e3a0f65f6`): the confusion alert cues "sacmaliyo", "tanimiyo" → `drowsy_confused` (story only,
`reader: false`). `content/decision/ortopedi.yaml` v0.1.6 (sha256 `5c7f66c688aad61b026d197a92ed6c8e763f3ce4cc2908492591acf33f90bec4`): `dedupe.covers`
`daily_limits` by `aggravating_activity` and `aggravating_activity` by `daily_limits`. No prior or likelihood
changed.

**4. Staff text (items 2, 3, 8, 9).** Pack `staff_lines` (Turkish staff text, confirmed answers only, never shown or
spoken to the patient, never translated, never triage), each shown as "Doktor dikkatine: …": uroloji
`d_uncontrolled_colic` "Kontrolsüz kolik ağrısı: erken analjezi/antiemetik" (with `y_uncontrolled_colic`); dahiliye
`d_fever_confusion` "Ateş + bilinç değişikliği: sepsis/İYE açısından değerlendirin" (`fever_present` and
`drowsy_confused` "yes"). Signed as wording, not wired (item 8, partly built): "Kontrol ilacı kesilmiş + kurtarıcı
yanıtsız". The staff story sentence `onvizit_protocols.story.STAFF_PRIOR_MI` "Geçirilmiş kalp krizi." in place of
"Kalp krizi olduğunu belirtiyor." (item 9; content/phrases/SIGNOFF.md).

**Translations.** The English, Arabic and Russian translations of every pack revision 19 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-18 on the instruction of the clinical owner: `i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/endokrinoloji.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/endokrinoloji.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`. The new wording is the relative's wording of item 7 (`proxy`); the rest is rehashed for the rules, aliases and staff lines.

**Voice clips.** No clip was generated. No new spoken text is in use: the 17 relative's wordings of item 7 (1011
characters as written) are not shown or spoken until the selector is built, and the clip build does not read
`text_proxy_tr` yet; `uv run python services/inference/scripts/verify_manifest.py` is clean.

**Existing tests changed.** Where an approved item changes the expected value:
`test_signoff_r15.py::test_item_2_a_t1_input_that_completes_a_red_rule_is_asked_first` (item 1: the RED-completing
tiers are T1 and T2, were T1), `test_signoff_r15.py::test_item_28_gastro_red_core_asks_the_orthostatic_item`
(item 12: kardiyoloji has department RED-core slots too), `test_signoff_r16.py::test_item_17_record_only` (item 2:
`uro_nausea` is read by `y_uncontrolled_colic`, no longer record only). Record bookkeeping only (revision numbers,
versions, dates and the "Signed (revision N)" line): `test_decision_model.py` (the tables of revision 19),
`test_signoff_r8.py`, `test_signoff_r10.py`, `test_signoff_r11.py`, `test_signoff_r12.py`, `test_signoff_r13.py`
(also the ortopedi table revision in `test_joint_swelling_item`), `test_signoff_r15.py`, `test_signoff_r16.py`,
`test_signoff_r17.py`, `test_signoff_r18.py`, `test_rev14_lexicons.py`.

## Packs, decision tables and staff text — revision 18

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-16 on the clinical owner's instruction. After seeing the
list of 9 items drafted from the simulation review of round 21, the clinical owner answered on 2026-12-16:
"Approve all 9", and chose "3 options" for item 6 (the injured-limb question takes the answers normal / zor ama
kullanabiliyorum / hiç kullanamıyorum, and only "hiç kullanamıyorum", for a leg "hiç basamıyorum", raises the
existing YELLOW). Signed in the roles of the clinician and Vivax Teknoloji (the translations); no medicine lexicon
or medicine check changed, so no pharmacist row. No person's name is recorded on anyone's behalf, and no review
beyond this approval is claimed. Every new patient-facing text is in the files below and signed here; no text is
generated by a model. The old and new text of every item, one row per item, with its status, is in
[docs/review/clinical-signoff-r18-2026-12-16.md](../../docs/review/clinical-signoff-r18-2026-12-16.md). Items 4, 5, 7
and 9 are partly built and item 8 is not built; the reasons are in that record.

**Packs.** `gogus_hastaliklari` 0.1.7, `kardiyoloji` 0.1.9, `ortopedi` 0.1.8, `uroloji` 0.1.6. Every new number
carries `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-16"}`: the night waking (once a week) and
the reliever uses a week that mean every two hours (84) of the new RED rule, both the signed values of revisions 16
and 17. No common pack changed.

**1. Escalation (items 1, 3).** ortopedi red flags `head_injury_loc`, `head_injury_drowsy`, `head_injury_vomiting`
(module "Başa darbe", T1, wording unchanged), each RED (`r_head_injury_loc`, `r_head_injury_drowsy`,
`r_head_injury_vomiting`, script `s_red_ortho`), each unknown in `y_red_flag_unknown`, and each before the universal
bleeding screen like every red flag of the department (revision 10, F18). gogus_hastaliklari RED
`r_reliever_failing_severe` (`reliever_failing` yes and (`night_waking_per_week` ≥ 1 or `reliever_per_week` ≥ 84),
script `s_red_chest`); `y_reliever_failing` and its staff note are unchanged.

**2. Options and wording (item 6).** ortopedi `cannot_bear_weight`: single choice, label "Yaralı bölgeyi
kullanabilme", question unchanged, options `normal` "Normal basabiliyorum ya da kullanabiliyorum", `zor` "Zor ama
basabiliyorum ya da kullanabiliyorum", `hic` "Hiç basamıyorum ya da kullanamıyorum" (reader synonyms in
`aliases_tr`), help "Yalnızca birinin yardımıyla ya da bir yere tutunarak basabiliyorsanız, Hiç basamıyorum ya da
kullanamıyorum deyin."; `y_cannot_bear_weight` on `hic`. The reader reads weight borne only with help, or a bare
"hayır"/"yok", as `hic`, checked (never lower than the former "no").

**3. Decision tables (items 2, 6).** `content/decision/kardiyoloji.yaml` v0.1.6 (sha256 `8eee8bf6c96204e2ce193f1672ee9e07e119dad64261a7f407b848c69819a987`): the alert
cues "soguk ter", "terle" → `cp_cold_sweat` and "20 dakika", "yirmi dakika", "gecmiyor" → `cp_rest_20min` (were
`chest_pain_present`), both `reader: false` (story only; a story-only row leaves a red flag's deny cues valid).
`content/decision/ortopedi.yaml` v0.1.5 (sha256 `34b49cfc389f4162d19effeea345b9ec0f85871c993f451ac197eae797948d7c`): the signed `cannot_bear_weight` row is read
with `yes_codes: [normal, zor]` (new field: a yes/no row on a single-choice item; no new number).

**4. Staff text (items 4, 5, 7).** Pack `staff_lines` (new field; Turkish staff text, confirmed answers only, never
shown or spoken to the patient, never translated, never triage), each shown in the staff handoff as "Doktor
dikkatine: …": kardiyoloji `d_hf_signs` "Kalp yetmezliği bulguları: ödem + ortopne/PND" and `d_cp_cold_sweat`
"Göğüs ağrısı + soğuk ter" with ", risk etkenleri: diyabet, sigara" for the factors answered; uroloji
`d_sepsis_signs` "Sepsis şüphesi: ateş + titreme + yan ağrısı"; ortopedi `d_anticoag_head_strike` "Antikoagülan +
başa darbe". Signed as wording, not wired (item 4, partly built): "Erken gebelikte pıhtılı kanama". The composite
pre-alert (item 5, partly built): "Doğrulanmamış kırmızı bayrak (hikâyeden): " (the revision-13 line) followed by
the signed labels of the RED rule's matched items joined by "; ", wired in the r21-flow code. The staff label
`onvizit_api.staff_view.RELATIVE_NOTE_LABEL_TR` "Yakınının sözleri" in place of "Hastanın sözleri" for a story a
relative wrote (item 7, partly built; content/phrases/SIGNOFF.md).

**Translations.** The English, Arabic and Russian translations of every pack revision 18 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-16 on the instruction of the clinical owner: `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`. Only `ortopedi` has new wording (the label, help and options of item 6); the others are rehashed for the rules and staff lines.

**Voice clips.** No clip was generated. The 3 (123 characters as spoken) new Turkish texts without a clip, the
options of item 6 (`uv run python services/inference/scripts/verify_manifest.py`), are left for the clip build, to
be built by the owner.

**Existing tests changed.** Where an approved item changes the expected value:
`test_signoff_r16.py` items 13 and 14 (item 6: weight borne only with help is the option `hic`, was "no"; an
unaided "basabiliyorum" is never `hic`, was "yes"; the help line names the option; the label is "Yaralı bölgeyi
kullanabilme"; `y_cannot_bear_weight` fires on `hic`), `test_signoff_r17.py::test_item_3_breathless_on_exertion_is_no_chest_pain_alert`
and `test_decision_model.py::test_alerts_match_red_flag_mentions_only` (item 2: "soğuk ter" names `cp_cold_sweat`,
was `chest_pain_present`), `test_understand_r5.py::test_r5_c1_without_cues_a_mixed_red_flag_reply_abstains` (item 2:
the cold-sweat flag now has story-only cues, so the test builds the reply reader as the booth does, with the
`reader: false` rows left out), `evals/decision/scripts.yaml` `orto_knee` (item 6: `cannot_bear_weight` `hic`, was
"no"; evals/datasets/CHANGES.md). Record bookkeeping only (revision numbers, versions, dates and the "Signed
(revision N)" line): `test_decision_model.py`, `test_signoff_r8.py`, `test_signoff_r10.py`, `test_signoff_r11.py`,
`test_signoff_r12.py`, `test_signoff_r13.py` (also the ortopedi table revision in `test_joint_swelling_item`),
`test_signoff_r15.py`, `test_signoff_r16.py`, `test_signoff_r17.py`, `test_rev14_lexicons.py`. API
(`services/api/tests`): `test_dedupe_questions.py` (record: kardiyoloji table 0.1.6). After merging the
sim-review-r21 code fixes: `packages/protocols/tests/test_r21_flow.py` C6/C7 (item 6: the reading is now a choice,
"zor" for a hard but possible use, "hic" with help or not at all, never "hic" for a possible use) and
`services/api/tests/test_r21_flow.py` C2, C7 and C12 (item 1: the head-injury danger signs are RED of their own, so the
anticoagulant + head-strike replay answers them "no"; item 6: P7's reply reads "zor").

## Packs, decision tables and staff text — revision 17

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-15 on the clinical owner's instruction. After seeing the
list of 18 items drafted from the simulation reviews of rounds 19 and 20, the clinical owner answered on
2026-12-15: "Approve all 18", and chose RED for item 1 (a blood thinner with a blow to the head is
`r_anticoag_head_strike`, not a priority YELLOW). Signed in the roles of the clinician and Vivax Teknoloji (the
translations); no medicine lexicon or medicine check changed, so no pharmacist row. No person's name is recorded on
anyone's behalf, and no review beyond this approval is claimed. Every new patient-facing text is in the files below
and signed here; no text is generated by a model. The old and new text of every item, one row per item, with its
status, is in [docs/review/clinical-signoff-r17-2026-12-15.md](../../docs/review/clinical-signoff-r17-2026-12-15.md).
Items 1, 11 and 16 are partly built and items 13 and 18 are not built; the reasons are in that record.

**Packs.** `common` 0.1.9, `common_cocuk` 0.1.4, `ddx_abdominal_pain` 0.1.5, `ddx_headache` 0.1.5, `genel_cerrahi`
0.1.5, `gogus_hastaliklari` 0.1.6, `kardiyoloji` 0.1.8, `noroloji` 0.1.7, `ortopedi` 0.1.7, `uroloji` 0.1.5. Every
new number carries `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-15"}`: the age for the
heart-failure pattern (60) and the reliever uses a week that mean every two hours (84). `pediatri` changes only
through `common_cocuk` (the "Dün" option).

**1. Escalation (items 1, 2, 4, 7, 11, 15).** ortopedi RED `r_anticoag_head_strike` (`on_blood_thinner` yes and
`fall_head_strike` yes; script `s_red_ortho`); a known blood thinner makes the head-strike question urgent through the
signed `red_completion` row. uroloji red flags `uro_confused`, `uro_faint_standing`, `uro_no_fluids`, `uro_low_urine`
(module "Ateş", T0), each RED (`r_uro_confused`, `r_uro_faint_standing`, `r_uro_no_fluids`, `r_uro_low_urine`, script
`s_red_uroloji`) and each unknown in `y_red_flag_unknown`. kardiyoloji YELLOW `y_hf_pattern` ((`orthopnea` or `pnd`
yes) and (`leg_swelling` or `exertional_dyspnea` yes) and (age ≥ 60 or `heart_history` with a heart attack, a rhythm
problem, high blood pressure or diabetes)). gogus_hastaliklari YELLOW `y_reliever_failing` (`reliever_failing` yes or
`reliever_per_week` ≥ 84), staff note "Kurtarıcı inhaler sık ve yanıtsız". genel_cerrahi: the severe pain and the
rigid abdomen are two red flags, each RED (`r_severe_pain_rigid_abdomen`, new `r_rigid_abdomen`), each unknown in
`y_red_flag_unknown`. noroloji: `worst_headache` asks the worst-ever half only (the sudden half is the signed
`ha_thunderclap`), RED unchanged. common: `y_pregnancy_possible` holds for an unknown pregnancy or a "yes" with no
week answered; a "yes" with its week answered is `y_pregnancy_known` (YELLOW, the level kept). `y_uro_fever_flank`
also reads the flank sites `sag_yan`, `sol_yan`.

**2. New questions (items 1, 2, 4, 7, 9, 11).** ortopedi module "Başa darbe" (`head_injury_detail`, opened by
`fall_head_strike` yes): `head_injury_loc`, `head_injury_drowsy`, `head_injury_vomiting`, `head_injury_headache`,
`head_injury_hours` (T1, record only); `aggravating_activity_arm` (module "Ağrıyı artıran hareketler",
`aggravating_arm`, for a shoulder or hand site; record only). kardiyoloji module "Nefes darlığı ve şişlik"
(`hf_detail`, opened by `exertional_dyspnea`, `leg_swelling` or `orthopnea` yes): `pnd` (T1), `weight_gain` (T2,
record only), and the signed common red flag `breathless_at_rest`. uroloji `fever_max` (the signed question of
internal medicine). gogus_hastaliklari `reliever_failing` (T1). common `gestation_weeks` (T1, module
`ddx_pregnancy_detail`, 1–42 weeks).

**3. Order and gating (items 2, 9, 14, 17).** kardiyoloji `leg_swelling` T1. A pregnancy told in the story (or
answered "yes") lifts the signed rows `{before: sex, after: pregnancy}` and `{before: age_years, after: pregnancy}`
(`unless_told: [pregnancy]`), so a told pregnancy and the pregnancy red flags come before age and sex. ortopedi
`night_pain` and `morning_stiffness` only while no injury is told or answered (`t_joint_inflammation`), and
`joint_fever` only without an injury; `aggravating_activity` (stairs and walking) only while the site is not a
shoulder or a hand (`t_aggravating_leg`).

**4. Options and wording (items 8, 9, 10, 15).** `onset` option `yesterday` "Dün" (common and common_cocuk; read for
"dün", "dünden beri", "1 gündür"; it opens the acute-abdomen module and the since-it-started headache wording; the
decision tables read it as "Birkaç gün önce", their signed likelihood, no new number); `pain_sites` options `sag_yan`
"Sağ yan (böğür)" and `sol_yan` "Sol yan (böğür)", aliases "sağ bilek", "sağ bileğim" (`sag_el`) and "sol bilek",
"sol bileğim" (`sol_el`); ortopedi arm options "Elimi ya da kolumu oynatırken", "Bir şey tutarken ya da
kavrarken"; `severe_pain_rigid_abdomen` "Karnınızda çok şiddetli bir ağrı var mı?" (label "Çok şiddetli karın
ağrısı"), `rigid_abdomen` "Karnınız tahta gibi sert mi?"; `worst_headache` "Bu baş ağrısı, şimdiye kadar
yaşadığınız en şiddetli baş ağrısı mı?" (label "Hayatının en şiddetli baş ağrısı", clarify "Bu, şimdiye kadarki en
kötü baş ağrınız mı?").

**5. Decision tables (items 3, 5, 6, 16).** `content/decision/kardiyoloji.yaml` v0.1.5 (sha256 `6adee9b1cf43da3fd7b8400cbb78c9e62c9a432e8489a79939a05b1ca562cc36`):
"nefesim kesil" and "nefes alamiyor" removed from the `chest_pain_present` alert. `content/decision/kadin_dogum.yaml`
v0.1.2 (sha256 `5a83fa42d04b1ac4eece1aa7555195a3e59ffe4ac3e1d5a7a36a7bacc3d900e9`): alert "pihti", "pihti geliyor" → `preg_vaginal_bleeding`.
`content/decision/dahiliye.yaml` v0.1.5 (sha256 `6da7ae9fa4fee399c018ff5e628e5bc9288927664b37dc91dbe543a8b9ef53ca`): alert "kafasi karisik", "tanimiyor", "bilinci
bulanik", "sacmaliyor" → `drowsy_confused`. Both new alert rows are `reader: false` (new field): read in the story (the
alert and the told fact), never by the reply reader, whose reading of a red flag changes once the flag has cues.
`content/decision/noroloji.yaml` v0.1.4 (sha256 `c3d3347159a5e89985b270787cc0914e283932728341776d6e7cd4f3334d2830`): `ha_visual` and `vision_change` imply each other
("yes" and "no", pending, checked at the end). `content/decision/ortopedi.yaml` v0.1.4 (sha256 `539393eeb48202b00edc2969e756aa075adcb4833cb1fa63caf717c0e7e7a69b`): a
pain site implies the orthopaedic "where" (`pain_sites` contains bel, boyun, a shoulder, knee, hip, hand or foot →
`pain_location`; new `implies` form `when: {item, contains}`).

**6. Staff text (item 12).** `onvizit_protocols.story.STAFF_PREGNANT_STATED`: "Gebe olduğunu belirtiyor." / "The
patient states she is pregnant." for a pregnancy told in the story and confirmed, or with its week answered (staff
voice only; signed in content/phrases/SIGNOFF.md). The staff line of item 7 is the YELLOW note above.

**Translations.** The English, Arabic and Russian translations of every pack revision 17 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-15 on the instruction of the clinical owner: `i18n/ar/common.yaml`, `i18n/ar/common_cocuk.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/genel_cerrahi.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/noroloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/common.yaml`, `i18n/en/common_cocuk.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/genel_cerrahi.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/common.yaml`, `i18n/ru/common_cocuk.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/genel_cerrahi.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`.

**Voice clips.** No clip was generated. The 21 (926 characters as spoken) new and changed Turkish texts without a clip
(`uv run python services/inference/scripts/verify_manifest.py`) are left for the clip build, to be built by the owner.

**Existing tests changed.** Where an approved item changes the expected value: `test_understand.py` (item 10: "dün",
"dünden beri", "dün akşam başladı", "since yesterday", "вчера", "امس" read `yesterday`, was `few_days`; one day is
`yesterday` and two days `few_days` in the bucket rule; "dünden beri" is the option itself, with no amount),
`test_answer_support.py`, `test_narrative_first.py`, `test_r8_story.py` and `test_r19_story.py` (item 10:
`yesterday`, was `few_days`; the r19 test pinned `few_days` until this approval), `test_onset_merge.py` and
`test_signoff_r7.py` (item 10: the onset options include `yesterday`), `test_departments.py` (item 8: the pain sites
include `sag_yan`, `sol_yan`), `test_story.py` (item 15: the worst-headache label without "ani"),
`test_signoff_r16.py::test_item_17_record_only` (item 2: `orthopnea` is read by `y_hf_pattern`),
`test_signoff_r11.py::test_settled_once_the_differential_is_separated` (item 2: with `leg_swelling` T1 the second
scenario's 25-question budget is taken by required questions, so no optional question is left to settle). Record
bookkeeping only (revision numbers, versions and the "Signed (revision N)" line): `test_decision_model.py`,
`test_signoff_r8.py`, `test_signoff_r10.py`, `test_signoff_r12.py`, `test_signoff_r13.py`, `test_signoff_r15.py`,
`test_signoff_r16.py`, `test_rev14_lexicons.py`. API (`services/api/tests`): `test_interpret.py` and
`test_confirm_redflag.py` (item 10: "dünden beri" reads `yesterday`, shown "Dün"; was `few_days`, "1 gün önce"),
`test_collected_panel.py` (item 2: the golden summary hashes, leg swelling now answered),
`test_decision_gate.py` (item 2: a told leg swelling opens the breathing-at-rest red flag, so it is checked directly,
no longer deferred), `test_dedupe_questions.py` (record: kardiyoloji table 0.1.5),
`test_r20_story_close.py` (item 3, after merging the sim-review-r20 code fixes: "merdiven çıkarken nefesim kesiliyo"
no longer tells a chest pain, so it is not asked first; the told-chest-pain guard now uses the kept cue "soğuk ter").

## Packs, lexicons, decision tables and staff text — revision 16

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-15 on the clinical owner's instruction. After seeing the
list of 18 items drafted from the simulation reviews of rounds 17 and 18, the clinical owner answered on
2026-12-15: "Approve all 18". Each item is built as drafted; on item 9 the owner kept the current readings (9a "yok,
bilmiyorum öyle bir şey" to allergies stays unknown; 9b an inhaler range is read as the higher number). Signed in the
roles of the clinician, the pharmacist (the medicine items: 3, 13 and 15) and Vivax Teknoloji (the translations). No
person's name is recorded on anyone's behalf, and no review beyond this approval is claimed. Every new
patient-facing text is in the files below and signed here; no text is generated by a model. The old and new text of
every item, one row per item, with its status, is in
[docs/review/clinical-signoff-r16-2026-12-15.md](../../docs/review/clinical-signoff-r16-2026-12-15.md).

**Packs.** `common` 0.1.8, `dahiliye` 0.1.7, `ddx_abdominal_pain` 0.1.4, `ddx_headache` 0.1.4, `dermatoloji` 0.1.6,
`gogus_hastaliklari` 0.1.5, `kardiyoloji` 0.1.7, `kulak_burun_bogaz` 0.1.4, `ortopedi` 0.1.6, `uroloji` 0.1.4. Every
new number carries `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-15"}`: the asthma thresholds
(3 reliever uses a week, 1 night a week), the acute-abdomen window (4 days) and the age for a fall on a blood thinner
(65). `common_cocuk` and `pediatri` are unchanged.

**1. Escalation (items 1, 2, 4, 10–13, 15).** gogus_hastaliklari YELLOW `y_asthma_uncontrolled` (no controller and
reliever ≥ 3 a week or night waking ≥ 1 a week), note "Kontrolsüz astım bulguları (GINA)", protected row
`p_asthma_history`. ddx_headache `y_ha_new_pattern_raised_pressure`: gate `ha_pattern_change` or `ha_progressive`,
`ha_nausea` added (also in `p_ha_raised_pressure`), note "Kafa içi basınç artışı bulguları: {yanitlar}". ortopedi
`y_joint_fever` ("Eklem şişliği ile ateş: septik artrit açısından değerlendirin") and `y_injury_blood_thinner` ("Kan
sulandırıcı kullanırken yaralanma: kanama açısından değerlendirin"). uroloji `y_uro_fever_flank` ("Ateş ile yan
ağrısı ya da titreme: böbrek enfeksiyonu açısından değerlendirin"). ddx_abdominal_pain `y_abd_rlq_pattern` and
dahiliye `y_abd_rlq_fever` ("Sağ alt karın ağrısı örüntüsü: apandisit açısından değerlendirin"). common
`y_allergy_drug_reaction` ("Öncelikli: alerji grubundan ilaç başladıktan sonra kaşıntı, döküntü ya da şişlik
bildirildi"), listed before the clash note.

**2. New questions (items 4, 8, 11, 13, 15, 17).** ortopedi `joint_fever`, `fall_head_strike`, `fall_fainted`
(modules "Eklem şişliği ve ateş", "Düşme ya da çarpma"); common `allergy_drug_reaction` (module "Alerji
belirtileri"); uroloji `fever_present`, `chills` (module "Ateş"), `uro_nausea`, `kidney_stone_history`, and
`abd_red_urine` always asked (T2); kulak_burun_bogaz `voice_change`, `mouth_opening`, `one_side_swelling`,
`antibiotic_course`; kardiyoloji `palpitation_pattern` (four options), `palpitation_dizzy`, `orthopnea`;
ddx_abdominal_pain module "Karın ağrısı" (`abd_acute`) holds `abd_migration` for an acute pain. The record-only items
of item 17 feed no rule.

**3. Wording, labels and options (items 6, 7, 8, 14, 16).** `ha_progressive` label "Son günlerde/haftalarda artan baş
ağrısı"; the exertional-dyspnoea note without "acil"; `abd_faint` label "Karın ağrısıyla bayılma ya da ayağa kalkınca
bayılacak gibi olma"; `cannot_bear_weight` label "Basabiliyor ya da kullanabiliyor" and help line "Yalnızca birinin
yardımıyla ya da bir yere tutunarak basabiliyorsanız, Hayır diyebilirsiniz."; `ha_fever_stiff_neck` variant
"Başınızı öne eğerken enseniz sert ya da çok ağrılı mı?" after "no fever" (a told answer counts for the wording);
`pain_qualities` option `sizlayici` "Sızlayıcı" ("sızlama", "sızlıyor", "sızlıyo"; off `diger`) and "zonklama" on
`zonklayici`; `pain_sites` options `bogaz` "Boğaz", `alt_karin` "Alt karın", `kasik_sag` "Sağ kasık", `kasik_sol` "Sol
kasık"; ortopedi `merdiven` aliases "merdiven", "merdivende", "basamak". Protected rows `p_skin_atopy_hand`
(dermatoloji) and `p_abd_migration_appetite` (ddx_abdominal_pain).

**4. Reader (items 6, 13, 18).** "sızlama" and "zonklama" are no denial of pain; bearing weight only with help
("yardımla", "tutunarak", "bastonla", "destekle") is a checked "no" to `cannot_bear_weight`; after a gradual-onset
deny cue the verb "oldu" is no "yes". All readings are deterministic; a reply with a sudden word still abstains.

**5. Decision tables (items 5, 18).** `content/decision/noroloji.yaml` v0.1.3 (sha256 `bd665ae14c0e47b64a101250312dde3714b341207891669db5c60d39407e9586`): deny cues
"yavas yavas", "giderek art", "azar azar" for `worst_headache` and `ha_thunderclap`, with the sudden findings.
`content/decision/beyin_cerrahisi.yaml` v0.1.2 (sha256 `87e6693026ee4b75a183a7aa360a7a78bed22b066e517d9f1e03919991c592d4`): the same row for `ha_thunderclap`.
`content/decision/dahiliye.yaml` v0.1.4 (sha256 `22bd9b67f071244efdb3a2a57fbd4984b2a82d86f4d4f01ac351db96796c9867`): the rows for `ha_thunderclap` and
`abd_sudden_severe`, and `dedupe.implies` `hypertension`/`diabetes` → `chronic_conditions`.
`content/decision/kardiyoloji.yaml` v0.1.4 (sha256 `18e0a71de7fa79e650078aa800ffc7aab31241c51cc589eed91c2471e400585c`): `dedupe.implies` `hypertension`/`diabetes` →
`heart_history`. gastroenteroloji keeps its alert cues on `abd_sudden_severe` (no deny cues there).

**6. Medicine checks and staff text (items 2, 3, 13).** `content/lexicon/medicine_checks_tr.yaml` v1.2.0 (sha256
`817b955ce228d79be6daf670b6d644ff3c5a318721bc767ea29e5844f98aabe9`), signed by the pharmacist and the clinician: `symptom_checks` `gi_bleed_bleeding_risk` gives the staff line
"Doktor dikkatine: GİS kanama + kanama riskini artıran ilaç: {ilaçlar} / {belirti}" for `blood_vomit_stool` or
`vomiting_blood` with an antiplatelet, NSAID or anticoagulant (" (doğrulanmadı)" when a side was only told; staff
only, never triage). The staff note slot `{yanitlar}` lists the signed labels of the answers that made a YELLOW
rule fire ("(bilinmiyor)" for an unknown). A medicine list told in the story and confirmed at the end check sets the
blood-thinner and allergy-clash markers.

**Translations.** The English, Arabic and Russian translations of every pack revision 16 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-15 on the instruction of the clinical owner: `i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/kulak_burun_bogaz.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/kulak_burun_bogaz.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/kulak_burun_bogaz.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/uroloji.yaml`.

**Voice clips.** No clip was generated. The 27 new Turkish texts (1053 characters) are listed for the clip build
(`python -m onvizit_inference.clipbuild --dry-run`), to be built by the owner.

## Packs, lexicons, decision tables, staff text and UI strings — revision 15

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-14 on the clinical owner's instruction. After seeing the
consolidated list of 35 items, the clinical owner wrote on 2026-12-14: "sign off approved". Each item is built as
proposed; an item written as a question is built as its "yes" answer. Signed in the roles of the clinician, the
pharmacist (the medicine and allergen items: 1, 13, 24, 33) and Vivax Teknoloji (the translations). No person's name
is recorded on anyone's behalf, and no review beyond this approval is claimed. Every new patient-facing text is in
the files below and signed here; no text is generated by a model. The exact default of every item, one row per
item, is in [docs/review/clinical-signoff-r15-2026-12-14.md](../../docs/review/clinical-signoff-r15-2026-12-14.md).
Not part of this revision: the research ethics approval reference and the legal questions for counsel.

**Packs.** `common` 0.1.7, `beyin_cerrahisi` 0.1.5, `dahiliye` 0.1.6, `ddx_abdominal_pain` 0.1.3, `ddx_chest_pain`
0.1.2, `ddx_headache` 0.1.3, `dermatoloji` 0.1.5, `endokrinoloji` 0.1.5, `gastroenteroloji` 0.1.5, `genel_cerrahi`
0.1.4, `gogus_hastaliklari` 0.1.4, `hematoloji` 0.1.3, `kadin_dogum` 0.1.5, `kardiyoloji` 0.1.6, `noroloji` 0.1.6,
`ortopedi` 0.1.5. Every new number carries `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-14"}`.
`common_cocuk` and `pediatri` are unchanged.

**1. Allergy-group clash (items 1, 13).** Staff-only derived markers `allergy_group_clash` ("Alerji grubundan ilaç
kullanımı", from `medicine_list` and `allergy_list`) and `on_blood_thinner` ("Kan sulandırıcı ya da kan pulcuğu
ilacı kullanımı", from `medicine_list`), set by the booth from the signed medicine lexicon and medicine checks. A
clash opens module `allergy_reaction` ("Alerji belirtileri"): new T0 red flag `allergy_hives` "Şu anda vücudunuzda
kurdeşen, yani kaşıntılı kabarıklıklar var mı?" (label "Şu anda kurdeşen"), and `sudden_face_swelling` and
`breathless_at_rest` (moved into `common`, wording unchanged; still always asked in dermatoloji and
gogus_hastaliklari). Each has a RED rule (`r_allergy_hives`, `r_sudden_face_swelling`, `r_breathless_at_rest`) with
script `s_red_allergy` "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin.". New
YELLOW `y_allergy_group_clash` with staff note "Alerji grubu ile kullanılan ilaç çakışıyor: alerjik tepki açısından
değerlendirin" and YELLOW `y_allergy_reaction_unknown` (any of the three unknown). New T1 free-text `allergy_more`
"Başka alerjiniz var mı? Varsa adını söyleyebilirsiniz." (module `allergy_more`, after `allergy_list`): a name read
from the answer is added to the allergy list.

**2. Ordering (items 2, 3, 5).** `red_completion: rc_t1_first`: an unanswered T1 input whose answer would complete a
RED rule that already has its other inputs is asked first. `kardiyoloji` protected row `p_cp_exertional_core`
(`cp_radiation`, `cp_duration` when `cp_trigger` is exertion and `cp_relief_rest` is yes). `order_last:
ol_risk_screen_under_40`: `high_cholesterol`, `hypertension` and `diabetes` after the department's own questions
for a patient under 40 (signed number 40), except in kardiyoloji, endokrinoloji and nefroloji.

**3. Gating (items 4, 6, 7).** `severe_bleeding` is in module `bleeding_screen`, opened by a told bleeding, a blood
thinner (`on_blood_thinner`) or a department's injury or bleeding answer (`recent_injury`, `ha_head_injury`,
`blood_vomit_stool`, `abd_vaginal_bleeding`, `cp_haemoptysis`); hematoloji asks it always (`tier_overrides`). The
staff view still lists it (not asked). Its why line, owner-approved wording 2026-12-14: "Anlattıklarınız kanama
riskini artırabileceği için soruyoruz, acil bir durumu kaçırmamak için." (was "Bu soruyu herkese soruyoruz, …"; the
pediatri line is unchanged). `periods_stopped`: `t_ddx_menstrual` and `p_periods_from_40` from 45 (was
40), and a gynaecological complaint opens it (`t_ddx_menstrual_gyn` in kadin_dogum, `t_ddx_menstrual_abd_bleeding`).
`why_tr`: `diabetes` "Şeker hastalığı birçok şikâyeti etkileyebilir, bu yüzden soruyoruz.", `hypertension` "Yüksek
tansiyon birçok şikâyeti etkileyebilir, bu yüzden soruyoruz.", `high_cholesterol` "Kolesterol, kalp ve damar
sağlığınızı değerlendirmek için önemli bir bilgi, bu yüzden soruyoruz.", `periods_stopped` "Adetlerin durumu bazı
şikâyetleri doğru anlamamıza yardımcı olur, bu yüzden soruyoruz.".

**4. New questions (items 8–12, 31).** `ha_nausea` "Baş ağrınızla birlikte mide bulantınız oluyor mu?" (T2,
`ddx_headache`). gogus_hastaliklari: `wheeze` "Nefes alıp verirken göğsünüzden hırıltı ya da ıslık gibi bir ses
geliyor mu?", `chest_tightness` "Nefes alırken göğsünüzde sıkışma ya da daralma hissi oluyor mu?", and module
`asthma_control` ("Astım kontrolü", opened by either): `reliever_per_week` "Nefes açıcı (kurtarıcı) spreyinizi
haftada kaç kez kullanıyorsunuz?" (help "Kullanmıyorsanız sıfır deyin.", unit "kez", 0–100),
`night_waking_per_week` "Nefes darlığı, öksürük ya da hırıltı yüzünden haftada kaç gece uyanıyorsunuz?" (unit
"gece", 0–7), `controller_inhaler` "Her gün düzenli kullandığınız koruyucu bir nefes spreyiniz var mı?",
`asthma_ed_visits_12m` "Son bir yılda nefes darlığı yüzünden kaç kez acile gittiniz ya da hastanede yattınız?"
(unit "kez", 0–50), `oral_steroid_12m` "Son bir yılda nefes darlığınız için kortizon hap ya da şurup kullandınız
mı?". dahiliye and endokrinoloji (module `hyperglycaemia`, T2): `nocturia` "Gece idrara çıkmak için uykudan kalkıyor
musunuz?", `dry_mouth` "Ağzınızda sık sık kuruluk oluyor mu?", `polyphagia` "Son zamanlarda her zamankinden çok daha
fazla yemek yiyor musunuz?". `common`: `severity_worst` (scale 0–10, label "En kötü anındaki şiddet (sorulan)", the
`severity_peak` wording "Şikâyetiniz en kötü olduğunda ne kadar şiddetli? 0 hiç yok, 10 ise olabilecek en kötü
demek."), asked once when the severity reply did not state its worst. `ddx_chest_pain`: `chronic_cough`
"Haftalardır ya da daha uzun süredir devam eden bir öksürüğünüz var mı?". ortopedi: `aggravating_activity` "Ağrınız
hangi durumlarda artıyor? Birden fazlasını seçebilirsiniz." (Yürürken; Merdiven çıkarken ya da inerken; Oturduğum
yerden kalkarken; Bir şey kaldırırken; Dinlenirken de artıyor; Hiçbiri). No DDx weight or likelihood was added for
any new item (none was proposed).

**5. Wording (items 14–16, 31).** Clarify templates: `pain_present` "Şu an, bu anda, vücudunuzun bir yeri ağrıyor
mu?"; `abd_sudden_severe` "Karın ağrınız bir anda mı başladı ve çok mu kuvvetli?" (dahiliye), "Karnınızdaki ağrı
bir anda mı başladı ve çok mu kuvvetli?" (gastroenteroloji); `drowsy_confused` "Kafanız karışık mı, ya da uyanık
kalmakta çok mu zorlanıyorsunuz?"; `chronic_conditions` "Bir doktor size bu hastalıklardan birinin olduğunu
söyledi mi? Olanları seçebilirsiniz."; `abd_no_stool_gas` "Ağrınız başladığından beri gazınız hiç çıkmadı mı, ya da
hiç tuvalete çıkamadınız mı?"; `rash_fever_widespread` keeps its revision-12 template. New item field
`text_simple_tr` (shown after "anlamadım"): `blood_vomit_stool` "Kustuğunuzda kan geldi mi, ya da büyük tuvalette kan
ya da kapkara bir kaka gördünüz mü?", `drowsy_confused` "Son günlerde çok uykulu oldunuz mu, ya da ne yaptığınızı,
nerede olduğunuzu karıştırdınız mı?", `bladder_bowel_change` "Bel ağrınızla birlikte çişinizi ya da büyük
tuvaletinizi tutmakta yeni bir sorun başladı mı?", `abd_no_stool_gas` "Ağrı başladığından beri hiç gaz çıkaramıyor ya
da hiç büyük tuvalete çıkamıyor musunuz?", `abd_dark_urine` "Çişiniz çay rengi gibi koyulaştı mı, ya da kakanızın
rengi açıldı mı?", `abd_diarrhoea` "Ağrınızla birlikte sık sık sulu sulu büyük tuvalete çıkıyor musunuz?". New item
field `text_variants`: `ha_progressive` reads "Baş ağrınız son günlerde ya da haftalarda giderek daha sık ya da daha
şiddetli hâle geldi mi?", and "Baş ağrınız başladığından bu yana giderek daha sık ya da daha şiddetli hâle geldi
mi?" when the onset is under two weeks. `blood_vomit_stool` label "Kusmukta kan / dışkıda kan ya da kapkara (siyah)
dışkı" (round-14 M11).

**6. Options and lexicons (items 20–24, 33).** dermatoloji `skin_appearance`: "Kırmızı ve kabarık" split into
`kirmizi` "Kırmızı" (aliases "kızarık", "kızarmış", "kızarıklık") and `kabarik` "Kabarık"; `skin_sites` gains
`parmak_arasi` "El parmak araları". gogus_hastaliklari exposure option `animals` "Kedi, köpek, kuş ya da başka
hayvan". `pain_qualities` aliases: `batici` "batıyor", "batma", "batıyo"; `diger` "sızlama", "sızlıyor", "sızlıyo".
Condition lexicon (`content/lexicon/conditions_tr.yaml` v1.1.1, sha256
`60b9128ec9e52b69ae40acba4ef33aa7d9676ddf440cb7ff38824cd8d6a17014`), signed by the clinician: "kireç", "kireçli",
"eklem kireci" read as osteoarthritis (Kireçlenme, ICD-10 M15–M19). Allergen lexicon (`content/lexicon/allergens_tr.yaml`
v1.1.0, sha256 `ad1adf6effb2ee49706cf9e0acd512f51edec9f43ac18db40ee9534698dae31b`), signed by the pharmacist (item 33;
see "Allergen lexicon v1.1.0" below). `current_medicines` (item 24, reverses R7-m5): occasional or as-needed use
("ara sıra", "arada", "lazım olunca", "düzenli yok, ağrı kesici içiyom arada") is a checked yes; the entry keeps
its signed note "Ara sıra", and the read-back says "Kullandığınızı söylediğiniz ilaçlar: {value}." (item 17;
`content/phrases/SIGNOFF.md`). The "glifo" spelling (round-14 m7) already reads Glifor, checked with the patient;
the medicine lexicon is unchanged.

**7. Decision tables and flow (items 25–30).** `content/decision/dermatoloji.yaml` v0.1.3 (sha256
`d80417f87caae2dc19a394f5d87ea42428d234891a8f313017be52a776ea4774`): `kirmizi` and `kabarik` each keep the
likelihoods of the old option; nothing else changed. dermatoloji precedence `atopy_history` before
`previous_surgery`. `t_ddx_menstrual` carries the age term (45). Abdominal discriminators: polyuria and polydipsia
both confirmed yes count as a secondary abdominal pain for the cap (`HYPERGLYCAEMIA_CAP_ITEMS`); the cap constants
are signed as they stand (`MINOR_DISCRIMINATOR_CAP = 2`, mild below severity 7) and so is the m1 ordering cost of
`periods_stopped` (age under 40, cost 600). RED core: gastroenteroloji asks the orthostatic item `abd_faint` after age
and sex when the abdominal-pain set is open (`RED_CORE_DEPARTMENT_SLOTS`). noroloji and beyin_cerrahisi: YELLOW
`y_neuro_red_diabetes_glucose` with staff note "Kapiller kan şekeri: şeker hastası, nörolojik acil belirti (düşük
şeker inmeyi taklit edebilir)" (diabetes yes with a sudden weakness or speech red flag yes; the RED rules are
unchanged). The decision model allows seven options in a multi-choice row (was six) for the split.

**8. Staff text (items 19, 32).** The RED handoff shows the onset with the complaint it was given for:
"({complaint} için)", e.g. "(baş dönmesi için)" (`staff_view.ONSET_FOR_TR`). The premise note "(hasta {what}
olmadığını belirtti)" (sim review r10 M2) is signed and on by default (`ONVIZIT_PREMISE_NOTE`).

**9. UI strings (items 18, 34, 35).** "Kaç soru kaldı?" is answered with `chat.remaining` "Yaklaşık {n} soru
kaldı." (English "About {n} questions are left.", Arabic "بقي تقريبًا {n} من الأسئلة.", Russian "Осталось вопросов:
примерно {n}."), or the signed "Birkaç soru kaldı" when few are left. The body-site question strings (`siteAsk`,
four languages) are signed; `ONVIZIT_SITE_ASK` stays a deployment switch, off by default. The research consent
wording and the read-aloud passage step (`research.*`, four languages; `PASSAGE_VERSION` "1") are signed; research
stays off until the ethics approval reference is configured (`ONVIZIT_RESEARCH_ENABLED`,
`ONVIZIT_ETHICS_APPROVAL_REF`), and the legal questions for counsel stay open.

**Translations.** The English, Arabic and Russian translations of every pack revision 15 changed were drafted by an
AI and signed off by Vivax Teknoloji on 2026-12-14 on the instruction of the clinical owner: `i18n/ar/beyin_cerrahisi.yaml`, `i18n/ar/common.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_chest_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/gastroenteroloji.yaml`, `i18n/ar/genel_cerrahi.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/hematoloji.yaml`, `i18n/ar/kadin_dogum.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/noroloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/en/beyin_cerrahisi.yaml`, `i18n/en/common.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_chest_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/endokrinoloji.yaml`, `i18n/en/gastroenteroloji.yaml`, `i18n/en/genel_cerrahi.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/hematoloji.yaml`, `i18n/en/kadin_dogum.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/ru/beyin_cerrahisi.yaml`, `i18n/ru/common.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_chest_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/endokrinoloji.yaml`, `i18n/ru/gastroenteroloji.yaml`, `i18n/ru/genel_cerrahi.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/hematoloji.yaml`, `i18n/ru/kadin_dogum.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`.

**Voice clips.** No clip was generated. The new Turkish texts are listed for the clip build
(`python -m onvizit_inference.clipbuild --dry-run`), to be built by the owner.

## Lexicons, staff codes and UI strings — revision 14

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-13 on the clinical owner's instruction ("full lists +
codes"), in the roles of the pharmacist (the medicine files) and the clinician (the medicine files, the condition
lexicon and the new patient text). No person's name is recorded on anyone's behalf. No pack, question, triage rule,
cap, weight or threshold changed; the pack hashes above are unchanged. No text is generated by a model.

**1. TİTCK licensed medicines (`content/lexicon/medicines_titck_tr.yaml` version 2026-12-11, sha256
`e39b4699d0e77010259e1c432d14d7c3101efcc0593d7ed93a51ecca3c563a2a`), signed by the pharmacist and the clinician.**
Generated by `scripts/gen_titck_medicines.py` (version 1) from the public TİTCK "Ruhsatlı Beşeri Tıbbi Ürünler
Listesi" published 2026-12-11 (the Excel file's URL and sha256
`4defd468a8e35870834cc58cbee6bae46ba0fbbbc6e4970ec68865179b9c94e7` are in the file's header; 22,460 licensed, not
suspended products of 23,304 rows; the raw file is not committed). 1,745 brands extend 212 ingredients of the hand
lexicon (the hand entry stays authoritative: class, aliases and brands unchanged); 3,790 brands name 1,540 TİTCK
ingredients, classed by their ATC code with `class_atc`. Infusions, anaesthetics, muscle relaxants for
anaesthesia, immune sera, vaccines and group V are left out; short names, ordinary Turkish and English words
(word-frequency lists), names of the hand lexicon and first words of several ingredients are left out; 455 frequent
words a TİTCK name would otherwise read are listed in `not_names` ("eczane" is never a medicine). TİTCK names are
matched more strictly than hand names, and a TİTCK name heard a little differently is always asked, never taken.

**2. Medicine lexicon (`content/lexicon/medicines_tr.yaml` v1.1.0, sha256
`9a59aa929a034e8730f9cd02bd7b44b46597691ec33fabd0a30c51c190e52a41`), signed by the pharmacist and the clinician.**
Every ingredient carries its WHO ATC code (`atc`; a group code where the entry is a group: penisilin J01CE,
sülfonamid J01E, kalsiyum A12AA, demir B03A, magnezyum A12CC); `class_atc` maps each class to ATC groups; new
classes `dermatological`, `eye_ear`, `oncology` and `other` for TİTCK ingredients only. No hand name changed.

**3. Medicine checks (`content/lexicon/medicine_checks_tr.yaml` v1.1.0, sha256
`101bab4890870aebf53b744b5812f335b8c4cb4a45f273f755384bd5a9794450`), signed by the pharmacist and the clinician.**
`nsaid_kidney` names chronic kidney disease (`ckd`) beside `kidney`. The medicines offered for a class word ("kalp
ilacı", "şeker ilacı", "tiroit ilacı", "kan sulandırıcı", "mide ilacı", "romatizma ilacı") are the lexicon's
medicines of the classes of that use, the class word's own first, taking turns across the classes, the hand
medicines before the TİTCK ones and each by its number of licensed products; a class word's use is its most
specific one ("kan sulandırıcı" → kan sulandırıcı, no longer kalp).

**4. Condition lexicon (`content/lexicon/conditions_tr.yaml` v1.1.0, sha256
`8fc25bd89fef6511b97e40142e399fb96cdb45584d38f9e63d888fc37080f982`), signed by the clinician.** Every condition
carries its WHO ICD-10 categories (`icd10`, three-character categories or ranges; staff only, never a diagnosis).
New entries (59 conditions, was 50): `heart` "Kalp hastalığı", `valve` "Kalp kapak hastalığı", `ckd` "Böbrek
yetmezliği", `fatty_liver` "Karaciğer yağlanması", `cirrhosis` "Siroz", `rheumatic` "Romatizmal hastalık",
`ankylosing_spondylitis` "Ankilozan spondilit", `lung` "Akciğer hastalığı", `bronchiectasis` "Bronşektazi". The
vague words "kalp", "tiroit", "böbrek", "karaciğer", "romatizma" and "akciğer" read as their own entry with
`specific` conditions (heart: koroner, kalp yetmezliği, ritim bozukluğu, kapak; thyroid: hipotiroidi,
hipertiroidi, guatr; kidney: böbrek yetmezliği, böbrek taşı; liver: yağlanma, siroz, hepatit; rheumatic:
romatoid artrit, kireçlenme, ankilozan spondilit, gut, FMF, lupus; lung: astım, KOAH, bronşektazi, tüberküloz);
a specific condition said in the same answer replaces the vague one. The ICD-10 table (`icd10.py`) maps N18–N19 to
`ckd` and adds I05–I08, I34–I37, J47, K74 and M45.

**5. New patient text (UI string `meds.whichCondition`), signed by the clinician.** Shown for a vague condition
with the specific condition names to tap and "Bilmiyorum" (keeps the vague condition as said):

- Turkish: "Hangisi? Bilmiyorsanız da olur."
- English: "Which one? It's fine if you don't know."
- Arabic: "أيّها؟ لا بأس إن كنتم لا تعرفون." (formal plural, owner decision 157; before: "أيّها؟ لا بأس إن كنت لا تعرف.")
- Russian: "Какое именно? Ничего страшного, если не знаете."

The translations were drafted by an AI and signed off by Vivax Teknoloji on 2026-12-13 on the clinical owner's
instruction.

**6. Staff codes.** The staff summary's list entries carry `atc` (a medicine's ingredient) and `icd10` (a
condition) from the signed files above; the patient's screens, the interpret reply and the signed document never
show them.

**Voice clips.** No clip was generated. The clip build (`python -m onvizit_inference.clipbuild --dry-run`) reads
the packs and `content/phrases`, which revision 14 did not change: no new clip text there. The one new Turkish UI
string ("Hangisi? Bilmiyorsanız da olur.", 31 characters) is a patient-web string outside the clip build.

## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 13

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-13 on the clinical owner's instruction, in the roles of
revision 11: the clinician, the pharmacist (the medicine lexicon line) and Vivax Teknoloji. No person's name is
recorded on anyone's behalf. Every new patient-facing text is in the packs and files below and signed here; no
text is generated by a model.

**1. Headache raised-pressure questions (`ddx_headache` 0.1.2).** New optional T2 items in the `ha_ddx` module,
yes/no: `ha_morning_worse` "Baş ağrınız sabahları ya da uyandığınızda daha mı kötü oluyor?", `ha_vomiting` "Baş
ağrınızla birlikte kustuğunuz oluyor mu?" and `ha_visual` "Baş ağrınızla birlikte bulanık görme, çift görme ya da
görme kaybı oluyor mu?". Precedence: `ha_progressive` and `ha_pattern_change` are asked before every
raised-pressure question (`ha_wakes_from_sleep`, `ha_positional`, `ha_valsalva` and the three new ones), so the
protection can take hold. The protected row `p_ha_raised_pressure` now holds all six. `ha_progressive` is T1 in
noroloji and beyin_cerrahisi (`tier_overrides`), beside the revision-12 raised-pressure items. New YELLOW
`y_ha_new_pattern_raised_pressure`: `ha_pattern_change` is yes and any of `ha_wakes_from_sleep`,
`ha_valsalva`, `ha_morning_worse`, `ha_vomiting`, `ha_visual` is yes or unknown, or `ha_positional` is worse
standing, worse lying down or unknown (conservative: an unknown answer keeps the patient on the YELLOW list). No
RED rule changed. DDx weights (`content/ddx/weights.yaml` v0.1.1, sha256
`352a2e2eb7f8ff1703b04c18dd0d474d1d866e453ecd45af4172d0cb56b6c4f1`, signoff revision 13): `ha_f_morning_worse`
(raised-pressure mass 0.6), `ha_f_vomiting` (raised-pressure mass 0.6, CNS infection 0.3, migraine 0.3),
`ha_f_visual` (raised-pressure mass 0.6, giant-cell arteritis 0.8); no prior, existing weight or can't-miss flag
changed; `ddx.validate_model` passes.

**2. Dermatology (`dermatoloji` 0.1.4, decision table `content/decision/dermatoloji.yaml` v0.1.2, sha256
`c6eb28056afa80b07b5acccca52eb59638ec70d9a9029aa27732aaf1415ed329`).** Likelihoods for `skin_sites`,
`skin_appearance`, `skin_spreading`, `skin_itch`, `skin_new_contact`, `skin_wet_work` and `atopy_history`
(sources in the table, ESCD 2022 hand eczema guideline added). New protected row `p_skin_wet_work_hand`:
`skin_wet_work` is required once `skin_sites` is confirmed to contain the right or the left hand.

**3. RED scripts.** Every `s_red_*` script opens with "Görevliye haber verildi." (the staff are already told
when the RED screen shows). The standard script in every department and in `common` (`s_red_bleeding` too) is
"Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."; `s_red_child`
(`common_cocuk`) ends "Lütfen çocuğunuzun yanından ayrılmayın."; `s_red_self_harm` (`common_genel`) and
`s_red_harm_others` (`psikiyatri`) keep their thanks and support sentences. English "A staff member has been
informed.", Arabic "تم إبلاغ أحد الموظفين.", Russian "Сотруднику уже сообщили." (`RED_SCRIPT_OPENING`). The
RED triage text ("Lütfen hemen görevliye haber verin. …") is unchanged (follow-up).

**4. Medicine lexicon (`content/lexicon/medicines_tr.yaml` v1.0.2, sha256
`1c6c837f1b48dab2d01927d23eba3f7a6cc82632b78750f79cec945e4ade08d7`), signed by the pharmacist.** The spoken or
misspelt forms "glukofen" and "glikofen" are read as the brand Glucophage (metformin) (`brand_aliases`); the
chip shows the brand, never the misspelling. No other medicine changed.

**5. Body-site lexicon (draft, not signed; `content/lexicon/body_sites_tr.yaml` v0.4.0, sha256
`ea2be6b54cd59fd4b577881a60f1bfb0041405289a3e0ed20d91a9fa9f84ffb9`).** "iki elde de" (elde, ellerde, ellerinde)
fills both hands; "parmak arası" fills the hand; "elde etmek" is not a hand.

**6. Orthopaedics (`ortopedi` 0.1.4, decision table `content/decision/ortopedi.yaml` v0.1.3, sha256
`39f87bb170f2c5dad69cb352d607dc625098e8dffa7112c267f4a48f8063fc15`).** New T2 item `joint_swelling` "Ekleminizde
şişlik oluyor mu?" (yes/no), asked before `hot_swollen_joint`; likelihoods in the table (a hot swollen joint
implies a swollen joint).

**7. Staff pre-alert (owner-approved staff wording).** When the story tells a red flag that is an input of a RED
rule and it is not yet confirmed, the staff safety view lists "Doğrulanmamış kırmızı bayrak (hikâyeden): <label>"
(the item's signed Turkish label) once per item, unless the session is already RED or closed. Staff only: the
patient sees nothing new; no triage changes until the patient confirms (P2).

**Translations.** The English, Arabic and Russian translations of every pack revision 13 changed were drafted
by an AI and signed off by Vivax Teknoloji on 2026-12-13 on the instruction of the clinical owner: `i18n/ar/beyin_cerrahisi.yaml`, `i18n/ar/common.yaml`, `i18n/ar/common_cocuk.yaml`, `i18n/ar/common_genel.yaml`, `i18n/ar/dahiliye.yaml`, `i18n/ar/ddx_abdominal_pain.yaml`, `i18n/ar/ddx_chest_pain.yaml`, `i18n/ar/ddx_headache.yaml`, `i18n/ar/dermatoloji.yaml`, `i18n/ar/dis_hekimligi.yaml`, `i18n/ar/endokrinoloji.yaml`, `i18n/ar/enfeksiyon_hastaliklari.yaml`, `i18n/ar/gastroenteroloji.yaml`, `i18n/ar/genel_cerrahi.yaml`, `i18n/ar/gogus_hastaliklari.yaml`, `i18n/ar/goz_hastaliklari.yaml`, `i18n/ar/kadin_dogum.yaml`, `i18n/ar/kalp_damar_cerrahisi.yaml`, `i18n/ar/kardiyoloji.yaml`, `i18n/ar/kulak_burun_bogaz.yaml`, `i18n/ar/noroloji.yaml`, `i18n/ar/ortopedi.yaml`, `i18n/ar/psikiyatri.yaml`, `i18n/ar/tibbi_onkoloji.yaml`, `i18n/ar/uroloji.yaml`, `i18n/en/beyin_cerrahisi.yaml`, `i18n/en/common.yaml`, `i18n/en/common_cocuk.yaml`, `i18n/en/common_genel.yaml`, `i18n/en/dahiliye.yaml`, `i18n/en/ddx_abdominal_pain.yaml`, `i18n/en/ddx_chest_pain.yaml`, `i18n/en/ddx_headache.yaml`, `i18n/en/dermatoloji.yaml`, `i18n/en/dis_hekimligi.yaml`, `i18n/en/endokrinoloji.yaml`, `i18n/en/enfeksiyon_hastaliklari.yaml`, `i18n/en/gastroenteroloji.yaml`, `i18n/en/genel_cerrahi.yaml`, `i18n/en/gogus_hastaliklari.yaml`, `i18n/en/goz_hastaliklari.yaml`, `i18n/en/kadin_dogum.yaml`, `i18n/en/kalp_damar_cerrahisi.yaml`, `i18n/en/kardiyoloji.yaml`, `i18n/en/kulak_burun_bogaz.yaml`, `i18n/en/noroloji.yaml`, `i18n/en/ortopedi.yaml`, `i18n/en/psikiyatri.yaml`, `i18n/en/tibbi_onkoloji.yaml`, `i18n/en/uroloji.yaml`, `i18n/ru/beyin_cerrahisi.yaml`, `i18n/ru/common.yaml`, `i18n/ru/common_cocuk.yaml`, `i18n/ru/common_genel.yaml`, `i18n/ru/dahiliye.yaml`, `i18n/ru/ddx_abdominal_pain.yaml`, `i18n/ru/ddx_chest_pain.yaml`, `i18n/ru/ddx_headache.yaml`, `i18n/ru/dermatoloji.yaml`, `i18n/ru/dis_hekimligi.yaml`, `i18n/ru/endokrinoloji.yaml`, `i18n/ru/enfeksiyon_hastaliklari.yaml`, `i18n/ru/gastroenteroloji.yaml`, `i18n/ru/genel_cerrahi.yaml`, `i18n/ru/gogus_hastaliklari.yaml`, `i18n/ru/goz_hastaliklari.yaml`, `i18n/ru/kadin_dogum.yaml`, `i18n/ru/kalp_damar_cerrahisi.yaml`, `i18n/ru/kardiyoloji.yaml`, `i18n/ru/kulak_burun_bogaz.yaml`, `i18n/ru/noroloji.yaml`, `i18n/ru/ortopedi.yaml`, `i18n/ru/psikiyatri.yaml`, `i18n/ru/tibbi_onkoloji.yaml`, `i18n/ru/uroloji.yaml`.

**Voice clips.** No clip was generated: the new Turkish texts are listed for the clip build
(`python -m onvizit_inference.clipbuild --dry-run`), to be built by the owner.

## Allergen lexicon and allergy recall (2026-12-12)

Recorded by `Vivax Teknoloji` (organisation) on 2026-12-12 on the instruction of the clinical owner, who
decided "Sign as before": the pharmacist signs the allergen lexicon the same way as the medicine and condition
lexicons (revision 7). No person's name is recorded on anyone's behalf. Nothing here changes a pack hash, a
triage rule, a red flag or a number.

**Lexicon (signed by the pharmacist).** `content/lexicon/allergens_tr.yaml`, version `1.0.0`, `status: signed`,
with `signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-12"}`
(no `revision`: no pack revision goes with it). 87 entries in five categories: foods (39), environment (11),
contact and household products (23: laundry and dish detergents, softener, bleach, soap, shampoo,
fragrance, cosmetics, hair dye and henna, nail polish, nickel, latex, rubber, adhesive, plaster, paint and thinner, povidone iodine,
alcohol, sunscreen, insecticide, wool, sulphite, food additives), drug classes (4 read here; 8 aligned with an
ingredient of `medicines_tr.yaml` through `medicine:` and never matched here, so nothing is counted twice) and
other (2: cold, sun). Aliases are regional and colloquial forms ("pamador", "pomidor", "frenk" → Domates;
"badıcan" → Patlıcan; "zerdali" → Kayısı; "pisik" → Kedi tüyü). The loader refuses an alias the medicine
lexicon already reads. Staff-only category labels (Turkish, never patient-facing):
`medicines.CATEGORY_TR` food "besin", environment "çevresel", contact "temas / ev ürünü", drug_class "ilaç",
other "diğer". Tests: `packages/protocols/tests/test_allergens.py`, `services/api/tests/test_allergen_capture.py`.

**Allergy recall chips (patient-facing, signed with their translations).** `onvizit_protocols.allergy_recall`,
shown with `allergy_list` in `dermatoloji`, `gogus_hastaliklari` and `kulak_burun_bogaz` (there is no immunology
pack). A chip only adds its words to the patient's own answer; the patient still sends, edits or clears it
(P2). No clip: the chips are not spoken.

- `RECALL_HINT`: tr "Çoğu kişinin aklına gelmeyenler. Dokunursanız cevabınıza eklenir.", en "Things people
  often forget. Tap one to add it to your answer.", ar "أشياء يغفل عنها كثيرون. اضغطوا على أحدها لإضافته إلى
  إجابتكم.", ru "То, о чём часто забывают. Нажмите, чтобы добавить к ответу."
- `RECALL_WORDS` (same order in every language):
  tr "Çamaşır deterjanı", "Yumuşatıcı", "Parfüm", "Krem ve makyaj", "Saç boyası", "Nikel (takı, kemer tokası)",
  "Lateks eldiven", "Flaster", "Ev tozu", "Polen", "Yer fıstığı", "Penisilin", "Ağrı kesici";
  en "Laundry detergent", "Fabric softener", "Perfume", "Creams and make-up", "Hair dye", "Nickel (jewellery,
  belt buckles)", "Latex gloves", "Sticking plaster", "House dust", "Pollen", "Peanuts", "Penicillin",
  "Painkillers";
  ar "منظّف الغسيل", "منعّم الأقمشة", "العطر", "الكريمات ومستحضرات التجميل", "صبغة الشعر", "النيكل (الحُليّ، إبزيم
  الحزام)", "قفازات اللاتكس", "اللاصق الطبي", "غبار المنزل", "حبوب اللقاح", "الفول السوداني", "البنسلين",
  "المسكّنات";
  ru "Стиральный порошок", "Кондиционер для белья", "Духи", "Кремы и косметика", "Краска для волос", "Никель
  (украшения, пряжка ремня)", "Латексные перчатки", "Пластырь", "Домашняя пыль", "Пыльца", "Арахис",
  "Пенициллин", "Обезболивающие".

The English, Arabic and Russian texts were drafted by an AI and are signed on the owner's instruction, as in
revisions 5, 7, 8, 9 and 10; review by a native speaker is welcome.

**Told allergies (no new text).** An exposure the patient links to a reaction in the story or in any reply
("yeni deterjan kullanınca kaşınıyorum") is a told `allergies` "yes" and a told `allergy_list` in the patient's
own words: pending, checked by the patient like every told fact; it reaches triage only once confirmed (P2).

Changing anything above needs a new sign-off recorded here.
## Allergen lexicon v1.1.0 — draft, sign-off not recorded (2026-12-12; signed in revision 15)

**Owner's request (recorded).** After the live report (the booth asked "Neye alerjiniz var?", the patient typed
"yumos" and the allergy did not reach the staff handoff), the clinical owner asked on 2026-12-12 for softener
brands like Yumoş to be recognised and added to the brief, and widened it to brand and product names of every
category. Recorded by `Vivax Teknoloji` (organisation), roles only.

**What changed (`content/lexicon/allergens_tr.yaml` 1.0.0 → 1.1.0, `status: draft`, no `signoff`).** Brand
and product names as aliases of existing entries, for matching only (the entry still shows its category name
with the patient's word, "Yumuşatıcı (yumos)"; never advice): softener Yumoş, Vernel, Softlan; laundry
detergent Omo, Ariel ("aryel"), Persil, Alo, Bingo, ABC, Tursil; bleach Ace, Domestos ("domestoz"); dish
detergent Fairy ("feyri"), Pril; a new entry `dishwasher_detergent` (Bulaşık makinesi deterjanı: Finish,
"finiş"); soap Protex, Activex, Palmolive, "duru sabun", Hacı Şakir; shampoo Elidor, Pantene, Head &
Shoulders, Blendax; fragrance Rexona, Axe, Rebul, Eyüp Sabri Tuncer; cosmetics Nivea; hair dye Koleston,
Palette, Igora, Majirel; foods: a new entry `hazelnut_cocoa_spread` (Fındıklı kakao kreması (fındık, süt):
Nutella, "nutela"), milk products (yoğurt, ayran, peynir, kefir, tereyağı → Süt), fish (somon, levrek, çipura →
Balık). Spellings that only drop Turkish letters are not listed (matching folds them: "yumos" = "yumoş"). Also
fixed: two names with a comma ("Kozmetik (krem, makyaj)", "Katkı maddesi (koruyucu, renklendirici)") were cut
at the comma by the YAML flow mapping in 1.0.0; they are quoted now and the loader refuses a stray key.

**Sign-off not recorded.** The pharmacist's sign-off of 1.1.0 is not recorded here: the sign-off record states
that the pharmacist signed this version, and the alias list above was written after the owner's request, so no
pharmacist has reviewed it yet. Recording it now would be a signature on someone's behalf
(`content/lexicon/README.md`, "Changing a signed lexicon"). Version 1.1.0 stays `status: draft`; a draft loads and
reads exactly as a signed file (the status changes no matching), so the booth recognises the names now. Revision 15 (2026-12-14, sign-off item 33): the clinical owner approved v1.1.0 as listed above and the
pharmacist's sign-off is recorded (`status: signed`, `signoff: {role: "pharmacist", recorded_by: "Vivax
Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-14", revision: 15}`). The text below is kept as
written on 2026-12-12. Once the
pharmacist has reviewed the list, record it here as before (`signoff: {role: "pharmacist", recorded_by:
"Vivax Teknoloji", on_instruction_of: "clinical owner", at: ...}`, `status: signed`) and update
`packages/protocols/tests/test_allergens.py`.

## Flow change: RED core interview (2026-12-12)

On the owner's explicit instruction (owner role, 2026-12-12), a RED session now asks a short core set
(allergies, regular medicines, chronic conditions, age, sex, pregnancy where applicable; at most 6 answers,
about 2 minutes, stoppable by the patient) after staff are alerted and before the full RED screen. This is a
flow change only: no pack item, wording, triage rule, decision table or pack hash changed, and the signed
values above stay as signed. The core list is kept in code (`onvizit_protocols.red_core`) and selects existing
signed items only, so no signed pack had to be edited. The new booth banner strings (tr/en/ar/ru) and Turkish
staff labels are UI strings and await review. See `docs/contracts/safety-properties.md`, "RED core interview".

## Medicine clarification — revision 11 (2026-12-12)

Pharmacist and clinician sign-off recorded by Vivax Teknoloji on the clinical owner's explicit instruction
(roles only, 2026-12-12). Signed:

- `content/lexicon/medicine_checks_tr.yaml` v1.0.0: indication and prescriber narrowing, usual forms and
  times a day, the staff-only `allergy_groups` (penicillin group, NSAID group, resolved through the allergen
  lexicon's `medicine:` field) and `condition_checks` (NSAID with stomach history, kidney disease, heart
  failure).
- The patient-facing `medClarify` copy in patient-web (tr, with en/ar/ru drafted by an AI and signed on the
  owner's instruction; native review welcome): the option prompts ("Bunu mu kastettiniz?", "Bunlardan biri
  mi?", "Hiçbiri", "Bilmiyorum", "Adını yazayım"), the narrowing questions (indication, prescriber, times a
  day, timing and food, dose, appearance, duration) and their option labels.
- The staff-only Turkish text in `onvizit_protocols.medicine_clarify` ("Tanımlanamayan ilaç: …", "…
  uyuşmuyor — doğrulayınız", "Doktor dikkatine: …", "hasta seçeneklerden seçti").

Rules kept: an unconfirmed medicine never reaches triage or carries a drug class (P2); the "Doktor dikkatine"
lines are staff-only, never shown to the patient, never used in triage and never advice; every step is
recomputed by the server from the taps and replays deterministically (P15). The feature is on by default
(`ONVIZIT_MED_CLARIFY`). Changing anything above needs a new sign-off recorded here.

## Fewer confirmation taps (2026-12-12)

Clinician sign-off recorded by Vivax Teknoloji on the clinical owner's explicit instruction (roles only,
2026-12-12), for `ONVIZIT_LEAN_CONFIRM`, now on by default:

- A medicine or allergy name that the signed lexicon matches exactly and surely is shown already accepted;
  when the patient taps "Tamam, devam" with it on screen it is sent as `confirmed`, and staff read it as
  "hasta onayladı". Uncertain matches, dialect words and chronic conditions keep their own confirm chip.
- An exact medicine name goes straight to "Ne için kullanıyorsunuz?" without a separate "Evet".
- The read-back keeps the full text and the three signed statements on screen; one "Onaylıyorum ve
  imzalıyorum" button replaces "Evet, doğru" and the three checkboxes and makes all three attestations.
  In voice mode the recorded read-back is still required before signing.
- New text (tr; en/ar/ru drafted by an AI and signed on the owner's instruction, native review welcome):
  `readback.leanAttestIntro` "İmzalayarak şunları onaylıyorum:", `readback.leanSign` "Onaylıyorum ve
  imzalıyorum", `readback.leanBody` "Metni dikkatlice okuyun, sonra aşağıda imzalayın."

Told facts still go through the end check (P2); no engine or triage rule changed. Changing anything above
needs a new sign-off recorded here.

## Paediatric parent and child wordings (RB-47, 2026-12-19)

Signed by the clinician (role only) on 2026-12-19 on the clinical owner's instruction (owner decision 86 item 9),
as reviewed in [docs/review/child-wording-rb47-2026-12-19.md](../../docs/review/child-wording-rb47-2026-12-19.md):
the 28 entries of `content/overlays/answerer_wording_tr.yaml` (5 parent wordings, 28 child wordings, 3 child help
texts, 12 child option labels) and the two staff labels "çocuk bildirdi" and "çocuk bildirdi, ebeveyn onayladı".
Turkish only. The overlay is outside the signed packs and changes no pack hash: no rule, red flag, threshold,
option code or order. Record: `signoff: {by: "Vivax Teknoloji", role: "clinician", at: "2026-12-19"}` in the
overlay, and per entry `approved_sha256`, the hash of exactly the words signed; an entry edited later, or whose
signed pack text changed (`source_sha256`), is not used until it is signed again.

## Paediatric child forms and child_colour (C-MED draft 3, 2026-12-29)

Signed by the owner on 2026-12-29 ("Sign as drafted", C-MED draft 3), relayed via C-MED; recorded by C-FLOW, not
signed by C-FLOW or C-MED. Three new answerer-overlay child forms in `content/overlays/answerer_wording_tr.yaml`
(Turkish only): `child_face_swelling` (approved_sha256
`2bc4ba22470ce1dcb276aaa469f73b0e57a058e32aee7b8f2a7bdd0ca7751f9e`), `child_testicular_pain` (approved_sha256
`99979d8152a29677491aa87665e321a6239ac2adc3b49d4b61a3dec06e35f490`) and `child_ingestion` (approved_sha256
`4de0d185abaa905fbe6a14611c1182896f59cca601813c96449adcb03d3754e7`). With them, `child_colour` has no child form and
is always asked of the parent, also when the child answers (`answerer.PARENT_ONLY_ITEMS`, the owner's option (a)).
The overlay is outside the signed packs and changes no pack hash: no rule, red flag, option or pack text changed.

## Handover, «Dikkat» lines and the relative's questions (C-MED draft 4, 2026-12-29)

Signed by the owner on 2026-12-29 ("Sign as drafted", C-MED draft 4), relayed via C-MED; recorded by C-FLOW, not
signed by C-FLOW or C-MED. Turkish only. Its three parts:

1. The relative's feelings-only questions («… söylüyor mu?»): 11 texts in 14 pack entries (`text_proxy_tr`). They
   are pack text: the pack hashes that carry them stay in the *Pending re-signoff* table only because the same
   hashes also carry revisions 44 to 47, which wait for C-MED's medical gate.
2. The handover rule: `self_harm_thoughts` and `harm_to_others` are never asked of a relative
   (`handover.PATIENT_ONLY_ITEMS`); the device goes to the patient, the relative steps away, no relative-facing
   payload shows those items, and an unasked one gives staff a «Dikkat» line. Texts, with the sha256 of exactly the
   words signed:
   - `handover.HANDOVER_TEXT_TR` «Sıradaki soruyu hastanın kendisine sormamız gerekiyor. Lütfen cihazı hastaya verin
     ve mümkünse o yanıtlarken biraz uzaklaşın.» `f4c487ff97aae3a5f76cff3175cc5630ac49ba8019c48c593a3a5db190e76d28`
   - `handover.ACCEPT_TR` «Hasta şimdi yanıtlayacak» `5fd2c718659de166d4908d64c755aff4c0968aa6850679973418912901e4253f`
   - `handover.DECLINE_TR` «Hasta şu anda yanıt veremiyor» `e30b84f29671c335316ce48a5e071e948c794c9cac9b6e063a300f83f560c6ed`
   - `handover.RETURN_TEXT_TR` «Teşekkür ederiz. Lütfen cihazı yakınınıza geri verin.»
     `65cbc5dc22578b26c743a8831c95f9ed2e6bf1b56fa41b517a2c406dbadcdd37`
   - staff line (`proxy_unasked`) «{label}: Yakını yanıtladığı için bu soru hastaya cihazda sorulamadı. Lütfen hastaya
     yüz yüze, yalnızken sorun.» `83c8634b7d909af0d3d5d0de62425af12f95312e5e018812117bac9733432715`
3. A relative's «Bilmiyorum» on a first-tier red flag keeps the visit not-RED, with the staff line (`proxy_unknown`)
   «{label}: Yakını bilmediğini söyledi. Lütfen hastaya yüz yüze sorun.»
   `c1de975b44430d4d5aa884f0b218e00a5f0fbf26b49110612e6d54f639777172`

A changed text is refused by `test_signoff_r50` until it is signed again here.

## A told red flag, then denied (owner decision 148, 2026-12-22)

Signed by the clinician (role only) on 2026-12-22 on the clinical owner's instruction (owner decision 148, site
retest k1/k2b): when the complaint tells a red-flag finding ("kan kustum", "öksürürken kan geliyor") and the
patient then answers "Hayır" to that red-flag question, the visit stays non-red (clinical severity, owner decision
145) and staff read both sides in the staff line `"Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır."`, `{bulgu}` being the
item's signed label: in the staff view, `_onvizit.staff_lines` (its own id `told_denied_<item_id>`) and the doctor's
note, with an audit entry `_onvizit.told_denied` (`kind: told_denied`, the item id). Every yes/no red flag of every
department. The template is outside the signed packs and changes no pack hash: no rule, red flag, threshold or
order. Record: `TOLD_DENIED_SIGNOFF` in `onvizit_protocols.previsit` (`by: "Vivax Teknoloji"`, `role: "clinician"`,
`at: "2026-12-22"`, `decision: "148"`) with `approved_sha256` `63b119b43e50b0ac659d74405edb6217f55cf8937dedeba4e2e1d87be00a0150`, the hash of exactly the
words signed; a changed template is refused by its test until it is signed again here.
## Booth consent, KVKK and research texts by deployment (owner decisions 149 and 154, 2026-12-22)

Signed by the owner (role: owner) on 2026-12-22, owner decision 149, exactly as drafted for PR #322 (issue #271
items 4 and 5): both variants of `legal` in `apps/patient-web/src/i18n/{tr,en,ar,ru}.ts` (`legal.cloud` and
`legal.onprem`: the KVKK box and notice, the three consent hints, the consent names, and the research screen's
"what is kept", consent line and passage hint) and the stage research invitation `stage.researchInvite`. en/ar/ru
are signed on the AI-draft basis (`review: "ai_draft_native_review_pending"`); the Arabic consent, KVKK and research
screens address the patient in the formal plural (decision 146's rule). KVKK requests go to the hospital's patient
rights unit; no ICD-suggestion disclosure is added. Owner decision 154 amends 149 for the on-prem AI hint: it does
not say "Sesli yanıt için bu onay da gerekir", because on the pod speech (the booth's voice, "Dinle", speech to
text) needs no AI consent (`speechAllowed`, `consent.speech_needs_ai`). Record: `signoff: {by: "owner", role:
"owner", at: "2026-12-22", decision: "149"}` on `legal.cloud` and `decision: "149, 154"` on `legal.onprem`. The
consent text version is `kvkk-aydinlatma-v2`. Changing any of these texts needs a new sign-off recorded here;
`tests/unit/legal.test.tsx` checks every shown text against `LEGAL_FACTS`.


## On-prem research consent: reading data named (owner decisions 163 and 170, 2026-12-23)

Signed by role (clinician) on 2026-12-23, owner decision 163 (sign-off list item 7): the first line of the on-prem
research screen's "what is kept" (`legal.onprem.research.details[0]` in `apps/patient-web/src/i18n/tr.ts`) now names
the reading data, so the patient is told plainly that how long they take to read the texts is kept for research:

- before: "Görüşmenizin bir kopyası araştırma için hastanenin sunucusunda saklanır."
- after: "Görüşmenizin bir kopyası ve metinleri okuma süreniz gibi ekran kullanım bilgileriniz araştırma için hastanenin sunucusunda saklanır."

Record: `legal.onprem.research.revision` with `signoff: {role: "clinician", at: "2026-12-23", decision: "163"}` and
`approved_sha256`, the sha256 of exactly the research text shown (`researchText("onprem", tr)`), taken from
`researchTextSha256` in `apps/patient-web/src/lib/consentText.ts`. The booth offers joining only while the text it
shows hashes to `approved_sha256` (`researchApproved`), so the old text or an unsigned edit is refused. en/ar/ru:
signed by the owner as drafted in owner decision 170 (2026-12-23), on the AI-draft basis of decision 144 (Arabic in
the formal plural, Russian with "Вы"; native review pending), and shown from each dictionary's
`legal.onprem.research.details[0]`:

- en: "A copy of your talk and information on how you use the screen, such as how long you take to read the texts, are kept for research on the hospital's server."
- ar: "تُحفظ نسخة من مقابلتكم، ومعلومات عن استخدامكم للشاشة مثل المدة التي تستغرقونها في قراءة النصوص، لأغراض البحث على خادم المستشفى."
- ru: "Для исследования на сервере больницы сохраняются копия Вашей беседы и сведения о том, как Вы пользуетесь экраном, например сколько времени Вы читаете тексты."

Record: `revision.signoff: {role: "clinician", at: "2026-12-23", decision: "170", review:
"ai_draft_native_review_pending"}` with each language's `approved_sha256`. The cloud variant is unchanged.

| Text | sha256 |
|---|---|
| `researchText("onprem", tr)` (revision 163) | `c12dad3342b5618667ec65ea0079356e4c84d5175265b8e1cc7685a4dcca52c3` |
| `researchText("onprem", en)` (decision 170) | `5e343617f8f03b8f20ab686a2c704b8981e36d71348f6e4fc02b39dac0ead346` |
| `researchText("onprem", ar)` (decision 170) | `fa77e3682d8e29bbdb9e8fc02839d6caebf003b6b9d3a1977d634e73a70fe152` |
| `researchText("onprem", ru)` (decision 170) | `6c46b336ebaf2c00114e8928b0334e396231e086bd4d7b0cf3a97f0fe0585b07` |

Replaced (decision 149, now refused): en `dee78d84be5630adb4a66249274c5af2ee2cf1f143387b2261138ce196cc03e0`, ar
`08a4156c564716808762a80496efac09df164e82502b9781a3edd3d41f31dcaf`, ru
`d11454c5d720a34778a2d6fb2c2a992bd1e07552a6a7203ff8918f20b30acc70`.
