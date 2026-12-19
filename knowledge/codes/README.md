# ICD-10 and ICD-11 code tables (`knowledge/codes`)

The suggestion lane (`services/inference`, `POST /internal/icd`) only ever stores a code that is in these
tables, under the title the table gives. The directory is read by
`onvizit_protocols.icd_tables.load`, which refuses a file whose sha256 differs from `MANIFEST.json`.

## What is here now: a synthetic fixture, not a licensed edition

`icd10.tsv`, `icd11.tsv` and `map_10_11.tsv` hold a few dozen rows written for the tests and the eval set
(`evals/datasets/icd_tr.yaml`). `MANIFEST.json` marks them `"synthetic": true`. The codes and titles are
illustrative and are **not** checked against any edition. A service refuses to make suggestions from tables
marked synthetic (`ONVIZIT_ICD_ALLOW_SYNTHETIC=true` lifts that for development only), and
`GET /internal/icd/status` never reports `can_enable: true` for them, so they cannot reach a doctor.

## What is open and what is not

`SOURCES.md` says which file comes from where, under which terms, and gives the one command that builds a
real table directory. In short: the WHO ICD-11 list with Turkish titles is committed under
`who-icd11-mms-2026-01/` (CC BY-ND 3.0 IGO: code, title and URI stay together, with attribution); the ICD-10
list with Turkish titles is supplied by the hospital at install time; the WHO map is fetched, not committed;
`side/` is this project's own list of categories that may ask for a side; no clinician has reviewed it and it
is not applied unless the build is told to (`--side-tiers`, `--side-review`).

## What the owner must supply

1. **The ICD-10 list the hospital system accepts**: the edition its diagnosis field validates against, with
   Turkish titles. One row per code, categories (`R07`) and subcategories (`R07.4`) alike.
2. **The ICD-11 list** (MMS linearisation, one named release) with stem codes, and Turkish titles where an
   official translation exists (English titles are used where there is none).
3. **The ICD-10 to ICD-11 map** of the same two editions, if the publisher has one. Without it every
   suggestion carries one code and `mapped: false`.
4. **Which codes need a side** (Sağ / Sol / Bilateral) in the examination form, as a `needs_side` column
   or a separate list of codes. Without it no code asks for a side.
5. **The right to ship these files in the bundle**: a written statement of the licence, and the text for the
   manifest's `source` field (who supplied the lists, when, under which licence).
6. **The medical officer's approval of the editions**, recorded with the bundle.

The lists may be CSV or TSV with a header; any column names (they are mapped on the command line).

## Building the tables

From published source files, `scripts/fetch_icd_sources.py tables` does all of it in one step (see
`SOURCES.md`). From lists that are already one row per code:

```
uv run python scripts/build_icd_tables.py \
    --icd10 <icd10 list> --columns10 code=<their code column>,title_tr=<their title column> \
    --icd11 <icd11 list> --columns11 code=<...>,title_en=<...> \
    --map <map list> \
    --edition10 "<edition>" --edition11 "<release>" --source "<who, when, licence>" \
    --out <table directory>
uv run python scripts/build_icd_tables.py --check <table directory>
```

The script derives what a list leaves out (parent, leaf, chapter), writes the three tables and the manifest,
and loads the result as the service will. It prints counts and hashes, never a title. The licensed tables are
not committed to this repository unless the licence allows it: they travel in the bundle, and the service is
pointed at them with `ONVIZIT_ICD_TABLES_DIR`. Tables put in place while the service runs are picked up
without a restart.

## Format

`MANIFEST.json`: `format` (1), `synthetic`, and per file its name, sha256 and row count; for the two code
tables also `edition`, `source` and `symptom_chapters` (the sign and symptom chapters: `18` of ICD-10, `21`
of ICD-11).
`attachments` (optional) pins files that travel with the tables: the ICD-11 URI list, the notice and
the licence copy. `MANIFEST.template.json` shows every field.

`icd10.tsv`, `icd11.tsv` (UTF-8, tab-separated, one header line):

| Column | Meaning |
| --- | --- |
| `code` | `R07.4`; ICD-11 stem codes only (`MD30.Z`), no post-coordination |
| `title_tr`, `title_en` | at least one; the Turkish title is the one stored |
| `parent` | the less specific code, or empty |
| `is_leaf` | `1` when no row names this code as its parent |
| `chapter` | chapter number; decides whether a code is a sign or symptom code |
| `needs_side` | `1` when the examination form wants a side with the code |

`map_10_11.tsv`: `icd10`, `icd11`; one link per row.

## Switching the lane on

1. Build the tables and set `ONVIZIT_ICD_TABLES_DIR`.
2. `POST /internal/icd/self-check` runs one council on a made-up case against the tables and the model.
3. `GET /internal/icd/status` shows the table state, editions, row counts and the self-check; `can_enable`
   is true only with licensed tables and a passed self-check.
4. Run the eval set against the pod's model (`onvizit_evals.icd.run_live`); every stored code must be in the
   tables and no forbidden code may be stored. The expected codes of `evals/datasets/icd_tr.yaml` are the
   fixture's and have to be reviewed against the licensed edition first.
5. Only then set `icd.enabled`. The scope (sign and symptom codes plus conditions the patient stated) is
   fixed in code; widening it is a signed revision, not a setting.
