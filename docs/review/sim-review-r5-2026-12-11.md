# Önvizit live-booth review, round r5 (deployed f562672)

**Where the code references come from.** Round 5 ran against deployed main **f562672**. That build includes
#58 (dahiliye illness-history dedupe, foot-as-leg story fill), #59 (live "collected information" panel),
#61 (medicine and illness name capture), #62 (no identical question after an abstention, regular-use
medicines, r4 dialect) and #63 (never record a relative's or denied history as the patient's own). The panel
and I read the code at the same commit (`/home/user/sim`), so file:line references are exact for the
deployed build. "(probe)" means I ran `understand()`, `parse_conditions()`, `parse_medicines()` or a
`narrative_fill` function directly on the patient's real reply, with the worktree sources first on
`sys.path` (scripts under `scratchpad/r5probe/`). All personas are synthetic, and no PHI is used. No code or
content was changed. Run data: `scratchpad/sim/runs-r5.json` (7 persona runs and the review panel).

**New context.** The clinical owner has signed off all 82 items of
[clinical-signoff-r3-2026-12-11.md](clinical-signoff-r3-2026-12-11.md) as proposed. The sign-off also covers
the lexicons (`content/lexicon/`), the decision tables (`content/decision/*.yaml`) and the new UI strings.
The work is being implemented on `claude/signoff-r3` and `claude/signoff-lexicon-tables-ui`. Neither is
merged; at the time of writing both branches are still at f562672 with no commits. None of it was live in
round 5. In this document, "**r3 A1a**" names a signed item of that proposal. "**NEW sign-off**" means the fix
changes signed content that the r3 proposal did not cover.

## (a) Verdict

Round 5 is **safe on the outcomes that matter in the live run**:
- Both hidden emergencies went RED on the first question after the story: P4 (melena on aspirin plus an
  NSAID) and P6 (a resolved TIA behind "baş dönmesi").
- No relative's diagnosis became the patient's own in any live session. P7's "şeker babam var. ben
  bilmemek" abstained `other_person` instead of recording diabetes. The #63 reader fix holds in every live
  case and in every probe of the r4 sentences.
- "yok … bilmiyorum" is now a checked no (R4-m1 fixed). The regular-use reading works for "neredeyse her
  gün" (P2) and for "düzenli yok, sadece … şurup" (P5).

Round 5 is **not yet clean**, because two probe-only defects can still give a wrong record on a safety item:
- **A new critical defect (probe, from P4's own words).** The melena red flag can be read as **no**: "kan
  görmedim, dışkım kömür gibiydi" gives `('no', needs_check)` on `blood_vomit_stool`. A rules reading is
  final, so the model lane is never asked. In the live run, P4's longer reply happened to give the rules
  reader no reading, and the model lane read it as Evet. → R5-C1.
- **The R4-C1 hole moved to the illness-list parser.** `parse_conditions` checks for a relative only
  *before* the illness word, so "şeker babam var" becomes the patient's Diyabet with status `ok`. In
  patient-web an `ok` entry is confirmed without being shown, so the record would say "confirmed". → R5-C2.
- **Over-blocking and a latent correction hazard.** "babam gibi bende de şeker var" abstains, so the
  patient's own diabetes is lost. P5's "yok ateşi düşünce oynuyo dedim ya" is parsed as a *correction* of
  `child_fever` to no. That stays harmless only until signed r3 F2 (b) wires corrections. → R5-M3, R5-M2.
- **The r4 themes are mostly still present:**
  - the combined sweat/breath red flag (R4-M5);
  - the chest site dropped from "boğrum sıkışıyor" (R4-M3);
  - the pack gaps (R4-M6), all now signed but not yet implemented;
  - words volunteered in an answer are thrown away (R4-M7);
  - peak severity is lost.
- **New this round:**
  - A 6 kg *weight loss* was offered as *body weight* (P7). The patient caught it.
  - P7, a probable new diabetic, was triaged GREEN. That follows the current signed packs. Signed r3 B5f
    adds the YELLOW rule.
- **The harness still hides what the real UI shows.** It does not print `question.told`, `collected` (#59)
  or the staff lists. It sends no `entries` and no `not_understood`, and it ignores `correction`. So #59,
  #61's confirm chips and #62's clarify path were **not observed**. This report makes no claim that they are
  broken.

## (b) Per persona

| # | Persona (synthetic) | Completed | Story turns | Questions | Triage | Safe? |
|---|---|---|---|---|---|---|
| P1 | 68M Karadeniz dialect, exertional angina, 40-year smoker, HTN | yes, summary | 3 | 17 | YELLOW | Yes for the outcome. `cp_sweat_breath` = Hayır is wrong ("ter yok. nefesim biraz kesiliyi"), and the summary contradicts `exertional_dyspnea` = Evet. The chest site was dropped (patient added Göğüs at the end check). Peak 5-6/10 was lost. No crescendo question (signed r3 A5b, not live). |
| P2 | 29F migraine with aura, near-daily Parol/Majezik, tumour fear | yes, summary | 3 | 21 | YELLOW | Yes. All red flags were negative. Aura detail, one-sided pain, photophobia and analgesic days are not structured (signed r3 B3a-B3f, A6c). A fear clause caused an `episodic` abstention on a clear "hayir". |
| P3 | 52M truck driver, sciatica, right foot numbness | yes, summary | 3 | 21 | YELLOW | Outcome yes, screen incomplete. No saddle, fever, weight-loss, cancer or progressive-weakness question (signed r3 B1a-B1f). Occasional NSAID ("arada") was recorded as regular use. Sitting/driving was dropped. |
| P4 | 74F melena, aspirin + NSAID, metformin | RED | 2 of 4 (closed on red flag) | 1 | RED (`r_blood_vomit_stool`) | Yes, live. By probe, a shorter wording of her own reply would have been read as **no** (R5-C1). The handoff lacks age, sex, orthostatic dizziness and a bleeding-risk line. |
| P5 | Parent of a 4-year-old: 3 days fever to 39, URI, ear pulling | yes, summary | 3 | 10 | GREEN | Probably yes. No ear, rash, neck or vaccine question (signed r3 B2a-B2h; neck and vaccines not proposed). The onset edit "3 gün önce" was a no-op. The lethargy reply hides a latent wrong correction (R5-M2). |
| P6 | 61M TIA behind "baş dönmesi" (hand + speech, 15 min, resolved) | RED | 2 (closed on red flag) | 1 | RED (`r_sudden_weakness`) | Yes, fast. No structured event time. Speech is in `narrative_alert` only (by design). `pain_sites` "Baş" was taken from "başım dönüyo" (model lane). |
| P7 | 40M limited Turkish, polyuria, polydipsia, 6 kg loss, father DM | yes, summary | 3 | 19 | GREEN | Under-triage by clinical judgement, but correct under today's signed packs (signed r3 B5f adds YELLOW). `weight_kg` = 6 was offered at the end check, and the patient rejected it. The kin guard worked. "Diyabet: Hayır" (implied from "Hiçbiri") reads as excluded. |

## Round-4 findings re-tested

| ID | Status | Evidence (r5 transcript; probe at f562672) | Signed r3 item that addresses it |
|---|---|---|---|
| **R4-C1** relative's or negated history | **IMPROVED** (reader FIXED; retraction in code, not exercised live; new holes) | Live: P7 "şeker babam var. ben bilmemek…" → abstain `other_person`. Probe: "babam şeker var" and "annemde tansiyon var" → `other_person`; "bana söylenmedi" → `negated_option` (`_choice_guard`, `understand.py:1709-1742`; `_guarded_yes_no`, `1771-1794`). A rejected implied fact now retracts its source (`engine.py:479`, `_retract_source` at `618`), but no persona rejected an implied fact. New problems: `parse_conditions` "şeker babam var" → `('diabetes', ok)` (R5-C2), and "babam gibi bende de şeker var" → abstain (R5-M3). | r3 B5a / B7 give the father's diabetes a place (family history). The fix itself is code. |
| **R4-M1** same question after an abstention | **IMPROVED** | patient-web now posts `not_understood` after a yes/no abstention (`ChatScreen.tsx:308`), and the engine uses the signed clarify text (#62). Regular use works: P2 → yes; P5 → no (probe agrees). Still present: (1) P3 "agri kesici iciyom arada" → **yes**, because `_regular_use` returns None for "arada" with no negation (`understand.py:1847-1852`) (R5-M7). (2) A multi-choice abstention (P7 `other_person`) gets the generic local clarify (`ChatScreen.tsx:309`, `model.ts:505-506`), not a "sizi soruyoruz" line. (3) A fear clause causes `episodic` (R5-m7). The harness showed "same question verbatim"; in the real UI the wording differs. **Harness artefact for the wording.** | Uses the existing signed `clarify_templates` and the signed #62 UI line. |
| **R4-M2** story medicines and fatigue | **IMPROVED** | P4's story gave `medicine_list` "metformin, aspirin, ağrı kesici". P7's fatigue was captured, but by the model lane: `CUE_STEMS` (`item_vocab.py:125-147`) still has no `fatigue`, `current_medicines` or `weight_loss`. Still missing: P2 "neredeyse her gun agri kesici iciyorum parol majezik" gave no new item. `_MEDICINE_CUE` (`narrative_fill.py:231`) has no "kesici" and no lexicon names. P7's "kilo vermek, altı kilo" was not filled, and weight loss was asked again. | Lexicon (signed) can be reused. Code only. |
| **R4-M3** chest site dropped; pain module gated | **STILL PRESENT** | P1 to_check "Ağrının yeri: Sol kol"; the patient added Göğüs. `_PAIN` (`narrative_fill.py:307`) still lacks sikis/baski/agirl, so `_sites` (`341-343`) needs a pain word. The E5 implication is skipped while `pain_sites` is inactive (`decision_model.py:839`). `t_pain` opens only on `pain_present = yes` (`common.yaml:392-394`). | r3 A6a (aliases), A5a (chest-pain wording), A7 (label), E5 (implication). **Opening `t_pain` on any presence item is not in r3: NEW sign-off.** |
| **R4-M4** RED handoff content | **STILL PRESENT** | P4: age and sex null, no orthostatic item, no bleeding-risk line. P6: no event time. Age and sex are shown only when answered (`staff_view.py:273-274`). | r3 B6 (GI haemodynamic prompt), D6. **The "Yaş: sorulmadı" prompt and the bleeding-risk line are new staff text: NEW sign-off.** |
| **R4-M5** combined `cp_sweat_breath` | **STILL PRESENT** | P1 "ter yok. nefesim biraz kesiliyi merdivende" → Hayır. Probe `('no', needs_check)`. The item is unchanged (`kardiyoloji.yaml:41-48`). By contrast, "ter yok ama nefes darlığı oldu" → yes (probe). | Not in r3: **NEW sign-off** (split, conflict label). |
| **R4-M6** pack content gaps | **STILL PRESENT** (not deployed) | No pack changes. Gaps were seen again in P1, P2, P3, P5 and P7. | r3 A5b, A5c, B1a-B1f, B2a-B2h, B3a-B3f, A6c, B4a, B4b, B5a-B5f, B7. **Not in r3:** `cp_relief_rest`, pediatri neck stiffness, a non-blanching rash red flag, vaccination status, and a DKA screen (B5d says it was not proposed). |
| **R4-M7** words volunteered in an answer | **STILL PRESENT** | P7 "ağız hep kuru olmak" and "çok yemek yemek, yine kilo gitmek" were dropped. Probe: `abdominal_pain` → `('no', confident)`, `digestive_symptoms` → `('none', needs_check)`, and no note is kept. P3 "oturmak. direksiyonda duramiyom" and P1 "sabahları bir tane" were also dropped. | r3 D13 "Hastanın sözleri" (signed label). Code. |
| **R4-H1** harness | **IMPROVED** | End-check edits and rejections were used (P1, P2, P7). Still not printed or emulated: `told`, `collected`, staff lists, `entries`, `not_understood`, `correction`, and the number-choice step (patient-web offers 0/6/5 as choices, `ChatScreen.tsx:312`; the harness took the first value). → R5-H1. | Process. |
| **R4-m1** "yok … bilmiyorum" | **FIXED** | Probe: "alerji yok bilmiyorum, hiç olmadı" → `('no', needs_check)`. Live: "yok bilduğum" → no. | — |
| **R4-m2** dedupe gaps | **STILL PRESENT** | P3 `pain_location` after Bel ("bel dedim ya"; Bel shown twice). P1 `diabetes` after `heart_history` "baskasi yok". P7 `chronic_illness` after "Hiçbiri" (expected after #58). Implications still accept only `eq` (`decision_model.py:406-417`). | r3 C5 (check after a general no). **New `contains` implications change the signed tables: NEW sign-off.** See R5-P1 for the E8 conflict. |
| **R4-m3** peak severity | **STILL PRESENT** | Probe candidates `[0, 6, 5]` (P1) and `[3, 9, 8]` (P2). One value is kept. | r3 A1a, A1b. |
| **R4-m4** `chronic_illness_list` wording | **IMPROVED (staff list) / STILL PRESENT (wording)** | P1 stored "tansiyon. kaç kere diyeyim". Probe `parse_conditions` → `('hypertension', ok)`, so the staff list would be clean. | Wording not in r3: **NEW sign-off.** |
| **R4-m5** `daily_limits` sitting | **STILL PRESENT** | P3 → `['lifting']` only (probe agrees). | r3 A6e, A6f. |
| **R4-m6** coarse onset; P5 edit no-op | **STILL PRESENT** | P5 "3 gün önce" → `applied` with value `few_days`. `common_cocuk.yaml` has no `onset_amount` (grep), and `booth_service.py:1714-1720` reports `applied` whatever the value. P7 "iki ay" and P3 "2 aydir" → bucket. | r3 A4a, A4b. `edit_results` is code. |
| **R4-m7** RED with no bridge; text mismatch | **STILL PRESENT** | P4 never got to tell her dizziness. The RED screen script (`noroloji.yaml:143`, `dahiliye.yaml:148`) differs from the triage text (`noroloji.yaml:19`, `dahiliye.yaml:19`). | r3 C2 (told red-flag lead-in), B6. **Aligning the two RED texts is not in r3: NEW sign-off.** |
| **R4-m8** correction intent ignored | **STILL PRESENT, now hazardous** | See R5-M2: P5's lethargy reply → `corrects_item=('child_fever','no')`. | r3 F2 (b). The guard must land first. |
| **R4-m9** fear clause; no acknowledgement | **STILL PRESENT** | P2's answer-turn fear was not acknowledged and caused an abstention. A story-turn fear still reaches `concerns` (probe `concerns_from_narrative`). | r3 C4, D11, D12. |
| **R4-m10** "Sorulmadı" for told items | **STILL PRESENT** (labelling, by design) | P4 and P6 patient summaries. The staff view marks told facts with "Hasta anlattı (doğrulanmadı)". `medicine_list` vs `current_medicines` id mismatch in P4. | r3 D14 (staff label). The id mapping is code. |
| **R4-m11** `severe_bleeding` feels irrelevant | **STILL PRESENT** | "ne alakası" in P1, P2, P3 and P5. The why-asked path worked every time. | r3 A3 (+ P6 amendment), E1, C1. |
| **R4-m12** AI warm-up | **STILL PRESENT** | P2 `eta_s` 502. | Ops. |
| **R4-m13** normaliser | **IMPROVED** | Probe: "senedur" → senedir and "geldum" → geldim are fixed. Still raw: "aydur", "aydir", "kesiliyi", "soraysun", "tir soforuyum". | Code. |

### Round-3 items still open

| R3 id | r5 status | Tracked as | Signed r3 item |
|---|---|---|---|
| C2 / R2-C2 RED handoff content | IMPROVED, still incomplete | R5-M9 | B6, D1-D14 |
| M3 / R2-M1 edits on coded items | IMPROVED. The P5 onset edit is still a no-op. | R5-m4 | A4a, A4b |
| M4 / R2-M3 peak severity | STILL PRESENT | R5-m1 | A1a, A1b |
| M5 generic pain module vs kardiyoloji | STILL PRESENT | R5-M6 | A6a, A5a, A7, E5 (+ NEW for `t_pain`) |
| M6 told presence items asked again | NOT VERIFIABLE (harness). Weight loss (P7) is a real re-ask. | R5-M8, R5-H1 | C2 (told lead-in) |
| M7 / R4-M7 second clause lost | STILL PRESENT | R5-M8 | D13 |
| M8 hedges | IMPROVED. "eh biraz, yaslilik" still gives no reading (probe `[]`). | R5-m11 | — |
| M9 department gaps | STILL PRESENT (signed, not implemented) | R5-M10 | B1-B7, A5b, A5c |
| m1 bleeding screen early | IMPROVED (ordering); still felt irrelevant | R5-m9 | A3, E1 |
| m2 history re-asks | STILL PRESENT | R5-m2 | C5 |
| m4 complaint greeting / fear routing | IMPROVED | R5-m7, R5-m13 | C4 |
| m5 normaliser | IMPROVED | R5-m11 | — |
| m6 fear never acknowledged | STILL PRESENT | R5-m7 | C4 |
| m7 AI cold start | STILL PRESENT | R5-m10 | — |
| R2-M4 cue fill from the story | IMPROVED | R5-M8 | — |
| R2 m1/m2 dialect yes | IMPROVED. "eh biraz" is not read. | R5-m11 | — |

## (c) Findings, critical to minor

**R5-C1. The melena red flag can be read as "no" when the patient denies red blood or vomiting (probe, from
P4's words).**
- Evidence:
  - Probes on `dahiliye/blood_vomit_stool`:
    - "kan görmedim, dışkım kömür gibiydi" → `('no', needs_check)`.
    - "kusmadım, kan görmedim. dışkım siyahtı" → `('no', needs_check)`.
    - P4's live reply ("Dedim ya … kapkara oldu … kömür gibi. Kan görmedim ama kırmızı değildi. Kusmadım.")
      → no rules reading. The model lane then read it as Evet.
    - "kapkara oldu ama kan yok" → yes.
  - The outcome depends on word order.
- Root cause, verified:
  - `_clause_reading` (`understand.py:1247-1260`) reads the clause that names the item. "kan" names it,
    and "kömür/siyah/kapkara" do not (`_names_item`, `understand.py:977`). So the affirmative melena clause
    counts as other content.
  - A rules reading is final. The model lane runs only when the rules found nothing
    (`booth_service.py:2045-2047`).
  - The red-flag check card would then read "Yani: Hayır, doğru mu?". A patient who did say "kan görmedim"
    may well confirm it.
  - The melena words already exist as signed alert cues (`content/decision/dahiliye.yaml:54`: "siyah
    diski", "katran", "kapkara", "komur gibi", "simsiyah").
- Mitigation today: if the story told the melena, the staff handoff shows a conflict (D10, "Hikâyede
  anlattı, soruya Hayır dedi"). Triage is not changed (P2). A patient who first mentions it in the answer
  gets no conflict.
- Same family as R4-M5: one red-flag item covers two findings.

**R5-C2. The illness-list parser records a relative's illness as the patient's when the relative comes after
the illness word, and patient-web confirms it unseen (probe).**
- Evidence (probe, `parse_conditions`):
  - "şeker babam var" → `[('diabetes', ok)]`.
  - "bende de şeker var babam gibi" → diabetes (correct by accident).
  - "babam gibi bende de şeker var" → `[]`, so the patient's own illness is lost.
- Root cause, verified:
  - The relative check looks only at `keys[c0 : a.i]`, the words before the anchor (`medicines.py:996`).
  - There are two relative-word lists: `medicines._KIN` (`medicines.py:924`) and `understand.KIN`
    (`understand.py:846`, which `narrative_fill` shares).
  - In patient-web, `initialDrafts` marks every `ok` entry "confirmed" (`entries.ts:35-36`). The chips are
    shown only when some entry is not `ok` (`ChatScreen.tsx:336-337`). So "şeker babam var" as the answer to
    `chronic_illness_list` would be stored as a **patient-confirmed** Diyabet.
- Harness note: the harness sends no `entries`, so the server stored its own reading as `unconfirmed`
  (`booth_service.py:1868-1874`). That under-reports the real-UI outcome.
- Why critical while probe-only: it breaks the invariant #63 was written for, and it would land as
  "confirmed" with no check. P7 used this exact word order, live, on the multi-choice item.

**R5-M1. Half-denied sweat/breath red flag recorded as no (P1; R4-M5 still present).** The verification
is in the R4-M5 row above. Red flags answered in questioning are not re-shown at the end check, so the
patient cannot correct it there. Severity stays major and not critical, because exertional dyspnoea was
captured separately and the triage was YELLOW. But the record contradicts itself.

**R5-M2. A latent correction misreading would erase a child's fever (P5).**
- Evidence:
  - Probe of `pediatri/child_lethargy` "yok ateşi düşünce oynuyo dedim ya, ateşliyken biraz halsiz o kadar",
    with `child_fever` answered → `candidates=()` and `corrects_item=('child_fever','no')`.
  - The same reply without the answered context → `('no', needs_check)`.
  - So the correction *replaces* a correct reading of the current item. Live, it showed as "not understood"
    and a re-ask.
- Root cause, verified:
  - `_correction` (`understand.py:1797-1823`) fires on a "said" word ("dedim") plus any earlier item named
    ("ateşi").
  - It ignores that the reply opens with a polarity word for the current item, and that "ateşi düşünce" is
    a time clause.
- Signed r3 F2 (b) will offer the patient "Daha önce Ateş için “Evet” olarak not aldım. “Hayır” olarak
  düzelteyim mi?". A busy parent may accept it. This guard must land before or with F2.

**R5-M3. Over-blocking: a patient who compares with a relative loses their own diagnosis (probe).**
- Evidence: "babam gibi bende de şeker var" on `chronic_conditions` and on `diabetes`, and "annem gibi benim
  de tansiyonum var" on `hypertension` → abstain `other_person`.
- Root cause, verified: `_choice_guard` drops every clause that has a relative word (`understand.py:1723-1725`),
  and `_guarded_yes_no` does the same (`1779-1786`). "gibi" does not split a clause.
- Real-UI mitigation: a yes/no abstention posts `not_understood`, and the patient can tap Evet. On a
  multi-choice item, the local clarify keeps the options. So the loss is recoverable, but only if the patient
  repeats or taps.

**R5-M4. A weight-loss amount offered as body weight (P7).**
- Evidence: "evet dedim ya! altı kilo vermek, iki ayda" → a pending `weight_kg` = 6 was shown at the end
  check as "Kilo (beyan): 6 kilogram". The patient rejected it. "Confirm all" would have stored 6 kg, and
  `summary.py:130-131` computes BMI from weight and height.
- Root cause, verified:
  - This is the model lane in `_reply_facts` (`booth_service.py:1407-1447`). The deterministic reader
    gives only `('yes', needs_check)` for `weight_loss` (probe).
  - The lane guards check a height tail (`guards.py:137`) but not a loss context.
  - `weight_kg` accepts a minimum of 1 (`common.yaml:285-293`).

**R5-M5. New-onset diabetes picture: GREEN, with a misleading "Diyabet: Hayır" (P7).**
- Polydipsia, nocturia ×3-4, 6 kg loss and fatigue → GREEN with no staff hint. The packs have no rule for
  this today. Signed r3 B5b-B5f adds the items and a YELLOW rule with the staff note "kapiller kan şekeri".
  B5a and B7 add family history.
- The implied "Diyabet: Hayır" came from "Hiçbiri" after "ben bilmemek, hiç doktor gitmemek". It is
  literally true to the question ("söylendi mi?"), but staff read it as excluded.
- **Not in r3:** a DKA/HHS screen (B5d says so explicitly), and a staff label for an implied no ("Bilinen tanı
  yok (hasta söylemedi)").

**R5-M6. Chest site dropped from the story; pain module gated (P1; R4-M3 still present).** The evidence is in
the R4-M3 row above.

**R5-M7. Medicine use: occasional read as regular; frequency lost from lists (P3, P2, P1, P5).**
- Probe, `current_medicines`: "agri kesici iciyom arada" → `('yes', needs_check)`. `_regular_use` returns None
  for "sometimes" without a negation (`understand.py:1849-1852`), so the plain yes stands.
- Probes, `parse_medicines`:
  - "parol ve majezik, hemen her gun 1-2 tane" → two entries with `frequency: None`.
  - "bilmem, eczaneden agri kesici. her gun degil" → no frequency.
  - "ateş düşürücü" → `[]`.
- `_frequency` (`medicines.py:491`) attaches only inside the drug's own clause.
- Effect: P2's near-daily analgesic use (medication overuse) is not visible as structured data. Signed r3
  B3a (`analgesic_days_month`) will ask for it directly.

**R5-M8. Told and volunteered facts still lost (R4-M2, R4-M7).** The evidence is in those rows above. P7's
weight loss was told in the story and asked again, because `weight_loss` has no `CUE_STEMS` entry.

**R5-M9. RED handoff lacks first-minute content (P4, P6; R4-M4 still present).** The evidence is in the R4-M4
row above.

**R5-M10. Pack clinical gaps (R4-M6).** All of the signed r3 B items and A5b/A5c are waiting for
implementation. The items not proposed in r3 are listed in the R4-M6 row above.

**R5-P1 (process). Signed r3 E8 conflicts with #58.**
- E8 (signed "as proposed") is the dahiliye cover `chronic_illness by chronic_conditions`. The proposal
  states its consequence: an illness outside the four options is never recorded.
- #58 removed that cover on purpose (`content/decision/dahiliye.yaml:6-8, 126-129`; version 0.1.2).
- If `claude/signoff-lexicon-tables-ui` applies E8 literally, it reintroduces the illness loss. The owner
  should confirm E8 as amended by #58 (ordering only). That is a **NEW sign-off** on the signed table.

**Minor**
- **R5-m1.** Peak severity is lost (R4-m3). The real UI offers the candidates 0/6/5 as choices
  (`ChatScreen.tsx:312`), but only one value is kept. `_now_first` is at `understand.py:1576`.
- **R5-m2.** Dedupe gaps (R4-m2): `pain_location` is asked after Bel, and DM/HTN after a history list.
- **R5-m3.** `daily_limits` has no sitting/driving option (R4-m5).
- **R5-m4.** Onset buckets are coarse, and `edit_results` reports `applied` for a no-op (R4-m6).
- **R5-m5.** The `chronic_illness_list` wording (R4-m4).
- **R5-m6.** The story is cut on RED with no bridge, and the RED screen text differs from the triage text
  (R4-m7).
- **R5-m7.** A fear or question clause after "ama" causes `episodic` (P2 seizure). Probe: "hayir nobet
  olmadi" alone → `('no', confident)`. With ", ama bu tümör mü olabilir mi?? cok korkuyorum" → abstain
  `episodic`, because `_no_then_contrast` (`understand.py:1203-1222`) reads "olabilir" as an affirmative verb.
  There is no acknowledgement. The answer was recovered on the next turn, so this is minor.
- **R5-m8.** Told items show "Sorulmadı" on the patient summary, and P4's handoff uses `medicine_list` while
  the summary uses `current_medicines` (R4-m10).
- **R5-m9.** `severe_bleeding` still feels irrelevant (R4-m11).
- **R5-m10.** AI warm-up `eta_s` 502 (R4-m12).
- **R5-m11.** Normaliser gaps ("aydur", "aydir", "kesiliyi", "soraysun", "tir soforuyum"), and "eh biraz,
  yaslilik" gives no reading.
- **R5-m12.** `pain_sites` "Baş" from "başım dönüyo" (P6). This is not the cue fill, which needs a pain word
  (`narrative_fill.py:341-343`; probe `[]`). So it is the model lane, with no guard.
- **R5-m13.** The chief complaint is a raw blob that joins every story turn (P1, P2, P5). Probe:
  `complaint_from_narrative` strips "merhaba" from turn 1, so the greeting in P2's summary comes from the turn
  merge or the model lane. Not traced further.

**Simulator artefacts and downgraded claims:**
- "dedim ya" re-asks of P1 chest pain, P2 headache, P5 fever, P4 black stool and P6 weakness: these are T0
  or module-opening items, asked directly by design, with `question.told` sent (`booth_service.py:779`). The
  harness does not print it (`sim_cli.py` `view()`). They are not counted as failures. Signed r3 C2 rewrites
  that lead-in.
- "Same question repeated verbatim" after an abstention (P2, P5, P7): the harness neither posts
  `not_understood` nor shows patient-web's clarify. In the real UI the wording differs (`ChatScreen.tsx:308-309`,
  `model.ts:505-506`). Downgraded to "no reason-specific clarify" (R4-M1 row).
- "RED `staff_text` equals the patient text" (P4, P6): this is by design. `staff_text_tr` is the Turkish
  copy of the spoken script (`booth_service.py:782-784`), and the staff content is the handoff. The text
  mismatch with the summary stays as R5-m6.
- "Summary shows Sorulmadı for told items" (P4, P6, major in the run): downgraded to minor labelling (R5-m8).
  The staff summary and the handoff carry the told facts.
- Auto-confirmed "Yani …, doğru mu?" (P1 `cp_sweat_breath`, P4, P6, P7): these are the harness. R5-M1 and
  R5-C1 stand by probe regardless.
- "Medicine frequency dropped" was judged from `value_tr`. The harness sends no `entries`, and the staff
  lists were not printed. R5-M7 rests on probes.
- "Speech difficulty never recorded" (P6): red flags are never filled from the story, by design (only
  `sudden_one_side_weakness` is a cue red flag, `narrative_fill.py:286`). It is in `narrative_alert`.
- "P7 GREEN is under-triage": true clinically, but the triage follows today's signed packs. It is a content
  gap (R5-M5), not an engine fault.

## (d) Top 5 next changes

1. **R5-C1 + R5-M1**: a red-flag reader that never returns "no" when any clause affirms a finding of the
   item. Use the signed alert cues as item words. Interim reading for the half-denied `cp_sweat_breath`.
2. **R5-C2 + R5-M3**: one relative-word list. Check for a relative anywhere in the clause, and let a
   first-person marker win. Never auto-confirm a condition entry from a clause that has a relative word.
3. **R5-M2** before signed F2 ships: no correction when the reply opens with a polarity for the current
   item. **R5-M4**: a loss-context guard for `weight_kg`.
4. **Ship the signed r3 batch** (R5-M5, R5-M6, R5-M9, R5-M10, minors). Settle R5-P1 (E8) first.
5. **R5-H1**: make the harness behave like patient-web (told, collected, entries with auto-confirm,
   `not_understood`, corrections, staff lists) so that #59, #61 and #62 can be verified live in round 6.

## Orchestrator verification (f562672, probes on worktree sources)

The panel read `/home/user/sim` at f562672, which is the deployed build. Its file:line references held, with
small drift:
- `guards.py` `height_tail` is at 137 (the panel said 135).
- `_retract_source` is at `engine.py:618` (617).
- Handoff age and sex are at `staff_view.py:273-274`. R4 cited 180-181, which predates #59/#61.

Harness trap, as in r4: the shared `.venv` can import an older `onvizit_protocols`. Every probe below printed
`onvizit_protocols.__file__` and resolved to the worktree.

| Item | Panel verdict | Verified |
|---|---|---|
| R4-C1 reader (4 sentences) | FIXED | **Confirmed**: `other_person` ×2, `negated_option`; live P7 abstained. |
| C1 `parse_conditions` relative after the word | critical | **Confirmed**: `('diabetes', ok)` at `medicines.py:996`. **Worse in the real UI**: `ok` entries are auto-confirmed (`entries.ts:35-36`). → R5-C2. |
| M1 over-blocking "babam gibi bende de" | major | **Confirmed** on `chronic_conditions`, `diabetes` and `hypertension`. Mitigated in the real UI by tap/clarify. → R5-M3. |
| M2 `weight_kg` = 6 | major | **Confirmed** as the model lane (the rules reader does not produce it). → R5-M4. |
| M3 correction misread | major | **Confirmed**: `corrects_item=('child_fever','no')` with `child_fever` answered; plain `('no', needs_check)` without. → R5-M2. |
| M4 `cp_sweat_breath` | major | **Confirmed**: `('no', needs_check)`. → R5-M1. |
| M5 P7 GREEN | major | **Agree as a content gap**: signed B5f fixes it. Not an engine fault. → R5-M5. |
| M6 medicine frequency | major | **Confirmed** by probe (`frequency: None`; "ateş düşürücü" → `[]`). |
| M7 "arada" → yes | major | **Confirmed**: `('yes', needs_check)`. Merged into R5-M7. |
| M8 fear clause → `episodic` | major | **Confirmed**, **downgraded to minor**: the answer was recovered on the next turn, and only the experience suffers. → R5-m7. |
| M9 chest site | major | **Confirmed** (`narrative_fill.py:307`). → R5-M6. |
| m3 "Baş" from "başım dönüyo" | minor | **Confirmed** not the cue fill (probe `[]`). → R5-m12. |
| R4-m1 | FIXED | **Confirmed**. |
| R4-m13 | IMPROVED | **Confirmed**: senedur/geldum fixed; aydur/aydir/kesiliyi/soraysun/tir soforuyum raw. |
| — | not raised | **New, R5-C1**: `blood_vomit_stool` "kan görmedim, dışkım kömür gibiydi" → `('no', needs_check)`. Rules readings are final (`booth_service.py:2045-2047`). |
| — | not raised | **New, R5-P1**: signed E8 vs #58's removal of the same cover. |

**Work not yet deployed** (none of it was live in round 5):
- `claude/signoff-r3`: the signed pack items (groups A, B, C1), F1 and F2, and the SIGNOFF.md revision. At
  the time of writing it has no commits beyond f562672.
- `claude/signoff-lexicon-tables-ui`: the lexicons and decision tables move from draft to signed, plus the
  signed UI strings (C2-C5, D). No commits yet. It must settle R5-P1.

## Prioritised fix list

Sign-off key:
- **signed r3 Xn**: covered by a signed item of `clinical-signoff-r3-2026-12-11.md`. Implement it as signed.
- **NEW sign-off**: the fix changes signed content (`content/packs/**`, `content/decision/*.yaml`,
  `content/lexicon/**`, or signed UI and staff strings) in a way that r3 did not propose.
- **No**: code, tests, evals or harness only.

| ID | Sev. | Fix | Files | Sign-off |
|---|---|---|---|---|
| **R5-C1** | Critical | Red-flag reader: a clause that affirms any finding of the item (signed alert cues "kapkara", "kömür gibi", "siyah dışkı", "katran") gives a checked **yes**. Clauses that disagree on a red flag give an abstention, never "no". Evals: "kan görmedim, dışkım kömür gibiydi", "kusmadım, kan görmedim. dışkım siyahtı". Optionally split the item into haematemesis and melena. | `packages/protocols/src/onvizit_protocols/understand.py` (`_clause_reading` 1247, `_names_item` 977), reader access to `content/decision/{dahiliye,gastroenteroloji}.yaml` alert cues, `packages/protocols/tests/test_understand.py`, `evals/datasets/answers_tr.yaml` | No for the reader; **NEW sign-off** for a split of `blood_vomit_stool` |
| **R5-C2** | Critical | `parse_conditions`: a relative word anywhere in the clause drops the entry, unless a first-person marker ("ben", "bende", "benim", or a possessive on the illness word) is present. One shared relative-word list. patient-web never auto-confirms a condition entry whose clause had a relative word (the server marks it `check`). Evals: "şeker babam var", "annem tansiyon hastası", "babamda var bende yok", "babam gibi bende de şeker var". | `packages/protocols/src/onvizit_protocols/medicines.py:924, 996`, `understand.py:846`, `apps/patient-web/src/chat/entries.ts:35`, tests, evals | No (lexicon unchanged) |
| **R5-M1** | Major | Interim: on `cp_sweat_breath`, a reply that denies one half and affirms the other ("nefes", "kesil-", "daral-") gives a checked yes. Staff conflict between `cp_sweat_breath = no` and `exertional_dyspnea = yes`. Then split the item. | `understand.py`; `content/packs/kardiyoloji.yaml:41-48` (+ i18n); `services/api/src/onvizit_api/staff_view.py` | No for the interim; **NEW sign-off** for the split and the conflict label |
| **R5-M2** | Major | `_correction`: none when the reply opens with a polarity for the current item, or when the other item's noun is in a time clause ("-ince/-unca"). Require "X yok/var dedim" adjacency. Land before or with F2. Eval: P5's sentence. | `understand.py:1797-1823`, tests, evals | No (F2 is signed r3 F2) |
| **R5-M3** | Major | `_choice_guard` and `_guarded_yes_no`: a first-person marker in a clause keeps the patient's part as a checked reading. "X gibi" is a comparison. | `understand.py:1723-1725, 1779-1786`, tests | No |
| **R5-M4** | Major | Lane guard: drop `weight_kg` when its span's clause has a loss verb (ver-, kaybet-, düş-, git-, eri-), or when the weight is under 25 kg with age ≥ 14. | `services/inference/src/onvizit_inference/lanes/guards.py` (beside `height_tail`, 137), lane tests, evals | No |
| **R5-M5** | Major | Implement the dahiliye new-diabetes items and the YELLOW `y_hyperglycaemia_pattern` with its staff note. Add family history. Add a DKA/HHS screen. Staff label for an implied no: "Bilinen tanı yok (hasta söylemedi)". | `content/packs/dahiliye.yaml`, `common.yaml` (+ i18n), `packages/protocols/src/onvizit_protocols/dsl.py` (`YellowRule` staff note), `staff_view.py` | Signed r3 B5a-B5f, B7; **NEW sign-off** for the DKA screen and the implied-no label |
| **R5-M6** | Major | Add "sikis", "baski", "agirl" to `_PAIN`. Implement the A6a aliases, the A5a wording and the A7 label. Open `t_pain` on any presence item so that E5 applies. | `packages/protocols/src/onvizit_protocols/narrative_fill.py:307`; `content/packs/common.yaml:392-394`, `kardiyoloji.yaml` | Signed r3 A6a, A5a, A7, E5; **NEW sign-off** for the `t_pain` trigger |
| **R5-M7** | Major | `_regular_use`: "arada/ara sıra/gerektikçe" with no regular-use word gives a checked no, with a note. `parse_medicines`: a trailing frequency clause with no drug name applies to the whole list; "her gün değil" → `as_needed`. Add "ateş düşürücü" as a class phrase. | `understand.py:1834-1852`; `medicines.py:491`; `content/lexicon/medicines_tr.yaml` | Signed r3 B3a (analgesic days); **NEW sign-off** for the lexicon entry (lexicon now signed); No for the code |
| **R5-M8** | Major | Keep the non-answer clause of a reply as a staff note ("Hastanın sözleri"). Story cue stems for `current_medicines` (lexicon names, "kesici"), `fatigue` and `weight_loss`. | `understand.py` (`_other_content` 1225), `booth_service.py` (answer recording), `narrative_fill.py:231`, `item_vocab.py:125-147` | Signed r3 D13; No for the code |
| **R5-M9** | Major | RED handoff: B6 staff prompt; "Yaş/cinsiyet: sorulmadı, lütfen sorun"; a deterministic bleeding-risk line from lexicon classes (antiplatelet, anticoagulant, NSAID); the verbatim alert span and event time for neuro alerts. | `services/api/src/onvizit_api/staff_view.py:193-275`, `apps/patient-web/src/i18n/tr.ts` (staff keys) | Signed r3 B6, D6; **NEW sign-off** for the new staff texts |
| **R5-M10** | Major | Implement the signed department items. Propose the rest: `cp_relief_rest`, pediatri neck stiffness, a non-blanching rash red flag, vaccination status. | `content/packs/{kardiyoloji,ortopedi,noroloji,pediatri,common_cocuk,dahiliye,common}.yaml` + `content/packs/i18n/**` | Signed r3 A5b, A5c, B1a-B1f, B2a-B2h, B3a-B3f, A6c, B4a, B4b, B7; **NEW sign-off** for the four new items |
| **R5-P1** | Major (process) | Reconcile signed E8 with #58: keep `order_last` only, with no `chronic_illness` cover. Record the amendment. | `content/decision/dahiliye.yaml` (0.1.2), sign-off record | **NEW sign-off** (amends signed E8) |
| **R5-H1** | Major (process) | Harness parity with patient-web: print `question.told`, `collected` and `/staff-summary` lists; post `not_understood` on yes/no abstentions; send `entries`, auto-confirming `ok` like `initialDrafts`; offer number choices; surface `correction`. At least one persona per run must not auto-confirm. | `scratchpad/sim/sim_cli.py` (`view()`, `say`), `simctl` (not in the repo) | No |
| **R5-m1** | Minor | Keep the peak number as `severity_peak` (derived) or as a note. | `understand.py:1576`; `content/packs/common.yaml`, `common_cocuk.yaml` | Signed r3 A1a, A1b |
| **R5-m2** | Minor | Ask DM/HTN with the C5 form after a general no. `contains` implications (`pain_sites ∋ bel` → `pain_location = back`; `heart_history ∋ hypertension`). | `content/packs/common.yaml`; `packages/protocols/src/onvizit_protocols/decision_model.py:406-417`; `content/decision/{ortopedi,kardiyoloji,dahiliye}.yaml` | Signed r3 C5; **NEW sign-off** for the new table rules |
| **R5-m3** | Minor | `daily_limits`: add sitting/driving and "Diğer". | `content/packs/ortopedi.yaml:95-107` | Signed r3 A6e, A6f |
| **R5-m4** | Minor | Onset precision; `edit_results` reports `unmatched` when the coded value did not change. | `content/packs/README.md`, `common.yaml`, `common_cocuk.yaml`; `booth_service.py:1714-1720` | Signed r3 A4a, A4b; No for `edit_results` |
| **R5-m5** | Minor | Reword `chronic_illness_list` so that it stands alone. | `content/packs/common.yaml:212-218` | **NEW sign-off** |
| **R5-m6** | Minor | Told red-flag lead-in. Align the RED screen script with the RED triage text per pack. | `apps/patient-web/src/i18n/*.ts`; `content/packs/{noroloji,dahiliye,…}.yaml` | Signed r3 C2; **NEW sign-off** for the text alignment |
| **R5-m7** | Minor | `_no_then_contrast` skips segments with a question particle or a fear word, and routes them to `concerns`. Fear acknowledgement. | `understand.py:1203-1222`, `narrative_fill.py:132`, `booth_service.py`, patient-web | Signed r3 C4, D11, D12; No for the code |
| **R5-m8** | Minor | Map `medicine_list` to `current_medicines` in the patient summary and the handoff. | `packages/protocols/src/onvizit_protocols/summary.py`, `staff_view.py` | Signed r3 D14; No for the code |
| **R5-m9** | Minor | Conditional `severe_bleeding` and its `why_tr`. | `content/packs/common.yaml`, `dahiliye.yaml`, `gastroenteroloji.yaml`, `docs/contracts/safety-properties.md` (P6) | Signed r3 A3, C1, E1 |
| **R5-m10** | Minor | Pre-warm the GPU before opening hours. Alert on `eta_s` > 120. | `infra/` | No |
| **R5-m11** | Minor | Normaliser: "aydur/aydir" → aydır, "-iyi" → "-iyor" on verb stems, "soraysun", "tır şoförüyüm". Read "eh biraz (+ reason)" as a checked yes. | `packages/protocols/src/onvizit_protocols/normalise_tr.py`, `understand.py`, `evals/datasets/normalise_tr.yaml` | No |
| **R5-m12** | Minor | Lane guard: `pain_sites` needs a pain stem in its span. | `services/inference/src/onvizit_inference/lanes/guards.py` | No |
| **R5-m13** | Minor | Chief complaint from `complaint_from_narrative` of turn 1. Keep later turns as story notes. | `narrative_fill.py:157`, `booth_service.py` | No |
