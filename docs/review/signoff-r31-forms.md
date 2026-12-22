# Sign-off draft: examination form, round 31 (history fields, pain "Diğer", fall risk, follow-up answers)

**Status: DRAFT, awaiting the owner's recorded signature (clinician role).** The owner approved the rule list in
advance (owner decision 135); the signature is recorded by the owner's coordinator against this exact list, not
here. The form-map changes are in the draft general map
`content/forms-draft/muayene.yaml` (version `muayene-2`, `status: draft`). The booth keeps writing with the
signed `content/forms/muayene.yaml` (`muayene-1`) until the owner signs; a draft map is never loaded
(`FormMapRegistry.load` refuses it). Signing is one change: the draft moves to `content/forms/muayene.yaml`
with `status: signed` and a new entry in `content/forms/README.md`. A test keeps the draft equal to
`muayene-1` plus exactly the rules below (`packages/protocols/tests/test_form_map_r31.py`).

The pack changes of F1 and F3 (asking smoking, alcohol and fall risk of every adult, P1 to P3 below) use only
signed items and signed wording, but they change the pack hashes, and a pack whose hash is not signed is
refused in production. They are **not applied** in this PR: they are listed exactly here, to be built as pack
revision 31 in the change that records the owner's sign-off.

Owner requests (2026-12-22, verbatim):

1. "Alerji, kullanılan ilaç, geçirilmiş ameliyat, sigara ve alkol şu an yalnız öykü metninde geçiyor. Bunlar
   ayrıca form alanı olarak da gelsin. Also these to be asked from all patients."
2. "Ağrı yeri için açıklama yazılıyorsa 'Diğer' (999) seçeneği de seçili gelsin." With the addition: the
   regions the patient taps on the body map (PR #254) fill the pain-site field too.
3. "Düşme riski metinde geçiyor ama form alanı (281008_LS) boş. Bu alan da dolu gelsin."
4. "Ek sorulara verilen yanıtlar öykü metnine de eklensin."

## The owner's example row

The owner's example record (a `muayene-1` row, obstetric visit) shows the gaps: the story says "Düşme riski
olmadığını belirtiyor" while `281008_LS` is `""` and listed in `unfilled_required`; `4231_LM` is `["7"]` with
`4231_LM_D` "Alt karın" and no `999`; the operation, medicine, allergy, smoking and alcohol answers are only
sentences of `9900_TC`. With muayene-2 the same answers give `281008_LS` `2`, `4231_LM` `["7", "999"]` with
"Alt karın", and the five values of `_onvizit.history`, the story unchanged
(`test_the_owners_example_fills_the_fall_risk_the_pain_site_and_the_history_on_muayene_2`, made-up words).

## What exists today (muayene-1)

- The general Muayene Formu has **no field** for allergies, medicines, operations, smoking or alcohol (every
  field of the form is listed in contract section 10.1 and 10.2). These facts are sentences of `9900_TC` only,
  under "Özgeçmiş", "İlaçlar", "Alerjiler" and "Alışkanlıklar".
- A department form imported in the panel fills a structured history text field (its label names "Özgeçmiş",
  "Soygeçmiş", "Alerji", "Kullandığı ilaç", "Sigara", "Alkol", "Alışkanlık") with the story's whole line of
  that heading, and that line then **leaves** the story (rule `section`). No department form is uploaded on the
  server yet, so every row today uses the general map.
- `281008_LS` takes only `1` (Evet); a negative is never written (signed in muayene-1). And the fall-risk
  question `fall_risk` is `doctor_completes` (never asked) in every pack since revision 11, so the field is
  always empty and always in `_onvizit.unfilled_required`.
- `4231_LM_D` holds the patient's words for "Diğer", or the exact site within an option ("Sağ diz" with `10`
  Sağ Bacak) without ticking `999`.
- Follow-up answers are kept in `_onvizit.followups` only.

Who is asked what today (every department pack, from the compiled packs):

| Item | Adult packs (25 departments) | `pediatri` |
| --- | --- | --- |
| `allergies` (+ `allergy_list`) | T0, every patient | T0, the parent answers |
| `current_medicines` (+ `medicine_list`) | T0, every patient | T0, the parent answers |
| `previous_surgery` (+ `surgery_list`) | T1, every patient | T1, the parent answers |
| `smoking` | never asked (`doctor_completes`) but in kardiyoloji, gogus_hastaliklari, kalp_damar_cerrahisi | no item |
| `alcohol_use` | T2: dropped when the time budget runs out | no item |
| `fall_risk` | never asked (`doctor_completes`) | no item |

## The rules (field id → source)

### F1 History topics as values of their own (request 1)

| Where | Value | Source | Rule |
| --- | --- | --- | --- |
| general map, `_onvizit.history.allergies` | text, one line | `allergies`, `allergy_list`, `allergy_more`, `allergy_drug_reaction` | the story's sentences of these items, in the story's order; `""` when none |
| general map, `_onvizit.history.medicines` | text | `current_medicines`, `medicine_list` | same |
| general map, `_onvizit.history.surgeries` | text | `previous_surgery`, `surgery_list` | same |
| general map, `_onvizit.history.smoking` | text | `smoking`, `smoking_years`, `smoking_per_day` | same |
| general map, `_onvizit.history.alcohol` | text | `alcohol_use` | same |
| department form, a text field whose label names "alerji" / "allerji" | text | the allergies items above | rule `facts`: the same sentences, as many whole sentences as the field's length allows |
| department form, label "kullandığı ilaç", "kullanılan ilaç", "ilaç öyküsü", "ilaçlar" | text | the medicines items | rule `facts` |
| department form, label "ameliyat", "operasyon", "cerrahi öykü" | text | the operations items | rule `facts` |
| department form, label "sigara", "tütün" | text | the smoking items | rule `facts` |
| department form, label "alkol" | text | `alcohol_use` | rule `facts` |
| department form, label "Özgeçmiş", "Soygeçmiş", "Alışkanlıklar" | text | the story's line of that heading | rule `section`, unchanged (the line moves) |

- The story `9900_TC` **keeps** every one of these sentences (they are copied, not moved).
- The general form has no field, so the general map writes them under `_onvizit.history` (our keys, which a
  form filler ignores, for the owner's service to place). A department form that has such a field gets it filled
  on import (`fill: always`, rule `facts`), never `fill: never`.
- A department history field that is a choice (for example Var / Yok) stays `fill: never`: its options are not
  in the booth's codes. Raise it if one appears in the export.

Pack revision 31, proposed (signed items and wording only; `content/packs/common.yaml` 0.1.15 → 0.1.16):

- **P1** `smoking` "Sigara içiyor musunuz?" (options "Evet, içiyorum", "Eskiden içerdim", "Hiç içmedim"):
  remove `doctor_completes: true`; asked of every adult in every department (T1). Kardiyoloji,
  gogus_hastaliklari and kalp_damar_cerrahisi already ask it (`tier_overrides`).
- **P2** `alcohol_use` "Alkol kullanıyor musunuz?": `tier: T2` → `tier: T1`, so it is asked of every adult and
  never dropped by the time budget.
- Already asked of every adult and every child's parent: `allergies`, `current_medicines` (T0),
  `previous_surgery` (T1), with their lists.
- Until P1 and P2 are signed, `_onvizit.history.smoking` and a department smoking field fill only in the three
  departments that ask it, or when the patient tells it; alcohol only when the budget reaches it.

Paediatrics has no smoking and no alcohol item. **New wording needed (not shipped; for the owner):**

| Item (pediatri, `common_cocuk`) | The parent answers ("siz") | The child answers ("sen", RB-47 child wording) | Options (parent / child) |
| --- | --- | --- | --- |
| `smoking` | "Çocuğunuz sigara içiyor mu?" | "Sigara içiyor musun?" | "Evet, içiyor" / "Evet, içiyorum"; "Eskiden içerdi" / "Eskiden içerdim"; "Hiç içmedi" / "Hiç içmedim" |
| `alcohol_use` | "Çocuğunuz alkol kullanıyor mu?" | "Alkol kullanıyor musun?" | "Hiç kullanmıyor" / "Hiç kullanmıyorum"; "Ara sıra"; "Haftada birkaç kez"; "Her gün ya da hemen her gün" |

Proposed for paediatrics: asked from age 12 only (T1, `when: age_years >= 12`); under 12 not asked. The owner
decides the age.

### F2 Pain site "Diğer" (999) and the body map (request 2)

| Field | Rule |
| --- | --- |
| `4231_LM` | `999` (Diğer) is ticked **whenever `4231_LM_D` holds words**: the patient's own words for the site, a site with no option of its own ("Boğaz"), or a site named more exactly inside an option ("Sağ diz" with `10` Sağ Bacak, which now gives `["10", "999"]` and "Sağ diz"). A site with its own option and no words (Baş, Bel, …) ticks only its option. |
| `4231_LM` | A tapped body-map region (RB-59, PR #254) is one more answer of `pain_sites`: the option of the region's pain site from the table below; a region with no option ticks `999` with the region's plain name in `4231_LM_D`. Regions and answered sites are merged; the options stay in the form's order. |
| validation | A row whose `4231_LM_D` holds words without `999` is refused (`other_without_option`). |

This applies as soon as #254 merges: `previsit_output.build(regions={"pain_sites": [<tapped region codes>]})`;
without localisation data it changes nothing. A region the table does not list is reported as a gap of the map,
never guessed.

Region → option table (`4231_LM` options are those of the signed general map):

| Region (body map) | Plain name | `4231_LM` option | `4231_LM_D` words |
| --- | --- | --- | --- |
| `bas_sakak_sag` | Sağ şakak | `2` Baş |  |
| `bas_sakak_sol` | Sol şakak | `2` Baş |  |
| `bas_yan_sag` | Başın sağ yanı | `2` Baş |  |
| `bas_yan_sol` | Başın sol yanı | `2` Baş |  |
| `goz_sag` | Sağ göz ve çevresi | `2` Baş |  |
| `goz_sol` | Sol göz ve çevresi | `2` Baş |  |
| `kulak_sag` | Sağ kulak | `999` Diğer | Sağ kulak |
| `kulak_sol` | Sol kulak | `999` Diğer | Sol kulak |
| `yanak_sag` | Sağ yanak | `999` Diğer | Sağ yanak |
| `yanak_sol` | Sol yanak | `999` Diğer | Sol yanak |
| `cene_sag` | Çenenin sağı | `999` Diğer | Çenenin sağı |
| `cene_sol` | Çenenin solu | `999` Diğer | Çenenin solu |
| `boyun_yan_sag` | Boynun sağ yanı | `3` Boyun |  |
| `boyun_yan_sol` | Boynun sol yanı | `3` Boyun |  |
| `gogus_sag` | Göğsün sağı | `5` Göğüs |  |
| `gogus_sol` | Göğsün solu | `5` Göğüs |  |
| `sirt_sag` | Sırtın sağı (kürek kemiği) | `4` Sırt |  |
| `sirt_sol` | Sırtın solu (kürek kemiği) | `4` Sırt |  |
| `bel_sag` | Belin sağı | `6` Bel |  |
| `bel_sol` | Belin solu | `6` Bel |  |
| `yan_sag` | Sağ yan (böğür) | `999` Diğer | Sağ yan (böğür) |
| `yan_sol` | Sol yan (böğür) | `999` Diğer | Sol yan (böğür) |
| `karin_ust_sag` | Sağ üst karın (kaburgaların altı) | `7` Karın |  |
| `karin_ust_sol` | Sol üst karın (kaburgaların altı) | `7` Karın |  |
| `karin_yan_sag` | Karnın sağ yanı | `7` Karın |  |
| `karin_yan_sol` | Karnın sol yanı | `7` Karın |  |
| `karin_alt_sag` | Sağ alt karın | `7` Karın |  |
| `karin_alt_sol` | Sol alt karın | `7` Karın |  |
| `kasik_sag` | Sağ kasık | `999` Diğer | Sağ kasık |
| `kasik_sol` | Sol kasık | `999` Diğer | Sol kasık |
| `omuz_sag` | Sağ omuz | `999` Diğer | Sağ omuz |
| `omuz_sol` | Sol omuz | `999` Diğer | Sol omuz |
| `kol_ust_sag` | Sağ üst kol | `8` Sağ Kol |  |
| `kol_ust_sol` | Sol üst kol | `9` Sol Kol |  |
| `dirsek_sag` | Sağ dirsek | `8` Sağ Kol |  |
| `dirsek_sol` | Sol dirsek | `9` Sol Kol |  |
| `onkol_sag` | Sağ ön kol | `8` Sağ Kol |  |
| `onkol_sol` | Sol ön kol | `9` Sol Kol |  |
| `el_bilegi_sag` | Sağ el bileği | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `el_bilegi_sol` | Sol el bileği | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `el_sag` | Sağ el | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `el_sol` | Sol el | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `el_avuc_sag` | Sağ avuç içi | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `el_avuc_sol` | Sol avuç içi | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `el_ustu_sag` | Sağ elin üstü | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `el_ustu_sol` | Sol elin üstü | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `basparmak_sag` | Sağ başparmak | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `basparmak_sol` | Sol başparmak | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `parmaklar_sag` | Sağ elin parmakları | `8` Sağ Kol + `999` Diğer | Sağ el ya da el bileği |
| `parmaklar_sol` | Sol elin parmakları | `9` Sol Kol + `999` Diğer | Sol el ya da el bileği |
| `kalca_sag` | Sağ kalça | `999` Diğer | Sağ kalça |
| `kalca_sol` | Sol kalça | `999` Diğer | Sol kalça |
| `uyluk_sag` | Sağ uyluk | `10` Sağ Bacak |  |
| `uyluk_sol` | Sol uyluk | `11` Sol Bacak |  |
| `diz_sag` | Sağ diz | `10` Sağ Bacak + `999` Diğer | Sağ diz |
| `diz_sol` | Sol diz | `11` Sol Bacak + `999` Diğer | Sol diz |
| `baldir_sag` | Sağ baldır ve kaval kemiği | `10` Sağ Bacak |  |
| `baldir_sol` | Sol baldır ve kaval kemiği | `11` Sol Bacak |  |
| `ayak_bilegi_sag` | Sağ ayak bileği | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `ayak_bilegi_sol` | Sol ayak bileği | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `ayak_sag` | Sağ ayak | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `ayak_sol` | Sol ayak | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `ayak_ustu_sag` | Sağ ayağın üstü | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `ayak_ustu_sol` | Sol ayağın üstü | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `ayak_parmak_sag` | Sağ ayak parmakları | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `ayak_parmak_sol` | Sol ayak parmakları | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `taban_sag` | Sağ ayak tabanı | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `taban_sol` | Sol ayak tabanı | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `topuk_sag` | Sağ topuk | `10` Sağ Bacak + `999` Diğer | Sağ ayak |
| `topuk_sol` | Sol topuk | `11` Sol Bacak + `999` Diğer | Sol ayak |
| `bas_alin` | Alın | `2` Baş |  |
| `bas_tepe` | Başın tepesi | `2` Baş |  |
| `bas_ense` | Başın arkası | `2` Baş |  |
| `bas_tum` | Bütün baş | `2` Baş |  |
| `burun` | Burun | `999` Diğer | Burun |
| `agiz` | Ağız ve dişler | `999` Diğer | Ağız ve dişler |
| `boyun_on` | Boynun önü | `3` Boyun |  |
| `boyun_arka` | Boynun arkası (ense) | `3` Boyun |  |
| `gogus_orta` | Göğsün ortası | `5` Göğüs |  |
| `sirt_orta` | Sırtın ortası | `4` Sırt |  |
| `bel_orta` | Belin ortası | `6` Bel |  |
| `karin_mide_ustu` | Mide çukuru (göbeğin üstü) | `7` Karın |  |
| `karin_gobek` | Göbeğin çevresi | `7` Karın |  |
| `karin_kasik_ortasi` | Göbeğin altı, kasığın ortası | `7` Karın + `999` Diğer | Alt karın |
| `karin_tum` | Bütün karın | `7` Karın |  |
| `cinsel_bolge` | Cinsel bölge | `999` Diğer | Cinsel bölge |
| `tum_vucut` | Bütün vücut | `12` Tüm Vücut |  |

### F3 Fall risk `281008_LS` (request 3)

| Answer of `fall_risk` ("Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz.") | `281008_LS` |
| --- | --- |
| any of "Yürürken zorlanıyorum", "Görmekte zorlanıyorum", "Baston, yürüteç ya da tekerlekli sandalye kullanıyorum", "Son bir yıl içinde düştüm" | `1` Evet |
| "Hiçbiri" | `2` Hayır (**new**: muayene-1 never wrote a negative) |
| "Bilmiyorum", skipped, not asked, or "Hiçbiri" together with a positive (a contradiction) | `""`, and the field stays in `unfilled_required` |

- Only the item `fall_risk` feeds the field; no other answer or told fact does.
- **P3** (proposed, pack revision 31): remove `doctor_completes: true` from `fall_risk`, so every adult is asked
  it (T1) in its signed wording and options. Without asking it the field can never fill: today the question is
  never asked in any department (revision 11 "shorten the core"), so `281008_LS` stays empty even with
  muayene-2 until P3 is signed.
- Paediatrics has no fall-risk item; the field stays empty there. **New wording needed (not shipped):**
  parent: "Bunlardan çocuğunuz için geçerli olan var mı? Birden fazlasını seçebilirsiniz." with "Yürürken
  zorlanıyor", "Görmekte zorlanıyor", "Baston, yürüteç ya da tekerlekli sandalye kullanıyor", "Son bir yıl
  içinde düştü", "Hiçbiri"; child ("sen"): "Bunlardan senin için geçerli olan var mı? Birden fazlasını
  seçebilirsin." with the adult options ("Yürürken zorlanıyorum", …).
- Department forms (F5 below): the page's own value for "Hayır" is written (the made-up test export has `0`).

### F4 Follow-up answers in the story (request 4)

| Field | Rule |
| --- | --- |
| `9900_TC` | Each answered follow-up question ("ek soru", `_onvizit.followups`) is one sentence `Ek soru: <the question as asked> <the patient's answer>.` under the heading of the first fact it followed from (a medicine follow-up under "İlaçlar"), else under "Eşlik eden belirtiler". On one line, scrubbed as every text of the record (an identity number masked, a dose kept). A follow-up with no answer adds nothing; the same sentence is never added twice. |

**New doctor-facing words (in the draft map, `followups.label`):** "Ek soru". The sentence shape
`<label>: <text>.` is the form builder's signed note shape (the one "Yakınma başlangıcı: …" uses). No
patient-facing words change.

### F5 Department forms on muayene-2: the page's own option values

A general field whose department page lists the same option labels under other values ("Hayır" as `0` where the
general form has `2`) takes the page's values in every rule that names them (options, writable, the answer
table, a dependent field's condition), so what is written is an option the page has. A page whose labels do not
match one to one keeps the general values. Applies to imports made on muayene-2 only.

## Not changed

- Never-fill fields (vital signs, measurements, the examination note, laboratory, plan) stay empty.
- The diagnosis block, the red rules and the obstetric fields are as in muayene-1.
- The patient's read-back story (what the patient approves) does not change; only the doctor's `9900_TC` and the
  form fields do.

## To sign

- [ ] F1 general `_onvizit.history` and the department `facts` fields (with the label words above)
- [ ] P1 `smoking` asked of every adult; P2 `alcohol_use` T1
- [ ] F1 paediatric smoking and alcohol wording, and the age
- [ ] F2 "Diğer" with every description, and the region table
- [ ] F3 `281008_LS` Hayır for "Hiçbiri"; P3 `fall_risk` asked of every adult
- [ ] F3 paediatric fall-risk wording
- [ ] F4 "Ek soru" sentence and its heading rule
- [ ] F5 page option values on import
