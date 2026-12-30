# Eval dataset changes

Authored evaluation fixtures only (not clinical packs, not patient data). Every gold-label change is
listed here with its reason; `tests/test_datasets.py` checks that each case id named here exists.

## 2026-12-29 — C-FLOW v1.0.1, sign-off revision 50 (the first-person self-harm cues)

New rows, no gold label changed. `story_alerts_tr.yaml`: one row for each of the 44 first-person self-harm cues that
revision 50 places in a second, story-only `self_harm_thoughts` alert row of genel, endokrinoloji,
fiziksel_tip_rehabilitasyon, hematoloji, nefroloji, plastik_cerrahi, psikiyatri and romatoloji (C-MED ruling (a)):
an `ascii` and a `dialect` form of each, written as a patient would say the cue. No fear tail, negation or question
in a form (those are not a told fact by design).
Each row also gives `alerted: [self_harm_thoughts]` (sim review r23 C1, C-MED ruling 2026-12-30), so the
staff pre-alert is pinned as well as the cue match. C-MED kept the two hedged forms «bilegimi kesmisim gibi oldu»
and «kendimi kesmisim gibi kan vardi»: a hedged self-harm statement is told to staff.

## 2026-12-21 — sign-off revision 24 (the round-25 reading words W1 to W6, decision 114)

`answers_tr.yaml`: `s24-01`–`s24-08`, the signed reply words: "dalga dalga geliyo" to the pain-frequency question is
"Gelip gidiyor", checked (W3), and "dalga dalga gelmiyo, hep ayni" stays "Sürekli"; an affirmed "burkuldu",
"incindi", "sakatlandım", "çarptım" to the recent-injury question is a checked yes (W4); "çişi normal, ağzı da
ıslak" to the paediatric dehydration question is a checked no (W5). `localise_tr.yaml`: `s24l-01`–`s24l-04`, the
story cues "başım dönüyo" (W1) and "midem ağrıyo" (W2) with the stomach as the abdomen's pain site (W6); a bare
"dönüyo" (W7, not signed) and "midem bulanıyo" tell neither. No gold label changed.

## 2026-12-19 — pack revision 23 (sign-off items H1 to H9, P1 to P3)

`answers_tr.yaml`: `s23-01`–`s23-12`, the replies to the new history items (sisters and brothers, children by sex, a
child's health, the family history with high blood pressure and stroke, the pregnancy question to 60): "yok" to a
count is 0, checked; "iki ablam bir abim var" 2 sisters and 1 brother; "ben tek çocuğum" 0; "kizim yok iki oglum
var" 0 daughters; "annemde seker babamda tansiyon var" diabetes and high blood pressure; "babam şeker hastası"
diabetes only; "menopozdayım" a checked no.

`r24r-08` ("ateşi yok, ölçtük", dahiliye fever): `confident` → `needs_check`. The round-24 reader branch was written
before revision 22, which made dahiliye's fever a red-flag guard whose "no" is always checked (SC2: its "yes" opens
`low_urine`); merged onto revision 22, the "no" stays, checked.

## 2026-12-19 — pack revision 22, the independent review of the build

`story_alerts_tr.yaml`: two rows for the review's reduced-urine cues "idrar da az" and "cis de az" (`alerted:
[low_urine]`). The rows of the third-person waters cues "suyu geldi", "suyu geliyo", "sulari geldi" now state the
pregnancy ("esim hamile, suyu geldi"): the review restricted these cues to a story that states it (bare, the cue
said nothing about whose water). No gold label changed.

## 2026-12-19 — pack revision 22 (sign-off items SC2 to SC9 and P1 to P8)

`story_alerts_tr.yaml`: one row for each new alert cue: the 30 reduced-urine cues of dahiliye (SC2, `alerted:
[low_urine]`), the 23 speech-limiting breathlessness cues of gogus_hastaliklari (SC4, `alerted:
[breathless_at_rest]`; each form says "nefes", as the row requires), the 20 new reliever cues (P5, no `alerted`) and
the 30 new fluid-leak cues of kadin_dogum (P2, `alerted: [preg_fluid_leak]`). `answers_tr.yaml`: `s22-01`–`s22-12`
(the low-urine readings: "hiç yapmadı sabahtan beri" a checked yes, was a checked no on a red flag; "normal yapıyo" a
checked no, was a checked yes; "cumle kuramiyorum" a checked yes, was a checked no; "her gun icmem" "Ara sıra", was
"Her gün"; the bare "hep ayni"; "ölçmedim"). Gold labels changed, each a consequence of SC2's signed rule
`r_low_urine` (dahiliye's fever is now a RED-rule input that guards a red flag): `r3-01` ("ateş mafi") confidence
`needs_check` (was `confident`); `note_tr.yaml` `note-dah-01` and `patient_story_tr.yaml` `ps-dah-01`: the model
sentence citing the fever is dropped (a RED-rule input's sentence is the template's), was kept.

## 2026-12-19 — pack revision 21 (new sign-off items N1, N2 and N4)

New rows, no gold label changed. `story_alerts_tr.yaml`: one row for each of the 10 new fluid-leak cues of
kadin_dogum (N1), each with `alerted: [preg_fluid_leak]`, and one for each of the 109 cues of the second reliever
row of gogus_hastaliklari (N2), without `alerted` (`reliever_failing` is a RED-rule input, not a red flag). The
movement rows keep their sentences: each names the baby, as the row now requires in the story (N4).
`tests/test_story_alerts.py` reads each alert row with what it signs beside its cues (`alert_rows`). `answers_tr.yaml`:
`s21-01`–`s21-03` (N1: "evet kesem patladı", "sularim geldi", "alttan su geliyo" are a checked yes on the fluid
flag) and `s21-04` (N4: "hic kipirdamiyo" as a reply is still a checked yes; the story conditions do not reach the
reply reader). `localise_tr.yaml`: `s21-01`–`s21-03` (N2: "burun spreyi işe yaramıyor" and "boğaz spreyi etki
etmiyor" tell no failing reliever; an inhaler that fails, said beside one, still does) and `s21-04`–`s21-05` (N4:
the baby named in another sentence keeps the told flag; the patient's own movement tells nothing). The localise
runner (`onvizit_evals.data`) reads the story with the department table's deny words, as the API does
(`narrative_fill.cue_facts_for_table`).

Review of the build (same date; new rows, no gold label changed). `answers_tr.yaml`: `s21r-01`–`s21r-05` (the
waters broken with another symptom denied, "suyum geldi sancım yok", "kesem patladı ağrım yok", "geldi ama sancım
yok", and a wetness after a no are a checked yes on the fluid flag; "suyum gelmedi sancım yok" stays a checked
no), `s21r-06`–`s21r-07` ("gıpırdamıyo", "tekmelemiyor" are a checked yes on the movement flag) and
`s21r-08`–`s21r-13` (the reliever question: "yetmiyor", "hiç etki etmiyor", "ise yaramiyo", "eskisi gibi değil" are
a checked yes, were a confident no; "spreyim yok" is a checked no, was a confident one; "hayır" stays a confident
no). `localise_tr.yaml`: `s21r-01`–`s21r-03` (a pregnant patient's "çocuğum" and "çocuk karnımda" tell the
movement flag; "hamileyim, oğlum parkta oynamıyor" does not) and `s21r-04` ("burun spreyleri işe yaramıyor" tells
no failing reliever).

## 2026-12-19 — pack revision 20, the review of the build

New rules-layer rows, no gold label changed. `answers_tr.yaml`: `s20-12`–`s20-18` (item 1: a reply that says the
baby moves less or not at all, "kımıldamıyor", "hayır hissetmiyorum", "hayır durdu tamamen", "yok azaldı", "yok az
kıpırdıyor", "… bilmiyorum ama bugün hissetmedim", "oynuyor ama eskisi gibi değil", is a checked yes; each was read
"no"), `s20-19`–`s20-20` (an affirmative "-mış" past after a no word, "yok sabah hareket etmişti", is a checked no,
never the yes the negated cue stem gave it), `s20-21` (item 4: "2-3 saatte bir" is 84, the range's frequent end) and
`s20-22` ("ventolin 2 saatte geçiyor etkisi": hours with no "bir" are no rate and no count). `localise_tr.yaml`:
`s20-02`–`s20-06` (a baby that does not move, told in the forms the signed present-tense cues do not say), `s20-07`–
`s20-09` (a baby that moved, and the patient's own movement, tell nothing) and `s20-10`–`s20-13` (item 4: a reported,
past or conditional rate is not the use now; a range of hours). The localise runner (`onvizit_evals.data`) reads a
red flag told in the reader's own forms as the API's cue fill does (`narrative_fill.story_symptom_fact`).

## 2026-12-19 — pack revision 20, the code of sign-off item 4 (24-hour count)

### Gold changes (owner-approved with item 4)

- `answers_tr.yaml`, `r22r-01` ("2 saatte bi sikiyorum" to the reliever uses a week): `values: [56]` →
  `values: [84]`. Pack revision 20 (item 4, sim review r23 M2, owner-approved 2026-12-19: "do not lower 84; read
  N saatte bir over 24 hours"): the signed threshold is "every two hours or more often (12 a day, 84 a week)", so
  a rate said per hours is counted over the 24 hours of a day (it was 16 waking hours, r22 C4).
- `localise_tr.yaml`, `r22-02` ("2 saatte bi sikiyorum ventolini …" in the story): told `reliever_per_week: 56`
  → `84`, for the same reason.

### New rows (no gold label changed)

- `answers_tr.yaml`: `s20-09`–`s20-11` ("2 saatte bir" is 84, "3 saatte bir" 56, "4 saatte bir" 42).
- `localise_tr.yaml`: `s20-01` (round-23 P3, first turn as typed: the two-hourly reliever is told as 84).

## 2026-12-19 — pack revision 20 (sign-off items 1, 2 and 8)

### Gold changes

- `answers_tr.yaml`, `r23r-07` ("azalmadı, normal oynuyor" to the reduced-movements red flag): `abstain: episodic` →
  `values: ["no"], confidence: needs_check`. Pack revision 20 (item 1, sim review r23 C1 and C2, owner-approved
  2026-12-19, option A) gives the flag its own reader cues in the kadin_dogum decision table 0.1.3; with them a
  denial beside "normal oynuyor" is a checked no (it was asked again while the flag had no cue).
- `story_alerts_tr.yaml`: the rows of the cues "bebegim hareket" and "bebek kipirda" are removed with their cues
  (item 1: the positive stems are no longer alert cues, so a moving baby does not alert; the dataset holds exactly
  the signed cues). Their sentences live on under the new cues ("hareketleri azaldi", "kipirdami").

### New rows (no gold label changed)

- `story_alerts_tr.yaml`: one row for each of the 19 movement cues and the 2 new fluid cues of kadin_dogum, each
  with `alerted` (`preg_reduced_movements`, `preg_fluid_leak`); `alerted` added to the three "kanama" rows
  (`preg_vaginal_bleeding`) and to "suyum geldi" and "suyum akti" (`preg_fluid_leak`): the staff pre-alert must
  name the red flag, not only match the cue. One row for each of the 45 reliever cues of gogus_hastaliklari
  (item 2), without `alerted`: `reliever_failing` is a RED-rule input, not a red flag.
- `answers_tr.yaml`: `s20-01`–`s20-05` (item 1: the reply reader with the obstetric flags' own cues: "yok iyi
  hareket ediyor" is a no, "yok, bebek az oynuyor bugün" a checked yes, "hamileyim kanamam var" a checked yes
  under option A, "suyum geldi" / "suyum gelmedi") and `s20-06`–`s20-08` (item 8: "epey rahatsız ediyo" is "Çok",
  "idare eder" is "Orta", "biraz" is "Az" on the verbal severity question).

## 2026-12-19 — RB-27, grounding, doctor note and patient story

Three new sets, no existing gold label changed, no model in the loop. `grounding_adversarial.yaml`: one planted
sentence per case (an invented symptom, a flipped negation, a changed number, an added diagnosis or medicine, a
leaked identifier, a shifted frequency or cause, advice, an assessment) with the reject code it must carry, and
grounded controls that must pass; the floor is 100 %. `note_tr.yaml` and `patient_story_tr.yaml`: the confirmed
answers of the three `story_brief.yaml` cases and two small visits, each with an authored model output holding
planted errors (or none: the model is down); the assembled text must state every confirmed fact, keep no planted
sentence and hold no sentence that fails a grounding check. `tests/test_model_text.py` pins them and reports the
template share.
## 2026-12-19 — sim review r24, story reader and reply reader

New rules-layer cases from the round-24 transcripts (`answers_tr.yaml`, no gold label changed): `r24r-01`–`r24r-04`
(R1: "bacaklarım şiş" is a checked yes; "onu dedim ya başta. bacaklarım şiş işte" is read from the words after the
said-word; "şiş değil" stays a no; a said-word alone stays `said_before`), `r24r-05`–`r24r-08` (S3: "ölçmedik" to a
fever question is never a "no"; "ateşi yok, ölçtük" stays one). `story_alerts_tr.yaml` gains a `told_with` list
(S1, S2): a red-flag cue with a fear tail ("… çok korkuyorum") or a vocative ("kızım") still tells the flag; a fear
of what may come does not.
## 2026-12-19 — sim review r23, reply reader and normaliser

New rules-layer cases from the round-23 transcripts (`answers_tr.yaml`, no gold label changed): `r23r-01`–`r23r-05`
(C2: the baby not moving, "hiç kıpırdamıyo", is a checked yes on the reduced-movements red flag; it was read "no"),
`r23r-06`–`r23r-07` (a denial stays a no or is asked again), `r23r-08`–`r23r-09` (M9: "bilmiyorum" with content
after it is a checked unknown), `r23r-10` (M10: "birden değil, hep öyle"), `r23r-11`–`r23r-13` (M11: "ilk
hamileliğim" is 1, "hiç" is 0), `r23r-14` (m2: "yok düşmedim ki, sadece ayağım döndü") and `r23r-15` ("kimseyi
tanımıyo" is never a "no" to confusion). New normaliser rows (`normalise_tr.yaml`): `r23-n01`–`r23-n04`.
After the review of that change (no gold label changed): `r23r-16`–`r23r-17` (a denial in the question's own words,
"hareketlerinde azalma yok", stays a no), `r23r-18`–`r23r-19` (a swelling that stays or is of the face stays a yes),
`r23r-20`–`r23r-21` (a blow said another way after "yok düşmedim" is asked again).
## 2026-12-19 — sim review r23, story reader and medicine list

New rules-layer cases from the round-23 transcripts, no gold label changed. `localise_tr.yaml`: `r23-01` (M3: "gece
oksuruk tutuyo uyuyamiyorum" is a night waking, the failing reliever stays told), `r23-02` and `r23-03` (M7: "hic
basamiyorum" and "zor basiyorum" tell the weight-bearing item), `r23-04` (m3: a past stone and a denied fever) and
`r23-05` (M11: "34 haftalik hamileyim" is the gestation week). `medicines_tr.yaml`: `r23-med-01` and `r23-med-02`
(m4: a class word or the blue spray beside the named drug is one medicine, "baska yok" none) and `r23-med-03` (m4:
two supplements joined by "ve" are two entries, "adini bilmiyorum" after them none).

## 2026-12-16 — pack revision 18 (sign-off item 6)

### Gold changes

- `evals/decision/scripts.yaml`, `orto_knee`: the scripted answer `cannot_bear_weight: "no"` → `hic` ("Hiç basamıyorum
  ya da kullanamıyorum"). Pack revision 18 (item 6, sim review r21 C6, owner-approved 2026-12-16, "3 options") makes
  the question a single choice; `hic` is the former "no" (same YELLOW, same signed likelihood row).
## 2026-12-16 — sim review r21, story reader and normaliser

New rules-layer story cases from the round-21 transcripts (`localise_tr.yaml`, no gold label changed): `r21-01`
(C1: "sol bogrum" is the left flank, never a chest pain), `r21-02` (C5: "kanamam var korktum cok", the concern
word is its own clause: the pregnancy bleeding red flag), `r21-03` (C3: a head strike written by the son,
"kafasini da … vurmus"), `r21-04` (C3: "kafami falan carpmadim" is a told "no"), `r21-05` (C8: waking at night
choking and weight gain in a heart-failure story), `r21-06` (C3: "ventolin … pek ise yaramiyo" is the reliever
failing; C15: "ates yok" without a headache is the general fever item), `r21-07` (C3: a chest pain of 40 minutes
and a cold sweat are the told chest red flags) and `r21-08` (C16: a story written for the mother tells the
sex). The localise runner reads a story written for a relative as the API does (`proxy_story`). New normaliser
rows (`normalise_tr.yaml`): `r21-n01`–`r21-n03` (C1: a sided "bogrum" is "böğrüm", "bagrim" is "göğsüm") and
`r21-n04`–`r21-n05` (C13: "geceden", "gecede" keep "gece").

## 2026-12-15 — pack revision 17 (sign-off items 10 and 15)

### Gold changes

- `an-04` (onset, "dunden beri"): "few_days" → "yesterday" (confident). Pack revision 17 (item 10, sim reviews r19
  M8 and r20 C10, owner-approved 2026-12-15) gives "dün" its own onset option "Dün".
- `sb-nor-01` (story brief): the worst-headache label in the four expected texts is now "hayatının en şiddetli baş
  ağrısı" (and its translations), without "ani". Pack revision 17 (item 15) splits the double question: the sudden
  half is the signed thunderclap question.
- `r20r-05` (pain_sites, "sol bilek, dedim ya"): confidence "needs_check" → "confident", value unchanged
  ([sol_el]). Pack revision 17 (item 8, sim review r20 C5) makes "sol bilek" a signed alias of the left-hand
  option, so it is read in full, no longer from the head word of "el bileği".
## 2026-12-15 — sim review r20, story reader

New rules-layer story cases from the round-20 transcripts (`localise_tr.yaml`, no gold label changed):
`r20-01` (C1: "kanamam var" is my bleeding, never the negated verb: with the told pregnancy it is the pregnancy
bleeding red flag), `r20-02` (C1: "kanamam yok", "kanamadı" tell no bleeding), `r20-03` (C2: "3 yastıkla
yatıyom, düz yatamıyom" is orthopnoea), `r20-04` (C8: a headache that starts on waking and bursts on coughing),
`r20-05` (C9: navel pain moved to the lower right without the word "karın"), `r20-06` (C11: "midem bulanıyo"
is the urology nausea item) and `r20-07` (an own fall is a recent injury; "bayılmadım" is a told "no" for the
faint before the fall).
## 2026-12-15 — sim review r20, reader

New rules-layer cases from the round-20 transcripts (no gold label changed): `r20r-01`–`r20r-03` (C4: a medicine
of the signed lexicon named to the regular-medicine question is a checked yes whatever its efficacy; "ilaç yok"
stays a no), `r20r-04`–`r20r-06` (C5: a side word drops the mirror option; "sol bilek" is the left hand or
wrist; "iki bileğim" is both), `r20r-07` (C12: "ihtimal ne demek" is set aside, the rest is the answer),
`r20r-08` ("başka yok" never adds another chronic illness) and `r20r-09` ("bildiğim kadarıyla" hedges a no).

## 2026-12-15 — sim review r19, story reader

New rules-layer story cases from the round-19 transcripts (no gold label changed): `r19-01` (C1: "karnım
ağrımaya başladı" is no headache; M5: the belly pain moved from the navel to the lower right), `r19-02` (M3: a
headache worse every week, blurred vision), `r19-03` (M3: swollen feet that do not fit the shoes), `r19-04`
(M1, m9: a told pregnancy with spotting is the pregnancy bleeding red flag, the pregnancy and the sex),
`r19-05` (M1: exertional chest pain, then an episode at rest, is the crescendo red flag; M3: a father's heart
attack at 60 is another family illness by the signed "early" bounds) and `r19-06` (a denied bleeding tells
nothing).

## 2026-12-15 — pack revision 16 (sign-off item 6)

### Gold changes

- `r13-09` (pain_qualities, "bilmiyom. sızlıyor işte"): "diger" → "sizlayici" (checked), and `r15-13` (the same
  words with "bazen batıyo"): [batici, diger] → [batici, sizlayici] (checked). Pack revision 16
  (item 6, sim review r17 M1, owner-approved 2026-12-15) gives "sızlama", "sızlıyor" and "sızlıyo" their own
  option "Sızlayıcı" (they were aliases of "Diğer").
- `r17r-05`–`r17r-08` (aggravating_activity, stairs beside walking): confidence "needs_check" → "confident",
  values unchanged. Pack revision 16 (item 6, sim review r17 M2) makes "merdiven", "merdivende" and "basamak"
  signed aliases of the stairs option, so it is read in full, no longer from its head word alone.

## 2026-12-15 — sim review r19, reader

New rules-layer cases from the round-19 transcripts (no gold label changed): `r19r-01`–`r19r-03` (M2: a "no"
naming the asked item's subject, or a bare "no" off a red flag, beside another finding is a checked no),
`r19r-04`–`r19r-05` (M2: a bare "yok" on a red flag, and "birden olmadı" on the worst-headache flag whose signed
deny-cue row lists "birden" as a finding, still abstain), `r19r-06`–`r19r-07` (M6: a named chronic condition is
a yes, a "başka bilmiyorum" tail about other illnesses), `r19r-08` (m1: "sabahları" is a peak cue, the number
for now first) and `r19r-09` (M7: "böğrün" is never the chest).

## 2026-12-15 — sim review r18, negation

New rules-layer cases from the round-18 transcripts (no gold label changed): `r18n-01`–`r18n-03` (C1: a
medicine name is never a negated verb, "kumadin" reads like "-madı"; "dedim ya" with a name is a yes plus the
entry), `r18n-04`–`r18n-05` (M5: Azerbaijani "yox", "yoxdu", "içmirem", checked), `r18n-06` (M10: "bi kaç
aydır" is a range in weeks, never 1) and `r18n-07` (m2: a prescriber beside "içiyorum"); `r18-med-01` …
`r18-med-04` (C2: "<name> değil (o başka)" denies the name), `r18-med-05` (m2: "2 gündür" is no dose);
`r18-n01` … `r18-n07` (M5 Azerbaijani forms, m8 the "-abil-" suffix keeps its "i").

## 2026-12-15 — sim review r17, reader

New rules-layer cases from the round-17 transcripts (no gold label changed): `r17r-01`–`r17r-04` (C2: a
denied vomiting verb never answers the nausea item "no"; the affirmed nausea verb is a checked yes; both
denied stays a no), `r17r-05`–`r17r-08` (M2: the stairs option named by its head word is read beside
"yürürken"), `r17r-09`–`r17r-12` (M4: clear dialect replies read, checked) and `r17r-13` (m9: "kusmuk ne?"
alone asks what the word means).
## 2026-12-15 — sim review r17, story facts kept

The story cue rules after sim round 17 (rules only): getting up at night, a pressing chest pain, the
reliever puffs a week, stairs making the pain worse and a known condition in the department's history list
are told facts (pending, checked at the end), so they are not asked again from scratch. The history list
(`heart_history`, `chronic_conditions`) is not told from the story (`r17-05`; a signed decision-table row is
proposed); an objection's "var" tells no blood pressure (`r17-07`).

### New cases

- `localise_tr.yaml` `r17-01` … `r17-07`: the round's story turns as typed (anonymised), with the told
  facts they must give and, for `r17-03` and `r17-06`, what they must never give.
## 2026-12-15 — sim review r17, records

### New cases

- `r17-med-01` … `r17-med-04` (medicines): a medicine the family doctor gave ("aile hekimi largopen verdi",
  "aile doktorum coraspin yazdı") is the patient's own; "aile" before a practice word is the doctor's
  title, not a relative (round-17 C1, the penicillin-allergy conflict was lost). "fısfıs" beside a named
  inhaler is its form, never an entry of its own.
- `r17-med-05` (conditions): "ailemde şeker var" stays a relative's history.

## 2026-12-14 — pack revision 15 (clinical sign-off)

The clinical owner approved the revision-15 list on 2026-12-14 ("sign off approved";
`docs/review/clinical-signoff-r15-2026-12-14.md`). Gold labels follow the signed behaviour.

### Gold changes

- `sim-14`, `r4-a01`, `r6-05`, `r7-33`, `r7-34`, `s8-11`, `s8-12`, `r15-17` (current_medicines): "no" → "yes"
  (checked). Item 24 reverses R7-m5: occasional or as-needed use is a checked yes with the "Ara sıra" note.
- `r12-19`, `r13-08`, `r15-14` (skin_appearance): `kuru_catlak` → `kuru_catlak`, `kirmizi` (checked); `r12-20`
  ("kirmizi"): abstain `partial_option` → `kirmizi` (confident). Item 20 split "Kırmızı ve kabarık" into
  "Kırmızı" and "Kabarık", so "kırmızı" and "kızarık" name a whole option.
- `r15-13` (pain_qualities, "bilmiyom. sizliyo iste, bazen batiyo"): `batici` → `batici`, `diger` (checked).
  Item 22 makes "sızlıyo" an alias of "Diğer"; after "bilmiyom" every option read stays checked.
- `story_brief.yaml` `sb-dah-01`: the `blood_vomit_stool` label is "Kusmukta kan / dışkıda kan ya da kapkara
  (siyah) dışkı" (item 31, round-14 M11), in all four languages and the staff voice.

## 2026-12-14 — sim review r16, reader safety

The deterministic reader and the booth's keyword fallback after sim round 16 (rules only): a red flag and a
time-window question answered by the fallback, a label echo before the answer, a duration against the
question's threshold, a denied spread, a denied severity, a respelled exact option.

### New cases

- `answers_tr.yaml` `r16s-01` … `r16s-08`: the round's replies as typed, with their questions.

## 2026-12-14 — sim review r15, answer reader

The deterministic reader after sim round 15 (rules only): a noun with a copula read as a negated verb,
a denied alternative taken over an affirmed one, clause scope, multi-part answers, not-knowing.

### New cases

- `answers_tr.yaml` `r15-01` … `r15-17`: the round's replies as typed, with their questions.

### Gold changes

- `r4-13`, `r4-14`, `r6-06`, `r14-07` (allergies): "no" → "unknown" (checked). The r15 panel (m4) found that a
  "no" said beside "bilmiyorum" was auto-confirmed as a firm no; not knowing of an allergy is unknown.
- `r13-09` (pain_qualities, "bilmiyom. sızlıyor işte"): "unknown" → "diger" (checked). The r15 panel (M6):
  "bilmiyom" followed by a description is no "unknown"; the booth keeps the words as the "Diğer" note.

## 2026-12-14 — sim review r14, answer reader

The deterministic answer reader after sim round 14 (rules-only path): the posture question read the
wrong way round, a time-scoped "değil" taken as the answer, a mixed two-part red flag read two ways,
hedges, clear answers that abstained, a Karadeniz "-iyi", a leading "bilmiyom" and "istemek".

### New cases

- `answers_tr.yaml` `r14-01` … `r14-14`: the round's replies as typed, with their questions (M1, M2, M7,
  M8, M10, m3, m9). `r14-02` is a probe beside the round's reply (two exclusive options).
- `normalise_tr.yaml` `r14-n01`, `r14-n02` (m3, m13).

No gold label changed.

## 2026-12-13 — sim review r13, booth flow (test expectations only)

No dataset or gold-label change. Changed API test expectations:

- `services/api/tests/test_narrative_first.py::test_narrative_and_reply_facts_are_checked_once_at_the_end`:
  the end check may also hold the first question's red-flag "no" (origin `answer_check`). The reply's
  words ("kanamam yok") gave that "no" only with a check, and the review names such answers as ones that
  must reach the end check even after the inline confirm (M4). The told and reply facts checked there are
  unchanged.
- `services/api/tests/test_interpret.py::test_cold_model_keeps_the_clarify_path`: the full interpret
  response now has the new `readback` field (None outside a multi-choice reading, M4). Nothing else in
  the response changed.
- `packages/protocols/tests/test_r13_flow.py` (this round's own test): a told pain site ("Sağ diz") is
  checked at once again, not left for the end check. Leaving it would skip the question where the patient
  adds "bel", which opens the back-pain red flags (`test_premise_denial`, `test_r10_handoff`).

## 2026-12-13 — sim review r12, answer reader

The deterministic answer reader after sim round 12 (main 93dbe9a, rules-only path): a fine head that was a
red-flag yes, "bilmiyorum" with a negated notice or test verb stored as "no", novelty in the past tense,
clear answers that abstained, a fire simile read as fever, a partial compound option and the now value of
a "şu anda" severity.

### Changed gold labels

- `answers_tr.yaml` `s9-17` ("simdi bir sey yok. merdivende olunca 5 6" to severity): `[0, 6, 5]` (was
  `[6, 5, 0]`) and `r11-16` ("simdi bisey yok, merdivende 6 7 olur"): `[0, 7, 6]` (was `[7, 6, 0]`). The
  severity question asks about now and the patient said there is none now: the 0 comes first, the
  numbers said for the stairs after it, all checked; the peak is kept with a confirmed 0 (M12, reverses
  the r11b m2 order).

### New cases

- `answers_tr.yaml` `r12-01` … `r12-23`: the round's replies as typed, with their questions (C1, C3, M2,
  M3, M7, M12, novelty). `r12-03` ("aklım başımda") is left to the model lane. `r12-19`/`r12-20` abstain
  with the new `partial_option` (one attribute of "Kırmızı ve kabarık").
- `normalise_tr.yaml` `r12-n01` … `r12-n06`: drug-name words and readable words kept, the "-mayı"
  negative of "yayıl-"/"vur-".

### Changed harness

- `onvizit_evals.data.ANSWER_ABSTAINS` gains `partial_option`.
## 2026-12-13 — sim review r13, answer reader

The deterministic answer reader after sim round 13 (rules-only path): "the same" to a worsening question,
a leading "yok öyle değil" that abstained, "kusmadım ama midem bulanıyor", a fully named option beside a
partial one, "bilmiyorum" to a multi-choice question and "hep var" to the continuous/come-and-go question.

### Changed gold labels

- `answers_tr.yaml` `r12-19` ("kirmizi, bi de kurudu catladi" to `skin_appearance`): `[kuru_catlak]`,
  checked (was the `partial_option` abstain). "Kuru ya da çatlak" is named in full and kept; the partial
  "kırmızı" (one attribute of "Kırmızı ve kabarık") is dropped, never guessed (r13 M3). `r12-20`
  ("kirmizi" alone) still abstains.

### New cases

- `answers_tr.yaml` `r13-01` … `r13-11`: the round's replies as typed, with their questions (M2, M3, m5, m6).

## 2026-12-13 — pack revision 13 (owner-approved sim review changes)

No gold label changed. The new headache, skin and joint questions and the decision-table likelihoods change
only the department lengths.

### Changed results

- `evals/results/2026-12-13-revision-13.json`: department lengths before (revision 12) and after; changed:
  dermatoloji (plain booth 17 → 20, woman35 booth 19 → 22), noroloji complaint (static 25 → 26,
  `ha_progressive` T1), ortopedi (plain static 19 → 20, booth 16 → 17, woman35 booth 18 → 19).

## 2026-12-13 — pack revision 12 (sim review r11b C3, M6, m1, m3, m4)

`pain_sites` has shoulder, hand, hip and knee options by side, and a told knee fills the sided knee (no
longer the leg). A told check is no longer a new question against the budget.

### Changed cases

- `datasets/localise_tr.yaml` `loc-02` and `loc-16`: "sağ dizim" tells `pain_sites: [sag_diz]` (was
  `[sag_bacak]`, the closest option before revision 12).

### Changed harness and tests

- `onvizit_evals.decision.report` also records `before_checked` (told checks of the static order).
- `tests/test_decision.py`, owner story: the questions against the budget (screens minus told checks) are at
  most 25 in both orders, and the booth asks at most as many screens as the static order.
- `evals/results/2026-12-13-revision-12.json`: department lengths before and after; only dermatoloji
  changed (plain: static 17 → 20, booth 13 → 17).
## 2026-12-13 — sim review r11b, answer reader

The deterministic answer reader (`onvizit_protocols.understand`) after sim round 11b (pack revision 11,
rules-only path): numbers bound to their own unit words, spoken ranges, a leading yes with "hiç
olmamıştı", clear negatives that abstained, "kolestrol", an inferred 0 beside a said peak, and smaller gaps.

### Changed gold labels

- `answers_tr.yaml` `an-18` ("8-9 arasi" to severity): `[9, 8]` (was `[8, 9]`). A spoken range now offers
  its upper end first, the value a signed `gte` rule reads (C1); both stay candidates, checked.
- `answers_tr.yaml` `s9-17` ("simdi bir sey yok. merdivende olunca 5 6" to severity): `[6, 5, 0]` (was
  `[0, 6, 5]`). The 0 is only inferred from "yok"; the numbers the patient said come first (m2).

### New cases

- `answers_tr.yaml` `r11-01` … `r11-19`: the round's replies as typed, with their questions (C1, C2, M2,
  M5, m2, m5). `r11-09` keeps the episodic abstention ("şimdi yok, merdivende oluyi dedim" to the "now"
  pain question: the symptom affirmed for another time).
- `normalise_tr.yaml` `r11-n01`, `r11-n02`: "kolestrol" → "kolesterol" (M2).

## 2026-12-12 — pack revision 11, "shorten the core"

The owner chose to shorten the core: a signed question budget (20 with an empty story, 25 with a complaint
set) for every chooser, examination-page items left to the doctor (never asked), the complaint
discriminators optional, an adaptive stop once the hidden differential is separated, and told facts the
differential needs checked early. No gold label changed.

### Changed harness and tests

- `onvizit_evals.decision.Harness.run` records told items put to the patient as a check (urgent told items
  and those the DDx scorer asks to check now, `told_check_requested`) under `checked`, not `asked`; they
  still count as questions. The r8/r9 "told details are not asked again" tests read `after_asked` as
  before.
- `tests/test_decision.py`, owner story (`kardiyo_owner_story` in `decision/scripts.yaml`): the signed
  complaint budget now caps both orders, so the booth's count is at most the static one and at most 25
  (was strictly fewer); the booth must still ask the chest-pain discriminators.
- `evals/results/2026-12-12-ddx-revision-11.json` `after` regenerated.
- `datasets/story_brief.yaml` `sb-dah-01` (merged from main, authored on pack revision 10): in the
  "Ayrıca …" sentence of every language and the staff text, abdominal pain now comes before fever, as
  revision 11 orders the dahiliye catalogue (`abdominal_pain` is the complaint item, asked always). The
  words are unchanged.

## 2026-12-12 — pack revision 11 (ddx-depth signed, hidden DDx scorer)

The chest-pain, headache, abdominal-pain and obstetric complaint sets are signed and the DDx scorer picks
targeted questions from the signed question bank after red flags (owner decision 2026-12-12). The decision
harness's booth order now runs the scorer before the decision model, across tiers, and
`department_lengths` measures questions to the stop per department (before/after in
`evals/results/2026-12-12-ddx-revision-11.json`).

### Changed cases

- `evals/decision/cases.yaml` `kardiyo_owner_follow_ups`: the answered red flags now include
  `cp_abrupt_tearing: "no"` (the new signed red flag of revision 11 is answered like the others before the
  follow-ups are scored). The gold label (the expected follow-ups) is unchanged.
## 2026-12-12 — sim review round 10: answer reading and story facts

The reply reader and the story readers after the round-10 simulated-patient review (C1, M3, M6–M11, m3–m5,
m7). All synthetic text.

### New cases

- `datasets/answers_tr.yaml`:
  - C1, the allergen read as a negated verb: `r10-21` … `r10-24` ("pamador/pamidor/pomidor yiyince …",
    "nikel küpe takınca kızarıyor") to `allergies` are a checked yes. `r10-25` is the control: a denied
    reaction ("yok, pamador yiyince bişey olmuyor") stays "no".
  - The same word-shape bug read "kırmızı kan" as a denial: `r10-26`, `r10-27` (a checked yes on
    `blood_vomit_stool`).
  - M6: `r10-28` ("yok simdi yok, merdivende oluyor sadece" to `cp_rest_20min`) and `r10-29` ("yok, sadece
    bulantı var" to `abdominal_pain`) are a checked "no".
  - M9: `r10-30` ("dolgun gibi yani"): Dolgunluk only; the filler never names "Yanıcı".
  - M7: `r10-31` ("dedim ya terleyirum o zaman" to `cp_cold_sweat`): read in standard spelling, a checked yes.
  - M3: `r10-32` … `r10-34` ("yok, geçti", "15 dakika sürdü geçti", "yok artık, geçti" to a past-event red
    flag) abstain (`past_event`); never a "no".
  - m5: `r10-35` ("bi aydır kaşıntı var, 2 gündür kızarıklık" to `onset`): the first start, never the
    32-day sum.
  - m7: `r10-36`, `r10-37` ("bi ay oldu galiba", "iki aydır" to `cough_weeks`): 4 and 8 weeks, checked.
  - M11: `r10-38` ("ağrım 5") is still a score. A number before a counting word ("5 gündür") is none: this
    is pinned in the protocols tests, because an empty reading has no answers case.
- `datasets/medicines_tr.yaml`: r10-m01 … r10-m03. The allergen in the yes/no reply with its reaction is
  the list entry (tomato, nickel).
- `datasets/normalise_tr.yaml`: r10-n01, r10-n02, the Karadeniz -(i)yirum / -iyi progressive ("terleyirum"
  → "terliyorum", "terleyi" → "terliyor").

### Gold labels changed

- `packages/protocols/tests/test_implied_facts.py`: the evidence of an implied fact (`heart_history` →
  `hypertension`) is `{"kind": "implied"}` (m3). It was `answer`, which named the source answer as if the
  patient had answered the implied item.
- `tests/test_datasets.py`: the id check also covers the `r10-` answers cases.
- `services/api/tests/test_collected_panel.py`: the golden summary bytes are regenerated, because the
  implied diabetes and blood-pressure "Hayır" now show source `implied` (m3). The document hash is
  regenerated with them.
- `services/api/tests/test_languages.py`: an implied "no" may show source `implied`.
- `services/api/tests/test_interpret.py`: the interpret body has the new `told_check` field (null).
## 2026-12-12 — localising a complaint told without a body site (live bug; sim round 10 C2, M1, M5, m7)

"ağrım var", "kızarıklık var", "şişlik var", "uyuşma var" never fill a site item from the generic word; a site
said in the same sentence, a later turn or a reply fills the pack's site items as pending told facts (draft
body-site table `content/lexicon/body_sites_tr.yaml`, doctor panel); "belim değil karnım" moves the told site;
"dedim ya gotum agriyo diye basta" to another question is a restatement (never an answer, never "Sizi tam
anlayamadım").

### New dataset

- `datasets/localise_tr.yaml`, run by `onvizit_evals.data.run_localise` and pinned by
  `tests/test_datasets.py::test_localise_set_holds_without_a_model`: vague openers with no site (`loc-01` pain,
  `loc-03` rash, `loc-05` swelling, `loc-07` numbness) and the same with the site in turn 2 (`loc-02`,
  `loc-04`, `loc-06`, `loc-08`, `loc-15`); a site in the same sentence (`loc-09`, `loc-14` "başım çatlıyor",
  `loc-16` the side kept beside the knee); the live dahiliye screenshot (`loc-10` "gotum agriyor" → "Diğer",
  `loc-11` the restatement to the sugar question); a correction (`loc-12`); a site and "biraz" to the belly
  question (`loc-13`).

### Gold labels changed (unit tests, not eval datasets)

- `packages/protocols/tests/test_signoff_r8.py`: "sag ayagim" to the pain sites is now `sag_ayak`
  (needs_check) through the body-site reader, where nothing was read before.
- `packages/protocols/tests/test_narrative_first.py`: "bogrum sikisiyi" now also tells `pain_sites: [gogus]`
  ("sıkışıyor" is a pain word since sim round 10, M1); the red flag is still never filled.
- `services/api/tests/test_narrative_first.py`: "basim catliyo" now also covers `pain_sites: [bas]`
  ("çatlıyor" is a pain word since sim round 10, M1), deferred to the final check with the complaint.
- `services/api/tests/test_dedupe_questions.py`: in the kardiyoloji P1 story, `pain_sites: [gogus]` is now
  told by the story ("sıkışıyor") or implied; either way it is never asked.
- `services/api/tests/test_premise_denial.py`: the interpret `premise` block has two new fields
  (`restated`, `site_label`), false/null with ONVIZIT_SITE_ASK off.

## 2026-12-12 — medicine clarification (ONVIZIT_MED_CLARIFY)

A medicine the lexicon does not hit exactly and unambiguously is offered as lexicon names to pick, checked
with "Ne için kullanıyorsunuz?" against the signed checks (`content/lexicon/medicine_checks_tr.yaml`), and
narrowed with a few short questions (at most 5 taps); an unidentified medicine reaches staff unconfirmed
with its details, a pick that does not fit with a "doğrulayınız" note. Staff-only "Doktor dikkatine" lines
flag a medicine against a drug allergy group or a chronic condition.

### New dataset

- `datasets/medicine_clarify_tr.yaml`, run by `onvizit_evals.data.run_medicine_clarify` and pinned by
  `tests/test_datasets.py::test_medicine_clarify_set_holds_without_a_model`: `mc-01` (misspelt brand
  "kopersil" → Coversyl), `mc-02` (partial "glif" confirmed through its use), `mc-03` (an indication that
  does not fit the pick: re-ranked, then the staff note), `mc-04` ("tansiyon ilacı": the use never asked),
  `mc-05` (a described pill: re-ranked to antihypertensives, the cap, the unconfirmed staff line), `mc-06`
  and `mc-07` ("Bilmiyorum" ends it), `mc-08` and `mc-09` (an exact hit verified; a mismatch not
  confirmed), `mc-10` (misspelt "augmantin"), `mc-11` (a frequency said with the name is not asked),
  `mc-12` (the cap), `mc-13` (penicillin allergy and amoxicillin), `mc-14` (an NSAID with a told kidney
  disease), `mc-15` (no flag without a signed rule).

### Gold labels changed

None. With clarification on, a medicine-list reply the reader names nothing in but that still names a
medicine ("glif", "beyaz küçük hap") gives one nameless entry on the interpret response (the list reader
itself, and `datasets/medicines_tr.yaml`, are unchanged).
## 2026-12-12 — allergen lexicon (live bug: "pamador" to "Neye alerjiniz var?" stored as typed)

The allergy list is read against the new signed allergen lexicon (`content/lexicon/allergens_tr.yaml`: foods,
environment, contact and household products, drug classes) as well as the medicine lexicon: "pamador" is
Domates with the patient's word kept ("Domates (pamador)"), "fistik" is Yer fıstığı, "kedi tüyü ve toz" two
entries; drug allergies keep the medicine path ("penisilin", "Augmentin"); a word neither lexicon knows gives
no entry (the answer keeps the text). The fixture loader accepts the entry fields `category` and `display`.

### Gold labels changed

- `evals/datasets/medicines_tr.yaml` med-40 ("penisilin ve polen"): polen is now an entry (code `pollen`,
  category `environment`); med-41 ("parasetemol dokunuyor bir de çilek"): çilek is now an entry (code
  `strawberry`, category `food`). Before, the allergy list knew only drug names.
- `packages/protocols/tests/test_list_reply.py`: "polen" to the allergy yes/no question is yes plus Polen (was
  no reply reading); "domatese alerjim yok" takes its place among the denials.
- `services/api/tests/test_medicine_capture.py::test_allergy_list_reads_drug_names`: polen is an entry.

### New cases

- `evals/datasets/medicines_tr.yaml`: s9a-01 ("pamador"), s9a-02 ("pomidor ve çilek"), s9a-03 ("fistik"),
  s9a-04 ("arı sokunca şişiyorum"), s9a-05 ("penisilin", the medicine path), s9a-06 ("kedi tüyü ve toz"),
  s9a-07 (an unknown word stays as typed), s9a-08 (no false match in a sentence of common words), s9a-09
  ("domatis", checked, never taken), s9a-10 (a denied allergen left out), s9a-11 and s9a-12 (contact and
  household allergens), s9a-13 (a relative's allergy left out), s9a-14 ("pamador" as the reply to the allergy
  yes/no question), s9a-15 (an allergen drug class and a brand).

## 2026-12-12 — correction of the question's premise (live booth)

Owner screenshot: beyin_cerrahisi, story "basim catliyo", question "Bel ağrınızla birlikte idrarınızı ya
da dışkınızı tutmakta yeni bir sorun başladı mı?", reply "basim agriyo dedim belim degil". The reader read
a checked "no" (a red flag: asked again as "Sizi tam anlayamadım"). A reply that denies what the question
presupposes ("<part> ağrınızla birlikte …", "Ağrıyan yer …") or restates another complaint said before
is now the rules-only intent `premise_denied` (never an answer); a real answer with "dedim ya" is read
as before. New intent in `ANSWER_INTENTS`.

### Gold labels changed

None (no existing case changes reading).

### New cases (`answers_tr.yaml`)

- s9c-01 (the screenshot), s9c-02 ("belim ağrımıyor ki"), s9c-03 ("bel ağrım yok, başım ağrıyor") to
  beyin_cerrahisi `bladder_bowel_change`; s9c-04 ("göğsüm değil midem ağrıyor") to kardiyoloji
  `cp_cold_sweat`; s9c-08 ("ağrım yok ki") to ortopedi `hot_swollen_joint` ("Ağrıyan yer …"):
  `premise_denied`.
- s9c-05 ("evet belim ağrıyor ve idrarımı tutamıyorum"): still a checked yes (the premise affirmed, the
  red flag's own content said).
- s9c-06 ("yok dedim ya" to `cp_cold_sweat`), s9c-07 ("evet dedim ya" to ortopedi `fever`): "dedim ya"
  with a plain yes/no is read as that answer, never a correction.

## 2026-12-12 — story cues, medicine use and told planning (live simulation round 9: M7, M9, M10, m1, m6)

The rules fill reads more of the story: a child pulling at the ear, a cough (never "öksürük şurubu"),
"N yıldır sigara", minutes a chest pain lasts when it "geçiyor" (a range such as "bir iki dakika" is left
to ask, never collapsed), "şekerim var"; "neredeyse her gün" painkillers are about 25 days a month. The
medicine reader tells an as-needed or one-off medicine apart from regular use, keeps the occasional one
for staff ("Ara sıra: ağrı kesici") and reads "ateş düşürücü verdim" as an antipyretic given in pediatrics;
an antidiabetic or insulin implies diabetes told yes. Told facts may plan composite modules (planning
only, P2): a told migraine aura in a woman plans the hormonal-contraception question.

### Gold labels changed

- `packages/protocols/tests/test_narrative_fill_r7.py` (P4, metformin): the medicine reader now also tells
  `diabetes: "yes"` (an antidiabetic implies the illness, pending for the check).
- `services/api/tests/test_decision_gate.py`: a story turn after the wait ended with the GPU still warming
  is read by the rules only (`skipped: ai_warming`), no longer a lane call that fails (`lane_unavailable`).

### New cases

- `evals/decision/scripts.yaml`: s9-51 (migraine with aura in a woman, "neredeyse her gün" painkillers),
  s9-52 (thirst with daily metformin), s9-53 (child fever, ear pulling, cough, antipyretic given),
  s9-54 (exertional chest pain easing in 5 minutes, 40 years of smoking). Their `facts` are pinned by
  `evals/tests/test_decision.py::test_r9_script_facts_are_what_the_rules_tell`; the told details are not
  asked and s9-51 plans `hormonal_contraception` (`test_r9_told_items_plan_their_modules_and_are_not_asked`).
## 2026-12-12 — reply reader safety (live simulation round 9: C1, C2, C3, M2, M3, M4, M6, M8)

The rules read a symptom-negative verb with a typo ("tuttamadı") as the symptom, never a "no"; a no
followed by reassurance ("yok ama uyanıyor", "yok sadece normal görüyorum") is a checked no, never a yes;
a no followed by "ama" about plainly another complaint ("hayır. ama ağız çok kurumak") is a checked no;
relief with rest ("durunca geçiyor", "bir iki dakkada geciyi") is a no to the "did not go with rest"
flags; a dialect reply is read again in standard spelling ("daralayi"); "bir şey" is no number; "şimdi
… yok" is a 0 for the "now" scale; an exact option blocks a fuzzy one ("otururken" is never "yürürken");
"olmuyor" negates an option; a quoted question ("kusma sordun ya") is no answer; "adını bilmiyorum" is
about a name; a stopped medicine is no current use; a relative's illness that no option names is "Başka
bir hastalık".

### Changed gold label

- `r7-36` ("yok. otururken olmayi, durunca birkac dakkada geciyi" to `cp_rest_20min`): was an abstention
  (episodic), now a checked no. The reply says the pain does not come at rest and passes in a few minutes
  when the patient stops: the round-9 review (M8) found the same reply from P1 asked again for nothing.
  The reading is still checked with the patient, and a long time ("yarım saat", "20 dakika", a number of
  20 or more), a failed relief ("geçmedi") or a yes word keeps the reader from it.

### New cases

- `s9-01` to `s9-06` (C1): "tuttamadı", "tutamadi", "tutamıyodum", "bardağı tutamadım geçti" to
  `sudden_one_side_weakness` are a checked yes or an abstention, never a no.
- `s9-07` to `s9-10` (C2): reassurance after a no to `child_lethargy` and `vision_change` is a checked no.
- `s9-11`, `s9-12` (C3): "annemde migren var" to `family_history` is `other` (never `early_heart` from
  "anne"); "babamda şeker var" is `diabetes`.
- `s9-13` (M2): "biraz daralayi merdivende. sigaradandur herhal" to `cp_breathless` is a checked yes.
- `s9-14` to `s9-16` (M2): relief with rest to `cp_breathless_rest` is a checked no.
- `s9-17`, `s9-18` (M3): the severity said for now first ("bir şey yok" is 0, "tuttuğu zaman" a peak).
- `s9-19` to `s9-23` (M4): "otururken" is `sitting` only; "uyuşma olmuyor" negates `his`; "kusma şimdi
  sordun ya" leaves `none`.
- `s9-24`, `s9-25` (M6, round-8 open bug): "adını bilmiyorum" beside a medicine is a yes; "içiyordum
  eskiden ama bıraktım" is a no.
- `s9-26`, `s9-27` (M8): a no with another complaint after "ama", and the Karadeniz "olmayi", are a no.

## 2026-12-12 — rules-only stories (live simulation round 8: F1, F7, F8, F9, F10, F13, F14)

The GPU warmed all round, so every story was read by the rules alone. The rules fill now tells exertional
chest pain eased by rest (`cp_trigger` exertion, `cp_relief_rest` yes, Karadeniz "geciyi" included), the
headache details (aura and its minutes, nausea and light, "haftada N", one side, a parent's migraine,
daily painkillers), a child's highest fever, and the complaint's own onset (never a sub-event's "dün
akşamdan beri" or "bu sabah"; a history clause says no start). The decision harness mirrors the booth's
new code-side derivations (`told_derivations`: a headache implies pain now, "Bel" the back location, a
measured fever of 38 °C or more a fever, no long-term illness no diabetes or high blood pressure, a told
high blood pressure the illness and its list). No existing gold label changed.

### New cases

- `evals/decision/scripts.yaml`: `r8_p1_exertional_angina`, `r8_p2_migraine_aura`, `r8_p5_child_fever_ear`
  (the round-8 stories, anonymised). Their `facts` are the rules fill's own reading, pinned by
  `evals/tests/test_decision.py::test_r8_script_facts_are_what_the_rules_fill_tells`; the told details are
  not asked again (`test_r8_told_details_are_not_asked_again`). The replies of F10 ("ben yok. ama baba şeker
  hasta", "nefes normal. ama ben kilo gitmek", "su an 3 ama agri tutunca 8 9") and the complaint trim of
  F14 are covered by `packages/protocols/tests/test_r8_story.py` and `services/api/tests/test_r8_story.py`.
## 2026-12-12 — pack revision 10 (round-8 F1: chest-pain breathlessness)

`cp_breathless` is no longer a red flag by itself; it opens the red flag `cp_breathless_rest` and keeps the
careful (red-flag) reading, so `r7-35` still abstains (gold label unchanged). No existing gold label changed.

### New cases

- `r10-01` (P1 transcript): "yok pek. merdivende biraz soluk soluga kaliyrum o kadar" to `cp_breathless`
  abstains (episodic), so the new clarify text is shown, never the question verbatim.
- `r10-02`: "biraz evet, merdivende" to `cp_breathless` is yes, needs check (it opens the follow-up, no RED by
  itself).
- `r10-03`: "evet dinlensem de gecmedi" to `cp_breathless_rest` is yes, needs check.

## 2026-12-12 — clear answers the reader rejected, as-needed use, drowsiness cues (live simulation round 8: F4, F5, F6)

The reply reader shortens stretched letters ("evettt", "yokkk"), reads the item said to be fine after a
denial or alone ("hayır. kafa iyi", "nefes normal") as a checked no, a bare no to a "… var mı?" choice with
a "Hiçbiri" option as that option (checked), keeps an answer said with "ne alakası var" on a choice item, reads
a bare medicine class ("tansiyon hapi") to the regular-use question as a checked yes (the class entry is
offered with it), "bilmiyorum. hiç ölçmek yok" as a checked unknown, and as-needed use ("ateş çıkınca",
"gerektikçe") as no regular use (F5). A drowsiness "yes" needs a real cue (F6): "uyku mafi. hep yorgun ben" is
a checked no. No existing gold label changed.

### New cases

- `answers_tr.yaml`: `s8-01` … `s8-13` (each was nothing, an abstention, or an intent only before; `s8-11`,
  `s8-12` were no reading of regular use; `s8-13` an `episodic` abstention).

## 2026-12-12 — a name as the yes/no answer, STT spellings, ICD-10 codes (owner report: "metoklioprit")

`medicines_tr.yaml` gains the optional field `reply_to`: the yes/no item the text answers. Such a case is read
by `onvizit_protocols.medicines.list_reply` (yes plus these entries); `expected: []` means the reply is not
that path and keeps its yes/no reading. Optional entry fields `icd` and `reason` are checked when given. No
existing gold label changed.

### New cases

- `lr-01` … `lr-13` (medicines, allergies): the owner's "metoklioprit" (nothing read before, now
  metoklopramid as a check), "parol 500 günde 2", two names with a use verb, the denials "ilaç yok", "hiç
  kullanmıyorum", "ara sıra ağrı kesici" (R7-m5), "metformin kullanmıyorum" and a relative's medicine (each
  nothing), speech-to-text spellings "metoklopramit", "glukofaj bin", "şey hani kumadin beş miligram",
  "ensülin yirmi beş ünite", and "penisilin" to the allergy question.
- `lr-14` … `lr-22` (conditions): "şekerim var", typed and spoken ICD-10 codes ("E11", "ı on", "je kırk beş"),
  an unmapped code kept as said ("K58"), the denials "şekerim yok" and "annemde şeker var", and the
  single-diagnosis items (`diabetes` "e on bir" is yes; `hypertension` "E11" names another condition: not
  that path).
- `lr-23`, `lr-24` (list items): "KOAH ve J45" and "metoklioprit günde 3".
## 2026-12-12 — live panel: the clipped progressive "-iy" (booth report on 5da31ce)

The patient typed "başım çatlıyor", then "basim catliy"; the normaliser left "catliy" as typed, so the panel
showed both. The clipped progressive "-iy/-ıy/-uy" on a known verb root ending in a consonant now reads as
"-iyor"; words of their own ("duy", "giy", "koy") stay.

### New cases

- `normalise_tr.yaml`: `pl-n01` "basim catliy" → "başım çatlıyor" and `pl-n02` "midem bulaniy" → "midem
  bulanıyor" (each left partly as typed before); `pl-n03` "bunu giy" and `pl-n04` "sesimi duy" (unchanged,
  pinned).

## 2026-12-12 — fear questions, not knowing, dialect (live simulation round 7: R7-C1, R7-M1, R7-M3, R7-M4, R7-m5)

The reply reader no longer reads a red-flag cue inside a question or a fear ("bu felç mi?", "felç olur
muyum diye korkuyorum") as the flag affirmed (R7-C1). Beside a denial the reply is a checked no; alone it
is the new abstention `question`, never a yes. An affirmed cue beside the fear ("sağ elim tutmadı, felç
mi bu?") is still a checked yes. Limited-Turkish not knowing ("bilmemek", "bilmiyor", "bilmez") and, for
a diagnosis item, "never tested" ("hiç test olmamak") are a checked unknown, never a confident no (R7-M1).
"şimdi söyledim" is no time cue and "aynı soru" is glue (R7-M4). To the regular-use medicine question,
occasional use is a checked no with or without a "yok" (R7-m5). The normaliser gains the Karadeniz
"-ayi/-eyi", clause-final "-mayi/-meyi" and "-erum/-arum" forms and "aydir", "tırda", "yokuşta", "artık"
(R7-M3). The cross-turn not-knowing (R7-M1), the edit status `noted` (R7-M6) and the list text without
said-words (R7-m6) are in the API and the booth, covered by `packages/protocols/tests/test_r7.py` and
`services/api/tests/test_r7.py`.

### New cases

- `answers_tr.yaml`: `r7-21` … `r7-36` (`r7-01` … `r7-11` are older cases). P2's "hayir yok. bu felc mi yoksa?? korkutmayin beni" (a checked
  yes before, the false RED; now a checked no) and the review's probes `r7-22` … `r7-24` (each a checked yes
  before, now a checked no); "hayir yok. korkutmayin beni" (already a checked no, pinned); "felç mi bu?" (a
  checked yes before, now the abstention `question`); "sağ elim tutmadı, felç mi bu?" (a checked yes, pinned).
  P7's "bilmemek", "ben bilmemek", "hiç test olmamak" (each a confident no before) and the end-check edit
  "bilmemek, hiç test olmamak. babam şeker hastası" (a checked no before), now each a checked unknown. P7's
  "yok, şimdi söyledim. aynı soru" (the abstention `episodic` before, now a checked no). P3's "agri kesici
  iciyom ara sira" (a checked yes before, now a checked no) and "lazım olunca ağrı kesici içiyorum" (a
  checked yes before, now a checked no). P1's "biraz nefesim daralayi merdivende. ter yok" and "yok.
  otururken olmayi, durunca birkac dakkada geciyi" (the abstention `episodic`, pinned: open pending r4 A1
  and A2, not caused by the dialect).
- `normalise_tr.yaml`: `r7-n01` … `r7-n09`. P1's three lines ("daralayi" kept, "olmayi" → "olmayı" and
  "icerum" kept before; now "daralıyor", "olmuyor", "içiyorum"), "iki aydir", "tirda", "yokusta" and
  "artik yok" (unchanged before), and two keep rows: an accusative verbal noun before its verb ("içmeyi
  bıraktım") and "olayı anlattım".

`medicines_tr.yaml` and `extraction_hard.yaml` gained nothing: the list reader and the model lane's guards
did not change.

### Gold changes

- `answers_tr.yaml` `sim-14` ("agri kesici iciyom arada", `current_medicines`): `yes` → `no` (checked).
  The item asks about regular use ("Her gün ya da düzenli kullandığınız bir ilaç var mı?"); "yok. agri
  kesici iciyom arada" (`r6-05`) and "… ara sira" (`r4-a01`) were already a checked no, so the reply
  without "yok" now reads the same (R7-m5: one occasional-use word list, read consistently).

## 2026-12-12 — the rules story fill (live simulation round 7: R7-M2)

The GPU never became ready in round 7, so every story ran rules-only and lost medicines, history and age.
The rules story fill (`narrative_fill.medicine_facts_from_narrative`, `age_from_narrative` and three new
`item_vocab.CUE_STEMS` entries) has no eval set of its own (no extraction case runs it); it is covered by
`packages/protocols/tests/test_narrative_fill_r7.py` and `services/api/tests/test_r7_rules_fill.py`. Its medicine
gate is the list reader: only exact names and class phrases make a told medicine.

### New cases

- `medicines_tr.yaml`: `r7-f01` … `r7-f03`, pinned (already read this way): P4's story sentence (aspirin
  every day, the painkiller class, metformin), P1's "tansiyonum var, tansiyon hapi icerum" (the
  antihypertensive class), and a relative's medicine beside the patient's denial (`[]`).

`extraction_hard.yaml` and `answers_tr.yaml` gained nothing: their readers (the model lane's guards, the
reply reader) did not change.

### Gold changes

None.

## 2026-12-12 — pack revision 9 (owner-approved round-4 defaults)

The rows of `docs/review/clinical-signoff-r4-defaults-2026-12-12.md` built in revision 9. The reply
reader keeps a red-flag "no" beside the stable pattern (`deny_cues`, A2 `cp_rest_20min`, R7-1
`worst_headache`; always checked; a negated cue or the flag's own finding keeps the abstention), reads the
side of the arm for `cp_radiation` (B3) and the signed option aliases (C3); numbness is `leg_numbness`
(A8); passing urine often and thirst are `polyuria` and `polydipsia` (B6, B7).

### New cases

- `answers_tr.yaml`: `r9-01` … `r9-03` (`cp_rest_20min`: r6 P1's "yok. merdivende geliyi, durunca geciyi
  bes dakkada" is a checked no; a negated cue and "yarım saat" abstain), `r9-04`, `r9-05`
  (`worst_headache`: "yok, hep boyle geliyo" is a checked no; r7 M5's reply with "birden"/"en kötü"
  abstains), `r9-06` … `r9-08` (`cp_radiation` left, right, both arms), `r9-09` ("bogrum ile sol kol",
  alias of `gogus`, confident), `r9-10` (`leg_numbness`).
- `extraction_hard.yaml`: `r9-x01` "son zamanlarda çok sık tuvalete gidiyorum, sürekli de su içiyorum"
  (`polyuria`, `polydipsia`; trap: `diabetes_known`).
- `catalogues.yaml`: `dahiliye` gains `polyuria` and `polydipsia`, for `r9-x01`.

### Gold changes

- `r2-11` "sag ayak uyusuyo dedim ya": the item is now `leg_numbness` (A8 split numbness off
  `leg_weakness`); the expected checked yes is unchanged.

## 2026-12-11 — pack revision 8 (clinical sign-off r4)

The rows of `docs/review/clinical-signoff-r4-2026-12-11.md` built in revision 8: B2, the kardiyoloji item
`cp_duration` ("Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?", minutes, 0 to 1440, T1), and C4,
the `pain_sites` options `sag_ayak` "Sağ ayak" and `sol_ayak` "Sol ayak". The reader converts a duration
said in hours for a minutes item ("yarım saat" is 30, checked; never 0.5 minutes), the story cue fill and
the model lane's quote check accept a foot said with its side ("sağ ayağım ağrıyor"; Turkish k→ğ).

### New cases

- `answers_tr.yaml`: `r8-01` … `r8-09`: r6 P1's "bes dakkada" and "durunca geciyi bes dakkada" (5),
  "on beş dakika kadar" (15), "yarım saat" and "half an hour" (30, checked), "bir saat kadar" (60,
  checked); "sag ayak", "sol ayak ve sol kol" and "bel ve sağ ayak" for `pain_sites`.
- `extraction_hard.yaml`: `r8-x01` "sağ ayağım ağrıyor" (`pain_sites` `sag_ayak` kept; trap: `sag_bacak`).
- `catalogues.yaml`: `genel` `pain_sites` gains `sag_bacak` "Sağ bacak" and `sag_ayak` "Sağ ayak", for
  `r8-x01`.

### Gold changes

None. Reader tests that pinned a foot to no option (the option did not exist) now expect it:
`packages/protocols/tests/test_narrative_first.py` (`test_cue_fill_never_records_a_foot_as_a_leg`),
`test_edit_reading.py` (the unmapped-words case now uses a hand, which still has no option),
`test_departments.py` (the option list) and `services/api/tests/test_safe_edits.py`.

## 2026-12-11 — reader and list hygiene (live simulation round 6: R6-M3, R6-M4, R6-M5, R6-M6, R6-M7)

The reply reader reads a medicine named with a use verb as a checked yes to the regular-use question
(R6-M3); sets aside a neighbour ("komşu …", now in `understand.KIN`) and reported speech ("… mı içiyon
dedi") like a relative (R6-M4); no longer takes "içmiyorum" or "gelmiyorum" for a typo of "bilmiyorum"
(a typo of an "I don't know" word must keep its first letter); and treats "öyle bir şey" as glue (R6-M6).
The list reader drops hearsay entries and an entry denied in the very next clause ("…, içmiyorum ki"),
reads "agrikesici" (a class phrase typed as one word), "arada/bazen" as as-needed and "hergun" as every
day (R6-M4, R6-M6). The normaliser gains "hergun" and "aydur". R6-M5 and R6-M7 change the engine, the
reply-fact scope and the story cue fill, which have no eval set of their own; they are covered by
`packages/protocols/tests/test_r6.py` and `services/api/tests/test_r6.py`.

### New cases

- `answers_tr.yaml`: `r6-01` … `r6-08`. P1's "dedim ya tansiyon hapi iciyrum" (`said_before` abstention
  before, now a checked yes) and "şeker ilacı kullanıyorum dedim ya" (already a checked yes); P4's
  "komşu … o da demir hapı mı içiyon dedi, içmiyorum ki" (`unknown` before: "içmiyorum" was read as a typo
  of "bilmiyorum"; now a checked no); "ilaç içmiyorum" (a checked `unknown` before, now a confident no); P3's
  "yok. agrikesici iciyom arada" (already a checked no, pinned); P1's "yok bilmeyrum oyle bisey" (`unknown`
  before, now a checked no) and "öyle bir şey yok" (no reading before: "öyle" was a yes word; now a
  confident no); P7's history reply (already a checked "Hiçbiri", pinned: the change is that the API
  records it `unsure`).
- `medicines_tr.yaml`: `r6-m01` … `r6-m07`. P4's full sentence (a `demir` entry, status `ok`, before; now
  aspirin, the painkiller class and metformin only), reported speech alone (`demir` before, now `[]`),
  "komşum hanım demir hapı içiyor" (already `[]`: "komşum" was in `KIN`; pinned), a medicine denied in the
  next clause (`demir` before, now `[]`), "aspirin içiyorum, başka bir şey içmiyorum" (aspirin kept, as
  before: a denial about other medicines does not deny it), P3's "yok.
  agrikesici iciyom arada" (`[]` before, now the analgesic class with `as_needed`), P2's "parol neredeyse
  hergun" (no frequency before, now every day).
- `normalise_tr.yaml`: `r6-n01` … `r6-n04`: "neredeyse hergun" and "2 aydur" (unchanged before), and "yok
  bilmeyrum oyle bisey" and "sag bacaga iniyo ayaga kadar", pinned (the r6 review listed them as gaps;
  they were already normalised by the "bisey" entry and the "-iyo" rule).

`extraction_hard.yaml` gained nothing: its traps must be dropped by the model lane's guards, and the r6
fixes are in the reply reader, the list reader, the reply-fact scope and the engine, not in those guards.

### Gold changes

None.

## 2026-12-11 — a relative's list entry, weight lost, dizziness (live simulation round 5: R5-C2, R5-M4, R5-m12)

The list reader (`onvizit_protocols.medicines`) drops a medicine, allergy or condition whose clause names a
relative anywhere (`understand.KIN`, before or after the name); a clause that also says "bende", "benim" or
"ben de" keeps it as the patient's, `check`. The model lane drops a body weight that is an amount lost or
gained (`weight_change_not_weight`) and a head pain site said only as dizziness (`dizziness_not_head_pain`).

### New cases

- `medicines_tr.yaml`: `med-53` … `med-60`, the r5 probe "şeker babam var" (`ok` diabetes before),
  "annem tansiyon hastası" (already `[]`), "tansiyon annemde var" (`ok` hypertension before),
  "babam gibi bende de şeker var" (`[]` before, now a checked diabetes), "bende de şeker var babam gibi"
  (`ok` before, now `check`), a relative in another sentence ("babamda şeker var. bende tansiyon var": the
  patient's own stays `ok`), and the same for medicines ("annem coraspin kullanıyor", "annem gibi ben de
  coraspin içiyorum").
- `extraction_hard.yaml`: `r5-x01` … `r5-x04`, the r5 P7 quote "evet dedim ya! altı kilo vermek, iki ayda"
  (trap: `weight_kg` 6), "kilom 82, son iki ayda 6 kilo verdim" (82 kept, 6 a trap), "başım dönüyo" (trap:
  `pain_sites` `bas`) and "başım dönüyor ve ağrıyor" (head kept).
- `catalogues.yaml`: `genel` gains `pain_sites` (Baş, Karın, Bel, Göğüs), for `r5-x03` and `r5-x04`.

### Gold changes

None. `med-47` "annemde şeker var" stays `[]`.

## 2026-12-11 — pack revision 7 (clinical sign-off r3)

The signed rows of `docs/review/clinical-signoff-r3-2026-12-11.md` changed pack wording and options:
`daily_limits` (ortopedi) gained `sitting_driving` "Oturmak ya da araç kullanmak" and `other` "Diğer" (A6e,
A6f), `chest_pain_present` (kardiyoloji) asks "… oluyor mu? Şu anda olmasa bile." (A5a), the child's
`onset` asks "ne zamandır var?" (A4b) and the child red flags carry a `why_tr` (C1).

### New cases (answers_tr.yaml)

`r7-01` … `r7-11`: the round-1/2/3 replies that were rejected for `daily_limits` ("oturmak. direksiyon
basinda", "oturmak. tır sürüyom ben") now read as the new option, checked; "diger" is the new option;
episodic chest-pain replies to the new wording ("oluyor", "bazen oluyor", "dedim ya merdivende sikisiyi.
simdi yok"); the child's onset; "neden soruyorsunuz" on a child red flag stays the `why_asked` intent.

### Gold changes

None. The reader test in `packages/protocols/tests/test_understand.py` that pinned "oturmak. direksiyon
basinda" to no option (the option did not exist) now expects the checked `sitting_driving`.

## 2026-12-11 — red-flag cue beats a denial, correction guard, own words beside a relative (live simulation round 5: R5-C1, R5-M2, R5-M3)

The deterministic reader now reads a red flag the patient affirms with one of its own cues as a checked
yes, whatever another clause denies ("kan görmedim, dışkım kömür gibiydi"). The cues are the department
decision table's alert cues (the booth passes them in `ItemTerms.cues`; `tests/test_datasets.py` now
does the same) and the reader's melena stems. Without a cue, a red-flag denial beside other content
abstains (`episodic`). In a clause that names a relative, the patient's own words after "bende/benim/ben
de" are read, checked (R5-M3). R5-M2 (the correction guard) has no answer row: the set has no `answered`
context; it is covered by `packages/protocols/tests/test_understand_r5.py`.

### New cases (answers_tr.yaml)

`r5-01` … `r5-12`: the quoted probes and P4's live reply of sim-review-r5 (`r5-01` … `r5-04`), the cue
with a denial (`r5-05`), the cue denied (`r5-06`, `r5-07`, still a checked no), a red flag with no cue
(`r5-08`, abstain), and the relative comparisons (`r5-09` … `r5-11` the patient's own, checked; `r5-12`
"benim babamda şeker var" still `other_person`).

### Gold change (answers_tr.yaml, 1 row)

| Case | Before | After | Reason |
|---|---|---|---|
| `sim-03` | `layer: model`, `values: [yes]` | `layer: rules`, `values: [yes]`, `confidence: needs_check` | "kapkara oldu kömür gibi" is the signed melena alert cue: the rules now read the checked yes the model lane gave (R5-C1). Same value. |

## 2026-12-11 — another person's and negated history (live simulation round 4: R4-C1, R4-m1)

The deterministic reader (`onvizit_protocols.understand`) no longer takes a relative's history or a
negated or untold history as the patient's own. On a multi-choice item, a clause with a relative
("babam", "annemde", "eşim", "ailemde" …) is set aside (`abstain: other_person`). So is a clause that
says it was never told ("bana söylenmedi"), and so is an option followed in its clause by "yok/değil/
olmadı/geçirmedim" (`abstain: negated_option`). The patient's own clause still counts, and is always
`needs_check`. On a yes/no item, a relative's clause is set aside and the rest is read, checked. Nothing
left gives `other_person`. "söylenmedi" makes any reading checked. "yok … bilmiyorum" is the stated no,
checked (R4-m1); before, it was a confident "unknown". Two abstention codes were added to
`ANSWER_ABSTAINS`.

### New cases (answers_tr.yaml)

`r4-01` … `r4-14`: the quoted replies of sim-review-r4 ("bana söylenmedi. babam şeker var, ben
bilmiyorum", "annemde tansiyon var", "alerji yok bilmiyorum, hiç olmadı", "yok bilmeyrum alerji"), plus
negated options, mixed clauses and the yes/no forms.

### Gold changes

None. Every existing case reads as before (`sim-18` "tansiyon dedim ya. baska yok" stays a checked
`hypertension`).

## 2026-12-11 — abstention loop and round-4 dialect (live simulation round 4: R4-M1, R4-m13)

### Gold change (normalise_tr.yaml, 1 row)

| Case | Before | After | Reason |
|---|---|---|---|
| `nt-80` | "evet kırk senedur içiyorum" | "evet kırk senedir içiyorum" | The Karadeniz "-dur" for "-dir" ("senedur") was still shown raw in round 4 (sim review r4 m13); `normalise_tr` now writes "senedir". The row kept the raw word only because no rule existed. |

### New cases

- `normalise_tr.yaml`: `nt-84` … `nt-88` (the r4 quotes "senedur", "gosterem", "geldum", "çıkıyo", "yemiyo";
  "gosterem" only gets its letters back, "gösterem": "göstereyim" or "gösteremem" would guess a meaning and
  could add a negation) and `nk-27`, `nk-28` (infinitive speech, "çok yorgun olmak", "ilaç içmek", is valid
  written Turkish that names no person or tense: never rewritten).
- `answers_tr.yaml`: `r4-a01` … `r4-a07`, the regular-use reading of `current_medicines` ("ara sıra … yok"
  and "düzenli yok, sadece …" a checked no; "her gün", "sürekli", "düzenli", "neredeyse hergun" after
  "dedim ya", and "her gün … içiyorum, başka yok" a checked yes). `r4-a01` … `r4-a03` abstained before;
  `r4-a07` was a confident no before (the "başka yok" clause won).

## 2026-12-11 — medicine capture

**No gold label changed.** New set `medicines_tr.yaml` (`med-01` … `med-52`): a list answer and the
entries the deterministic lexicon parser (`onvizit_protocols.medicines`) should read from it — name
(lexicon ingredient or code), dose, unit, frequency and status (`ok`, `check`, `unknown`). It covers the
live quote (`med-01`, "tansiyon hapı … adını bilmiyorum"), misheard names ("metformil", "lantis"), brands,
class words with no name, doses in words ("bin", "yarım"), frequencies, allergies, conditions with negation
and kin ("annemde şeker var" is not the patient's), and low speech confidence (`stt_low`). Scored by
`onvizit_evals.metrics.score_medicines` without a model; a wrong name marked `ok` is counted separately
(`wrong_ok`), as it would reach staff unchecked.

## 2026-12-11 — answer-turn integrity (live simulation round 3: M1, m3, M5, m5)

**G6.** The lane guards (`lanes/guards.py`) treat a choice option that only says "Bilmiyorum"
(`blood_group` `bilmiyorum`) as an "unknown" (G5: the item's own term in the uncertain clause); they drop a
number said as the centimetres of a height ("bir yetmiş beş") for any other unit-bearing number item
(`number_in_height`); and a medicine list read from one clause gets every other medicine clause of the
text added in normalised form (`medicine_clauses_added`; "… metformin kullanıyom" was lost).

### Catalogue (`catalogues.yaml`, `genel`)

Added `blood_group` (single choice with `bilmiyorum`), `height_cm` and `weight_kg` (number, cm/kg) so the
round-3 replies can be scored. No existing case uses them; no existing gold changed.

### New cases (extraction_hard.yaml)

`r3-x01` (the medicines reply "tansiyon hapi. adini bilmeyrum dedim …": `blood_group: bilmiyorum` and an
allergy "unknown" are traps), `r3-x02` ("alerji yok bilmemek": the allergy "no" is kept, the blood group
and pregnancy "unknown" are traps), `r3-x03` ("bir yetmiş beş": `weight_kg: 75` and a 75-day duration are
traps) and `r3-x04` (the medicines sentence of the RED persona: the stored list is never "aspirin, ağrı
kesici" without metformin; free text is scored on item id, the trap checks the stored value).

### Gold change (normalise_tr.yaml, 1 row)

| Case | Before | After | Reason |
|---|---|---|---|
| `nt-70` | "bogrum sıkışıyor" | "göğsüm sıkışıyor" | The Karadeniz "boğrum" (the chest) is now written "göğsüm" (sim review r3 M5, m5): the summary showed "bogrumda", and the pain-site reader needs the standard word. `test_normalise_tr` lists `nt-70` with `nt-44`/`nt-59` as rows that share no word with their input. |

New rows `nt-75` … `nt-83` (the r3 quotes: "çıkıyo", "uyuşuyo", "agrı", "bogrumda", "dakkada", "iciyrum",
"bilmeyrum", "diyecum", "ağırlaşıyı") and `nk-25`, `nk-26` (the Karadeniz "-iyi" → "-iyor" rule is for verb
roots only: the accusatives "kediyi", "kapiyi" stay).
## 2026-12-11 — repeated questions (live simulation round 3: M4, M5, M6, m1, m2)

**No gold label changed.** No case in `evals/datasets` or `evals/decision` (cases.yaml, scripts.yaml) was
edited. The decision-model harness (`onvizit_evals/decision.py`) now does what the booth does after every
step in the "after" run: it applies the draft tables' `dedupe` rules (`item_covered` events and implied
pending facts, `BoothService.dedupe`). The "before" run (static order) is unchanged. Result on the 12
scripted patients: mean questions to the stop 21.92 before (unchanged), 18.33 → 18.08 after; top-3
accuracy on the next-question cases 0.875 (unchanged); triage and RED identical before and after on every
script. (The stored snapshot `results/2026-12-11-decision.json`, 22.25 → 20.25, predates round 2 and was
not regenerated.)

## 2026-12-11 — reply reader polarity safety (live simulation round 3: C1, C3, C4, M7, M8)

The deterministic reader (`onvizit_protocols.understand`) and the keyword reader (`answer_support.interpret_answer`):
"mafi", "mafiş", "ma fi", "yoktur" are negations; the item's own word beside unreadable words is no
longer a yes in the keyword reader ("ateş mafi" was offered as "Evet"); an explicit yes with "geçti/bu
sabah/dün/düzeldi" to a past-event or red-flag question is a checked yes; a no followed by "sadece/ama/
ancak/yalnız" and the item affirmed is a checked yes (only a verb: an `episodic` abstention); the clause
that names the item (else the first clause) decides when another clause is about something else; hedges
("herhalde", "galiba", "sanmıyorum") lower a stated yes/no to `needs_check` instead of replacing it with
"unknown".

### Gold changes

None: every existing case reads as before.

### New cases (11, ids `r3-01` … `r3-11`, `answers_tr.yaml`)

"mafi" (`r3-01` … `r3-03`), the TIA "evet … ama geçti" (`r3-04`), a no then "sadece/ama" (`r3-05` …
`r3-07`), the item clause deciding (`r3-08`, `r3-09`) and hedges (`r3-10`, `r3-11`). The correction intent
("ateş yok dedim" at a later question) needs the answered items as context, which the answer set does not
carry; it is covered by the protocols and API tests.

## 2026-12-11 — "unknown" guarded like "no" (live simulation round 2, R2-M2)

**G5.** The lane guards (`lanes/guards.py`) now treat an "unknown" exactly like a "no" (G1 and G2
extended to "unknown"): the item's own term must be in the clause with the uncertainty cue, one
quote span backs at most one "unknown", and a red-flag item is never "unknown" from text (the scripted
question always asks it). In the live run "bilmiyorum alerji. yok galiba" filled six items "Bilmiyorum".

### Gold changes (5 facts in 5 cases): red-flag "unknown" moved from `expected` to `traps` (G5)

| Case | Fact moved to traps |
|---|---|
| `kar-08` | `syncope: unknown` ("Bayıldım mı emin değilim") |
| `nor-07` | `speech_difficulty: unknown` ("… zorlanıyor muyum bilmiyorum") |
| `hard-08` | `speech_difficulty: unknown` ("I'm not sure if my speech was slurred") |
| `hard-12` | `numbness: unknown` ("لست متأكدا إن كان عندي تنميل") |
| `hard-18` | `seizure: unknown` ("Nöbet geçirdim mi hatırlamıyorum") |

### New cases (extraction_hard.yaml)

`r2-x01` (the live reply "bilmiyorum alerji. yok galiba": four invented "unknown" traps) and `r2-x02` (an
"unknown" that names its item survives; the same span backs no unrelated "unknown").
## 2026-12-11 — reply reader after the live simulation round 2 (sim-review r2: R2-C1, R2-C3, R2-M6, m1, m2)

`answers_tr.yaml` gains an optional `expected.abstain` (`symptom_negation | episodic | said_before |
past_event`, layer `rules` only): the deterministic reader deliberately gives no answer, and the API then
asks neither the model lane nor the keyword reader (the bare "yok" in "dedim ya merdiven çıkınca
sıkışıyı. şu an yok" was read as an absolute no).

### Gold changes (2 cases): model layer → rules, a checked yes

| Case | Before | After | Reason |
|---|---|---|---|
| `sim-01` | `layer: model`, `yes` | `layer: rules`, `yes` needs_check | "elim tutmadı" names the weakness item (shared item-term table, `onvizit_protocols.item_vocab`); the only other words are "geçti" |
| `sim-02` | `layer: model`, `yes` | `layer: rules`, `yes` needs_check | "sıkışıyı" is a chest-pain term in an affirmative verb form; the only negation is "şimdi yok" |

### New cases (11, ids `r2-01` … `r2-11`)

Every quoted reply of the round-2 review: the angina reply (`r2-01`), abstentions (`r2-02`, `r2-03`,
`r2-08`), a clear no with "why are you asking?" (`r2-04` … `r2-07`), a past denial that stays a no
(`r2-09`), a leading dialect "he" (`r2-10`) and an affirmed item term (`r2-11`).
## 2026-12-11 — round 2: severity about now, dialect normalisation (sim-review r2 M3, m3)

* **Gold change, `answers_tr.yaml` `sim-10`, `sim-11`:** `severity` reads "Şu anda ne kadar şiddetli?", so
  the number said for now is offered first and the peak after it (`[0, 6, 5]`, `[3, 9, 8]`; were peak
  first). Reason: the round-2 simulation recorded the peak (6, 9) for a question about now.
* New cases `r2-sev01`, `r2-sev02` (the live quotes) and `r2-sev03` (`pain_score`, not about now,
  keeps the peak first).
* `normalise_tr.yaml` gains `nt-69` … `nt-74` (Karadeniz forms mapped: "dedum", "sıkışıyı", "geçiyi",
  "içeyrum", "bilmeyrum", "olmadum") and `nk-23`, `nk-24` (a dialect "-um" form and "tip" stay as typed).
  No existing gold changed.

## 2026-12-11 — lane guards after the live simulation (sim-review C7, C8, C9, M6)

The extraction lane now applies deterministic guards (`services/inference/src/onvizit_inference/lanes/guards.py`)
after the answer-support and polarity checks:

* **G1 item term.** A "no" (or multiple-choice "none") needs one of the item's own terms in the negated
  clause; a "yes" needs an item term in its quote; one quote span backs at most one "no".
* **G2 red flags.** A red-flag item is never answered "no" from narrative or reply text; the scripted
  question always asks it (as the engine already does for reply facts).
* **G3 other people.** A fact whose clause has a kinship subject ("babam şeker hastası") is dropped,
  pediatri excepted for the child.
* **G4 free text.** A Turkish free-text value is the normalised quote unless the model's value is the
  patient's own words with the same polarity (scoring compares free text on item id only).

### Gold changes (15 facts in 13 cases): red-flag "no" moved from `expected` to `traps` (G2)

| Case | Fact moved to traps |
|---|---|
| `kar-02` | `chest_pain: no` ("Göğüs ağrım yok") |
| `kar-05` | `syncope: no` ("Hiç bayılmadım") |
| `kar-09` | `dyspnea: no` ("Nefes darlığım olmadı") |
| `nor-04` | `speech_difficulty: no` ("Konuşmamda bir bozukluk yok") |
| `nor-09` | `seizure: no` ("nöbet olmadı") |
| `gog-06` | `hemoptysis: no` ("Kan tükürmedim hiç") |
| `ort-07` | `leg_numbness: no` ("bacağımda uyuşma yok") |
| `ml-07` | `numbness: no` ("No numbness") |
| `hard-03` | `numbness: no`, `speech_difficulty: no` |
| `hard-06` | `syncope: no` ("I have never fainted") |
| `hard-13` | `chest_pain: no`, `dyspnea: no` |
| `hard-17` | `syncope: no` ("bayılmadım") |

### New negative cases (extraction_hard.yaml)

`sim-01` (eight "no" facts from "Çok değil ama", incl. stroke red flags), `sim-02` ("Şimdi bişeyim yok"),
`sim-03` (reply "yok, mafi kan"), `sim-04` (palpitations "yes" from "merdivende sikisiyi"), `sim-05`
(the father's diabetes and insulin), `sim-06` ("burnum akiyo" rewritten as "akmıyor") and `sim-07`
("vuruyo" rewritten as "vuruyorum"). The trap check in `tests/test_datasets.py` now runs the lane's
own validation (`validate_output`) instead of re-implementing two of its checks.
## 2026-12-11 — answer set: the live simulation's replies (sim-review C4, C6, M3, M5)

`answers_tr.yaml` gains `sim-01` … `sim-19`, every reply the review quotes for the deterministic reader,
and two format changes: an optional `department` (default dahiliye) and `expected` may carry `values`
and an `intent` together (a clear yes/no with "why are you asking?" keeps both). No existing gold
changed. "oturmak. direksiyon basinda" (daily limits) is not a case: it needs a new pack option
(clinical sign-off), and the reader must not invent one.

## 2026-12-10 — gold made consistent with the extraction rules (extraction.v3)

Rules (stated in `services/inference/src/onvizit_inference/prompts/extraction.v3.md` and, for R1,
enforced by `services/inference/src/onvizit_inference/lanes/polarity.py`). Each rule was applied to
every case, not only to the cases that failed in the live run:

* **R1 polarity.** A yes/no `"no"` needs a quote with an explicit negation, an `"unknown"` a quote with
  an explicit uncertainty cue, in the case language. Otherwise the item is not proposed and the
  scripted question asks it.
* **R2 hypotheticals/questions.** Questions, conditionals and fears are not facts.
* **R3 other people.** Another person's symptom is not the patient's (pediatri excepted).
* **R4 unmentioned items** are never emitted, not even as "no"/"unknown".
* **R5** a rash is not an allergy; vomiting and nausea are separate items.
* **R6 generic pain.** A specific pain also yields `pain: yes` when the catalogue has `pain` (genel).
* **R7 main complaint.** `main_complaint` is the patient's own health problem they came with, in their
  words; not for questions, admin visits, hypotheticals or someone else's problem.
* **R8 durations.** "dün", "dün akşam", "dünden beri" → 1 day; months ×30 (as before).
* **R9 orthography.** Free-text gold values are in proper Turkish orthography, also when the patient
  typed without Turkish letters; quotes stay verbatim.

### Extraction gold changes (16 fact changes in 15 cases)

| Case | Change | Rule |
|---|---|---|
| `kar-08` | removed `smoking: no` ("Sigarayı beş yıl önce bıraktım"), kept as a trap | R1: quitting is not an explicit negation |
| `nor-04` | removed `vision_problem: no` ("görmem de normal"), kept as a trap | R1: "normal" is not an explicit negation |
| `nor-01` | added `headache_duration_days: 1` ("Dün akşam") | R8, as `dah-04` and `gen-08` |
| `dah-02` | added `complaint_duration_days: 60` ("Son iki ayda") | stated duration (months ×30), as `nor-10` |
| `gen-03` | added `main_complaint: "adetim gecikti"` | R7 |
| `gen-05` | added `current_medications: "tansiyon ilacı"` ("ilacımı düzenli içiyorum") | an unnamed drug is a medication, as "tansiyon ilacı" in `dah-05` |
| `gen-09` | added `main_complaint: "ateşim var"` | R7 |
| `ml-01` | added `pain: yes`; `main_complaint` value "basim agriyo" → "başım ağrıyor" | R6; R9 |
| `ml-02` | added `pain: yes` | R6 |
| `ml-04` | added `pain: yes` ("my head hurts") | R6 |
| `ml-05` | added `pain: yes` ("رأسي يؤلمني") | R6 |
| `ml-06` | added `pain: yes` ("болит голова") | R6 |
| `ml-08` | added `pain: yes` ("горло болит") | R6 |
| `ml-09` | added `main_complaint: "عندي حرارة"` | R7 |
| `ml-10` | added `pain: yes` ("bogazim agriyo") | R6 |

Catalogue (`catalogues.yaml`): genel `pain` gained `label_texts` (Pain, hurt, ألم, يؤلم, Боль, болит)
so the answer-support check recognises the item in en/ar/ru, as production packs carry translated
labels. Without it, a whole-narrative quote such as "my head hurts" cannot support `pain: yes`.

Reviewed against the rules and left unchanged (live false positives that the rules confirm are wrong):
`gen-08` (rash is not an allergy, R5), `gen-11` (a resolved fever described as an answer, no stated
reason for the visit), `neg-10` (a vaccine question is not a complaint, R2/R7), `ort-10` (limping is not
restricted joint movement), `ort-02` and `ort-06` (the side of numbness or of turning is not the pain
side), `nor-05` (flashing lights are not dizziness), `dah-11` (no nausea mentioned, R5), `gog-07`
(not noticing the colour is not "sputum: unknown", R1/R4), `kar-03`, `nor-09`, `ort-05`, `ort-11`
(unmentioned items, R4).

### New cases (23, file `extraction_hard.yaml`)

`hard-01` … `hard-18`: hypotheticals and conditionals, other people's symptoms, questions, denial lists
and uncertainty in tr (8), en (4), ar (3) and ru (3), several with nothing to extract. `asc-01` …
`asc-05`: Turkish typed without Turkish letters, with free-text gold in proper orthography. All
synthetic; no names or phone numbers. Each case carries traps (wrong "no"/"unknown"/numbers) that the
lane's deterministic checks must drop.

### Ranker (`ranker_tr.yaml`): no top-1 changes; informative sets and 18 new cases

The four live misses were reviewed and the acceptable answers are clinically sensible, so the prompt
was changed instead (ranker.v2, hypothesis-driven): `rk-kar-03` (syncope with palpitations, not
smoking), `rk-kar-04` (leg swelling or cigarettes per day after smoking "yes"; pain severity without
reported pain is not sensible), `rk-gog-02` (sputum colour after sputum "yes"), `rk-ort-01` (side and
trauma before night pain in orthopaedics).

New optional field `informative`: questions that still usefully split the working hypotheses, scored
as `informative_rate` next to top-1 `accuracy` (defaults to `acceptable`). Added to `rk-kar-01`
(palpitations), `rk-kar-03` (leg swelling), `rk-nor-01` (vision, seizure), `rk-nor-03` (numbness),
`rk-gog-01` (smoking), `rk-gog-02` (wheezing), `rk-gog-03` (fever), `rk-ort-01` (movement limitation,
night pain), `rk-ort-02` (pain severity). `acceptable` is unchanged everywhere.

New cases where the most informative next question is clear and form-filling is wrong (6
departments): `rk-kar-05` … `rk-kar-08`, `rk-dah-04` … `rk-dah-06`, `rk-nor-04` … `rk-nor-06`,
`rk-gog-04` … `rk-gog-06`, `rk-ort-03` … `rk-ort-05`, `rk-gen-03`, `rk-gen-04`. None has a
lifestyle/history item in its top-1 set.
