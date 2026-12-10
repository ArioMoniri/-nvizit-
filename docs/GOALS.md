# Goals

Önvizit takes a patient's pre-visit history at a booth in the hospital, before they see the doctor.

## What success looks like

1. **The patient leaves with a clear summary of their own history.** One screen, every statement linked to what the patient actually said or tapped. The summary is shown only to the patient and sent nowhere.
2. **No red flag is missed.** Every red-flag question for the department is asked, and only the deterministic rules engine can raise RED or YELLOW. A RED answer sends the patient to staff at once.
3. **Patients finish.** Median under seven minutes when typing, one question per screen, plain Turkish, "Yoruldum, bitir" always available without losing safety-critical items.
4. **The record holds up.** The patient reads the summary aloud, the reading is recorded, they sign, and the server signs the whole bundle. Every AI call leaves a MEDLOG record.
5. **Operations can see everything without seeing patients.** The ops console runs on live metrics and ids only.

## Non-goals for the MVP

- Diagnosis, treatment advice, or any patient-facing medical interpretation.
- A mobile app, home use, or SMS links. It is a booth.
- Languages other than Turkish (the selector exists; content does not).
- Any delivery of the summary: no hospital information system link, no FHIR export, no doctor view.
