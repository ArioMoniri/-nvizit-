# Medicine, condition and allergen lexicons

**Status: signed (version 1.0.0).** The pharmacist signed off both files; the sign-off was recorded by
`Vivax Teknoloji` on the clinical owner's instruction on 2026-12-11 (`content/packs/SIGNOFF.md`,
revision 7). Each file carries the record as `signoff: {role, recorded_by, on_instruction_of, at,
revision}`. These files are data for the booth's medicine and condition capture. They are not packs.
Nothing under `content/packs/**` changes with them, and they put no new question in front of the
patient. The sign-off changes no matching: the same text reads the same entries as before.

**Revision 14 (2026-12-13, "full lists + codes").** `medicines_tr.yaml` 1.1.0 gives every ingredient its WHO ATC
code (`atc`) and maps the classes to ATC groups (`class_atc`); `medicines_titck_tr.yaml` (generated from the public
TİTCK licensed products list, see below) adds the licensed brands; `conditions_tr.yaml` 1.1.0 gives every condition
its WHO ICD-10 categories (`icd10`), adds common chronic conditions (bronchiectasis, chronic kidney disease, fatty
liver, cirrhosis, ankylosing spondylitis, heart valve disease) and marks the organ words patients say ("kalp",
"tiroit", "böbrek", "karaciğer", "romatizma", "akciğer") as vague, each listing the `specific` conditions the
booth then offers ("Hangisi? Bilmiyorsanız da olur."). Signed by role only: the medicine files by the pharmacist
and the clinician, the conditions by the clinician, recorded by `Vivax Teknoloji` on the clinical owner's
instruction (`content/packs/SIGNOFF.md`, revision 14). Staff see the codes beside each entry; the patient never
does.

The allergen lexicon (`allergens_tr.yaml`, version 1.0.0) was added on 2026-12-12 and signed the same way
("Sign as before"): the pharmacist's sign-off recorded by `Vivax Teknoloji` on the clinical owner's
instruction on 2026-12-12 (`content/packs/SIGNOFF.md`, "Allergen lexicon and allergy recall"), `signoff:
{role, recorded_by, on_instruction_of, at}` (no `revision`: no pack revision goes with it).

**Allergen lexicon v1.1.0: draft.** Brand and product names patients say instead of the category ("yumos" →
Yumuşatıcı, "Omo" → Çamaşır deterjanı, "Koleston" → Saç boyası, "Nutella" → Fındıklı kakao kreması), added on the
clinical owner's request of 2026-12-12 (the live "yumos" report). Brand names are aliases for matching only; the
entry shows its category name with the patient's word ("Yumuşatıcı (yumos)") and is never advice. The
pharmacist's sign-off of 1.1.0 is not recorded yet (`content/packs/SIGNOFF.md`, "Allergen lexicon v1.1.0"):
`status: draft`, no `signoff`. A draft reads exactly as a signed file.

| File | What it holds | Version |
|---|---|---|
| `medicines_tr.yaml` | about 220 active ingredients common in Turkish primary and secondary care (Turkish spelling, a few international spellings as aliases), their class, the very common Turkish brand names that map to them, and the lay class words patients say instead of a name ("tansiyon hapı", "ağrı kesici") | `version` in the file |
| `conditions_tr.yaml` | about 50 common chronic conditions with lay Turkish words ("şeker" → diyabet, "tansiyon" → hipertansiyon, "sara" → epilepsi) | `version` in the file |
| `medicines_titck_tr.yaml` | generated, not edited by hand: the brands of the licensed, not suspended products of the TİTCK "Ruhsatlı Beşeri Tıbbi Ürünler Listesi" (source URL, date and sha256 in the header), as further names of a hand ingredient (`extends`; the hand entry stays authoritative) or of a TİTCK ingredient classed by its ATC code (`ingredients`); `not_names` lists frequent words a TİTCK name would otherwise read. Run `scripts/gen_titck_medicines.py` (see its docstring) to refresh it; the raw Excel file is never committed. TİTCK names are matched more strictly than the hand list: an exact name of at least 5 letters, and a name heard a little differently only when the hand list has nothing, the word has at least 7 sounds and differs by one, and always asked, never taken | `version` in the file (the list's date) |
| `allergens_tr.yaml` | about 90 allergens common in Türkiye in five categories (`food`, `environment`, `contact` for contact and household products, `drug_class`, `other`), each with regional and colloquial aliases ("pamador", "pomidor", "frenk" → Domates; "fistik" → Yer fıstığı; "toz" → Ev tozu) and, from v1.1.0, the brand and product names patients say instead of the category ("yumos", "Vernel" → Yumuşatıcı; "Omo", "Ariel" → Çamaşır deterjanı; "Ace", "Domestos" → Çamaşır suyu; "Koleston" → Saç boyası; "Nutella"; "yoğurt" → Süt); a drug class the medicine lexicon already reads names its ingredient (`medicine:`) and is never matched here | `version` in the file (1.1.0, draft) |

## Source

`medicines_titck_tr.yaml` is generated from the public TİTCK list (above). The hand-written files were
assembled from general knowledge of Turkish primary and secondary care practice. It is **not**
taken from a licensed drug database (İTS, SGK, a pharmacopoeia). Brand names are listed only where
the author was confident they are real and sold in Türkiye; when in doubt a brand was left out. The
pharmacist's sign-off (revision 7) took both files out of `draft`. Missing names are expected: an
unknown name is never a problem for the patient, who is then asked to type it.

## Changing a signed lexicon

Any change (a name, an alias, a brand, a class word) bumps `version`, sets `status: draft` and removes
the `signoff` record until the pharmacist signs the new version; record that sign-off in
`content/packs/SIGNOFF.md`. The loader refuses `status: signed` without a `signoff` record and a
`signoff` record on a draft. Never add a signature on someone's behalf.

## What they are for

- `onvizit_protocols.medicines.parse_medicines`, `parse_allergies` and `parse_conditions` read the
  patient's list answer (`medicine_list`, `allergy_list`, `chronic_illness_list`) into entries: what was said, the
  lexicon name and ingredient, the dose, unit and frequency the patient stated, and how the name
  matched (`exact`, `fuzzy`, `unknown`) with a score.
- The allergy list reads the allergen lexicon first (an allergen said exactly, with Turkish endings and
  final-consonant softening: "fıstığa", "köpeğe"), then the medicine lexicon as before (drug allergies:
  "penisilin", "Augmentin", "ağrı kesici"); a word heard a little differently goes to the lexicon whose name is
  closer, with the medicines' safeguards. An allergen entry carries its `code`, `category` and `display`, the
  name with the patient's own word when it is another word ("Domates (pamador)"). A word neither lexicon
  knows gives no entry: the answer keeps the patient's text, and `unmatched_parts` keeps every part of a list
  answer no entry names, exactly as typed, for the staff handoff ("hastanın sözleri (sözlükte yok)"), so
  nothing the patient said is dropped because the lexicon has no match.
- The booth shows each entry as a chip. A fuzzy or unknown name is never stored silently: the
  patient confirms it, corrects it (typing, with lexicon spellings to tap) or says they do not know.

## What they never do

- Never suggest a drug or a dose, never judge a dose (a "1000 mg" is kept as said, however large).
- Never fill an item, change triage or reach the signed document: the confirmed answer text stays in
  the pack's free-text item; the structured entries are for staff only.
- Never logged: drug names, doses and patient text stay out of logs and metrics (counts and reasons
  only).

## Replay (P15)

The lexicon `version` and every entry's match result are recorded in the `answer_recorded` event
(the names themselves are in the vault, referenced from the event). A replay reads them back and
never re-matches against a newer lexicon.

## Format

```yaml
schema: onvizit.lexicon.medicines/1
lexicon: medicines_tr
version: "1.0.0"           # bump on every change
status: signed             # "draft" until the pharmacist's sign-off is recorded
signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}
language: tr
classes: [antihypertensive, ...]
class_hints:               # lay words instead of a name; cue: true needs "ilaç/hap/iğne" after it
  - {phrase: "tansiyon", class: antihypertensive, cue: true}
ingredients:
  - {name: metformin, class: antidiabetic, atc: A10BA02, aliases: [], brands: [Glifor, Glucophage, Matofin],
     brand_aliases: {Glucophage: [glukofen, glikofen]}}   # optional (1.0.2): read and shown as the brand
class_atc:                 # 1.1.0: the ATC groups of each class (longest prefix wins; TİTCK entries are classed by it)
  antidiabetic: [A10B, A10X]
```

```yaml
schema: onvizit.lexicon.conditions/1
lexicon: conditions_tr
version: "1.0.0"
status: signed
signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}
language: tr
conditions:
  - {code: diabetes, name: Diyabet, icd10: [E10-E14], synonyms: [diyabet, şeker, şeker hastalığı]}
  - {code: heart, name: Kalp hastalığı, icd10: [I51],     # 1.1.0: `specific` makes it vague: "Hangisi?"
     specific: [coronary, heart_failure, arrhythmia, valve], synonyms: [kalp, kalp hastalığı]}
```

```yaml
schema: onvizit.lexicon.allergens/1
lexicon: allergens_tr
version: "1.1.0"
status: draft              # 1.0.0 was signed; 1.1.0 awaits the pharmacist's sign-off
language: tr
categories: [food, environment, contact, drug_class, other]
allergens:
  - {code: tomato, name: Domates, category: food, aliases: [domates, pamador, pomidor, frenk]}
  - {code: fabric_softener, name: Yumuşatıcı, category: contact, aliases: [yumuşatıcı, yumoş, vernel, softlan]}
  - {code: cosmetics, name: "Kozmetik (krem, makyaj)", category: contact, aliases: [kozmetik, nivea]}  # quote a name with a comma
  - {code: penicillin, name: Penisilin, category: drug_class, medicine: penisilin}  # read by medicines_tr
```

The loader (`onvizit_protocols.medicines.load_lexicons`) validates the files (the allergen file only when it
is there; it refuses an allergen alias the medicine lexicon already reads); the schema test is
`packages/protocols/tests/test_medicines.py` and `packages/protocols/tests/test_allergens.py`.

## Medicine clarification checks (`medicine_checks_tr.yaml`)

**Status: draft (version 1.0.0)** until the pharmacist's sign-off is recorded. Behind
`ONVIZIT_MED_CLARIFY`. Small, deterministic data for `onvizit_protocols.medicine_clarify`:

| Key | What it holds |
|---|---|
| `indications` | the fixed "Ne için kullanıyorsunuz?" answer codes (tansiyon, şeker, ...) and the classes each fits |
| `prescribers` | the fixed prescribing-department codes and the classes each usually prescribes |
| `forms`, `ingredient_forms` | the usual form (oral, injection, inhaler, liquid) of a class or an ingredient |
| `max_times_per_day` | a class taken at most N times a day (statin: 1) |
| `allergy_groups` | a drug allergy group (penicillin, NSAID): its drug allergens by their `allergens_tr.yaml` code (the allergen lexicon is the one source of drug allergens; the loader refuses an ingredient it already gives), plus the further ingredients or classes of the group |
| `condition_checks` | a class against a told chronic condition (NSAID with gastritis/ulcer, kidney disease, heart failure) |
| `symptom_checks` | (1.2.0, pack revision 16) pack items answered or told yes (blood in vomit or stool) against classes (antiplatelet, NSAID, anticoagulant); (1.3.0, pack revision 20) a weight gain in a short time (`weight_gain`) against the class diuretic |

Uses: a pick the patient's answers do not fit (use, department, times a day, form) is never confirmed;
the medicine is re-offered or stored unconfirmed with a staff note ("... uyuşmuyor — doğrulayınız").
The allergy and condition rules give staff-only "Doktor dikkatine" lines in the handoff: never shown to
the patient, never used in triage, no advice. A broader interaction engine is out of scope. The loader
(`medicine_clarify.load_checks`) refuses a class, ingredient or condition the lexicons do not have, any
change to the fixed code lists, and the same status/signoff mismatch as the lexicons; the tests are
`packages/protocols/tests/test_medicine_clarify.py`.

## Body sites (`body_sites_tr.yaml`)

**Status: draft (version 0.2.0)** until the clinical owner's sign-off is recorded (the loader refuses
`status: signed` without `signoff`). Built from the doctor panel's design input (2026-12-12) for the live
bug "a complaint told without a body site is never localised". Deterministic data for
`onvizit_protocols.body_sites` (`load_body_sites`), read by `narrative_fill.site_facts_from_text`,
`narrative_fill.site_unsupported`, `understand` (site replies, restatements) and the API's site note:

| Key | What it holds |
|---|---|
| `symptoms` | the generic symptom words (pain, rash, swelling, numbness): never a site, never a site item alone |
| `sites` | canonical site codes with a neutral `label_tr`, colloquial, dialect, misspelt and vulgar forms, look-alikes (`not`), the symptoms each is read with (`applies`), limbs (a side may be said), ambiguous forms (`ask`, `fill_as`) |
| `fills` | which pack items and option codes a site gives (only codes the signed packs have; a site with none gives "Diğer"/"Başka bir yer" as a pending told fact, never another site) |
| `generic` | what a symptom with no site still tells ("ağrım var" → `pain_present` yes) |
| `asks` | the booth's own site questions (ONVIZIT_SITE_ASK, default off): option keys and their sites; the draft texts are the patient-web `siteAsk` i18n |
| `unspoken` | vulgar forms: matching data only, never shown, spoken, quoted to staff or put in a summary (the neutral label stands in) |

Everything it gives is a pending told fact the patient checks at the end (P2); it never fills a red flag
or a derived item, and the log carries every fact and the site note, so replay never reads it (P15). Tests:
`packages/protocols/tests/test_localise.py`; eval set `evals/datasets/localise_tr.yaml`.
