# ICD-10 and ICD-11 code tables (`knowledge/codes`)

The suggestion lane (`services/inference`, `POST /internal/icd`) only ever stores a code that is in its
tables, under the title the table gives. A table directory is read by
`onvizit_protocols.icd_tables.load`, which refuses a file whose sha256 differs from `MANIFEST.json`.

## What is here

| Path | What it is |
| --- | --- |
| `who-icd11-mms-2026-01/` | The WHO ICD-11 list with Turkish titles (18,375 stem codes, each with its URI), its source record, notice and licence copy. **The built-in table set of the product**: on a fresh install the suggestion lane runs on it alone (ICD-11 only). |
| `side/` | This project's list of ICD-10 categories that ask for a side; tier A is applied to an imported ICD-10 list under the review named in `side/NOTICE.md`. |
| `icd10.tsv`, `icd11.tsv`, `map_10_11.tsv`, `icd11_uri.tsv`, `MANIFEST.json` | A synthetic fixture of a few dozen rows for the tests and the eval set (`evals/datasets/icd_tr.yaml`), marked `"synthetic": true`. Its codes, titles and URIs are made up and are **not** checked against any edition. A service refuses to make suggestions from tables marked synthetic (`ONVIZIT_ICD_ALLOW_SYNTHETIC=true` lifts that for development only), and its status never reports `can_enable: true` for them. |
| `MANIFEST.template.json` | Every field of a built directory's manifest. |
| `SOURCES.md` | Which file comes from where and under which terms. |

Never committed here: an ICD-10 list with Turkish titles and the WHO ICD-10 to ICD-11 map. Their licences do
not allow it (`SOURCES.md`); each installation imports its own.

## How the tables reach the service

**From the admin panel** (the way an installation works; operator guide `docs/ops/icd-import.md`, API in
`docs/contracts/onprem-v1.md` section 11.1). A platform operator uploads the ICD-10 list, the ICD-11 list or
the map, each with a source statement (publisher, release, licence or permission, and the unit that supplied
it), or has the WHO map fetched with its pinned sha256. Each upload is checked and converted by
`onvizit_protocols.icd_import` and becomes a new version, which is not in use until it is activated. The
versions are kept in PostgreSQL; the inference service fetches the active one and loads it with no restart.
Until an ICD-10 list is imported, every suggestion carries one ICD-11 code and `mapped: false`.

**From the command line** (development, evals, a look at what a source gives). The same importer:
`scripts/fetch_icd_sources.py tables` builds a directory from published source files (see `SOURCES.md`), and
from lists that are already one row per code:

```
uv run python scripts/build_icd_tables.py \
    --icd10 <icd10 list> --columns10 code=<their code column>,title_tr=<their title column> \
    --icd11 <icd11 list> --columns11 code=<...>,title_en=<...> \
    --map <map list> --attach <icd11_uri.tsv: code and WHO URI of every ICD-11 code> \
    --edition10 "<edition>" --edition11 "<release>" --source "<who, when, licence>" \
    --out <table directory>
uv run python scripts/build_icd_tables.py --check <table directory>
```

A service started with `ONVIZIT_ICD_TABLES_DIR` uses that directory and does not fetch from the panel.
Both scripts print counts and hashes, never a title.

## What the owner supplies

1. **The ICD-10 list the hospital system accepts**: the edition its diagnosis field validates against, with
   Turkish titles. One row per code, categories (`R07`) and subcategories (`R07.4`) alike. Any column names.
2. **The right to use it**: the licence or the written permission, entered in the source statement of the
   upload.
3. Optional: **another ICD-11 release** than the built-in one, and **a map** other than WHO's.

Approved by the owner on 2026-12-19 in the clinician and pharmacist roles
(`docs/review/icd-signoff-2026-12-19.md`): the two ICD editions, the four instruction files of the lane, the
fixed scope rule, the expected codes of the eval set and the draft side list.

## Format

`MANIFEST.json`: `format` (1), `synthetic`, and per file its name, sha256 and row count; for the code tables
also `edition`, `source` and `symptom_chapters` (the sign and symptom chapters: `18` of ICD-10, `21` of
ICD-11). `tables.icd11` is always there; `tables.icd10` and `tables.map_10_11` are optional (a map needs the
ICD-10 table). `attachments` pins files that travel with the tables: `icd11_uri.tsv` (code and WHO URI of
every ICD-11 code; tables that are not test data do not load without it), the notice and the licence copy,
and, in a directory written by the importer, `map_pairs.tsv` (every link of the map source) and `PARTS.json`
(what each part came from), from which a part can be replaced and the directory built again.

`icd10.tsv`, `icd11.tsv` (UTF-8, tab-separated, one header line):

| Column | Meaning |
| --- | --- |
| `code` | `R07.4`; ICD-11 stem codes only (`MD30.Z`), no post-coordination |
| `title_tr`, `title_en` | at least one; the Turkish title is the one stored |
| `parent` | the less specific code, or empty |
| `is_leaf` | `1` when no row names this code as its parent |
| `chapter` | chapter number; decides whether a code is a sign or symptom code |
| `needs_side` | `1` when the examination form wants a side with the code |

`map_10_11.tsv`: `icd10`, `icd11`; one link per row. `icd11_uri.tsv`: `code`, `uri`.

## Switching the lane on

1. The active version is the one wanted (admin panel › ICD tabloları).
2. Run the self-check from the page: one council on a made-up case against the active tables and the model.
3. When it has passed, switch the suggestions on from the same page. The server refuses the switch unless the
   inference service has the active tables loaded and their self-check passed, and switches it off again
   when another version is activated.
4. Before the suggestions are shown to doctors, run the eval set against the pod's model
   (`onvizit_evals.icd.run_live`): every stored code must be in the tables and no forbidden code may be stored.

The scope (sign and symptom codes plus conditions the patient stated) is fixed in code; widening it is a
signed revision, not a setting. Every ICD-11 code is stored and sent with its title and its WHO URI, and the
WHO citation and licence link are shown where ICD-11 content is shown.
