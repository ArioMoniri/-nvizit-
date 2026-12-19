# ICD tables: which file comes from where, and how to build them

Checked on 2026-12-19. This is a reading of the published licence texts, not legal advice.

| Part | Source | In this repository | At install time |
| --- | --- | --- | --- |
| ICD-11 codes, Turkish and English titles, URIs | WHO, ICD-11 MMS release 2026-01, Turkish file | **Yes**: `who-icd11-mms-2026-01/` | nothing to do: it is the built-in table set |
| ICD-10 codes with Turkish titles | the national list of the Ministry of Health coding reference server | **No** | the hospital uploads its export in the admin panel |
| ICD-10 to ICD-11 map | WHO, mapping tables 2026-01 | **No** | fetched from WHO in the admin panel (sha256 pinned), or uploaded |
| Which codes ask for a side | this project's derivation (`side/`), approved by the owner on 2026-12-19 after seven categories were removed | **Yes**: codes, tier and counts only | tier A is applied to an imported ICD-10 list |

`knowledge/codes/icd10.tsv`, `icd11.tsv`, `map_10_11.tsv`, `icd11_uri.tsv` and `MANIFEST.json` are the small
synthetic fixture the tests use.

## In the admin panel

Page "ICD tabloları" (`docs/ops/icd-import.md`; API in `docs/contracts/onprem-v1.md`, section 11.1). Each
upload carries a source statement: publisher, release, the licence or written permission, and the unit that
supplied the list (a role, never a person). The statement is stored with the version, written into the
manifest's `source` field and into the audit log. The panel and the command line share one importer
(`onvizit_protocols.icd_import`), so what is said below about each source holds for both.

## The one command (development and evals)

```
uv run python scripts/fetch_icd_sources.py tables \
    --icd10 <the hospital's ICD-10 export: xlsx, csv or tsv> \
    --columns10 "code=<their code column>,title_tr=<their title column>" \
    --edition10 "<edition name as every stored row will carry it>" \
    --source10 "<publisher>; <release>; <URL>; fetched <YYYY-MM-DD>; <licence or terms>" \
    --icd10-permission "<where the written permission is on record>" \
    --map <mapping.zip> \
    --out <table directory>
uv run python scripts/build_icd_tables.py --check <table directory>
```

- Offline: give `--map` a `mapping.zip` that was carried in, or leave it out (then no suggestion is paired).
  Online: `--download-map <directory>` fetches it from WHO into a new directory and refuses it when the sha256
  is not the reviewed one.
- Without `--icd10-permission` the tables are marked test-only (`"synthetic": true`): the service will not
  show them to a doctor and `can_enable` stays false.
- Without `--side-tiers` no code asks for a side. `--side-tiers A --side-review "<where the review of the side
  list is on record>"` applies the marks; marks applied with no `--side-review` leave the tables test-only,
  and the manifest's ICD-10 `source` says which tiers were applied and under which review.
- An export in the Windows Turkish code page: add `--encoding cp1254`. An old `.xls` file: save it as `.xlsx`.
- The command prints row counts, the map coverage and hashes, never a title. The manifest it writes follows
  `MANIFEST.template.json`.

The directory holds `icd10.tsv`, `icd11.tsv`, `map_10_11.tsv`, `MANIFEST.json`, and the attachments pinned in
the manifest: `icd11_uri.tsv` (the URI of every ICD-11 code), `NOTICE.md`, `icd11-license.pdf`, `map_pairs.tsv`
(every link of the map source) and `PARTS.json` (what each part came from).

## ICD-11 (committed)

- File: `SimpleTabulation-ICD-11-MMS-tr.zip`,
  <https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-tr.zip>, sha256
  `c96fba63ea3fb36de63e151ce375b3081870485137c046a75c01f7eae0348168`, release stamp
  `Version:2026 Jan 17 - 05:30 UTC`.
- Licence, from <https://icd.who.int/en/docs/icd11-license.pdf> (a copy is in `who-icd11-mms-2026-01/`):
  "1.2. Classifications License. The Classifications are licensed under the Creative Commons Attribution-NoDerivs
  3.0 IGO license"; "1.2.2. WHO does not consider incorporation of the Classifications into a software product to
  be an “adaptation”, provided that you do not do any of the following: a. Reproduce or remodelling the
  Classifications in part or whole and distribute it under a different name or without attribution; b. Reproduce
  and distribute the Classifications in part or whole without the Classifications’ codes; c. Reproduce the
  Classifications in part or a whole without the Classifications URIs"; "1.2.3. Incorporation of Classifications
  into a software product, in data transmission and storage must include Classifications code, title and URI.";
  "1.2.5. Adding data fields to Classifications concepts is permitted if such additions are clearly identified as
  additions that do not originate from WHO."
- What the file holds: 35,664 coded categories. The list keeps the 18,375 stem codes of chapters 01 to 26 and
  leaves out chapter X (extension codes, 17,159) and chapter V (functioning assessment, 130). Every kept code
  has an English title and a linearization URI; 53 have no Turkish title of their own (the Turkish file repeats
  the English word, as for Latin names) and show the English one. Nothing is machine-translated.
- It is read from the `.xlsx` in the zip: the `.txt` has line breaks inside cells.
- To rebuild the list from the WHO file:
  `uv run python scripts/fetch_icd_sources.py icd11 --source <zip> --fetched <day> --out knowledge/codes/who-icd11-mms-2026-01`.
  A new WHO release is a new directory and a new review of the licence, never an edit of this one.

## ICD-10 with Turkish titles (not committed)

No licence could be read for the national list, and WHO's own text says it cannot grant one for a translation:
"WHO is the copyright holder of ICD-10, and can grant licences for the use of ICD-10 worldwide for commercial
and non-commercial uses." and "ICD-10 has also been translated into many other languages. WHO does not publish
these language version and cannot authorize the use of these language versions. If you wish to obtain any of
these language versions, you need to contact the relevant authorities."
(<https://cdn.who.int/media/docs/default-source/publishing-policies/copyright/who-faq-licensing-icd-10.pdf>)

So the list is never committed and never bundled. An installation uploads its own copy in the admin panel
and records the permission in the upload's source statement. What the permission should cover:

1. from the Ministry of Health directorate that runs the coding reference server, for the Turkish titles;
2. from WHO (licensing@who.int), for ICD-10 inside a commercial software product, or proof that an existing
   licence covers this product.

What the operator does: on a network that reaches it, download the ICD-10 list as an Excel export from the
coding reference server (<https://skrs.saglik.gov.tr/>, ICD-10 list, "Excel" export; the address reported
for the export is <https://skrs.saglik.gov.tr/Anasayfa/ICD10ExportExcel>, not confirmed), keep a copy of the
site's terms of use, and upload the file in the panel. The server did not answer from the build
network, so its column names are not known here: open the file, read the header row, and name the code and
title columns in the upload's column mapping (`--columns10` on the command line). Rows that are not a code by form (block headings) are skipped and counted; a
code listed twice with different titles stops the import and names the line.

## ICD-10 to ICD-11 map (fetched, not committed)

- File: `mapping.zip`, <https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip>, sha256
  `2eb158cf2a0d53690d6e9baf0956f7617e1315e4f2a44dfc3db3be8f49193a1d`. The table used is
  `10To11MapToOneCategory`.
- The zip carries no licence text. The ICD-11 licence says: "1.2.4. Mapping or producing crosswalks between other
  classifications and terminologies and Classifications and producing translations are not covered by the
  Classifications License and are subject to a separate written agreement from WHO."
  (<https://icd.who.int/en/docs/icd11-license.pdf>). Bundling it needs WHO's written confirmation (icd@who.int);
  until then each installation fetches its own copy: "WHO eşlemesini indir" in the panel downloads it from the
  address above and refuses any other sha256; a pod without internet access gets the file uploaded instead.
- Kept: a link when the ICD-10 code is in the hospital's list and the target is one stem code of the ICD-11
  list. Left out and counted: ICD-10 codes the list does not hold, rows with no ICD-11 code, and targets that
  are several codes joined together.
- The map only pairs two codes the council proposed on its own. It never produces an ICD-11 code from an
  ICD-10 code, and every stored item stays a suggestion the doctor confirms.

## Side (committed as this project's own list)

See `side/NOTICE.md`. The side is a separate field next to the code (Sağ / Sol / İki taraflı), never a code
suffix. In ICD-11 the matching extension codes are XK9K (Sağ), XK8G (Sol), XK9J (İki taraflı) and XK70 (Tek
taraflı, belirtilmemiş); they are extension codes and are not in the stem-code list.

The list is a count over the US modification laid on whole WHO categories. An earlier review found codes
marked that have no side; their seven categories were taken out of tier A (`side/NOTICE.md`, "Removed after
review"), and the owner then approved the draft list on 2026-12-19 in the clinician and pharmacist roles. On
that approval tier A is applied to an ICD-10 list imported from the panel. An ICD-10 code asks for a side
when its category is in tier A; an ICD-11 code does when every ICD-10 code the map links to it (or to its
whole four-character category) does. Both rules are additions of this project. The lane holds a code back
when it asks for a side and none is known. On the command line no mark is applied unless `--side-tiers` is
given, and marks without `--side-review` leave the tables test-only.

## Measured on 2026-12-19 (ICD-10 side: an unlicensed test booklet, used for the importer test only)

- ICD-11: 18,375 codes; 1,241 in the symptom chapter (21).
- ICD-10 test list: 11,329 codes (2,036 categories, 9,293 subcategories).
- Map: 12,301 coded rows; 10,774 links kept; 95.1 % of the ICD-10 test list has a link. Not kept: 1,040 rows
  whose ICD-10 code the test list does not hold, 78 without an ICD-11 code, 406 joined targets, 3 extension-code
  targets.
- Side: with tier A as it was then (231 categories), 1,613 ICD-10 codes and 1,962 ICD-11 codes asked for one.
  Not measured again after the seven categories were removed (the test booklet is not in the repository).
- Eval set (`evals/datasets/icd_tr.yaml`): every code it names exists in these tables. Scripted on the real
  tables, 8 of 10 cases store what the set expects and no forbidden code is stored. Two differ because the
  scripted seat titles were written for the synthetic titles: `icd-abdomen-04` (MD81.4) and `icd-knee-07`
  (R53, MG22) lose a vote on the title check. Real map targets also differ from the fixture's (for example
  R51, R53, R11, R42, M17.9, J45.9 and G43.9 link to other ICD-11 codes than the fixture pairs them with).

## Before `icd.enabled` is switched on

Done in the product:

- Every stored and sent ICD-11 suggestion carries code, title and the WHO URI (section 1.2.3 quoted above).
- The WHO citation and the licence link are shown where ICD-11 content is shown; no WHO emblem.
- The switch is refused unless the active tables are loaded and their self-check has passed.
- The owner approved the two editions, the instruction files, the scope rule, the expected codes of the eval
  set and the side list on 2026-12-19, by role (`docs/review/icd-signoff-2026-12-19.md`).

Still for the installation:

1. The permissions for the ICD-10 list are on record and named in the upload's source statement.
2. A decision on the map: fetch per installation (as now) or WHO's written confirmation to bundle.
3. The eval set is run live against the imported tables and its seat titles are checked against the real
   ones (they were written for the synthetic titles).
4. Whether reimbursement still requires ICD-10 is confirmed, so an ICD-11 suggestion is not taken for the code
   the doctor must enter.
