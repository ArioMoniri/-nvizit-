# Side list: what it is and where it comes from

`side_relevant_icd10.tsv` lists three-character ICD-10 categories for which a side (Sağ / Sol / İki taraflı)
is worth recording next to the diagnosis. It is **this project's own derivation, not an official list** of
WHO or of the Ministry of Health.

Review on record: the owner approved the draft list on 2026-12-19 in the clinician and pharmacist roles
(`docs/review/icd-signoff-2026-12-19.md`), after the seven categories under "Removed after review" were
taken out of tier A. Nothing beyond that approval is claimed: no category-by-category clinical review has
been done.

- `icd10_category`: the category; the mark applies to it and to its subdivisions.
- `tier`: `A` (224 categories) when half or more of the codes of that category in the US clinical
  modification name a side; `B` (87) when some do but fewer than half. Tables imported from the admin
  panel apply tier `A` under the review above. On the command line no tier is applied by default:
  `--side-tiers A` (or `AB`) of `scripts/fetch_icd_sources.py` applies the marks, and without
  `--side-review "<where the review is on record>"` such tables are marked test-only and never reach a
  doctor. Tier `B` is not covered by a use in the product: it is offered, never asked.
- `cm_codes`, `cm_codes_naming_side`: the two counts the tier rests on. They are the counts of the source
  review, not a plain word count: for 8 categories the review counted fewer titles than a search for
  "left", "right", "bilateral" and "unilateral" finds.

Evidence: ICD-10-CM FY2027 code descriptions (`icd10cm-code-descriptions-2027.zip`, sha256
`93e3ad6004badf470c55bfe679b748ae88fd9b2b421851e409eec382c7713b9a`). Source: CDC (National Center for Health
Statistics). The agency's page on the use of its materials says: "Most of the information on the CDC and
ATSDR websites is not subject to copyright, is in the public domain, and may be freely used or reproduced
without obtaining copyright permission." and asks for attribution
(<https://www.cdc.gov/other/agencymaterials.html>). Only category codes and counts are kept here; no title of
any classification is in the file. The use of this material does not imply endorsement by CDC.

Limits: the US modification is not the Turkish list, and words such as "left" in a code title do not always
mean a paired organ. The tier is a count over a whole category of the US modification, applied to the whole
WHO category, so it can mark codes that have no side at all. A mark holds a suggestion back when no side is
known. The oncology sites C07, C09, C30.0, C38.4, C41.3, C41.4 and C45.0 are candidates to add by hand in a
later review.

## Removed after review

An earlier review of a table built with tier `A` found codes marked that have no side: ICD-10 I70.0, M10.9,
M06.9, H81.1, H52.1, G81.9 and M80.0, and over the map ICD-11 FA20, FA25, BD40, 9D00 and AB31.0. The list
works on whole categories, so their seven categories were taken out of tier `A` (and out of the file) before
the list was approved:

| Category | Counts in the US modification (codes, codes naming a side) | Code the review named |
| --- | --- | --- |
| G81 | 15, 12 | G81.9 |
| H52 | 37, 24 | H52.1 |
| H81 | 29, 21 | H81.1 |
| I70 | 246, 174 | I70.0 |
| M06 | 101, 56 | M06.9 |
| M10 | 121, 70 | M10.9 |
| M80 | 324, 192 | M80.0 |

They can come back below the category level (only the subdivisions that are paired) in a later review.
