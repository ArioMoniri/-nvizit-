# ICD tables from the admin panel

How a platform operator imports the ICD-10 list, the ICD-11 list and the ICD-10 to ICD-11 map, activates a
version, and switches the suggestions on. Page: admin panel › **ICD tabloları** (`/icd`). API:
`docs/contracts/onprem-v1.md`, section 11.1. Sources and licences: `knowledge/codes/SOURCES.md`.

## What a fresh install has

The built-in version: the WHO ICD-11 list with Turkish titles that travels with the bundle (18,375 stem
codes, each with its WHO URI). It is a real table set for ICD-11, not test data. There is no ICD-10 list and
no map yet, so every suggestion carries one ICD-11 code and `mapped: false`. The suggestions are off.

## Importing a list

1. Open **ICD tabloları** and go to **Liste içe aktar**.
2. Choose what is uploaded:
   - **ICD-10 listesi**: the export of the list the hospital system's diagnosis field accepts (xlsx, csv or
     tsv). Open the file once, read its header row, and type the names of the code column and the Turkish
     title column into **Sütun eşlemesi**. Rows that are not a code by form (block headings) are skipped and
     counted. A csv in the Windows Turkish code page: choose **Windows Türkçe (cp1254)**.
   - **ICD-11 listesi**: a WHO release (`SimpleTabulation-ICD-11-MMS-<language>.zip` or the xlsx in it) is
     uploaded as it is, with no column names. Any other list needs a code, a title and a WHO URI column:
     a code without its URI is refused, because the WHO licence asks for code, title and URI together.
   - **ICD-10 → ICD-11 eşlemesi**: WHO's `mapping.zip` as it is, or a list with one ICD-10 and one ICD-11
     column. **WHO eşlemesini indir** downloads the file from WHO's own address and refuses it when its
     sha256 is not the reviewed one. A pod without internet access cannot download: fetch the file on
     another computer and upload it.
3. Fill in the source statement: publisher, release, the licence or the written permission (its text or
   where it is on record), and the unit that supplied the list. Write no person's name. The statement is
   kept with every version built from the list and is written to the audit log.
4. **Temel sürüm** is the version the other two parts are taken from; the newest one by default. Upload
   the ICD-10 list first and the map after it (or the other way round: a map uploaded first is kept and
   applied once an ICD-10 list is there).
5. **Yükle ve denetle**. The file is checked and converted; the page then shows how many codes were kept,
   how many rows were skipped, and for a map how much of the ICD-10 list it covers. Nothing is in use yet.

A file is refused, and nothing is kept, when it is not one of the list formats, is larger than 64 MB or
400,000 rows, is a workbook with macros, is a zip that unpacks unreasonably large, lists a code twice
with different titles, or has a title that begins like a spreadsheet formula. The page shows the file
part and the line; fix the file or the column names and upload again.

## Activating, rolling back, deleting

- **Etkinleştir** makes a version the one in use. The inference service fetches it within 15 seconds,
  with no restart. If the suggestions were on they are switched off: the self-check belongs to one set of
  tables.
- **Önceki sürüme dön** returns to the version that was in use before. The built-in version can always be
  activated again.
- **Sil** removes a version that is not in use. The built-in version cannot be deleted. At most 20
  versions are kept.

## Switching the suggestions on

1. **Durum ve öneri anahtarı** must show "Etkin tablolar yüklü".
2. **Öz denetimi çalıştır**: one council on a made-up case against the active tables and the model. No
   patient data is used.
3. When it has passed, **Önerileri aç** becomes available. The server checks again on its own and answers
   `409 icd_not_ready` when the active tables are not the ones that were checked.

After a restart of the inference service the page shows "Öz denetim çalıştırılmadı" until the check is
run again; suggestions that were on stay on.

## Side marks

Tier A of the side list (`knowledge/codes/side/`) is applied to an imported ICD-10 list and carried over
the map to ICD-11, under the owner's approval of 2026-12-19 (clinician and pharmacist roles). A code that
asks for a side is held back when the patient's answers give none.

## What is recorded

Every import, activation, roll-back, deletion and self-check is one row of the admin audit log: who, when,
the version, row counts, hashes and the source statement. No code title and no file content is written to
a log. The versions and their files are in PostgreSQL (`icd_table_versions`, `icd_table_files`,
`icd_table_activations`), so a database backup carries them.
