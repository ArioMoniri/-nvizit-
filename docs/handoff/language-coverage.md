# Language coverage: tr, en, ar, ru (2026-12-22, base `main` d6400ac9)

The owner's rule: the patient hears, reads, answers and approves in the language they spoke; the doctor
reads Turkish, whatever the patient's language. This page lists, per booth language, what is translated and
working, what falls back and what is missing, and what branch `claude/all-languages` changed. Numbers come
from the registry, the phrase files, the clip manifest and the dictionaries on that base.

Legend: **ok** translated and served; **signed text** the language uses the signed pack text where
Turkish has a signed overlay on top of it (no Turkish is shown); **tr only** Turkish sessions only, by
design, nothing shown in other languages; **gap** missing or wrong; **fixed** fixed on this branch.

## 1. The patient's side

| Area | tr | en | ar | ru | Where |
| --- | --- | --- | --- | --- | --- |
| Booth UI strings (patient screens) | ok | ok, 735 strings | ok, 733, RTL | ok, 734 | `apps/patient-web/src/i18n/*.ts`; key parity, no Turkish letters (`tests/unit/i18n.test.tsx`) |
| Booth UI: groups still marked DRAFT | signed | draft | draft | draft | live panel marks, `speechRate`, `intro`, `child`, `stage`, RB-67 "heard"; shipped as drafts (UI, not clinical), listed in `docs/review/signoff-r34-languages.md` §5 |
| Booth error screen (`app/error.tsx`) | ok | **fixed** (was Turkish) | **fixed** | **fixed** | reads the screen's `<html lang>` |
| Pack questions, options, help, why, clarify, units, simple, variants, proxy | ok | ok, 33/33 packs complete, signed | ok, 33/33 | ok, 33/33 | `content/packs/i18n/<lang>/`; `source_sha256` pinned to the signed Turkish pack (`translation_problems`) |
| Answer-card labels (option tiles) | ok | ok (pack option texts) | ok | ok | same files; #260 adds pictures, no new labels |
| Red-flag questions and RED scripts | ok | ok, `RED_SCRIPT_OPENING` fixed per language | ok | ok | pack translations; staff copy stays Turkish (`staff_text_tr`) |
| Booth phrases (greeting, acks, side replies, closing question, premise lines) | 56 | 56/56 signed | 56/56 | 56/56 | `content/phrases/ui_phrases_<lang>.yaml` |
| Open prompts (RB-22, one per department) | signed overlay, 25 | 25, signed (decision 144, AI translation, native review pending) | 25, same | 25, same | `open_prompts_tr.yaml` `translations` |
| Follow prompts after the story | ok | ok | ok | ok | `open_prompts_follow_tr.yaml` `translations` |
| Severity read-back line (N12) | ok | ok | ok | ok | `severity_readback_tr.yaml` `translations`; **fixed**: no Turkish line if a language is missing (`severity_readback.line_for`) |
| Child and parent wordings (RB-47) | signed overlay, 36 lines + 12 options | 34 items signed (27 under decision 144, the 7 revision-31 child forms under decision 191; review pending) | same, masculine and feminine by the child's recorded sex | same | `answerer_wording_tr.yaml` `translations` |
| Body map words, size words, localisation (RB-58/59/60) | open PRs #254/#262: all four | same, signed with the Turkish | same; Arabic body-map lines use "you" singular while the packs use the formal plural (review note) | same | not on `main` |
| Model side replies (pod) | ok | tr only, signed lines | tr only | tr only | `side_replies._model_line` |
| Model follow-up questions (pod) | ok | **fixed**: was a Turkish model question to an en/ar/ru patient; now tr only | **fixed** | **fixed** | `followups.propose` |
| Premise checks (r27 D1) | ok | tr only | tr only | tr only | `premise_check.eligible`; the readers are Turkish |
| Doctor's context questions | ok | tr only | tr only | tr only | `inference.context_questions` (contract 2339) |
| Turkish-word readers (R6, R7, R10, N17; #307) | ok | via the interpret lane and the buttons | same | same | `understand.py` |
| Viva's spoken lines: clips | 642/685 pack texts, 45/56 phrases | **0** | **0** | **0** | `content/clips/manifest.json` (keys `sha256("<lang>:<spoken>")`); every en/ar/ru line is live speech |
| Live speech (TTS) per language | ok | voice per language **fixed** (`tts.voices`); whether the hospital's TTS speaks en is unknown: the probe now says | same, ar | same, ru | `LiveSpeech.voice_for`; probe `languages` + `notes`; admin panel notes a language with no voice |
| Speech to text language | session language | session language; **fixed**: `stt.language` set to `tr` used to transcribe en/ar/ru visits as Turkish | **fixed** | **fixed** | `shapes.visit_language`, `stt.languages` |
| Story read-back (pod, flow 2) | template or model | **fixed**: always the signed template lines in en (the model lanes read Turkish) | **fixed** | **fixed** | `model_text.note_and_story(story_language=…)` |
| Story read-back: word highlight | ok | ok (words split on spaces) | ok | ok | `research_timing.words`; checked per language |
| Read-back of the cloud summary (flow 1) | ok | ok, deterministic | ok | ok | `summary.readback_text`; **gate**: a language missing a signed read-back line is refused at startup (`readback_gaps`, none today) |
| Read-back and receipt: unit words with numbers | ok | **fixed** ("1 day") | **fixed**: CLDR forms ("2 يومان", "3 أيام") | **fixed** ("2 дня", "21 день") | `plurals.py`; `unit.forms` + `Intl.PluralRules` in the booth |
| The receipt ("not aldım") and the done screen | ok | ok | ok | ok | dictionaries |
| Patient error messages from the API | ok | 14 codes + generic | same | same | `languages.PATIENT_ERRORS` |
| Consent texts | ok | ok, `terms_version` `<base>:en` | ok | ok | dictionaries; hash per language |
| Staff screens of the booth (sign-in, identity, RED acknowledgement), kiosk, admin panel | Turkish | Turkish (staff) | Turkish | Turkish | by design; the admin panel also has English |

## 2. The doctor's side (always Turkish)

| Output | tr | en | ar | ru | Checked by |
| --- | --- | --- | --- | --- | --- |
| Pre-visit row `content_json` (form fields, `_onvizit`) | Turkish | Turkish | Turkish | Turkish | `test_all_languages.py` |
| `9900_TC` (Öykü) and the complaint field | Turkish | Turkish pack lines; the patient's own words as said **+ "(hastanın kendi dilinde)"** (**fixed**: no mark before) | same | same | `previsit.own_language_row`; `test_language_parity.py` |
| The page (`html`) | Turkish | Turkish, footer "Görüşme dili: İngilizce" | same | same | `previsit_html._footer` |
| Staff view (`/staff-summary`) | Turkish | Turkish labels and coded answers; own words marked (**fixed**) | same | same | `staff_view.staff_summary` |
| RED staff text | Turkish | Turkish | Turkish | Turkish | `test_languages.py::test_red_in_arabic_keeps_turkish_staff_text` |
| `patient_story` column | session language (contract 3: the story the patient approved) | en | ar | ru | contract `patient_story` row; the Turkish text for the doctor is `9900_TC` |
| Approval | `_onvizit.approval` now records `language`, `note_sha256` (the Turkish `9900_TC` written from the same facts) and `fact_ids`; `story_decided` records `language` and `note_sha256`; the cloud `summary_approved` records `language` | | | | `test_all_languages.py` |
| Query API (#311) | reads `content_json` and `html`: Turkish; it must not offer `patient_story` as the doctor's text | | | | open PR |

The patient's story and the doctor's note come from one confirmed fact set: `model_text.note_and_story`
already falls back to the templates when they disagree; `test_language_parity.py` checks, for four
departments and every language, that the story states the same facts with the same polarity as the Turkish
story and the note, and the API test checks it on every visit.

## 3. Open PRs with content that is Turkish or Arabic only

| PR | What | For en/ru (and ar) |
| --- | --- | --- |
| #260 answer cards, size words | `textSize.both` (row label, −, +, three stop names): Turkish signed (decisions 129, 132); en/ar/ru are drafts in the PR | 6 strings per language to sign (UI) |
| body-map port (`claude/bodymap-port`) | the branch is not on the remote; the body map itself is in #254/#262 with all four languages | nothing to audit |
| #254 / #262 localisation, body-map modes | region names (87 × 4), 36 lines and the Kramer/burns modes are in all four languages, signed with the Turkish (decisions 123, 124) | Arabic register (singular "you") to review; clips: Turkish only |
| #308 form fields (revision 32) | Turkish staff fields; i18n re-pinned, no translated text changed | nothing; the owner's note on asking children about alcohol and smoking is a pack question, not a language one |
| #307 revision 31 | 34 new or changed patient lines (child belly red flags, FTR back-pain red flags, relative fever line, allergy "why", child dehydration split); en/ar/ru are AI drafts "native review pending" inside files marked signed | 34 lines per language, listed in sign-off §3 |
| #312 site safety | staff-only Turkish (RED in the projection, unknown red flags, child test patients) | nothing patient-facing |
| #262 clips | Viva clips: Turkish lines only | en/ar/ru stay live speech until a clip build per language |

## 4. What `claude/all-languages` changed

- Speech: `stt.languages`, `tts.languages`, `tts.voices` (runtime settings, admin panel); a code set for one
  language is never sent for a visit in another; the TTS probe lists each booth language's voice and code and
  notes a language with no voice of its own.
- Pod story: in en/ar/ru the read-back is always the signed template lines in that language; the doctor's
  note stays Turkish (model or template); approval and decision record the language and the note's hash.
- Doctor's texts: the patient's free-text words kept as said, marked "(hastanın kendi dilinde)", in the note,
  the complaint field and the staff view.
- No Turkish line reaches an en/ar/ru patient: model follow-ups Turkish visits only; the severity read-back
  line never falls back to Turkish; the booth error screen speaks the session language; a language whose
  read-back lacks a signed line is refused at startup.
- Tests: `services/api/tests/test_all_languages.py` (tr/en/ar/ru pod and cloud visits through the API),
  `packages/protocols/tests/test_language_parity.py`, `apps/patient-web/tests/e2e/storyLanguages.spec.ts`
  (en, ru, ar RTL story read-back), a Russian session in `tests/e2e/i18n.spec.ts`, inference speech tests.

## 5. Still open (owner)

1. A native review of the en/ar/ru lines signed on the AI drafts (decision 144; `review:
   ai_draft_native_review_pending`); the revision-31 lines take the same mark when #307 lands; the Arabic
   body-map lines of #254/#262 in the formal plural (sign-off §6).
2. Say which voices the hospital's TTS has for en, ar and ru (`tts.voices`); with none, en/ar/ru lines are
   spoken with `tts.voice` and the probe notes it.
3. A clip build for en/ar/ru if Viva's own voice is wanted in those languages (today 0 clips).
