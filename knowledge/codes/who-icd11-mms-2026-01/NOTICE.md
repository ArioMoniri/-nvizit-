# ICD-11 list: source, licence and what was added

`icd11.list.tsv` holds the stem codes of **ICD-11 for Mortality and Morbidity Statistics (MMS)**, release
2026-01, with the Turkish titles published by the **World Health Organization (WHO)**.

- Source file: `SimpleTabulation-ICD-11-MMS-tr.zip` from
  <https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-tr.zip>
  (sha256, release stamp and the day it was fetched are in `SOURCE.json`).
- Citation: International Classification of Diseases, Eleventh Revision (ICD-11), World Health Organization
  (WHO) 2019, <https://icd.who.int/browse11>. Licensed under the Creative Commons Attribution-NoDerivatives
  3.0 IGO licence (CC BY-ND 3.0 IGO).
- Licence terms: `icd11-license.pdf` in this directory is the copy of
  <https://icd.who.int/en/docs/icd11-license.pdf> that was read on the day of the fetch. Licence text:
  <https://creativecommons.org/licenses/by-nd/3.0/igo/legalcode>.

WHO does not endorse this product and is not affiliated with it. WHO gives no warranty for the
classification.

## What is WHO's and what is not

From WHO, unchanged: the `code`, the Turkish title (`title_tr`), the English title (`title_en`) and the
linearization `uri` of every category. Titles are copied letter for letter; only the leading outline dashes
of the tabulation, zero-width marks and surrounding blanks are removed.

Not from WHO (additions of this project, as section 1.2.5 of the licence asks them to be named):

- `parent` (the next shorter code in this list) and `chapter` are read off the tabulation's layout;
- an empty `title_tr` means the Turkish file gives no title of its own for that code (it is missing or
  letter for letter the English one); the English title is then the one shown;
- in a built table directory: `is_leaf`, `needs_side`, and the pairing with ICD-10 codes.

Left out of the list: chapters and blocks (they carry no code), chapter V (functioning assessment) and
chapter X (extension codes), which are not stem codes.

## Conditions that travel with every copy

Section 1.2.3 of the licence: "Incorporation of Classifications into a software product, in data
transmission and storage must include Classifications code, title and URI." A table directory built by
`scripts/fetch_icd_sources.py` therefore carries `icd11_uri.tsv` (code and URI), this notice and the licence
copy, each pinned in the manifest. Do not rename the classification, do not edit a title, do not ship the
codes without their URIs, and do not use the WHO name or emblem beyond this citation.
