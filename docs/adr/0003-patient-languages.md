# ADR 0003 — Patient languages (tr, en, ar, ru)

Status: accepted (lead decision); translations are AI drafts awaiting native-speaking clinical review
Date: 2026-12-10

## Decision (BLUF)

A booth session runs in one of Turkish, English, Arabic or Russian, chosen at start and fixed for the
session. Turkish is the source of truth and is always offered. Another language is offered only when
`ONVIZIT_BOOTH_LANGUAGES` lists it **and** every pack has a complete, current translation; while those
translations are unsigned AI drafts, also `ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=true`, which production
refuses. Triage runs on item ids and option codes only, so it is identical in every language. The
patient reads, hears and signs everything in their own language; staff text stays Turkish. There is no
clinician document in any language: the product is pre-visit intake for the patient only.

## Context

Patients at a private hospital in Türkiye include English, Arabic and Russian speakers. The intake is a
safety-relevant interview (RED escalation), so a language must never change what is asked or how answers
are triaged, and a wrong translation must not reach patients unreviewed in production.

## Details

* **Content.** `content/packs/i18n/<lang>/<pack>.yaml` translates every patient text of a Turkish pack
  (labels, questions, help, clarify, options, units, sections, modules, RED scripts, triage texts,
  department name). `source_sha256` pins the Turkish pack; any Turkish edit makes the translation stale
  and the language unavailable. `draft: true` / `signoff: null` until a native-speaking clinician signs.
  Tests enforce completeness, freshness, formal address, one question per screen, no diagnosis wording,
  no digits, and the fixed RED opening per language.
* **Startup gate.** The API refuses to start if a configured language is incomplete, stale, or an
  unsigned draft without the allow flag; production also refuses unsigned Turkish pack wording
  (`content/packs/SIGNOFF.md`). Staging starts and logs warnings.
* **Engine.** `session_started.language` sets the language. Replay, eligibility, ordering and triage
  ignore it (a property test replays the same events in all four languages and compares). The RED
  screen carries the patient text in the session language and `staff_text_tr` in Turkish.
* **Voice.** STT runs in the session language (the API passes it to inference). Each language has its
  own spoken-number normaliser and its own clip keys (`sha256("<lang>:<spoken>")`, Turkish keeps
  `sha256(spoken)`); a missing clip falls back to on-demand TTS. Research audio uses the multilingual
  voice changer.
* **LLM lanes.** Extraction reads narratives in any of the four languages and returns item ids and
  codes with the patient's supporting quote; a value the quote does not support is dropped ("never
  infer, guess or default a value the patient did not say"). Free answers can be interpreted into
  candidate codes, which the patient must confirm; red-flag items need an explicit yes/no. The summary
  lane writes Turkish only, so a non-Turkish read-back is the deterministic text.
* **Signing.** The patient signs the read-back in the session language; the signed document records
  `language` and that read-back, covered by the hash and the signature. Consent `terms_version` is
  `<base>:<lang>` with the hash of the text shown in that language.
* **Persistence.** `language` on the session projection, intake recordings and research records
  (migration 0004). Logs, metrics and traces carry no patient text in any language.

## Consequences

* Translations and the rewritten Turkish wording must be signed before production serves them; until
  then production runs Turkish only and refuses unsigned packs.
* Audio clips for non-Turkish texts are rendered on demand until a clip build for them is run.
* Adding a language means: a translation file per pack, a spoken normaliser, STT/TTS support, the RED
  opening, patient error texts and booth phrases, then clinical review.
