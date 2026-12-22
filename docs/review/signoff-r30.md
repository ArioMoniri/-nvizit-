# Sign-off draft: sim round 30 (T1)

**Status: draft, not signed.** The shipped signed packs and decision tables stay in use until the clinical owner
signs. Nothing in `content/` is changed by this draft. `content/packs/SIGNOFF.md` is left for the owner: no
row, no hash and no signature is recorded here. The revision number is given when it is signed.

Found in sim round 30 (`docs/handoff/sim-review-r30.md`, PR #278). The code-only fixes of the same round (T2
contact masking, T3 contact clauses in the complaint, T4 a confirmed severity word, T5 the staff story wording
of a word-answered 0–10 item) are in the round-30 fixes PR. This file lists only what needs the owner.

## T1 (major): a told cough in dahiliye asks no breathing red flag

### What the shipped dahiliye pack and decision table do with "öksürük"

- **Pack** (`content/packs/dahiliye.yaml` 0.1.10; includes `common`, `ddx_chest_pain`, `ddx_headache`,
  `ddx_abdominal_pain`): no cough item, no cough module, no trigger on a cough. The story reader fills
  `cough_present` only in a pack that has the item (`narrative_fill`, sim review r16 m7), and dahiliye has none.
  P43's story ("üç gündür öksürüğüm var, balgam çıkarıyorum") fills only `chief_complaint` and `onset`.
- **Decision table** (`content/decision/dahiliye.yaml` 0.1.7): seven hypotheses (gastroenteritis, peptic,
  hepatobiliary, urinary, metabolic, systemic infection, malignancy). None is respiratory, no cue is "oksur",
  and no alert row names a breathing or coughing-blood phrase. So the order goes to the abdominal and diabetes
  items.
- **The signed items that exist elsewhere:**

| Item | Where | Signed wording (patient) | Tier, flag | Rule today |
| --- | --- | --- | --- | --- |
| `breathless_at_rest` "Dinlenirken ağır nefes darlığı" | `common.yaml`, module `allergy_reaction` (opened only by `allergy_group_clash`) | "Şu anda otururken bile nefes almakta çok zorlanıyor musunuz?" | T0, red flag | RED `r_breathless_at_rest` (`s_red_allergy`); unknown: YELLOW `y_allergy_reaction_unknown` with "Yanıtlanmadı: …". Always asked in gogus_hastaliklari (revision 15 `tier_overrides`), opened by kardiyoloji `t_hf_detail` (revision 17 `activate_items`) |
| `chest_pain_present` "Göğüs ağrısı" | `ddx_chest_pain.yaml`, module `cp_complaint` | "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile." | T0 | a "yes" opens `cp_ddx` (RED `r_cp_abrupt_tearing`, unknown `y_cp_ddx_red_flag_unknown`) |
| `coughing_blood` "Öksürükle kan gelmesi" | `gogus_hastaliklari.yaml` only (no module: always asked there) | "Öksürürken ağzınızdan kan geldi mi?" | T0, red flag | RED `r_coughing_blood` (`s_red_chest`); unknown: gogus `y_red_flag_unknown` |
| `cough_present` "Öksürük" | `gogus_hastaliklari.yaml` only | "Öksürüğünüz var mı?" | T0 | opens gogus module `cough` |
| `cp_haemoptysis` "Göğüs ağrısıyla öksürükte kan" | `ddx_chest_pain.yaml`, module `cp_ddx` | "Son günlerde öksürürken ağzınızdan kan geldi mi?" | T2, no flag | a "yes" opens the bleeding screen; no RED |

### Proposed: the smallest signed change (option A, recommended)

Only signed items, signed wording and the signed RED script text are used. No new patient-facing text and
no new clip.

**A1. `dahiliye.yaml` 0.1.10 → 0.1.11:**

- A1.1 Module `{id: cough_told, title_tr: "Öksürük"}` (the signed title of the gogus module `cough`).
- A1.2 Item `cough_present`, the signed gogus item, recorded from the story and asked only as its told-check:

  ```yaml
  - id: cough_present
    kind: yes_no
    tier: T2
    module: cough_told
    section: complaint
    label_tr: "Öksürük"
    text_tr: "Öksürüğünüz var mı?"
  ```

- A1.3 Trigger, on the told (pending) or answered cough:

  ```yaml
  - id: t_cough_breathing
    when: {item: cough_present, eq: "yes"}
    activate_modules: [cough_told]
    activate_items: [breathless_at_rest, chest_pain_present, coughing_blood]
  ```

- A1.4 `precedence`, as gogus_hastaliklari has (the bleeding screen after the department's own red flags):
  `{before: breathless_at_rest, after: severe_bleeding, unless_told: [severe_bleeding]}` and
  `{before: coughing_blood, after: severe_bleeding, unless_told: [severe_bleeding]}`.
- A1.5 `y_red_flag_unknown` gains `{item: coughing_blood, eq: "unknown"}` (its signed staff line "Yanıtlanmadı:
  {yanitlar}" then names it). `breathless_at_rest` unknown is already YELLOW through common
  `y_allergy_reaction_unknown`.

**A2. `common.yaml` (version bump): `coughing_blood` moves here from gogus_hastaliklari, the way revision 15
moved `breathless_at_rest`.** Same id, label, wording, tier and flag. It sits in a new module
`{id: cough_red_flags, title_tr: "Öksürük"}` that no common trigger opens, so no other department asks it.
`r_coughing_blood` moves with it (`when: {item: coughing_blood, eq: "yes"}`), with the script
`s_red_cough`. That script's text is the signed RED script text "Görevliye haber verildi. Birisi hemen yanınıza
gelecek. Bu arada oturup dinlenin.", the text of `s_red_chest` and `s_red_internal`, so it uses the same clip.

**A3. `gogus_hastaliklari.yaml` (version bump):** the item and `r_coughing_blood` are removed (they come from
common now). `tier_overrides` gains `{item: coughing_blood, tier: T0, ask_always: true}`, so it is still always
asked there, as `breathless_at_rest` is. `y_red_flag_unknown` and the precedence row keep reading
`coughing_blood`. `s_red_chest` stays, because `r_reliever_failing_severe` uses it.

**A4. Translations (en, ar, ru):**
- the `cough_present` text moves to `i18n/*/dahiliye.yaml`, copied from `i18n/*/gogus_hastaliklari.yaml` with no new wording;
- the `coughing_blood` text moves from the gogus files to `i18n/*/common.yaml`;
- the module titles are copied the same way;
- every edited pack's `source_sha256` is re-pinned.

**A5 (optional). `content/decision/dahiliye.yaml` 0.1.7 → 0.1.8:** two alert rows are copied verbatim from the
signed gogus table, so that a told red flag is asked first:
- `{cues: ["nefes alamiyor", "nefesim kesil", "boguluyor", "otururken nefes"], items: [breathless_at_rest]}`;
- `{cues: ["kan tukur", "kanli balgam", "oksurunce kan", "agzimdan kan"], items: [coughing_blood]}`.

No prior, likelihood, deny cue or dedupe rule changes.

### The exact list to sign (option A)

| # | File | Change |
| --- | --- | --- |
| A1.1 | `dahiliye.yaml` | module `cough_told` "Öksürük" |
| A1.2 | `dahiliye.yaml` | item `cough_present` (signed gogus label "Öksürük" and text "Öksürüğünüz var mı?"), T2, module `cough_told` |
| A1.3 | `dahiliye.yaml` | trigger `t_cough_breathing`: `cough_present` = yes → module `cough_told`, items `breathless_at_rest`, `chest_pain_present`, `coughing_blood` |
| A1.4 | `dahiliye.yaml` | precedence: `breathless_at_rest`, `coughing_blood` before `severe_bleeding` (unless told) |
| A1.5 | `dahiliye.yaml` | `y_red_flag_unknown` + `coughing_blood` = unknown |
| A2 | `common.yaml` | `coughing_blood` moved from gogus (module `cough_red_flags` "Öksürük"); `r_coughing_blood` moved, script `s_red_cough` (signed RED script text) |
| A3 | `gogus_hastaliklari.yaml` | item and rule removed; `tier_overrides` `{item: coughing_blood, tier: T0, ask_always: true}` |
| A4 | `i18n/{en,ar,ru}/{dahiliye,common,gogus_hastaliklari}.yaml` | texts moved, no new wording; `source_sha256` re-pinned |
| A5 (optional) | `content/decision/dahiliye.yaml` | two alert rows copied from the gogus table |

### Checked in a scratch build (not shipped)

A copy of `content/` with A1 to A3 applied was run through the API with the real engine, rules only, the
signed follow prompts on and the decision model on. Results:
- **P43** (`r29-story-contacts`): before prompt 2 the booth asks
  - the told-check of `cough_present`,
  - `blood_vomit_stool`, `coughing_blood`, `breathless_at_rest`,
  - `fever_present`, `abdominal_pain`, `age_years`, `chest_pain_present`.

  That is 25 questions in all (21 without the change).
- **RED:** a "yes" to `coughing_blood` (`r_coughing_blood`) or to `breathless_at_rest` (`r_breathless_at_rest`)
  in dahiliye is RED at once.
- **gogus_hastaliklari:** `coughing_blood` and `breathless_at_rest` are still asked first.
- **A dahiliye story with no cough** ("son zamanlarda çok halsizim, yorgunum", "karnım ağrıyor iki gündür") asks
  no cough question. The module keeps `cough_present` to its told-check. Without the module the item is asked
  cold within the budget.

### Option B (smaller, not recommended)

Use the `cp_haemoptysis` already included from `ddx_chest_pain` in A1.3 in place of `coughing_blood`, and leave
out A2 and A3. That touches dahiliye only. But `cp_haemoptysis` is T2 and no red flag: in the scratch build it was
asked only after prompt 2, and a "yes" only opens the bleeding screen. A RED would need a new dahiliye rule. Its
staff label also says "Göğüs ağrısıyla", which is wrong for a cough without chest pain.

### Safety

- **Escalation only:** three red-flag or T0 questions are added after a told cough, and no level is lowered.
- **No new rule:** `r_coughing_blood` keeps its `when`, and only its pack and script id change.
- **No patient-facing text:** the told-check uses the signed told-confirm template.
- **Staff lines unchanged:** the YELLOW staff lines are the signed "Yanıtlanmadı: {yanitlar}".

When signed, the hashes of `dahiliye`, `common` and `gogus_hastaliklari` change, and with A5 the decision table
too (the signed table of `content/packs/SIGNOFF.md`). The same trigger could later be added to other adult
departments where a cough is told (for example `enfeksiyon_hastaliklari`, `kulak_burun_bogaz`). That is not
proposed here.

## Code fixes of the round (no signed words; listed for the owner's information)

- **T2:** the contact masking takes the spoken and spaced forms. The PHI canary covers it. Ages, durations,
  doses and temperatures are kept.
- **T3:** the masked contact and a request to use it are left out of the complaint. The verbatim story stays the evidence.
- **T4:** the confirmed verbal word replaces the told one.
- **T5:** the staff story shows "Şikâyetin şiddeti: Hastanın sözleri: orta.". It is built from:
  - the signed story template "{label}: {value}.";
  - the signed item label;
  - the signed staff label "Hastanın sözleri" (sign-off r3 D13);
  - the patient's own reply.

  No new template or staff phrase. A shorter staff wording (for example "sayı vermedi", as the review suggests)
  would be new words and is not proposed.
