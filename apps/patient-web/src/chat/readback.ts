/**
 * Pack revision 20 (sign-off item 10): the yes/no items the build left out of the approved read-back frame
 * "Yani {label} var / yok, doğru mu?" because their signed label does not read as a sentence in it (a
 * bracket or a slash in the label, a past event, a double negative on "no", third person said to the
 * patient, no noun). They keep the old read-back ("Yani {label} — Hayır, doğru mu?"). The list is the
 * build's choice, not the owner's: the read-through of all 198 yes/no labels that the approved item asks
 * for has not happened yet, and the owner decides each of these 28 (10 are red flags). The same list, and
 * all 198 labels in the frame, are in docs/review/clinical-signoff-r20-2026-12-19.md; a test keeps the two
 * equal. Item ids only: no patient text.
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
