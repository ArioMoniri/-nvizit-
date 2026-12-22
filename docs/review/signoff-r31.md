# Sign-off draft: the open sim findings (round 31)

**Status: signed by the clinical owner (clinician role), 2026-12-22, owner decision 134, as revision 31**, all eleven items as recommended: M2 option (a), L1 option (b), R3.2 with the signed line.

These are the findings still open in `docs/handoff/sim-review-r30.md` (c) that need signed patient words or a
rule change. The code-only fixes of the same list (R7, N17, M5, M3) are in the release-gaps PR with their
booth-level tests (`services/api/tests/test_r31_flow.py`, `apps/patient-web/tests/unit/dialogue.test.tsx`).

## Every open finding of sim-review-r30 (c), where it stands

| Finding | Status | Where |
| --- | --- | --- |
| R7 "aşıları tam" unread | **fixed** (code) | `understand._r31`; `test_r31_flow.py::test_r7_*`, `test_r31_reader.py` |
| N17 "biraz halsiz ama oynuyor" unread | **fixed** (code) | `understand._r31`; `test_r31_flow.py::test_n17_*`, `test_r31_reader.py` |
| M5 "Hastanın eklediği: “yok”" in the RED staff text | **fixed** (code) | `staff_view`; `test_r31_flow.py::test_m5_*` |
| M3 two "dönelim" lines after the off-topic redirect | **fixed** (code) | booth `chat/model.ts`; `tests/unit/dialogue.test.tsx` |
| D1 premise loops ("aslında") | **already fixed** | `test_r27_flow.py::test_d1_p13_*`, `test_d1_p30_*`, protocols `test_r25_reader.py`; the r30 P13 repeats are the persona's pattern (r30 (e)) |
| N3 follow answers read for onset only | **already fixed** (severity, operations, denials) | `test_r29_flow.py::test_n12_*`, `test_r30_flow.py` T4, `test_open_follow_prompts.py`; the medicines asked again is N16 |
| R3 child belly red flags, child core closing | **owner draft** | below |
| R9 "Ateşiniz" to a relative | **owner draft** | below |
| N18 no back red flags in FTR | **owner draft** | below |
| M2 "evet merdivende" | **owner draft** (moves a red flag away from RED) | below |
| L1 "çişi normal, su içiyor" | **owner draft** (two-part red flag) | below |
| R6 "yok" to alcohol | **owner draft** (signed aliases) | below |
| R10 "çok şiddetli … kıvranıyorum" | **owner draft** (signed aliases) | below |
| N6 prompt 1 after a story red flag | **owner draft** (signed order) | below |
| D6 sibling and children counts everywhere | **owner draft** (form setting) | below |
| M4 allergy "why" | **owner draft** (new line) | below |
| S11 "2 gecedir her gece" → 7 nights | **won't fix** | the patient corrects the told "1" ("yok 1 değil … her gece"); every night is 7 a week, read right |
| N7 "hakem rezaletti ya, neyse" to 0–10 | **won't fix** | the rules cannot tell chatter from a garbled answer; "not understood" asks again with the buttons, which is safe |
| N8 "biraz şişti" to "şiş, kızarık ve sıcak mı?" | **won't fix** | one part of a three-part question is not the whole answer; after the first unread the patient gets the buttons (the ×3 is the persona) |
| N5 the follow prompts have no Viva clip | **not code** (media pack) | render the two signed prompts as Viva clips in the next media pack |
| N14, N15, N16, M1, M6, M7, M8, M9, S9 | **open** (code, not done in this round) | unchanged since r25–r28; none unsafe (each ends GREEN or YELLOW on the safe side or adds a question) |

How the lines are written:
- the "siz" form to the patient and to a parent ("Çocuğunuz…"); no line here is said to a child;
- an already-signed line is reused word for word where one fits, and marked **signed**;
- a new line is marked **new**; it needs the owner's words and a clip before it ships.

The order is the safety order: R3, R9, N18, M2, L1, then the readers (R6, R10), then the flow (N6, D6, M4).

## R3 (major, coverage): no belly red flags for a child, and no closing question in the child RED core

Seen: P34 (9 years, "karnı sancılanıyor, bir kere kustu") gets only the general child red flags; pediatri has no
abdominal module. P14 and P16: the child RED core ends at the medicines (`red_core_anything_else` is in
`common` only).

**R3.1, the smallest rule change: a `child_belly` module in `pediatri.yaml`,** opened by a told belly ache and
asked before the end check. Pediatri has no belly item today, so the module comes with its opener, recorded from
the story and asked only as its told-check (as revision 30 did for the dahiliye cough):
- `child_belly_pain` (T2), "Çocuğunuzun karnı ağrıyor mu?" (**new**); trigger `t_child_belly`:
  `child_belly_pain = yes` opens `child_belly`.

| Item | Line to the parent | Source |
| --- | --- | --- |
| `child_bilious_vomit` (T0, red flag) | "Çocuğunuz yeşil renkte kustu mu?" | **new** |
| `child_stool_blood` (T0, red flag) | "Çocuğunuzun kakasında kan ya da kapkara renk gördünüz mü?" | **new**, from the signed `blood_vomit_stool` simple line ("… büyük tuvalette kan ya da kapkara bir kaka gördünüz mü?") |
| `child_belly_distension` (T0, red flag) | "Çocuğunuzun karnında belirgin bir şişlik ya da gerginlik var mı?" | **new**, from the signed `abd_distension` ("Karnınızda belirgin bir şişlik ya da gerginlik var mı?") |
| `child_pain_migration` (T1) | "Çocuğunuzun ağrısı önce göbeğinin çevresinde başlayıp sonra sağ alt tarafa mı geçti?" | **new**, from the signed `abd_migration` ("Ağrınız önce göbeğinizin çevresinde başlayıp sonra sağ alt tarafa mı geçti?") |

Rules (the owner picks the level of each):
- proposed RED: `child_bilious_vomit = yes` or `child_belly_distension = yes`, with the signed child RED script
  `s_red_child` (`common_cocuk.yaml`); no new script text;
- proposed YELLOW: `child_stool_blood = yes` or `child_pain_migration = yes`, staff line from the item label;
- `unknown` on any of the three red flags joins `y_child_red_flag_unknown` (its signed staff line
  "Yanıtlanmadı: {yanitlar}").

**R3.2, the child RED core's closing question:** `common_cocuk` takes the signed `red_core_anything_else` with
its signed relative line, unchanged:
- to the parent: "Hasta hakkında eklemek istediğiniz başka bir şey var mı?" (**signed**, `text_proxy_tr`);
- or, if the owner prefers the child named: "Çocuğunuz hakkında eklemek istediğiniz başka bir şey var mı?" (**new**).

Test once signed: P34 asks `child_bilious_vomit`, `child_stool_blood` and `child_belly_distension` before the
end check; P14 and P16 end the core on the closing question.

## R9 (minor, wording): the RED core asks a relative "Ateşiniz var mı, …?"

Seen: P1 (a grandson for his grandfather, the confusion core): `fever_present` is the only core line in the
second person; the other core lines say "Hastanın …".

Proposed: a relative's line on `fever_present` (`text_proxy_tr`, in `common` and every pack that has its own
`fever_present`: dahiliye, enfeksiyon_hastaliklari):
- "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?" (**new**, the signed "Ateşiniz var mı, ya da son
  günlerde ateşlendiniz mi?" in the form of the signed relative lines, e.g. "Hastanın yaşı kaç?").

No rule change.

## N18 (major, coverage): "belim ağrıyor" in FTR gets no back-pain red flags

Seen: P24 (fiziksel_tip_rehabilitasyon): no bladder, bowel or saddle-numbness question. The back module is in
`ortopedi.yaml` only.

Proposed: the signed ortopedi back module in `fiziksel_tip_rehabilitasyon.yaml`, items and wording unchanged
(**signed**):
- `bladder_bowel_change` (red flag): "Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun
  başladı mı?"
- `saddle_anaesthesia` (red flag): "Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma var mı?"
- `leg_weakness`: "Bacaklarınızda güçsüzlük var mı?"
- `leg_numbness`: "Bacaklarınızda ya da ayaklarınızda uyuşma var mı?"

with ortopedi's trigger `t_back_pain` (revision 11: `pain_location = back` or `pain_sites` contains `bel`) and
the same RED and unknown rules as ortopedi. Test: P24 asks both red flags before the end check.

## M2 (minor, reading of a red flag): "evet merdivende" to "Şu anda otururken bile …" reads a checked yes

Seen: P7. "merdivende" contradicts "otururken"; the checked yes over-triages (RED), the safe direction.

Proposed rule (no new words): a "yes" said with a place or activity word that contradicts the question's "at
rest" ("merdivende", "merdiven çıkınca", "yürürken", "yokuşta", "koşunca", "efor yapınca") is not read as yes:
the reader abstains as `episodic`, as "merdivende oluyo, otururken yok" already does, and the question is asked
again with its buttons. A bare "evet" stays yes. It moves a red-flag reading away from RED, so it is the owner's
to choose: (a) as proposed, or (b) keep the checked yes (today).

## L1 (minor, reading of a red flag): "çişi normal, su içiyor" to the child dehydration question is unread

Seen: P34 ×3, then `unknown` and YELLOW `y_child_red_flag_unknown` (safe). The signed question has two parts:
"Çocuğunuz her zamankinden çok daha az çiş yapıyor mu, ya da ağzı çok kuru ve ağlarken gözyaşı gelmiyor mu?".
The reply denies only the first; reading it as "no" would deny the dry mouth and tears unasked.

Proposed (pick one):
- (a) keep it unread (today; YELLOW with the staff line). No change.
- (b) split the item: `child_dehydration` keeps the urine part, a new `child_dry_mouth` (T0, red flag) asks
  "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?" (**new**, the signed second half), both
  read by `y_child_red_flag_unknown`. Then "çişi normal" is a "no" to the first part, checked.

## R6 (minor, reader): "yok" to "Alkol kullanıyor musunuz?" is unread

Seen: P9, P15 ×3. The signed aliases of `hic` have "içmem", "kullanmam" but no bare "yok" / "hayır".

Proposed alias change in `common.yaml` `alcohol_use` (reader synonyms only, never shown or spoken):
- `hic`: add "yok", "hayır", "hiç", "kullanmıyorum", "içmiyorum".

A reply with a quantity or a time ("yok pek", "yok ara sıra") still goes to `ara_sira` by the signed aliases.

## R10 (minor, reader): "çok şiddetli … kıvranıyorum" in the story is not a told verbal severity

Seen: P33. The story does not fill `severity_verbal`; the 0–10 question is asked cold (its first reply does
fill it since round 29).

Proposed alias change in `common.yaml` `severity_verbal` (reader synonyms only):
- `cok`: add "çok şiddetli", "şiddetli", "kıvranıyorum", "çok kötü".

The story's told verbal severity is then checked at the end, as "hafif" is today ("Az").

## N6 (minor, flow): prompt 1 is offered after a told red flag

Seen: P3 (asthma): the staff alert at turn 1, then follow prompt 1, then the red-flag checks. This follows the
signed order and adds one turn before the red flags.

Proposed rule (no new words): once a story red flag has raised the staff alert, follow prompt 1 is not offered;
the red-flag checks come next. Prompt 2 (medicines, illnesses) stays.

## D6 (major, flow): family and social counts in every non-RED session

Seen: `siblings_sisters` ("Kaç kız kardeşiniz var?"), `siblings_brothers` and `children_any` asked in the ankle
sprain, sore throat, knee, dizziness, renal colic and epigastric sessions, before the family history list.

Proposed form setting (no new words): ask the three only in the departments whose examination form has the
fields (the form map, stream K), and never before the complaint's own optional items (order them last among the
T2 items).

## M4 (minor, wording): the allergy "why" uses the medicines reason

Seen: P10. "Neden soruyorsunuz?" to the allergy question gives "Kullandığınız ilaçları bilmek…", because the
allergies sit in the medications section.

Proposed: a `why_tr` on `allergies` (and its relative line):
- "Size zarar verebilecek bir ilacın ya da yiyeceğin verilmemesi için soruyoruz." (**new**);
- or the signed every-patient reason "Bu soruyu herkese soruyoruz, …" if the owner prefers no new line.

## The owner's list (each line to sign or decline)

1. R3.1: pediatri `child_belly` module opened by the told "Çocuğunuzun karnı ağrıyor mu?", four parent lines
   (three new red flags, one T1), RED on green vomit or a swollen belly, YELLOW on blood in the stool or a
   migrating pain.
2. R3.2: the child RED core closes with the signed "Hasta hakkında eklemek istediğiniz başka bir şey var mı?".
3. R9: relative line "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?" on `fever_present`.
4. N18: the signed ortopedi back module and its rules in fiziksel_tip_rehabilitasyon.
5. M2: a yes with a contradicting activity word to "otururken bile" abstains (a) or stays a checked yes (b).
6. L1: keep the dehydration reply unread (a) or split the item with "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?" (b).
7. R6: `alcohol_use` `hic` aliases "yok", "hayır", "hiç", "kullanmıyorum", "içmiyorum".
8. R10: `severity_verbal` `cok` aliases "çok şiddetli", "şiddetli", "kıvranıyorum", "çok kötü".
9. N6: no follow prompt 1 after a story red-flag alert.
10. D6: the sibling and children counts only where the department form has them, last among T2.
11. M4: allergy reason "Size zarar verebilecek bir ilacın ya da yiyeceğin verilmemesi için soruyoruz."
