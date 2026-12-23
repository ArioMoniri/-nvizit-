# Adding a department's examination-form map

What to do when the owner hands over the examination form of one department. The contract is
`docs/contracts/onprem-v1.md`, section 10 (10.5 for department forms).

## What exists

- `content/forms/` holds the signed field maps: one general map and at most one file per department. The
  general map is `muayene.yaml` (version `muayene-2`, decision 140; `muayene-1` before); its sign-off is recorded by role in
  `content/forms/README.md`. The draft it was signed from stays under `packages/protocols/tests/fixtures/` for
  the tests, and `test_signed_form_map.py` keeps the two equal.
- A department with no file uses the general map. Its own questions are then sentences of the story field
  (`9900_TC`), under the fixed sub-headings; no confirmed answer is lost
  (`packages/protocols/tests/test_previsit_departments.py`).
- A map holds only part ids and labels, field ids and labels, field kinds, option values and labels, a maximum
  length, the booth item that feeds a field and the fill rule. Nothing else from a form is ever committed.

## On the pod: through the admin panel

The owner's department-forms export (schema 1.2) needs no command: upload it on the panel's "Bölüm formları"
page. Every department becomes a versioned map in the database (the general rules kept, the department's fields
`fill: never` but for structured history fields), with the filler's map (CSS paths); tick "activate" or activate a
version per row, roll back, and change which question pack a service code is interviewed with. Its ICD catalogue,
and the hospital's ICD-10 export, are uploaded on the "ICD tabloları" page (json). The file itself is never kept.
Contract: `docs/contracts/onprem-v1.md`, section 10.5.

The appointment service's own department list (service code, numeric id, name, in use) links each department
to its form and its pack in one go: `onvizitctl department-route import <csv> --dry-run`, then without
`--dry-run` (contract section 10.5, `docs/ops/install.md`). Like the form export, the list names the hospital:
it stays outside the repository, and so does any mapping made from it.

`scripts/form_to_field_map.py <export> --service <code> --department <pack> ...` writes the same map as a draft
file, for a department whose map is to be signed into `content/forms/`.

## The raw form never enters the repository

The file the owner hands over names the system it came from. Keep it outside the checkout, for example in a
directory under your home. Do not copy it into the tree, a test, an issue, a commit message or a chat.

Three guards run in CI and stop a mistake:

- `scripts/ci/check_no_raw_form.py`: the extract itself, its file name, the system's names, hosts and paths.
- `scripts/ci/check_field_map.py`: the same fingerprints, plus: every file under `content/forms/` is a neutral
  map, is signed, fits the map it extends, and nothing but `.yaml` maps and a README is in that directory.
- The converter refuses to read a raw form from inside the repository and refuses to write a result that the
  guards would flag.

If the new form is a new extract (another file, other names), add its fingerprints to `check_no_raw_form.py`
(`--fingerprint TEXT` prints the hash to add) before any work, so the guards know it too.

## Steps

1. **Convert.** The converter does not know the key names of the raw file; give them on the command line. They
   stay in your shell, not in the repository.

   ```sh
   uv run --no-sync python scripts/form_to_field_map.py /path/outside/the/repo/form.json \
       --department <pack code> --version muayene-<pack code>-1 \
       --base content/forms/<general map>.yaml --out content/forms/<pack code>.yaml \
       --id-key <KEY> --label-key <KEY> --type-key <KEY> --options-key <KEY> \
       --value-key <KEY> --option-label-key <KEY> --children-key <KEY> \
       --hidden-key <KEY> --max-length-key <KEY> --multi-type <WORD> --date-type <WORD>
   ```

   It writes a draft department extension: the parts and fields the general map does not already have, every
   field `fill: never` and without a source. It prints counts only: parts, fields, and what it left out (hidden
   fields, fields the general map already has, fields without a plain id or label).

   A form that shares nothing with the general form (no complaint part, no general examination part) cannot be
   an extension. Write a whole map for it by hand, with `departments: [<pack code>]`, starting from the general
   map's rules (`onset`, `diagnosis`, `declared`).

2. **Read the result.** Open the `.yaml` and check that it holds only ids, labels and option values. Remove any
   field that is not part of the visit form.

3. **Decide what the booth may fill.** For each field, with the medical officer:

   - examination findings, vital signs, measurements, laboratory results, plans, approvals: leave `fill: never`.
     A never-fill field cannot have a source; the map does not load if it has one.
   - a field a patient's answer can fill: set `fill: always` and give it a `source`:

     | Rule | Field kind | Use |
     | --- | --- | --- |
     | `choice` | single | `values: {<option code of the item>: <option value of the field>}`; `not_written` lists codes that fill nothing. |
     | `multi` | multi | `options: {<option code>: {value: <field option>, text: <words kept>}}`; `other_field` names the free-text field beside it. |
     | `flags` | multi | `options: {<yes/no item>: {value: <field option>}}`: each item answered "yes" ticks its option. |
     | `number` | text or single | a whole number up to `max`. |
     | `text` | text | `values: {<option code>: <text to write>}`, or `free_text: true` for the patient's reply on one line. |
     | `date` | date | a date the patient gave; never one after the visit. |
     | `facts` | text | `items: [...]`: the story's sentences of these items (allergies, medicines, operations, smoking, alcohol), the story keeping them. From the general map `muayene-2` on; the panel's import sets it for a history field of one of these topics. |
     | `days_ago` | date | the visit date minus a number of days, up to `max`. |

   Only items of that department's pack can be named. A negative that would lower the doctor's vigilance is not
   written: list only the positive option under `writable`.

4. **Check.**

   ```sh
   uv run --no-sync python scripts/ci/check_field_map.py
   uv run --no-sync python scripts/ci/check_no_raw_form.py
   uv run --no-sync python scripts/form_map_report.py --drafts --department <pack code> --items
   ```

   The report lists, by id, which items fill which fields, which items stay text only, which items the map reads
   that the pack does not have, and which fields the pack cannot reach or never asks. A field out of reach is a
   mapping that can never fill: fix the map or raise it as a pack question.

5. **Sign.** A map under `content/forms/` must be `status: signed`; CI fails on a draft there. Signing is the
   owner's and the medical officer's act (contract section 15): set `status: signed` in the change they approve.
   Until then keep the draft out of `content/forms/` or on a branch.

6. **Add the department to the tests.** `packages/protocols/tests/test_previsit_departments.py` runs every
   department pack through the whole chain with the maps of the test fixtures. When the first signed maps are in
   `content/forms/`, point `previsit_synthetic.maps()` at that directory so the same invariants hold for them:
   the content validates, the page shows the JSON's red alert and important items, never-fill fields are empty, no answer
   is lost, red comes only from the signed rules.

## What the owner's service sees

A row of that department has the general parts plus the department's parts, and `form_map_version` names the
department's map. `scripts/form_map_report.py --schema <pack code>` prints the JSON Schema of its `content_json`.
Rows written before the map was added keep the version they were written with.

## Changing a map later

The next version of a signed map, while it awaits the owner, is kept under `content/forms-draft/` (checked by
`check_field_map.py` like every map, never loaded by the booth); `muayene-2` waited there
(docs/review/signoff-r31-forms.md), signed on 2026-12-22 (decision 140) and now in `content/forms/`.

A changed map is a new `version` in the same file: a directory holds one map per department, so the new version
replaces the old one. Rows written with the old version keep it in `form_map_version` and keep the page that was
stored with them; they are not rendered again. The owner's service should read `form_map_version` before it
places a department's parts.
