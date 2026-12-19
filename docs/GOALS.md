# Goals

Önvizit takes a patient's pre-visit history at a booth in the hospital, before they see the doctor.

The product is being rebuilt to run on an offline pod. The plan, the owner decisions of 2026-12-19 and the issue
list are in [`roadmap/onprem-rebuild.md`](roadmap/onprem-rebuild.md). Where that document and this one differ, the
rebuild document wins.

## Goals of the on-prem rebuild (flow 2)

1. **It moves as one bundle.** Linux x86-64, PostgreSQL already there, no Docker, no internet. After the move only
   settings change, and they change in the admin panel with no redeploy. The installer picks free ports and prints
   the links to the patient booth and the admin panel.
2. **Every red-flag question is asked of everyone, and red is only a column.** There are no triage levels and no
   staff alert. The signed rules set a latched boolean `red` on the row; the interview continues to the end.
3. **One row per person and appointment.** The patient types only the TC number and confirms name, sex, age,
   department and doctor once. The row holds the identifiers, the pre-visit as JSON in the examination form's
   parts, an HTML page, the previous-visit context, `red` and the dates, as plain columns the owner's service reads
   with SQL.
4. **The patient tells the story once.** Open questions first; what the story answered is not asked again; the
   yes / no layout stays. Previous-visit context, when present, shapes the questions.
5. **The model writes, inside guards.** The doctor note, a first-person story the patient reads and approves,
   ICD-10 and ICD-11 suggestions for the doctor, and follow-up questions. Signed questions stay the base; a lane
   that fails its eval on the pod stays off and the booth runs on signed text.
6. **Voice first, with a host.** Speaking and listening with a live transcript, speech at 1.2x by default and
   adjustable, a mascot who takes notes and asks; typing and tapping always work.
7. **Patients finish and want to.** Visual cues, transitions and a light game layer carry the patient to the end;
   the screen ends with "işaretlendi" and no document id.
8. **Operations can change and see everything on the pod.** Model, speech, appointment service, database, rate,
   parallelism and switches from the admin panel; model telemetry and health without patient content.
9. **Research is optional and pseudonymised.** With consent the approved story is read aloud and stored as voice
   and matching text in dated folders on the pod.

Non-goals of the rebuild: diagnosis or treatment advice to the patient; triage levels or staff alerts; fine-tuning
the pod's model; any cloud dependency at run time; a read API for the hospital side; filling examination, vitals,
lab or plan fields.

Each goal's risk, where an owner decision reversed an earlier rule, is stated once in section 2 of the rebuild
document.

## Goals of today's booth (flow 1)

These stay true for the booth as deployed today. "Superseded" marks a line the rebuild replaces; the line still
describes flow 1.

1. **The patient leaves with a clear summary of their own history.** One screen, every statement linked to what the patient actually said or tapped. The summary is shown only to the patient and sent nowhere.
   *Superseded for the rebuild by goals 3 and 5: the pre-visit is written to a row the doctor's system reads.*
2. **No red flag is missed.** Every red-flag question for the department is asked, and only the deterministic rules engine can raise RED or YELLOW. A RED answer sends the patient to staff at once.
   *Superseded for the rebuild by goal 2: no levels and no staff alert; every red-flag question is still asked.*
3. **Patients finish.** Median under seven minutes when typing, one question per screen, plain Turkish, "Yoruldum, bitir" always available without losing safety-critical items.
4. **The record holds up.** The patient reads the summary aloud, the reading is recorded, they sign, and the server signs the whole bundle. Every AI call leaves a MEDLOG record.
   *Superseded for the rebuild in part: the patient approves the story by tap, no hand signature; the MEDLOG record stays.*
5. **Operations can see everything without seeing patients.** The ops console runs on live metrics and ids only.

## Non-goals of today's booth (flow 1)

- Diagnosis, treatment advice, or any patient-facing medical interpretation.
- A mobile app, home use, or SMS links. It is a booth.
- Languages other than Turkish (the selector exists; content does not).
- Any delivery of the summary: no hospital information system link, no FHIR export, no doctor view.
  *Superseded for the rebuild: the row with JSON and an HTML page is the delivery; there is still no export API.*
