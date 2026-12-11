# Question-quality review, December 2026 (proposal only)

**Status: proposal, not signed, except two items that are now done:** merge 1 (one onset question) is in the
packs as [SIGNOFF.md](../../content/packs/SIGNOFF.md) revision 6, and the narrative limits (4 turns / 180 s) are
signed in [content/interview/SIGNOFF.md](../../content/interview/SIGNOFF.md) revision 1, both by `Vivax
Teknoloji` on the clinical owner's instruction. Nothing else in `content/packs/` or `content/phrases/` was
changed. The packs are clinically signed ([content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md), revision 5). Every change below
needs the owner's approval, an edit in a separate PR, the new hashes listed under *Pending re-signoff* and a new
sign-off before production serves it. Numbers (caps, thresholds) need a sign-off record each.

## Why

Owner feedback from staging: the questions feel vague and form-like; patients want to talk first and then be
asked follow-ups. In the reviewed live session (Genel) the patient was asked 13 of 24 active items, including
"Yaklaşık ne kadar önce başladı? Sadece sayıyı söylemeniz yeterli." (`onset_amount`) followed by the read-back
"Yani 3, doğru mu?". That pair is the clearest example of a question that only makes sense as half of a
form field.

What the engine now does without any pack change (this PR):

- **Multi-turn narrative**: the patient can talk for several turns; facts are extracted after every turn and
  confirmed in one batched check. Every item the patient confirmed there is not asked again.
- **Any reply fills any item**: a free-text or voice reply that mentions other items fills them as pending
  facts (`needs_check`); they are not asked, and are confirmed together at the end. Red flags are never
  filled this way: they are always asked directly.
- **Follow-ups, not a questionnaire**: after the narrative the order is red flags and required T0 items, then
  the gaps in the same section or module as what the patient described (the ranker picks the most informative
  one within that group), then the rest. Each follow-up carries `context` (the signed label of the related
  fact) so the booth can say a templated lead-in.
- **Fatigue** counts only questions actually asked.

What still needs the packs to change is below: wording that is vague, items that duplicate each other, and caps.

## Departments reviewed

`genel` (= `common` + `common_genel`) and, as the three most-used departments, `dahiliye`, `kardiyoloji` and
`ortopedi`. Usage volumes are not in this repository: these were chosen as the highest-volume outpatient
clinics of a private general hospital and the first packs signed in revision 1. **Owner: confirm against the
real clinic volumes**; the same review method applies to any other pack.

Column *Skip if told*: whether the item can be left unasked when the patient's narrative (or a reply) covered
it and the patient confirmed it in the batched check. The engine already does this for every item; "No" means
we recommend the clinical owner requires a direct question anyway (a pack-level flag would be needed, see
*Engine follow-ups*).

## Proposed caps

| Pack | Value | Now | Proposed | Why |
| --- | --- | --- | --- | --- |
| `genel`, `dahiliye`, `kardiyoloji`, `ortopedi` | `budget.fatigue_max_questions` | 30 | **15** | The cap only limits T2 items (T0/T1 and red flags are never dropped, P8). With the narrative covering the main complaint, onset and severity, 15 asked questions leave room for every T0/T1 item of these packs plus a few T2. 30 was never reached in practice and gives no fatigue protection. |
| all four | `budget.t2_coverage_target` | 0.6 | 0.6 (unchanged) | Keep; with the lower fatigue cap it rarely binds. |
| interview | `narrative.max_turns` (`content/interview/narrative.yaml`) | (new) | **4** | Enough for "tell me more" twice and a last "anything else?". **Signed** (`content/interview/SIGNOFF.md` revision 1). |
| interview | `narrative.time_cap_s` | (new) | **180** | Three minutes of talking from the first turn; the total session cap (`time_cap_s` 600) stays. **Signed** (revision 1). |

`narrative.yaml` is signed: every environment, production included, runs the multi-turn narrative with 4 / 180.

## Merges (the biggest wins)

1. **Onset: `onset` + `onset_unit` + `onset_amount` → one question. Done (pack revision 6).** Implemented as
   the second option below: `onset` stays the coded item (chips kept) with "Şikâyetiniz ne zamandır var?" and
   the help "Örneğin: dünden beri, 3 gündür, 2 haftadır."; a free answer is read by
   `onvizit_protocols.understand`; `onset_unit` and `onset_amount` carry `derived_from: onset`, are never asked
   and are filled only from the amount and unit stated in the onset answer's own words (`answer_recorded.related`).
   `t_onset_detail` and the `onset_detail` module are removed (they only opened the two questions). Original
   proposal:
   "Şikâyetiniz ne zamandır var?" with free spoken/typed duration ("üç gündür", "2 hafta", "dünden beri",
   "yıllardır"), parsed deterministically into `{amount, unit}` by the answer-understanding duration parser
   (owned by the interpret work; not an LLM). It replaces three taps and the "Sadece sayıyı söyleyin" step.
   - Needs a DSL addition: a `duration` kind (value `{amount: int, unit: gun|hafta|ay|yil}`, bounds per unit),
     or keep `onset` as the coded item and derive it from the parsed duration (`today` for under a day,
     `few_days` under 7 days, `weeks` under 5 weeks, otherwise `months`) so `t_onset_detail` and any future
     rule keep working. The second option keeps every rule unchanged and only removes `onset_unit` and
     `onset_amount`.
   - The narrative usually answers it ("iki gündür"): skip if told.
2. **`severity` vs `pain_score`**: when the complaint is pain, both ask 0–10 one after the other. Proposal:
   keep `severity` for every complaint; ask `pain_score` only when `pain_sites` differs from the main complaint
   (a trigger on a new `pain_is_main_complaint` derived flag), or drop `pain_score` and read `severity` instead.
   The yellow rule on `severity` ≥ 8 reads `severity` only, so dropping `pain_score` changes no rule.
3. **Chronic illness, four ways**: `chronic_illness` (yes/no) + `chronic_illness_list` (free text) +
   `diabetes` + `hypertension` in `common`, plus `chronic_conditions` (multi-select incl. diabetes and
   hypertension) in `dahiliye` and `heart_history` (incl. hypertension and diabetes) in `kardiyoloji`. A
   dahiliye patient can be asked about diabetes three times. Proposal: one multi-select in `common`,
   "Size daha önce bunlardan biri söylendi mi?" (Şeker hastalığı, Yüksek tansiyon, Kalp hastalığı, Böbrek
   hastalığı, Karaciğer hastalığı, Astım ya da KOAH, Başka bir hastalık, Hiçbiri), with "Başka bir hastalık"
   opening the free-text list. Department packs add options through a pack-level option extension (DSL
   change) instead of their own item. Not a red flag, so multi-select is allowed (P14).
4. **`fever` (common_genel) and `fever_present` (dahiliye)**: same text, two ids. Proposal: one `fever` item
   in `common`; `dahiliye` keeps `fever_max` / `fever_days` keyed to it (its yellow rules on fever height and
   duration read only those two items, and its `t_fever` trigger moves to the common `fever` item).
5. **`pain_present` + `pain_sites` (common) vs `pain_location` (ortopedi)**: an orthopaedic patient is asked
   where the pain is twice. Proposal: in `ortopedi`, skip `pain_sites` when `pain_location` is answered (a
   precedence + trigger), or map `pain_location` onto `pain_sites` codes. `t_back_pain` reads `pain_location`,
   so keep that item.
6. **`pain_present` when the main complaint is pain**: "Şu anda vücudunuzun herhangi bir yerinde ağrı var
   mı?" right after the patient said "başım ağrıyor" feels like the booth did not listen. With the narrative
   the extractor fills it; keep the item, skip if told.

## Item by item

### `common` (included by every department)

| Item | Tier | Problem | Proposed wording | Skip if told |
| --- | --- | --- | --- | --- |
| `chief_complaint` | T0 | Fine as a narrative opener; as a *question* after the narrative it repeats what was just said. | Keep text; it is the narrative's job now. Ask only if the narrative produced no main complaint: "Bugün sizi en çok ne rahatsız ediyor?" | Yes |
| `onset` | T0 | Coded buckets are fine for rules but feel like a form; see merge 1. | "Şikâyetiniz ne zamandır var? Örneğin üç gündür, iki haftadır…" (free duration) | Yes |
| `severity` | T0 | Abstract 0–10 for non-pain complaints (e.g. cough). | "Bu şikâyet sizi şu an ne kadar zorluyor? 0 hiç zorlamıyor, 10 dayanılmaz." | Yes |
| `age_years` | T0 | Fine; staff often know it from registration. | Keep. Proposal: prefill from HIS demographics when available (needs integration), else ask. | Yes |
| `sex` | T0 | Fine; "Belirtmek istemiyorum" kept. | Keep; prefill from HIS when available. | Yes |
| `pregnancy` | T0 | Fine, help text good. | Keep. | No (ask directly: safety-relevant for tests) |
| `allergies` | T0 | Merges naturally with `allergy_list`. | "Bir ilaca, yiyeceğe ya da başka bir şeye alerjiniz var mı? Varsa neye olduğunu da söyleyebilirsiniz." (one reply fills both via reply facts) | Yes |
| `allergy_list` | T1 | Asked even when the patient already named it in the previous reply. | Keep text; reply facts now fill it from the `allergies` answer. | Yes |
| `current_medicines` | T0 | Same pattern as allergies. | "Her gün ya da düzenli kullandığınız ilaçlar var mı? Varsa adlarını da söyleyebilirsiniz." | Yes |
| `medicine_list` | T1 | Fine. | Keep. | Yes |
| `severe_bleeding` | T0 red flag | Fine, specific. | Keep. | No (always ask; P6) |
| `onset_unit` | T1 | Vague half-question ("gün, hafta, ay ya da yıl olarak düşünürsek hangisi?"). | Remove (merge 1). | n/a |
| `onset_amount` | T1 | The question from the feedback: "Sadece sayıyı söylemeniz yeterli" makes no sense on its own; the read-back "Yani 3" loses the unit. | Remove (merge 1). | n/a |
| `pain_present` | T1 | Feels unheard when pain is the complaint (merge 6). | "Şikâyetinizin dışında, vücudunuzda ağrıyan başka bir yer var mı?" when the complaint is pain; otherwise keep. | Yes |
| `pain_score` | T1 | Duplicates `severity` (merge 2). | Drop or condition on a second pain site. | Yes |
| `pain_frequency` | T1 | Fine. | "Ağrınız hep var mı, yoksa gelip geçiyor mu?" | Yes |
| `pain_sites` | T1 | 13 options is a long list to hear by voice. | Keep options on screen; voice prompt: "Ağrı en çok nerenizde?" (the interpreter maps the answer). | Yes |
| `pain_qualities` | T1 | Medical vocabulary ("künt", "derin", "hassasiyet") is hard for patients; T1 for a descriptive item is high. | "Ağrınızı nasıl tarif edersiniz? Örneğin baskı gibi, yanma, batma, zonklama…" (free answer mapped to codes); propose tier T2. | Yes |
| `chronic_illness` | T1 | "Uzun süredir devam eden bir sağlık sorunu" is vague (merge 3). | Replaced by the single multi-select of merge 3. | Yes |
| `chronic_illness_list` | T1 | Merge 3. | Opened by "Başka bir hastalık". | Yes |
| `diabetes` | T1 | Merge 3. | Option of the merged item. | Yes |
| `hypertension` | T1 | Merge 3. | Option of the merged item. | Yes |
| `previous_surgery` | T1 | Merges with `surgery_list`. | "Daha önce ameliyat oldunuz mu? Olduysanız ne ameliyatı olduğunu da söyleyebilirsiniz." | Yes |
| `surgery_list` | T1 | Fine. | Keep. | Yes |
| `fall_risk` | T2 | Abrupt with no context ("Bunlardan sizin için geçerli olan var mı?"). | "Günlük hayatınızda bunlardan biri sizin için geçerli mi?" | Yes |
| `blood_group` | T2 | Low value for most visits; most patients do not know it. | Ask only in `kadin_dogum` / surgical packs (move out of `common`). | Yes |
| `height_cm` | T2 | Fine. | "Boyunuz yaklaşık kaç? Santimetre olarak, örneğin yüz yetmiş." | Yes |
| `weight_kg` | T2 | Fine. | Keep. | Yes |
| `lmp_days_ago` | T1 | "Kaç gün önce" is hard; patients know a date. | "Son adetiniz ne zaman başladı? Yaklaşık bir tarih ya da kaç gün önce olduğu yeterli." (parsed to days) | Yes |
| `gravida` … `living_children`, `father_blood_group` | T2 | Obstetric block of 7 numbers in a row is a form, not a conversation. | Keep in `kadin_dogum` only; in other departments drop the `t_obstetric` trigger. | Yes |

### `common_genel`

| Item | Tier | Problem | Proposed wording | Skip if told |
| --- | --- | --- | --- | --- |
| `self_harm_thoughts` | T0 red flag | Wording is careful and good. | Keep. | No (always ask; P6) |
| `fever` | T1 | Duplicate of `dahiliye.fever_present` (merge 4). | Move to `common` as the one fever item. | Yes |
| `general_symptoms` | T2 | Generic list without context. | "Son zamanlarda bunlardan birini fark ettiniz mi?" | Yes |

### `dahiliye`

| Item | Tier | Problem | Proposed wording | Skip if told |
| --- | --- | --- | --- | --- |
| `blood_vomit_stool` | T0 red flag | Two questions in one (vomit and stool). Acceptable for a red flag (either is RED). | Keep. | No |
| `fever_present` | T0 | Duplicate (merge 4). | Use common `fever`. | Yes |
| `fever_max` | T1 | Fine. | "Ateşinizi ölçtünüz mü? En yüksek kaç dereceydi?" | Yes |
| `fever_days` | T1 | Fine. | "Ateşiniz ne zamandır var?" (free duration, parsed to days) | Yes |
| `abdominal_pain` | T0 | Overlaps `pain_sites` = Karın. | Keep; skip if told (the narrative usually covers it). | Yes |
| `abd_sudden_severe` | T0 red flag | Two conditions in one (sudden *and* severe); a "yes" to only one is ambiguous. | "Karın ağrınız birdenbire mi başladı ve dayanılmayacak kadar şiddetli mi?" (clinical owner: decide whether either alone should count). | No |
| `digestive_symptoms` | T2 | Fine. | "Bulantı, kusma, ishal ya da kabızlık oldu mu?" | Yes |
| `weight_loss` | T2 | Fine. | Keep. | Yes |
| `fatigue` | T2 | Overlaps `general_symptoms` "Halsizlik" in genel. | Keep in dahiliye only. | Yes |
| `urination_change` | T2 | Two questions in one (burning *or* frequency). | "İdrar yaparken yanma ya da sık idrara çıkma oluyor mu?" | Yes |
| `chronic_conditions` | T1 | Duplicate (merge 3). | Remove; use the merged common item. | Yes |

### `kardiyoloji`

| Item | Tier | Problem | Proposed wording | Skip if told |
| --- | --- | --- | --- | --- |
| `chest_pain_present` | T0 | Good, concrete ("ağrı, baskı ya da sıkışma"). | Keep. | Yes |
| `cp_rest_20min` | T0 red flag | Two conditions (at rest and over 20 minutes). | Keep (clinically intended). | No |
| `cp_sweat_breath` | T0 red flag | Two symptoms; either is RED, so acceptable. | Keep. | No |
| `syncope` | T0 red flag | Fine. | Keep. | No |
| `cp_trigger` | T1 | Fine. | "Göğüs ağrınız en çok ne zaman geliyor: yürürken mi, dinlenirken mi?" | Yes |
| `palpitations` | T1 | Fine. | Keep. | Yes |
| `exertional_dyspnea` | T1 | Fine. | Keep. | Yes |
| `cp_character` | T2 | Duplicates `pain_qualities` when both pain modules open. | Skip when `pain_qualities` answered (precedence + trigger), or drop. | Yes |
| `cp_radiation` | T2 | "vuruyor" is colloquial but clear. | Keep. | Yes |
| `leg_swelling` | T2 | Fine. | Keep. | Yes |
| `heart_history` | T2 | Duplicate (merge 3). | Remove; "Kalp krizi" and "Kalp ritmi sorunu" become options of the merged item. | Yes |
| `smoking` | T2 | Fine. | Keep. | Yes |

### `ortopedi`

| Item | Tier | Problem | Proposed wording | Skip if told |
| --- | --- | --- | --- | --- |
| `pain_location` | T0 | Duplicates `pain_sites` (merge 5). | Keep; skip `pain_sites` when answered. | Yes |
| `recent_injury` | T0 | Fine. | "Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı?" (keep) | Yes |
| `limb_cold_numb` | T0 red flag | Three findings in one; either is RED, acceptable. | Keep. | No |
| `cannot_bear_weight` | T1 | **Polarity trap**: the id says "cannot", the question asks "basabiliyor musunuz?" and the rule fires on "no"; it also asks about leg *or* arm. A "hayır" to "…ya da kolunuzu kullanabiliyor musunuz?" is ambiguous. | Split by `pain_location`: leg/foot/knee/hip → "Yaralanan bacağınızın üzerine basabiliyor musunuz?"; arm/hand/shoulder → "Yaralanan kolunuzu kullanabiliyor musunuz?". Rule unchanged (fires on "no"). | No (ask directly: the rule depends on exact polarity) |
| `bladder_bowel_change` | T0 red flag | Fine. | Keep. | No |
| `leg_weakness` | T1 | Two symptoms (weakness or numbness). | Keep (either is the concern). | Yes |
| `hot_swollen_joint` | T1 | Three findings (swollen, red, warm) joined by "ve": a patient with only two says "hayır". | "Ağrıyan yerde şişlik, kızarıklık ya da dokununca sıcaklık var mı?" (clinical owner: confirm "ya da" is the intent). | Yes |
| `night_pain` | T2 | Fine. | Keep. | Yes |
| `morning_stiffness` | T2 | "yarım saatten uzun" is a number in text (fine for P12: expanded). | Keep. | Yes |
| `daily_limits` | T2 | Fine. | Keep. | Yes |

## Narrative prompts (proposed wording, `content/phrases`)

Current `narrative_prompt`: "Sizi bugün buraya getiren şikâyeti kendi sözlerinizle kısaca anlatır mısınız?"
"Kısaca" asks the patient to hold back, the opposite of what we want.

| Phrase id | Proposed `text_tr` | Use |
| --- | --- | --- |
| `narrative_prompt` | "Sizi dinliyorum. Bugün sizi buraya ne getirdi? Ne hissediyorsanız, ne zamandır sürüyorsa, aklınıza ne geliyorsa kendi sözlerinizle anlatın; acele etmeyin." | First turn |
| `narrative_continue_1` (new) | "Anlıyorum. Bununla ilgili eklemek istediğiniz başka bir şey var mı?" | After a turn, while turns remain |
| `narrative_continue_2` (new) | "Başka sizi rahatsız eden, söylemek istediğiniz bir şey var mı? Yoksa \"bu kadar\" demeniz yeterli." | Second continuation; tells the patient how to finish |
| `narrative_done_ack` (new) | "Teşekkür ederim, hepsini not aldım. Şimdi birkaç şeyi doğru anladım mı diye birlikte bakalım." | Narrative ended, before the batched check |
| `follow_up_lead_in` (new, template) | "{about_label} hakkında birkaç şey daha soracağım." | Shown when `question.context` is set; `{about_label}` is the signed label only |
| `transition_questions` | "Şimdi anlattıklarınızı tamamlamak için birkaç kısa soru soracağım." | Replaces "Şimdi size birkaç kısa soru soracağım." |

New phrases need translations (en/ar/ru) and clips; the template phrase needs a clip per label or on-demand TTS.

## Engine follow-ups the proposals need (not done here)

- `duration` answer kind or the coded-from-duration rule for merge 1 (DSL + compiler + summary rendering).
- An optional per-item `ask_directly: true` flag for the "No" rows above (pregnancy, red flags,
  `cannot_bear_weight`) so a narrative fact for them is shown in the check *and* the item is still asked.
  Red flags already behave this way for replies; narrative facts for red flags are still accepted in the
  batched check today.
- Pack-level option extension for merge 3.

## Sign-off steps

1. Owner approves or edits each row above.
2. A PR edits the packs (and phrases), adds `{value, signoff}` for the changed caps with the unsigned marker,
   lists the new pack hashes under *Pending re-signoff* in `content/packs/SIGNOFF.md`, and re-renders clips.
3. The clinical owner signs: markers replaced by `{by, role, at}`, hashes moved to the signed table, a
   revision row added. Same for `content/interview/narrative.yaml` (`content/interview/SIGNOFF.md`).
