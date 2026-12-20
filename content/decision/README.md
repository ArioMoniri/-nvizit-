# Decision tables (`decision.v1`)

**Status: every table here is signed.** The tables were drafted from the guidelines listed in each
file's `sources` and signed off by the clinician; the sign-off was recorded by `Vivax Teknoloji` on the
clinical owner's instruction on 2026-12-11 (`content/packs/SIGNOFF.md`, revision 7). Each file carries
`status: signed` and the record `signoff: {role, recorded_by, on_instruction_of, at, revision}`. The
sign-off changes no behaviour: `ONVIZIT_DECISION_MODEL` still decides whether the tables pick
questions, and the `dedupe` rules still apply whatever it says.

Changing a signed table (a prior, a likelihood, a cue, an alert or a `dedupe` rule) bumps `version` and
needs a new sign-off recorded in `content/packs/SIGNOFF.md` before it ships. Never add a signature on
someone's behalf.

E8 (the dahiliye cover `chronic_illness by chronic_conditions`) was not adopted: the clinical owner
decided on 2026-12-11 to keep its removal in #58, so the general long-term illness question is always asked.

## What they are for

One file per department (`<department>.yaml`, file name = department code). Each file lists a small
hidden differential (working hypotheses with priors) and likelihoods `P(answer | hypothesis)` for
the pack items that tell the hypotheses apart. The booth's decision model
(`packages/protocols/src/onvizit_protocols/decision_model.py`) uses them to pick the next question
with the most expected information gain, minus a cost/fatigue penalty.

## What they never do

- They only **order** and **de-duplicate** questions (`dedupe`, below). The pick is always one of the engine's candidates. Red flags and
  urgent items come first. Static order is the fallback.
- They never put text in front of the patient. No hypothesis id, alias or cue is shown or spoken to
  the patient. Patient text lives only in `content/packs/**` and the i18n catalogues.
- They never diagnose and never touch triage. RED/YELLOW rules, the summary and the department
  routing ignore them.
- Hypothesis ids show up only in the staff/ops `decision_trace` of the `question_presented` event.

## Format

```yaml
department: kardiyoloji          # must equal the file name
version: "0.1.0"
status: signed                               # required, exactly this text
signoff: {role: clinician, recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}
                                             # required: role, recorded_by and at
sources: ["<guideline name>", ...]           # required, non-empty
settings:                                    # optional
  cost_weight: 0.05      # bits per minute of item answer time (pack cost_s)
  cue_weight: 3.0        # log-odds added to a hypothesis whose cue is in the opening story
  plan_boost: 1.5        # log-odds added when the background planner named the hypothesis
  min_pick_eig: 0.005    # below this, the model has no opinion (the next fallback picks)
  stop: {confidence: 0.9, min_eig: 0.03}
hypotheses:              # priors sum to 1
  - {id: stable_angina, prior: 0.2, aliases: [...], cues: [...]}
alerts:                  # story phrases that make a red-flag/urgent item go first (yes/no items)
  - {cues: ["soguk ter"], items: [chest_pain_present]}
  - {cues: ["pihti"], items: [preg_vaginal_bleeding], reader: false}   # story only (pack revision 17)
  - {cues: ["sprey yetmi"], items: [reliever_failing], deny: ["burun spreyi"]}        # pack revision 21
  - {cues: ["oynami", "hareketi yok"], items: [pregnancy, preg_reduced_movements],   # pack revision 21
     story_subject: ["bebe"], third_person_cues: ["oynami"]}
  - {cues: ["kesem patladi"], items: [pregnancy, preg_fluid_leak], not_after: ["safra"]}   # pack revision 22
deny_cues:               # optional (pack revision 9, A2/R7-1): a red flag with no alert cue
  - {items: [cp_rest_20min], cues: ["durunca gec"], findings: ["yarim saat"]}
likelihoods:
  <item>: {p_yes: {<hyp>|default: p}}                                   # yes/no
  <item>: {outcomes: [a, b], p: {<hyp>|default: [pa, pb]}}              # single choice
  <item>: {options: [a, b], p_each: {<hyp>|default: [pa, pb]}}          # multi choice (≤ 6)
  <item>: {bins: [[label, lo, hi|null]], p: {<hyp>|default: [...]}}     # numeric
dedupe:                  # optional (sim review r3); signed with the table
  order_last: [severe_bleeding]          # after every other item of the decision model's pick pool
  covers:                # the item is not asked once every `by` item is answered or told
    - {item: pain_score, by: [severity], when_yes: [chest_pain_present], cues: ["agri"]}
  implies:               # an answered or told value states another item: a pending implied fact
    - {when: {item: chest_pain_present, eq: "yes"}, item: pain_sites, value: [gogus]}
    - {when: {item: pain_sites, nonempty: true}, item: pain_present, value: "yes"}   # any non-empty multi choice
    - {when: {item: pain_sites, contains: bel}, item: pain_location, value: back}    # one option (pack revision 17)
```

An alert row with `reader: false` (pack revision 17) is read in the story only (the alert and the told fact),
never by the reply reader: a red flag's reply reading depends on whether it has cues (a denial beside other
content is a "no" only for a flag with cues), so a new story cue never changes a signed reply reading.

Pack revision 21, three optional fields of an alert row, signed with the table. `deny`: phrases that are not
what the row's cues mean ("burun spreyi" on a row whose cues say "sprey"); a cue said with one of its own words
inside such a phrase is not said, and only the phrase's words are set aside, so "burun spreyi işe yaramıyor ama
ventolin yetmiyor" still says the row. The last word of a deny phrase is read without its compound ending, so
"burun spreyi" is also "burun sprey", "burun spreyleri", "burun spreyim" (review of the build). `validate_table`
accepts `deny` only on a row that names no red flag.
`story_subject`: word stems one of which the story sentence must say beside the cue ("bebe" for the
fetal-movement cues, which are verb stems with no baby word). `third_person_cues`: cues of the row that a
first-person verb never says ("kipirdami" is not said by "kıpırdamıyorum"). The last two are read in the story
only (`match_alerts`, `alert_fact_from_narrative`): a reply to the item's own question is read with the cues as
they are. A row with none of the three is read as before.

Pack revision 22, one more optional field, signed with the table. `not_after`: single word stems that, right
before a cue, make it another thing ("safra" before "kesem patladi": the gallbladder; "burn" before "suyu geldi":
a runny nose). Read in the story (`match_alerts`, `alert_fact_from_narrative`); a reply to the item's own question is read with the cues as they are. Only the word right before the cue counts. Unlike
`deny`, it may sit on a row that names a red flag, because it never sets aside a cue said elsewhere in the
sentence.

`deny_cues` (revision 9) are read by the reply reader only, never shown or spoken: a cue said beside a denial
keeps the reader's "no" (always checked) where it would otherwise abstain (`episodic`); a cue negated by its
suffix or a following negation does not count, and any `findings` phrase, negated or not, keeps the
abstention. A cue never turns a "yes" or another abstention into "no". `validate_table` allows them only on a
yes/no red flag with no alert cue the reply reader reads (pack revision 18: a `reader: false` row does not count).

`yes_codes` (pack revision 18) on a `p_yes` row lets a single-choice item carry a signed yes/no likelihood: the
listed options are its "yes" and every other option its "no" (the three-option injured-limb question reads the
weight-bearing row with "Normal" and "Zor ama …" as the "yes"); no new number.

`dedupe` rules never name a red flag (covered or implied) or an item a RED/YELLOW rule reads (covered);
`validate_table` checks this and every item, option and value. `when_yes`/`cues` (optional, either is enough):
the cover applies only when a `when_yes` item is "yes" (answered or told) or the story says a cue. The API
writes the outcome into the session log (`item_covered`, `facts_extracted` with `origin: "implied"`), whatever
`ONVIZIT_DECISION_MODEL` says, so replay never reads a table (P15). A covered item is neither asked nor shown
as "not asked"; an implied fact is checked by the patient at the end (P2).

Cues and aliases are ASCII-folded, lower case and matched as word prefixes. A cue directly followed by
a negation (`yok`, `değil`, …) does not count. `validate_table` checks that every item, option and
outcome exists in the department pack. CI runs it (`packages/protocols/tests/test_decision_model.py`).
