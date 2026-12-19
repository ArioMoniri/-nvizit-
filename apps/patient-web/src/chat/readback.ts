/**
 * Pack revision 20 (sign-off item 10): the yes/no items whose signed label does not read as a sentence in
 * the approved read-back frame "Yani {label} var / yok, doğru mu?" (the owner's read-through of all 198
 * yes/no labels marked 28: a bracket or a slash in the label, a past event, a double negative on "no",
 * third person said to the patient, no noun). They keep the old read-back ("Yani {label} — Hayır, doğru
 * mu?") until the owner words them. The same list is in docs/review/clinical-signoff-r20-2026-12-19.md; a
 * test keeps the two equal. Item ids only: no patient text.
 */
export const READBACK_OLD_FORM: ReadonlySet<string> = new Set([
  "diabetes",
  "pregnancy_confirmed",
  "periods_stopped",
  "anti_d_received",
  "cp_recent_immobility",
  "cp_prior_clot",
  "ha_pattern_change",
  "ha_progressive",
  "abd_no_stool_gas",
  "blood_vomit_stool",
  "atopy_history",
  "self_harm_thoughts",
  "oral_steroid_12m",
  "cp_rest_20min",
  "cannot_swallow_saliva",
  "mouth_opening",
  "worst_headache",
  "headache_side",
  "hormonal_contraception",
  "cancer_history",
  "infant_under_3_months",
  "child_lethargy",
  "child_seizure",
  "antipyretic_given",
  "harm_to_others",
  "urinary_retention",
  "uro_no_fluids",
  "kidney_stone_history",
]);
