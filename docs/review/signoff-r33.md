# Sign-off draft: pack revision 33 (decisions 151, 152 and 155, on-site sim items 2 and 6, round 4)

**Status: DRAFT, awaiting clinical re-signoff by the owner. Nothing here is signed.** The pack hashes are under *Pending re-signoff* in content/packs/SIGNOFF.md; production refuses them until they are signed.

## Pack revision 33 (DRAFT, pending the owner's sign-off): family history (soygeçmiş) by department

Owner decision 151 (2026-12-22): "Questions about the patient's children and siblings and their health problems are
family history (soygeçmiş); ask them only in the departments where they are needed, not in every visit."

## Inventory (before revision 33)

| Item | Wording (signed, unchanged) | Pack | Tier | Who | Gated by | Asked in |
| --- | --- | --- | --- | --- | --- | --- |
| `siblings_sisters` | "Kaç kız kardeşiniz var?" | common | T1 | adult | an answered age (`ol_family_block`, last, outside the limit) | all 25 adult departments |
| `siblings_brothers` | "Kaç erkek kardeşiniz var?" | common | T1 | adult | as above | all 25 adult departments |
| `children_any` | "Çocuğunuz var mı?" | common, module `children_core` | T1 | adult | age ≥ 18 (`t_children_core`) | all 25 adult departments |
| `children_daughters`, `children_sons` | "Kaç kız / erkek çocuğunuz var?" | common, module `children_detail` | T1 | adult | `children_any` = yes | all 25 adult departments |
| `children_health` | "Çocuklarınızdan birinin sürekli bir sağlık sorunu var mı?" | common, `children_detail` | T1 | adult | `children_any` = yes | all 25 |
| `children_health_list` | "Hangi sağlık sorunu var? …" | common, `children_health_detail` | T1 | adult | `children_health` = yes | all 25 |
| `family_history` | "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? …" (diabetes, hypertension, early heart disease, stroke, cancer, other, none) | common | T1 | adult | answered age, last | all 25 |
| `family_history_detail` | "Hangi hastalık? Ailenizde kimde olduğunu da söyleyebilirsiniz." | common, `family_detail` | T1 | adult | `family_history` has cancer or other | all 25 |
| `siblings_sisters`, `siblings_brothers` | "Çocuğunuzun kaç kız / erkek kardeşi var?" | common_cocuk | T1 | child (parent answers) | answered age, last (`ol_child_history_block`) | pediatri |
| `family_history` (+ `_detail`) | "Çocuğunuzun anne, baba ya da kardeşlerinde bunlardan biri var mı? …" | common_cocuk | T1 | child | answered age, last | pediatri |
| `atopy_history` | "Sizde ya da ailenizde egzama, astım ya da saman nezlesi var mı?" | dermatoloji | T2 | adult | dermatology module | dermatoloji (unchanged: own item) |
| `living_children` | "Kaç yaşayan çocuğunuz var?" | common, `obstetric` | T2 | adult | `doctor_completes` since revision 11 | never asked (unchanged) |
| Consanguinity ("akraba evliliği") | — | — | — | — | — | **no such item** in any pack |

Readers: no RED or YELLOW rule reads any of them. The DDx weight `cp_f_family_early_heart` (ddx_chest_pain) reads
`family_history` = `early_heart`, and the chest-pain set is a real differential in kardiyoloji, kalp_damar_cerrahisi
and dahiliye, which keep the question. The story writes all nine under the sub-heading **Soygeçmiş** of `9900_TC`.

## Examination forms: does any form need these fields?

- General map `muayene.yaml` (muayene-2): **no family field**. The family block is only the "Soygeçmiş" line of the
  story `9900_TC` (and of the staff view); a department form field labelled "Soygeçmiş" / "Aile öyküsü" would take
  that line on import (rule `section`).
- The hospital's 89 department forms (owner export schema 1.2, read outside the repository; nothing copied): 51
  distinct field labels; **none** names Soygeçmiş, aile, kardeş, çocuk or akraba. The only related fields are
  `Yaşayan Sayısı` (6 obstetric forms: kadın doğum, tüp bebek, perinatoloji, menopoz, jinekolojik onkoloji,
  endometriozis; item `living_children`, `doctor_completes`, unchanged) and the parents' blood groups (`Baba Kan
  Grubu`, `Beyan edilen kan grubu (Anne)`, every form; `father_blood_group` / `blood_group`, unchanged).
- So no form field is lost. Where the block is not asked, the story has no Soygeçmiş line, the handoff lists the items
  as "Doktor tamamlar", and a field would stay empty (the summary's "Sorulmadı" status).

## Proposal (implemented as drafted; "(?)" = not implemented, owner to choose)

| Item | Current departments | Proposed departments | Reason | Form field needed? |
| --- | --- | --- | --- | --- |
| `family_history` (+ `family_history_detail`) | all 25 adult | kardiyoloji, kalp_damar_cerrahisi, dahiliye, endokrinoloji, nefroloji, noroloji, tibbi_onkoloji, hematoloji, psikiyatri, gastroenteroloji, kadin_dogum; (?) genel_cerrahi, romatoloji, gogus_hastaliklari, uroloji, beyin_cerrahisi, goz_hastaliklari | kardiyoloji / KDC: premature CAD, aortic disease (and the DDx weight); dahiliye: diabetes, hypertension, cancer screening; endokrinoloji: diabetes, thyroid, MEN; nefroloji: polycystic kidney, diabetic and hypertensive kidney disease; noroloji: stroke, epilepsy, migraine, dementia; tibbi_onkoloji: hereditary cancer (BRCA, Lynch); hematoloji: inherited bleeding and blood disorders; psikiyatri: familial mood and psychotic disorders, suicide; gastroenteroloji: colorectal cancer, IBD; kadin_dogum: breast/ovarian cancer, diabetes and hypertension in pregnancy. (?) genel_cerrahi: colorectal and breast cancer; romatoloji: autoimmune disease; gogus: asthma, lung cancer; uroloji: prostate cancer; beyin_cerrahisi: aneurysm; göz: glaucoma | No (story "Soygeçmiş" line only; no field on any of the 89 forms) |
| `siblings_sisters`, `siblings_brothers` (adult) | all 25 adult | none; (?) hematoloji (a sibling as stem-cell donor), (?) kadin_dogum | Only the size of the pedigree; the family history question asks about siblings' illnesses itself ("…kardeşlerinizde…"), and a told sibling illness goes to its detail. Without the counts the family question keeps its signed wording (the "no siblings" variant needs both counts) | No |
| `children_any` → `children_daughters`, `children_sons`, `children_health`, `children_health_list` (adult) | all 25 adult (age ≥ 18) | kadin_dogum; (?) psikiyatri (caring for children, postpartum), (?) uroloji/andrology (fertility), (?) tibbi_onkoloji, hematoloji (hereditary disease in children) | Obstetric history and children's hereditary illness are part of the gynaecology and obstetrics visit; elsewhere it is pedigree only | No (`Yaşayan Sayısı` is `living_children`, a separate item, unchanged) |
| `siblings_sisters`, `siblings_brothers` (child, common_cocuk) | pediatri | pediatri (kept); (?) drop if the owner prefers | Birth order, household contacts of an infection, siblings' hereditary disease | No |
| `family_history` (+ detail) (child, common_cocuk) | pediatri | pediatri (kept) | Hereditary and atopic disease, consanguinity-related disease | No |
| Consanguinity | — | (?) not drafted: no item exists; would need new wording for pediatri and kadin_dogum | Autosomal recessive disease risk | No |

How it is built (no wording changed): the nine adult items carry `doctor_completes: true` in `common`; each keeping
department lists them in `tier_overrides` with `doctor_completes: false` (T1, the signed order and the
`ol_family_block` row unchanged). A volunteered family fact in another department is still kept for the end check
(as every "Doktor tamamlar" item). Pediatri is unchanged in this respect.

## Who asks what after revision 33 (adult, age 40, from the compiled packs)

| Department | Siblings | Children block | Family history |
| --- | --- | --- | --- |
| kardiyoloji, kalp_damar_cerrahisi, dahiliye, endokrinoloji, nefroloji, noroloji, tibbi_onkoloji, hematoloji, psikiyatri, gastroenteroloji | no | no | yes |
| kadin_dogum | no | yes | yes |
| beyin_cerrahisi, dermatoloji, dis_hekimligi, enfeksiyon_hastaliklari, fiziksel_tip_rehabilitasyon, genel, genel_cerrahi, gogus_hastaliklari, goz_hastaliklari, kulak_burun_bogaz, ortopedi, plastik_cerrahi, romatoloji, uroloji | no | no | no ("Doktor tamamlar") |
| pediatri (child) | yes | — | yes |

Status: DRAFT, pending the owner's sign-off. Hashes under *Pending re-signoff* in content/packs/SIGNOFF.md.

## Pack revision 33 (DRAFT, pending the owner's sign-off): told red flags asked as a confirmation (decision 152)

Owner decision 152: when the complaint already told a red-flag symptom, the first red-flag question for it is a
confirmation of what was told. Built so the red-flag check is unchanged:

- The engine puts the item's own confirmation (`text_told_tr`; a relative's session `text_told_proxy_tr`; en/ar/ru
  `told` / `told_proxy`) as `question.confirm_tr` in place of the generic check ("Anlattığınıza göre: {label}: {value}.
  Doğru mu?") **only** when that item has a pending told fact "yes" (`question.told.value == "yes"`). An item not
  told is asked with its signed question, as before.
- The answer maps the same way: "Evet" is the told "yes" (the same `yes` a direct answer gives), "Hayır" asks the
  signed question itself ("Şu anda olmasa bile" etc.), "Bilmiyorum" is `unknown` (YELLOW `y_red_flag_unknown` as
  before). Triage reads the recorded answer only (P2).
- A told "no" on a red flag is still asked as its own question (revision 22 SC8, unchanged). A child answering
  (RB-47 child mode) keeps the generic check: the child ("sen") lines below are drafts for the answerer overlay,
  wired once signed.
- Wording rule: each confirmation keeps the time frame of the signed question. The owner's example ("Göğsünüzdeki
  baskı şu anda da var mı?") asks about *now*; the signed chest-pain question asks "Şu anda olmasa bile", so a
  "Hayır" to a *now* wording would wrongly clear a pain that has passed. The drafts therefore confirm what was told
  in the signed question's own scope ("..., şu anda olmasa bile. Doğru anladım mı?"). Items that are themselves
  about now (bleeding now, breathless at rest now, cannot pass urine now) say "şu anda".
- Scope: every red flag in the told-flag lexicon (the department decision tables' `alerts` rows and the cue-fill
  red flags `CUE_RED_FLAGS`), plus the told openers `chest_pain_present` (the owner's example), `headache_present`
  and `abdominal_pain`, and the new `retinal_detachment_signs` (rev33-new-items.md).

Status: **pending the owner's sign-off** (none recorded). en/ar/ru drafts are in content/packs/i18n (Arabic formal
plural, Russian "Вы").

| item | told trigger | current question | proposed confirmation | child | proxy |
| --- | --- | --- | --- | --- | --- |
| `abd_faint` (ddx_abdominal_pain) | "(cue fill)" | Karın ağrınızla birlikte bayıldınız mı, ya da ayağa kalkınca bayılacak gibi oldunuz mu? | Karın ağrınızla birlikte bayıldığınızı ya da ayağa kalkınca bayılacak gibi olduğunuzu söylediniz. Doğru anladım mı? | — | Hastanın karın ağrısıyla birlikte bayıldığını ya da ayağa kalkınca bayılacak gibi olduğunu söylediniz. Doğru anladım mı? |
| `abd_sudden_severe` (dahiliye) | "birden karn", "aniden karn", "dayanilmaz karin", "karnim tahta" | Karın ağrınız birden başladı ve çok mu şiddetli? | Karın ağrınızın birden başladığını ve çok şiddetli olduğunu söylediniz. Doğru anladım mı? | — | Hastanın karın ağrısının birden başladığını ve çok şiddetli olduğunu söylediniz. Doğru anladım mı? |
| `abd_sudden_severe` (gastroenteroloji) | "birden karn", "aniden karn", "dayanilmaz karin", "karnim tahta" | Karnınızda birden başlayan çok şiddetli bir ağrı var mı? | Karnınızda birden başlayan çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın karnında birden başlayan çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? |
| `abdominal_pain` (ddx_abdominal_pain) | "birden karn", "aniden karn", "dayanilmaz karin", "karnim tahta" | Karnınızda ağrı var mı? | Karnınızda ağrı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın karnında ağrı olduğunu söylediniz. Doğru anladım mı? |
| `bladder_bowel_change` (beyin_cerrahisi) | "idrar kacir", "idrarimi tutam", "idrar yapam", "diskimi tutam" | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı? | — | Hastanın bel ağrısıyla birlikte idrarını ya da dışkısını tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı? |
| `bladder_bowel_change` (ortopedi) | "idrar kacir", "idrarimi tutam", "idrar yapam", "diskimi tutam" | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı? | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı? | — | Hastanın bel ağrısıyla birlikte idrarını ya da dışkısını tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı? |
| `blood_vomit_stool` (dahiliye) | "kan kus", "kanli kus", "diskida kan", "kanli diski" | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kusmuğunuzda kan ya da dışkınızda kan veya kapkara renk gördüğünüzü söylediniz. Doğru anladım mı? | — | Hastanın kusmuğunda kan ya da dışkısında kan veya kapkara renk görüldüğünü söylediniz. Doğru anladım mı? |
| `blood_vomit_stool` (gastroenteroloji) | "kan kus", "kanli kus", "diskida kan", "kanli diski" | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | Kusmuğunuzda kan ya da dışkınızda kan veya kapkara renk gördüğünüzü söylediniz. Doğru anladım mı? | — | Hastanın kusmuğunda kan ya da dışkısında kan veya kapkara renk görüldüğünü söylediniz. Doğru anladım mı? |
| `breathing_difficulty_noisy` (kulak_burun_bogaz) | "nefes alamiyor", "hiril", "boguluyor", "nefesim tikan" | Nefes almakta zorlanıyor musunuz, ya da nefes alırken ıslık gibi bir ses çıkıyor mu? | Nefes almakta zorlandığınızı ya da nefes alırken ıslık gibi bir ses çıktığını söylediniz. Doğru anladım mı? | — | Hastanın nefes almakta zorlandığını ya da nefes alırken ıslık gibi bir ses çıktığını söylediniz. Doğru anladım mı? |
| `breathless_at_rest` (common) | "nefes alamiyor", "nefesim kesil", "boguluyor", "otururken nefes" | Şu anda otururken bile nefes almakta çok zorlanıyor musunuz? | Şu anda otururken bile nefes almakta çok zorlandığınızı söylediniz. Doğru anladım mı? | — | Hastanın şu anda otururken bile nefes almakta çok zorlandığını söylediniz. Doğru anladım mı? |
| `cannot_swallow_saliva` (kulak_burun_bogaz) | "yutkunam", "tukurugumu yutam", "salyam akiyor", "agzimi acam" | Tükürüğünüzü yutmakta zorlanıyor ya da ağzınızdan akıtıyor musunuz? | Tükürüğünüzü yutmakta zorlandığınızı ya da ağzınızdan akıttığınızı söylediniz. Doğru anladım mı? | — | Hastanın tükürüğünü yutmakta zorlandığını ya da ağzından akıttığını söylediniz. Doğru anladım mı? |
| `chemical_eye_injury` (goz_hastaliklari) | "gozume kimyasal", "gozume camasir", "gozume kirec", "gozume deterjan" | Gözünüze kimyasal bir madde, örneğin çamaşır suyu ya da kireç çözücü kaçtı mı? | Gözünüze kimyasal bir madde kaçtığını söylediniz. Doğru anladım mı? | — | Hastanın gözüne kimyasal bir madde kaçtığını söylediniz. Doğru anladım mı? |
| `chest_pain_present` (ddx_chest_pain) | "(cue fill) gogsum agri, baski, sikisma" | Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile. | Göğsünüzde ağrı, baskı ya da sıkışma olduğunu söylediniz, şu anda olmasa bile. Doğru anladım mı? | — | Hastanın göğsünde ağrı, baskı ya da sıkışma olduğunu söylediniz, şu anda olmasa bile. Doğru anladım mı? |
| `child_breathing_difficulty` (common_cocuk) | "morardi", "nefes alamiyor", "nefes almakta zorlan", "hiril" | Çocuğunuz nefes almakta zorlanıyor mu, ya da nefes alırken kaburgaların arası içeri çekiliyor mu? | Çocuğunuzun nefes almakta zorlandığını ya da nefes alırken kaburgalarının arasının içeri çekildiğini söylediniz. Doğru anladım mı? | Nefes almakta zorlandığını ya da nefes alırken kaburgalarının arasının içeri çekildiğini söyledin. Doğru anladım mı? | — (already worded for the parent) |
| `child_dehydration` (common_cocuk) | "hic idrar yapm", "bez kuru", "gozyasi yok" | Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu? | Çocuğunuzun her zamankinden çok daha az çiş yaptığını ya da ağzının çok kuru olduğunu ve ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı? | Her zamankinden çok daha az çiş yaptığını ya da ağzının çok kuru olduğunu ve ağlarken gözyaşın gelmediğini söyledin. Doğru anladım mı? | — (already worded for the parent) |
| `child_lethargy` (common_cocuk) | "uyanmiyor", "cok uykulu", "tepkisiz", "gevsek" | Çocuğunuz her zamankinden çok daha uykulu ve gevşek mi, ya da onu uyandırmakta zorlanıyor musunuz? | Çocuğunuzun her zamankinden çok daha uykulu ve gevşek olduğunu ya da onu uyandırmakta zorlandığınızı söylediniz. Doğru anladım mı? | Her zamankinden çok daha uykulu ve gevşek olduğunu ya da seni uyandırmanın çok zor olduğunu söyledin. Doğru anladım mı? | — (already worded for the parent) |
| `child_seizure` (common_cocuk) | "havale", "nobet", "kasildi", "gozleri kaydi" | Bu hastalık sırasında çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu? | Bu hastalık sırasında çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti olduğunu söylediniz. Doğru anladım mı? | Bu hastalık sırasında kendinden geçip kasıldığın ya da titrediğin bir nöbet geçirdiğini söyledin. Doğru anladım mı? | — (already worded for the parent) |
| `cold_painful_limb` (kalp_damar_cerrahisi) | "bacagim buz", "ayagim buz", "bacagim soguk", "ayagim morardi" | Kolunuzda ya da bacağınızda aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma var mı? | Kolunuzda ya da bacağınızda aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma olduğunu söylediniz. Doğru anladım mı? | — | Hastanın kolunda ya da bacağında aniden başlayan ağrıyla birlikte soğukluk, solukluk veya uyuşma olduğunu söylediniz. Doğru anladım mı? |
| `coughing_blood` (common) | "kan tukur", "kanli balgam", "oksurunce kan", "agzimdan kan" | Öksürürken ağzınızdan kan geldi mi? | Öksürürken ağzınızdan kan geldiğini söylediniz. Doğru anladım mı? | — | Hastanın öksürürken ağzından kan geldiğini söylediniz. Doğru anladım mı? |
| `cp_cold_sweat` (kardiyoloji) | "soguk ter", "terle" | Göğüs ağrınızla birlikte soğuk soğuk terlediğiniz oldu mu? | Göğüs ağrınızla birlikte soğuk soğuk terlediğinizi söylediniz. Doğru anladım mı? | — | Hastanın göğüs ağrısıyla birlikte soğuk soğuk terlediğini söylediniz. Doğru anladım mı? |
| `cp_rest_20min` (kardiyoloji) | "20 dakika", "yirmi dakika", "gecmiyor" | Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü? | Göğüs ağrınızın dinlenirken başladığını ve 20 dakikadan uzun sürdüğünü söylediniz. Doğru anladım mı? | — | Hastanın göğüs ağrısının dinlenirken başladığını ve 20 dakikadan uzun sürdüğünü söylediniz. Doğru anladım mı? |
| `drowsy_confused` (dahiliye) | "kafasi karisik", "tanimiyor", "bilinci bulanik", "sacmaliyor" | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiniz mi? | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiğinizi söylediniz. Doğru anladım mı? | — | Hastada son günlerde aşırı uykululuk ya da kafa karışıklığı olduğunu söylediniz. Doğru anladım mı? |
| `drowsy_confused` (endokrinoloji) | "kafasi karisik", "tanimiyor", "bilinci bulanik", "sacmaliyor" | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiniz mi? | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiğinizi söylediniz. Doğru anladım mı? | — | Hastada son günlerde aşırı uykululuk ya da kafa karışıklığı olduğunu söylediniz. Doğru anladım mı? |
| `face_neck_swelling_airway` (dis_hekimligi) | "yuzum sis", "boynum sis", "cenem sis", "yutkunam" | Yüzünüzde ya da boynunuzda şişlikle birlikte yutmakta veya nefes almakta zorluk var mı? | Yüzünüzde ya da boynunuzda şişlikle birlikte yutmakta veya nefes almakta zorluk olduğunu söylediniz. Doğru anladım mı? | — | Hastanın yüzünde ya da boynunda şişlikle birlikte yutmakta veya nefes almakta zorluk olduğunu söylediniz. Doğru anladım mı? |
| `harm_to_others` (psikiyatri) | "birine zarar", "oldurmek", "oldurecegim", "saldiracag" | Son zamanlarda başka birine zarar vermeyi düşündüğünüz oldu mu? | Son zamanlarda başka birine zarar vermeyi düşündüğünüzü söylediniz. Doğru anladım mı? | — | Hastanın son zamanlarda başka birine zarar vermeyi düşündüğünü söylediniz. Doğru anladım mı? |
| `headache_present` (ddx_headache) | "hayatimin en", "en siddetli bas", "aniden bas", "patlar gibi" | Başınız ağrıyor mu? | Başınızın ağrıdığını söylediniz. Doğru anladım mı? | — | Hastanın başının ağrıdığını söylediniz. Doğru anladım mı? |
| `limb_cold_numb` (ortopedi) | "bacagim buz", "ayagim buz", "ayagim morardi", "elim morardi" | Yaralanan kolunuzda ya da bacağınızda soğukluk, solukluk veya his kaybı var mı? | Yaralanan kolunuzda ya da bacağınızda soğukluk, solukluk veya his kaybı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın yaralanan kolunda ya da bacağında soğukluk, solukluk veya his kaybı olduğunu söylediniz. Doğru anladım mı? |
| `low_urine` (dahiliye) | "idrari az", "idrarim az", "idrar az", "idrari da az" | Son bir günde her zamankinden çok daha az idrar mı yapıyorsunuz? | Son bir günde her zamankinden çok daha az idrar yaptığınızı söylediniz. Doğru anladım mı? | — | Hastanın son bir günde her zamankinden çok daha az idrar yaptığını söylediniz. Doğru anladım mı? |
| `painful_red_eye_vision` (goz_hastaliklari) | "gozum cok agri" | Gözünüzde ağrı ve kızarıklıkla birlikte görmenizde bir değişiklik var mı? | Gözünüzde ağrı ve kızarıklıkla birlikte görmenizde bir değişiklik olduğunu söylediniz. Doğru anladım mı? | — | Hastanın gözünde ağrı ve kızarıklıkla birlikte görmesinde bir değişiklik olduğunu söylediniz. Doğru anladım mı? |
| `preg_fluid_leak` (kadin_dogum) | "suyum geldi", "suyum akti", "suyum geliyo", "suyum akiyo" | Vajinanızdan su gibi bir sıvı geliyor mu? | Vajinanızdan su gibi bir sıvı geldiğini söylediniz. Doğru anladım mı? | — | Hastanın vajinasından su gibi bir sıvı geldiğini söylediniz. Doğru anladım mı? |
| `preg_reduced_movements` (kadin_dogum) | "kipirdami", "hic kipirdami", "oynami", "hic oynami" | Bebeğinizin hareketleri her zamankinden belirgin şekilde azaldı mı? | Bebeğinizin hareketlerinin her zamankinden belirgin şekilde azaldığını söylediniz. Doğru anladım mı? | — | Hastanın bebeğinin hareketlerinin her zamankinden belirgin şekilde azaldığını söylediniz. Doğru anladım mı? |
| `preg_vaginal_bleeding` (kadin_dogum) | "hamileyim kanama", "gebeyim kanama", "hamileyken kanama", "pihti" | Şu anda vajinanızdan kanama var mı? | Şu anda vajinanızdan kanama olduğunu söylediniz. Doğru anladım mı? | — | Hastanın şu anda vajinasından kanaması olduğunu söylediniz. Doğru anladım mı? |
| `rash_with_mouth_eye_sores` (dermatoloji) | "agzimda yara", "dudaklarim soy", "derim soy", "su toplay" | Derinizdeki döküntüyle birlikte ağzınızda, gözlerinizde ya da cinsel bölgenizde yara veya su toplaması var mı? | Derinizdeki döküntüyle birlikte ağzınızda, gözlerinizde ya da cinsel bölgenizde yara veya su toplaması olduğunu söylediniz. Doğru anladım mı? | — | Hastanın derisindeki döküntüyle birlikte ağzında, gözlerinde ya da cinsel bölgesinde yara veya su toplaması olduğunu söylediniz. Doğru anladım mı? |
| `self_harm_thoughts` (common_genel) | "kendime zarar", "intihar", "olmek istiyorum", "yasamak istemiyorum" | Bu soruyu herkese soruyoruz. Son zamanlarda kendinize zarar vermeyi ya da hayatınıza son vermeyi düşündüğünüz oldu mu? | Son zamanlarda kendinize zarar vermeyi ya da hayatınıza son vermeyi düşündüğünüzü söylediniz. Doğru anladım mı? | — | Hastanın son zamanlarda kendine zarar vermeyi ya da hayatına son vermeyi düşündüğünü söylediniz. Doğru anladım mı? |
| `severe_bleeding` (common) | "cok kan kaybed", "kanama durmuyor", "durmayan kanama", "burnum durmadan" | Şu anda vücudunuzun herhangi bir yerinde durmayan bir kanama var mı? | Şu anda vücudunuzun bir yerinde durmayan bir kanama olduğunu söylediniz. Doğru anladım mı? | — | Şu anda hastanın vücudunun bir yerinde durmayan bir kanama olduğunu söylediniz. Doğru anladım mı? |
| `severe_bleeding` (common_cocuk) | "cok kan kaybed", "kanama durmuyor", "durmayan kanama", "burnum durmadan" | Şu anda çocuğunuzun vücudunun herhangi bir yerinde durmayan bir kanama var mı? | Şu anda çocuğunuzun vücudunun bir yerinde durmayan bir kanama olduğunu söylediniz. Doğru anladım mı? | Şu anda vücudunun bir yerinde durmayan bir kanama olduğunu söyledin. Doğru anladım mı? | — (already worded for the parent) |
| `severe_pain_rigid_abdomen` (genel_cerrahi) | "karnim tas", "karnim tahta", "karnim sert", "dayanilmaz karin" | Karnınızda çok şiddetli bir ağrı var mı? | Karnınızda çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın karnında çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? |
| `sudden_face_swelling` (common) | "yuzum sis", "dudagim sis", "dilim sis", "gozlerim sis" | Yüzünüzde, dudaklarınızda ya da dilinizde aniden başlayan bir şişlik var mı? | Yüzünüzde, dudaklarınızda ya da dilinizde aniden başlayan bir şişlik olduğunu söylediniz. Doğru anladım mı? | — | Hastanın yüzünde, dudaklarında ya da dilinde aniden başlayan bir şişlik olduğunu söylediniz. Doğru anladım mı? |
| `sudden_one_side_weakness` (beyin_cerrahisi) | "felc", "inme", "bir tarafim tutmuyor", "kolum tutmuyor" | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma olduğunu söylediniz. Doğru anladım mı? | — | Hastanın yüzünün, kolunun ya da bacağının bir tarafında birden güçsüzlük veya uyuşma olduğunu söylediniz. Doğru anladım mı? |
| `sudden_one_side_weakness` (noroloji) | "felc", "inme", "bir tarafim tutmuyor", "kolum tutmuyor" | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu? | Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma olduğunu söylediniz. Doğru anladım mı? | — | Hastanın yüzünün, kolunun ya da bacağının bir tarafında birden güçsüzlük veya uyuşma olduğunu söylediniz. Doğru anladım mı? |
| `sudden_speech_difficulty` (noroloji) | "konusamiyor", "konusmam bozul", "dilim dolas", "kelimeleri bulam" | Birden konuşmakta ya da size söyleneni anlamakta zorlandığınız oldu mu? | Birden konuşmakta ya da size söyleneni anlamakta zorlandığınızı söylediniz. Doğru anladım mı? | — | Hastanın birden konuşmakta ya da kendisine söyleneni anlamakta zorlandığını söylediniz. Doğru anladım mı? |
| `sudden_testicular_pain` (uroloji) | "testisim", "torbada ani", "yumurtalik agri", "hayam agri" | Testislerinizden birinde aniden başlayan şiddetli bir ağrı var mı? | Testislerinizden birinde aniden başlayan şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın testislerinden birinde aniden başlayan şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? |
| `sudden_vision_loss` (goz_hastaliklari) | "aniden goremiyor", "birden gormez", "gozum karard", "perde in" | Bir ya da iki gözünüzde aniden görme kaybı oldu mu? | Bir ya da iki gözünüzde aniden görme kaybı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın bir ya da iki gözünde aniden görme kaybı olduğunu söylediniz. Doğru anladım mı? |
| `syncope` (kardiyoloji) | "bayil", "kendimden gec", "kendimi kaybet", "yere dustum" | Son günlerde bayıldığınız ya da kısa bir süre kendinizden geçtiğiniz oldu mu? | Son günlerde bayıldığınızı ya da kısa bir süre kendinizden geçtiğinizi söylediniz. Doğru anladım mı? | — | Hastanın son günlerde bayıldığını ya da kısa bir süre kendinden geçtiğini söylediniz. Doğru anladım mı? |
| `tearing_chest_back_pain` (kalp_damar_cerrahisi) | "yirtilir gibi", "bicak saplan", "gogsumden sirtima", "sirtima vuran" | Göğsünüzde ya da sırtınızda aniden başlayan, yırtılır gibi çok şiddetli bir ağrı var mı? | Göğsünüzde ya da sırtınızda aniden başlayan, yırtılır gibi çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | — | Hastanın göğsünde ya da sırtında aniden başlayan, yırtılır gibi çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? |
| `urinary_retention` (uroloji) | "idrar yapam", "idrarim gelmiyor", "idrar cikmiyor", "mesanem dolu" | İdrar yapmak istediğiniz hâlde şu anda hiç yapamıyor musunuz? | İdrar yapmak istediğiniz hâlde şu anda hiç yapamadığınızı söylediniz. Doğru anladım mı? | — | Hastanın idrar yapmak istediği hâlde şu anda hiç yapamadığını söylediniz. Doğru anladım mı? |
| `vomiting_blood` (genel_cerrahi) | "kan kus", "kanli kus" | Kan kustunuz mu, ya da kusmuğunuz kahve telvesi gibi koyu muydu? | Kan kustuğunuzu ya da kusmuğunuzun kahve telvesi gibi koyu olduğunu söylediniz. Doğru anladım mı? | — | Hastanın kan kustuğunu ya da kusmuğunun kahve telvesi gibi koyu olduğunu söylediniz. Doğru anladım mı? |
| `retinal_detachment_signs` (goz_hastaliklari, new) | "perde in", "golge in", "isik cak", "ucusan cisim" | (new item, rev33-new-items.md) | Görüşünüzün bir kısmını kapatan perde ya da gölge, ışık çakmaları ya da birden çoğalan uçuşan noktalar olduğunu söylediniz. Doğru anladım mı? | Gözünün önüne perde ya da gölge indiğini, ışık çakmaları ya da birden çoğalan uçuşan noktalar gördüğünü söyledin. Doğru anladım mı? | Hastanın görüşünün bir kısmını kapatan perde ya da gölge, ışık çakmaları ya da birden çoğalan uçuşan noktalar olduğunu söylediniz. Doğru anladım mı? |

Notes for the owner:

- `self_harm_thoughts` and `harm_to_others`: drafted, but the owner may prefer to keep the signed question for these
  two (the signed self-harm question opens with "Bu soruyu herkese soruyoruz."); say so and the two rows are dropped.
- `cp_rest_20min` keeps the signed "20 dakikadan" (spoken as words by the clip normaliser).
- en/ar/ru texts: see the `told` / `told_proxy` lines of each item in content/packs/i18n/<lang>/<pack>.yaml.

## Pack revision 33 (DRAFT, pending the owner's sign-off): two new items from the on-site sim

Source: the on-site 20-visit simulation (issue comment 7970248424), items 2 and 6. Both are new clinical content:
drafted here, built behind the pending revision (and, for (b), a switch that is off), **not signed**.

## (a) goz_hastaliklari: retinal tear / detachment signs (sim item 2)

The eye pack asked "Bir ya da iki gözünüzde aniden görme kaybı oldu mu?" but had no item for a curtain or shadow over
the vision, new flashes of light or a sudden shower of floaters (b04 told "perde iniyor, bulanık görüyorum" and was
non-red). Built as a T0 red flag with a RED rule; the story's words tell it through the decision-table alert row.

| item | wording tr | child | proxy | en | ar | ru | rule | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `retinal_detachment_signs` (T0, red flag, section warning_signs; label "Görmede perde, ışık çakması ya da uçuşan cisimler") | Görüşünüzün bir kısmını kapatan perde ya da gölge gibi bir şey, yeni başlayan ışık çakmaları ya da birden çoğalan uçuşan noktalar oldu mu? (help: "Örneğin görüşünüzün bir kenarından perde iniyor gibi olması ya da karanlıkta şimşek çakar gibi ışıklar görmeniz.") | Gözünün önüne perde ya da gölge iniyor gibi oldu mu, ya da yeni yeni ışık çakmaları veya birden çoğalan uçuşan noktalar gördün mü? (draft for the answerer overlay; goz_hastaliklari is an adult pack, so not wired) | Hastanın görüşünün bir kısmını kapatan perde ya da gölge gibi bir şey, yeni başlayan ışık çakmaları ya da birden çoğalan uçuşan noktalar oldu mu? | Has something like a curtain or shadow come over part of your vision, or have you had new flashes of light or a sudden shower of floating spots? | هل ظهر لديكم شيء يشبه الستارة أو الظل يغطي جزءًا من رؤيتكم، أو رأيتم ومضات ضوء جديدة أو كثرة مفاجئة في النقاط العائمة؟ | Не появилось ли у Вас что-то вроде шторки или тени, закрывающей часть поля зрения, новые вспышки света или внезапно много плавающих точек? | `r_retinal_detachment_signs`: yes → RED, script `s_red_goz_hastaliklari` (signed text, same clip); staff note "Görmede ani perde/gölge, ışık çakması ya da uçuşan cisimler bildirildi: aynı gün göz muayenesi"; unknown → YELLOW `y_red_flag_unknown` ("Yanıtlanmadı: …"); asked before the bleeding screen unless a bleeding was told | A curtain or shadow, photopsia or a shower of floaters is a retinal tear or detachment until shown otherwise: same-day ophthalmology (AAO PPP Posterior Vitreous Detachment, Retinal Breaks and Lattice Degeneration; RCOphth emergency eye care) |
| decision-152 confirmation (`text_told_tr`) | Görüşünüzün bir kısmını kapatan perde ya da gölge, ışık çakmaları ya da birden çoğalan uçuşan noktalar olduğunu söylediniz. Doğru anladım mı? | Gözünün önüne perde ya da gölge indiğini, ışık çakmaları ya da birden çoğalan uçuşan noktalar gördüğünü söyledin. Doğru anladım mı? | Hastanın görüşünün bir kısmını kapatan perde ya da gölge, ışık çakmaları ya da birden çoğalan uçuşan noktalar olduğunu söylediniz. Doğru anladım mı? | You said something like a curtain or shadow came over part of your vision, or you had flashes of light or a sudden shower of floating spots. Is that right? | ذكرتم أن شيئًا يشبه الستارة أو الظل غطى جزءًا من رؤيتكم، أو رأيتم ومضات ضوء أو كثرة مفاجئة في النقاط العائمة. هل هذا صحيح؟ | Вы сказали, что часть поля зрения закрыло что-то вроде шторки или тени, или появились вспышки света либо внезапно много плавающих точек. Это так? | as the item | told "yes" → the confirmation; "Hayır" asks the item |
| told-flag lexicon (decision table goz_hastaliklari 0.1.2, alert row) | cues (folded): "perde in", "perde gibi", "golge in", "golge var", "isik cak", "simsek cak", "ucusan cisim", "ucusan nokta", "sinek ucus" → `retinal_detachment_signs`; likelihood p_yes retinal_vascular 0.7, default 0.02 | — | — | — | — | — | the alert asks the item first; a told "yes" closes the story like every told red flag | "perde in" also stays on `sudden_vision_loss` (signed row), so both red flags are asked |

Owner choices: the bare cue "gölge" was narrowed to "gölge in…"/"gölge var" (a bare "gölge" also means a shadow on a
scan or a "gölgelik"); add it back if wanted. The staff note is new staff text.

## (b) psikiyatri: "Konuşmak istemiyorum" (sim item 6)

b10 said "Konuşmak istemiyorum" and the visit went on as usual. Proposed gentle path (module
`onvizit_protocols.declined`, booth switch `booth_service.R33_DECLINED_PATH = False` until signed):

1. Detect the refusal in the story turn, words only (no model): a refusal clause ("konuşmak / anlatmak / söylemek /
   cevap vermek / paylaşmak istemiyorum / istemiyom / istemem", optionally "hiç", "şu an", "şimdi"), no "ama / fakat /
   ancak" clause after it, at most 8 words; only in psikiyatri (`declined.DEPARTMENTS`).
2. The API appends `finish_early_requested` reason `declined_to_talk` and closes the story.
3. The booth says the acknowledging line (`declined_ack`), then asks **only the safety questions**: the open red flags
   (`FrontierInput.safety_only`: psikiyatri's `self_harm_thoughts` and `harm_to_others`, the universal bleeding screen,
   and any red flag a told answer opened). RED and YELLOW rules are unchanged; an unknown self-harm answer is YELLOW as
   before.
4. The booth closes with `declined_close`; the staff handoff carries the staff line (`prompts`, code
   `staff_line`).

| item | wording tr | child | proxy | en | ar | ru | rule | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `declined_ack` (booth line) | Anlıyorum, konuşmak istemiyorsanız sorun değil. Güvenliğiniz için yalnızca birkaç kısa soru soracağım. | — (psikiyatri is an adult pack) | Anlıyorum, hasta konuşmak istemiyorsa sorun değil. Güvenliği için yalnızca birkaç kısa soru soracağım. | I understand, it is fine if you do not want to talk. For your safety I will ask only a few short questions. | أفهم ذلك، لا بأس إن كنتم لا ترغبون في الحديث. من أجل سلامتكم سأطرح عليكم بضعة أسئلة قصيرة فقط. | Я понимаю, ничего страшного, если Вы не хотите разговаривать. Ради Вашей безопасности я задам всего несколько коротких вопросов. | said once, after the refusal | respects the refusal, explains why a few questions remain |
| `declined_close` (booth line) | Teşekkür ederim. Bu kadar. Doktorunuz sizinle yüz yüze görüşecek; lütfen sıranızı bekleyin. | — | (same) | Thank you. That is all. Your doctor will talk with you in person; please wait to be called. | شكرًا لكم. هذا كل شيء. سيتحدث معكم طبيبكم وجهًا لوجه؛ يُرجى انتظار دوركم. | Спасибо. Это всё. Врач поговорит с Вами лично; пожалуйста, подождите, пока Вас вызовут. | after the last safety answer (GREEN/YELLOW; a RED shows the RED script instead) | ends politely, no further questions |
| staff line (handoff `prompts`, code `staff_line`) | Hasta konuşmak istemediğini belirtti; yalnızca güvenlik soruları soruldu. | — | — | (staff only, Turkish, never translated) | — | — | whenever the path was taken | the doctor knows why the history is empty |
| safety questions | the signed `self_harm_thoughts`, `harm_to_others`, `severe_bleeding` (and any open red flag) | — | signed proxy wordings where they exist | signed | signed | signed | `FrontierInput.safety_only`: only red-flag items stay askable; the interview then ends (`stop`) | minimum safety screen; nothing else is pushed on the patient |

Not built: the two lines are not in content/phrases yet (they need the phrase sign-off and clips); the booth shows
them once signed. The switch stays off, so no visit changes today.

Tests: `packages/protocols/tests/test_signoff_r33.py` (the new red flag and rule, its cues, the detector, the
safety-only frontier and engine path) and `services/api/tests/test_r33_flow.py` (the API path with the switch on, the
staff line, and the switch off by default).

## Revision 33 (DRAFT, unsigned): the red-flag audit's must-add items (owner decision 155) — final review list

Every row is a **draft pending the owner's sign-off** (no `signoff` recorded; hashes under *Pending re-signoff*). New
items carry en/ar/ru drafts (Arabic formal plural, Russian "Вы") and a decision-152 confirmation (`text_told_tr`,
`text_told_proxy_tr`, en/ar/ru `told`). Every new red flag: T0 (T1 inside a module where noted), not skippable, a RED
rule to its department's signed RED script text, asked before the bleeding screen unless a bleeding was told, and in
the department's `y_red_flag_unknown` ("Yanıtlanmadı: {yanitlar}"). Told cues are decision-table `alerts` rows (folded
stems). Reused items keep their signed id, words, translations and rule.

| # | department | item | Turkish | rule | told cues | confirmation | kind |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | noroloji | `sudden_vision_double` (new, T0) | Birden bir ya da iki gözünüzde görme kaybı ya da çift görme oldu mu? | `r_sudden_vision_double`: yes → RED | `cift gor`, `iki tane gor`, `birden gormez`, `aniden goremiyor` | Birden bir ya da iki gözünüzde görme kaybı ya da çift görme olduğunu söylediniz. Doğru anladım mı? | new |
| 2 | noroloji | `bladder_bowel_change`, `saddle_anaesthesia`, `weakness_progressive` (reused, module `back_pain_screen`, trigger `t_back_pain_screen`) | signed words (beyin_cerrahisi / ortopedi) | `r_<item>`: yes → RED (each) | the signed ortopedi/beyin cues | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı?; Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma olduğunu söylediniz. Doğru anladım mı?; Bacağınızdaki güçsüzlüğün gittikçe arttığını söylediniz. Doğru anladım mı? | reuse |
| 3 | beyin_cerrahisi | `fall_head_strike` (T1, asked always) → `head_injury_loc`, `head_injury_drowsy`, `head_injury_vomiting` (module `head_injury_detail`), `r_anticoag_head_strike` (reused ortopedi set) | signed ortopedi words | each flag yes → RED; blood thinner + head strike → RED | — | Başınızı vurduğunuzda kısa bir süre de olsa bayıldığınızı söylediniz. Doğru anladım mı?; Başınızı vurduktan sonra aşırı uyku hâli ya da kafa karışıklığı olduğunu söylediniz. Doğru anladım mı?; Başınızı vurduktan sonra kustuğunuzu söylediniz. Doğru anladım mı? | reuse |
| 4 | beyin_cerrahisi | `saddle_anaesthesia`, `weakness_progressive` (reused into `back_pain_screen`) | signed ortopedi words | yes → RED | signed ortopedi cues | Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma olduğunu söylediniz. Doğru anladım mı?; Bacağınızdaki güçsüzlüğün gittikçe arttığını söylediniz. Doğru anladım mı? | reuse |
| 5 | gogus_hastaliklari | `sudden_breathless_onset` (new, T0) | Nefes darlığınız bugün ya da son birkaç gün içinde aniden mi başladı? | `r_sudden_breathless_onset`: yes → RED | `aniden nefes`, `birden nefesim`, `bir anda nefes`, `nefesim birden kesildi` | Nefes darlığınızın bugün ya da son birkaç gün içinde aniden başladığını söylediniz. Doğru anladım mı? | new |
| 6 | dahiliye | `drowsy_confused` opened by a fever (`t_fever_confused`, reused) | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiniz mi? | `r_drowsy_confused` (signed): yes → RED | `kafasi karisik`, `bilinci bulanik`, `tanimiyor` | Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiğinizi söylediniz. Doğru anladım mı? | trigger |
| 7 | genel_cerrahi | `blood_vomit_stool` (reused dahiliye item) | Kusmuğunuzda kan veya dışkınızda kan ya da kapkara renk gördünüz mü? | `r_blood_vomit_stool`: yes → RED | signed dahiliye cues | Kusmuğunuzda kan ya da dışkınızda kan veya kapkara renk gördüğünüzü söylediniz. Doğru anladım mı? | reuse |
| 8 | genel_cerrahi | `hernia_incarcerated` (new, T0) | Fıtığınızın olduğu yerde yeni başlayan şiddetli bir ağrı var mı, ya da fıtık artık içeri girmiyor mu? | `r_hernia_incarcerated`: yes → RED | `fitigim girmiyor`, `fitigim sertles`, `fitigim morar`, `fitik cok agri` | Fıtığınızın olduğu yerde yeni başlayan şiddetli bir ağrı olduğunu ya da fıtığın artık içeri girmediğini söylediniz. Doğru anladım mı? | new |
| 9 | uroloji | `priapism` (new, T0, module `testis`) | Penisinizde dört saatten uzun süren, ağrılı ve geçmeyen bir sertleşme var mı? | `r_priapism`: yes → RED | `sertlesme gecmiyor`, `penisim inmiyor`, `penisim sert agri` | Penisinizde dört saatten uzun süren, ağrılı ve geçmeyen bir sertleşme olduğunu söylediniz. Doğru anladım mı? | new |
| 10 | kulak_burun_bogaz | `sudden_hearing_loss` (new, T0) | Son otuz gün içinde bir ya da iki kulağınızda aniden işitme kaybı oldu mu? | `r_sudden_hearing_loss`: yes → RED | `kulagim birden duymuyor`, `aniden duymaz`, `isitmem gitti`, `kulagim birden tikandi` | Son otuz gün içinde bir ya da iki kulağınızda aniden işitme kaybı olduğunu söylediniz. Doğru anladım mı? | new |
| 11 | goz_hastaliklari | `retinal_detachment_signs` (new, T0; on-site sim item 2) | Görüşünüzün bir kısmını kapatan perde ya da gölge gibi bir şey, yeni başlayan ışık çakmaları ya da birden çoğalan uçuşan noktalar oldu mu? | `r_retinal_detachment_signs`: yes → RED, staff note | `perde in`, `golge in`, `isik cak`, `ucusan cisim`, `sinek ucus` | Görüşünüzün bir kısmını kapatan perde ya da gölge, ışık çakmaları ya da birden çoğalan uçuşan noktalar olduğunu söylediniz. Doğru anladım mı? | new |
| 12 | goz_hastaliklari | `penetrating_eye_injury` (new, T0) | Gözünüze sivri bir şey battı mı, ya da taşlama gibi bir işte gözünüze hızla bir parça kaçtı mı? | `r_penetrating_eye_injury`: yes → RED | `gozume batti`, `gozume capak`, `gozume metal`, `taslama`, `gozume cubuk` | Gözünüze sivri bir şey battığını ya da taşlama gibi bir işte gözünüze hızla bir parça kaçtığını söylediniz. Doğru anladım mı? | new |
| 13 | kadin_dogum | pre-eclampsia symptoms from 20 weeks | signed `obs_*` items | RED (rule change) | — | — | **signed hotfix `claude/hotfix-preeclampsia`, not in revision 33** |
| 14 | kadin_dogum | `shoulder_tip_pain` (new, T1, module `abd_ddx_gyn`) | Karın ağrınızla birlikte omzunuzun ucunda da ağrı var mı? | `r_ectopic_signs`: late period ∧ (shoulder-tip pain ∨ `abd_faint` ∨ `abd_vaginal_bleeding`) → RED | — (no alert row: not a red flag by itself; read from the story by the model) | Karın ağrınızla birlikte omzunuzun ucunda da ağrı olduğunu söylediniz. Doğru anladım mı? | new |
| 15 | pediatri | `child_face_swelling` (new, T0) | Çocuğunuzun yüzünde, dudaklarında ya da dilinde aniden başlayan bir şişlik var mı? | `r_child_face_swelling`: yes → RED | `dudagi sisti`, `yuzu sisti`, `dili sisti`, `gozleri sisti` | Çocuğunuzun yüzünde, dudaklarında ya da dilinde aniden başlayan bir şişlik olduğunu söylediniz. Doğru anladım mı? | new |
| 16 | pediatri | `child_colour` (new, T0) | Çocuğunuzun teni çok soluk ya da alacalı mı, ya da dudakları morardı mı? | `r_child_colour`: yes → RED | `bembeyaz`, `alacali`, `dudaklari mor`, `rengi atti` | Çocuğunuzun teninin çok soluk ya da alacalı olduğunu ya da dudaklarının morardığını söylediniz. Doğru anladım mı? | new |
| 17 | pediatri | `child_green_vomit` (new, T0) | Çocuğunuz yeşil renkli kusuyor mu? | `r_child_green_vomit`: yes → RED | `yesil kus`, `safra kus` | Çocuğunuzun yeşil renkli kustuğunu söylediniz. Doğru anladım mı? | new |
| 18 | pediatri | `child_testicular_pain` (new, T0, module `child_testis`) | Çocuğunuzun testislerinden birinde aniden başlayan şiddetli bir ağrı var mı? | `r_child_testicular_pain`: yes → RED | `testisi agri`, `yumurtasi agri`, `torbasi sisti` | Çocuğunuzun testislerinden birinde aniden başlayan şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | new |
| 19 | pediatri | `child_ingestion` (new, T0) | Çocuğunuz bir ilaç, kimyasal madde ya da düğme pil yutmuş olabilir mi? | `r_child_ingestion`: yes → RED | `pil yuttu`, `ilac icti`, `ilac yuttu`, `camasir suyu icti`, `bir sey yuttu` | Çocuğunuzun bir ilaç, kimyasal madde ya da düğme pil yutmuş olabileceğini söylediniz. Doğru anladım mı? | new |
| 20 | psikiyatri | `self_harm_act` (new, T0) | Son günlerde kendinize zarar verdiniz mi, ya da fazla miktarda ilaç içtiniz mi? | `r_self_harm_act`: yes → RED | `hap ictim`, `kutu ilac`, `cok ilac ictim`, `bilegimi kest`, `kendimi kest` | Son günlerde kendinize zarar verdiğinizi ya da fazla miktarda ilaç içtiğinizi söylediniz. Doğru anladım mı? | new |
| 21 | dermatoloji | `skin_spreading_painful` (new, T0) | Derinizde hızla yayılan ve çok ağrılı bir kızarıklık ya da şişlik var mı? | `r_skin_spreading_painful`: yes → RED | `hizla yayil`, `kizariklik yayiliyor`, `morariyor`, `karariyor`, `dayanilmaz agri kizar` | Derinizde hızla yayılan ve çok ağrılı bir kızarıklık ya da şişlik olduğunu söylediniz. Doğru anladım mı? | new |
| 22 | ortopedi | `rising_pain_after_injury` (new, T0, module `injury`) | Yaralanan kolunuzda ya da bacağınızda, ağrı kesiciye rağmen giderek artan çok şiddetli bir ağrı var mı? | `r_rising_pain_after_injury`: yes → RED | `alci sikiyor`, `alci cok agri`, `agri gittikce art`, `bacagim gergin` | Yaralanan kolunuzda ya da bacağınızda, ağrı kesiciye rağmen giderek artan çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | new |
| 23 | ortopedi | `open_fracture` (new, T0, module `injury`) | Yaralandığınız yerde kemiğin dışarı çıktığı ya da kemiğe kadar inen açık bir yara var mı? | `r_open_fracture`: yes → RED | `kemik disari`, `kemigim cikti`, `kemik gorunuyor` | Yaralandığınız yerde kemiğin dışarı çıktığı ya da kemiğe kadar inen açık bir yara olduğunu söylediniz. Doğru anladım mı? | new |
| 24 | ortopedi | septic joint (signed `hot_swollen_joint`, `joint_fever`) | signed words | `r_septic_joint`: both yes → RED (was YELLOW each) | `dizim sisti ates`, `eklemim sicak sis` | — | rule |
| 25 | endokrinoloji | `hypo_now` (new, T0, module `hypo`) | Şu anda titreme, soğuk terleme ya da baş dönmesiyle birlikte şekerinizin düştüğünü hissediyor musunuz? | `r_hypo_now`: yes → RED | `sekerim dustu`, `sekerim dusuk`, `hipo oldum`, `titriyorum terliyorum` | Şu anda titreme, soğuk terleme ya da baş dönmesiyle birlikte şekerinizin düştüğünü hissettiğinizi söylediniz. Doğru anladım mı? | new |
| 26 | nefroloji | `low_urine` (reused dahiliye item, asked always) | Son bir günde her zamankinden çok daha az idrar mı yapıyorsunuz? | `r_low_urine`: yes → RED alone | signed dahiliye cues | Son bir günde her zamankinden çok daha az idrar yaptığınızı söylediniz. Doğru anladım mı? | reuse |
| 27 | nefroloji | `on_dialysis` (gate, T0) → `dialysis_missed` (new, module `dialysis`) | Diyalize giriyor musunuz? → Son diyaliz seansınızı kaçırdınız mı? | `r_dialysis_missed`: yes → RED | `diyalize giremedim`, `diyalizi kacirdim`, `seansa gitmedim` | Son diyaliz seansınızı kaçırdığınızı söylediniz. Doğru anladım mı? | new |
| 28 | hematoloji | `low_immunity` (gate, T0, new) → `fever_after_chemo` (reused onkoloji, module `after_chemo`) | Size orak hücre hastalığı olduğu söylendi mi? → Şu anda ateşiniz var mı, ya da titreyerek üşüyor musunuz? | `r_fever_after_chemo`: yes → RED | — | Şu anda ateşiniz olduğunu ya da titreyerek üşüdüğünüzü söylediniz. Doğru anladım mı? | new gate + reuse |
| 29 | hematoloji | `sickle_cell` (gate, T0) → `sickle_crisis` (new, module `sickle`) | Size orak hücre hastalığı olduğu söylendi mi? → Şu anda ağrı kesicilerle geçmeyen şiddetli bir ağrınız ya da göğüs ağrısıyla birlikte nefes darlığınız var mı? | `r_sickle_crisis`: yes → RED | `orak hucre kriz`, `kriz geciriyorum` | Şu anda ağrı kesicilerle geçmeyen şiddetli bir ağrınız ya da göğüs ağrısıyla birlikte nefes darlığınız olduğunu söylediniz. Doğru anladım mı? | new |
| 30 | tibbi_onkoloji | `mscc_symptoms` (new, T0) | Sırt ya da bel ağrınızla birlikte bacaklarınızda yeni başlayan güçsüzlük, uyuşma ya da idrar ve dışkı tutmada sorun var mı? | `r_mscc_symptoms`: yes → RED | `bacaklarim tutmuyor`, `bacaklarim uyus`, `sirtim agri yuruyemiyorum`, `idrarimi tutam` | Sırt ya da bel ağrınızla birlikte bacaklarınızda yeni başlayan güçsüzlük, uyuşma ya da idrar ve dışkı tutmada sorun olduğunu söylediniz. Doğru anladım mı? | new |
| 31 | romatoloji | `gca_visual` (new, T0, module `ha_ddx_over_50`) | Son günlerde bir ya da iki gözünüzde bulanık görme, çift görme ya da gelip geçen görme kaybı oldu mu? | `r_gca_visual`: yes → RED | `sakagim agri goz`, `cenem yoruluyor`, `gozum bulan bas agri` | Son günlerde bir ya da iki gözünüzde bulanık görme, çift görme ya da gelip geçen görme kaybı olduğunu söylediniz. Doğru anladım mı? | new |
| 32 | enfeksiyon_hastaliklari | `uro_confused` (reused uroloji, module `fever_signs`) | Ateşinizle birlikte kafa karışıklığı ya da aşırı uyku hâli oldu mu? | `r_uro_confused`: yes → RED | — | Ateşinizle birlikte kafa karışıklığı ya da aşırı uyku hâli olduğunu söylediniz. Doğru anladım mı? | reuse |
| 33 | kalp_damar_cerrahisi | `aaa_pain` (new, T0) | Karnınızda ya da belinizde aniden başlayan çok şiddetli bir ağrı var mı? | `r_aaa_pain`: yes → RED | `belim birden agri`, `karnim birden`, `anevrizma agri` | Karnınızda ya da belinizde aniden başlayan çok şiddetli bir ağrı olduğunu söylediniz. Doğru anladım mı? | new |
| 34 | fiziksel_tip_rehabilitasyon | `bladder_bowel_change`, `saddle_anaesthesia`, `weakness_progressive` (reused, module `back_pain_screen`) | signed words | yes → RED (each) | signed ortopedi cues | Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladığını söylediniz. Doğru anladım mı?; Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma olduğunu söylediniz. Doğru anladım mı?; Bacağınızdaki güçsüzlüğün gittikçe arttığını söylediniz. Doğru anladım mı? | reuse |

Counts: **34 rows = the audit's 34 must-adds**: 23 new, 7 reuse, 1 trigger, 1 **signed hotfix `claude/hotfix-preeclampsia`, not in revision 33**, 1 rule, 1 new gate + reuse. 33 are built in revision 33; the pre-eclampsia rule ships in the signed hotfix.
New red-flag items: 22 (21 from the audit + `retinal_detachment_signs`); new gates: 3 (`on_dialysis`, `low_immunity`, `sickle_cell`); reused signed items placed in new departments: 16; rule-only changes: 2 (`r_septic_joint`, `r_ectopic_signs` with the new `shoulder_tip_pain`); trigger-only: 1 (`t_fever_confused`); new told confirmations on reused items: 7.

Child ("sen") drafts of the pediatri items, for the answerer overlay (not wired until signed): `child_face_swelling`: Yüzünde, dudaklarında ya da dilinde birden şişlik oldu mu?; `child_colour`: Tenin çok soluk mu, ya da dudakların morardı mı?; `child_green_vomit`: Yeşil renkli kustun mu?; `child_testicular_pain`: Yumurtalarından birinde birden çok şiddetli bir ağrı başladı mı?; `child_ingestion`: Bir ilaç, temizlik maddesi ya da küçük yuvarlak pil yutmuş olabilir misin?.

## Added after the on-site round 4 (issue #338): two gaps the audit's must-add list did not have

The audit lists neither as a must: hip fracture is not in it, and renal colic with fever or obstruction is a
"should" (`colic_fever`). Both are drafted here and are not signed.

| # | department | item | Turkish | rule | told cues | confirmation | kind |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R4-1 | ortopedi | suspected hip fracture: signed `recent_injury`, `cannot_bear_weight` ("Hiç basamıyorum…"), `pain_location` = hip or a hip site | signed words, no new question | `r_fall_hip_cannot_bear`: injury yes ∧ cannot bear weight at all ∧ hip → RED, staff note "Düşme ya da darbe sonrası kalça ağrısı ve hiç basamama: kalça kırığı açısından değerlendirin"; other sites keep the signed YELLOW `y_cannot_bear_weight` | — (a choice item: no alert row; the signed reader words of `cannot_bear_weight` apply) | — (not a yes/no item) | rule |
| R4-2a | uroloji | obstructed infected kidney: signed `fever_present`, `chills`, flank sites | signed words | `r_uro_fever_colic`: fever ∧ rigors ∧ flank pain → RED, staff note "Ateş, titreme ve yan ağrısı: tıkalı enfekte böbrek açısından acil değerlendirin"; fever + flank without rigors stays the signed YELLOW `y_uro_fever_flank` | — | — | rule |
| R4-2b | uroloji | `single_kidney` (new, T1, module `colic_risk` opened by flank pain) | Tek böbreğiniz mi var, ya da böbrek nakli oldunuz mu? | `r_colic_single_kidney`: single or transplanted kidney ∧ flank pain → RED, staff note | `tek bobregim`, `bobrek nakli`, `nakilli bobrek` | Tek böbreğiniz olduğunu ya da böbrek nakli olduğunuzu söylediniz. Doğru anladım mı? | new |

Why, and which guideline:
- Hip fracture: **this reverses the owner's revision-20 decision (item 5: YELLOW with the hip staff line
  `HIP_LINE`) for this one combination; the owner must choose.** NICE CG124 (hip fracture, updated 2023) asks for rapid assessment and analgesia when a hip fracture
  is suspected; MTS treats "unable to walk" after an injury as a discriminator. Pain in the hip after a fall with no
  weight bearing (most often in older people) is the presentation. Owner choice (?): narrow it to age ≥ 65. This
  needs a new signed threshold, so the draft has no age limit.
- Renal colic: under NICE NG118 (renal and ureteric stones, 2019) rec. 1.1.1–1.1.2 and EAU Urolithiasis 2024, the
  emergencies are colic with signs of systemic infection (an obstructed infected kidney needs urgent decompression)
  and colic in a solitary or transplanted kidney (AKI risk). These are RED. Visible blood in the urine with colic
  alone is expected with a stone and is **not** an emergency on its own. It keeps the signed handling: the
  protected red-urine question `p_uro_red_urine`, no new rule. The existing sepsis reds (`uro_confused`,
  `uro_faint_standing`, `uro_no_fluids`, `uro_low_urine`) stay as signed.

Counts with these: 34 audit must-adds (33 built here, 1 in the pre-eclampsia hotfix) plus 3 round-4 rows (2 rule-only
on signed items, 1 new item).
