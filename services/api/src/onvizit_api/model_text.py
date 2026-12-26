"""The doctor note and the patient story: asked for once, checked, stored once.

``note_and_story`` is the one entry point. It

* asks the inference service for both texts from the confirmed facts only
  (``onvizit_protocols.story.fact_sheet``: a fact the patient told but has not confirmed is not in it);
* checks what comes back (:func:`usable`): every sentence cites confirmed facts, a template sentence
  is one of the signed sentences that were sent, a fixed fact (a "no", a "don't know", a red-flag
  item, a medicine, an allergy, pregnancy) is never model-worded, nothing confirmed is missing;
* builds the signed template text itself (:func:`local_template`) when the inference service does
  not answer or its answer does not hold, so a session always finishes;
* makes the note and the story state the same ``(fact id, polarity)`` for every fact both sheets
  hold, or both fall back (a staff-only fact is in the note sheet alone and is no disagreement);
* keeps each text as the row may hold it (:func:`for_record`): on one line per sentence, with no
  identity or phone number a reply happened to contain;
* stores each text once, under the hash of the facts it was written from. The same facts read the
  stored text and never call inference again (a replay, a reload, a second device); changed facts
  (an answer the patient corrected) are a new text under a new key.

Nothing here logs text. The store keeps the texts sealed in the vault, referenced from
``readback_texts``; writing them to the pre-visit row is the row writer's step.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from collections.abc import Iterable
from typing import Any, Protocol

from onvizit_protocols.answerer import child_reported_line
from onvizit_protocols.previsit import states_a_dose
from onvizit_protocols.story import cut_words, note_text, sentence_record, sheet_lines
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.anonymise import anonymise_report, scrub_for_record
from onvizit_api.canonical import hash_obj
from onvizit_api.ids import uuid7
from onvizit_api.inference import InferenceClient
from onvizit_api.models import ReadbackText
from onvizit_api.vault import PiiVault

KINDS = ("note", "story")
log = logging.getLogger("onvizit.api.model_text")
MODES = frozenset({"model", "mixed", "template"})
COMPLAINT_ID = "chief_complaint"
#: Site N7: set on the template texts written because a model lane did not answer.
MODEL_UNAVAILABLE = "model_unavailable"
MAX_COMPLAINT = 200
VAULT_KIND = "model_text"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_key(kind: str, sheet: dict[str, Any]) -> str:
    """What a stored text is filed under: the hash of the confirmed facts and their template sentences."""
    return hash_obj({"kind": kind, "facts": sheet["facts"], "templates": sheet["templates"]})


def _polarity(sheet: dict[str, Any], sentences: list[dict[str, Any]]) -> list[list[str]]:
    polarity = {f["id"]: f["polarity"] for f in sheet["facts"]}
    return [list(p) for p in sorted({(i, polarity[i]) for s in sentences for i in s["fact_ids"]})]


def local_template(
    kind: str, sheet: dict[str, Any], identifiers: list[str], *, degraded: bool = False
) -> dict[str, Any]:
    """The whole text from the signed templates, in the shape the inference lanes answer with."""
    sentences = [
        {
            **sentence_record(
                n,
                line["text"],
                line["fact_ids"],
                recordable=not anonymise_report(line["text"], identifiers)[1],
            ),
            "step": line["step"],
        }
        for n, line in enumerate(sheet_lines(sheet), start=1)
    ]
    run_id = str(uuid7())
    out: dict[str, Any] = {
        "mode": "template",
        "prompt": "none",
        "sentences": sentences,
        "template_share": 1.0,
        "rejected": {},
        "fact_polarity": _polarity(sheet, sentences),
        "degraded": degraded,
        "run_id": run_id,
    }
    if kind == "note":
        fact = next((f for f in sheet["facts"] if f["id"] == COMPLAINT_ID), None)
        complaint = (
            cut_words(scrub_for_record(fact["value_tr"], identifiers), MAX_COMPLAINT).rstrip(".")
            if fact
            else ""
        )
        oyku = note_text((s["step"], s["text"]) for s in sentences)
        out |= {
            "yakinma": {
                "text": complaint,
                "text_sha256": _sha(complaint),
                "origin": "template",
                "fact_ids": [COMPLAINT_ID] if fact else [],
            },
            "oyku": oyku,
            "oyku_sha256": _sha(oyku),
            "note": {"mode": "template", "prompt": "none", "run_id": run_id},
        }
    else:
        text = " ".join(s["text"] for s in sentences)
        out |= {"text": text, "story_sha256": _sha(text)}
    return out


def child_reported_note(sheet: dict[str, Any]) -> dict[str, Any] | None:
    """RB-47: the note's line for the facts a child reported (red-flag, medicine, allergy, dose and
    numeric answers): ``{"fact_ids", "text"}`` with the fixed staff line "Çocuk bildirdi: …", never
    model-worded. None when no fact of the sheet is marked."""
    marked = [f for f in sheet["facts"] if f.get("reported_by") == "child"]
    text = child_reported_line(f["label_tr"] for f in marked)
    return {"fact_ids": [f["id"] for f in marked], "text": text} if text else None


def _fixed(fact: dict[str, Any]) -> bool:
    return fact["polarity"] in ("no", "unknown") or bool(fact.get("classes"))


def _line_ok(line: Any, facts: dict[str, dict[str, Any]], max_len: int) -> bool:
    return (
        isinstance(line, dict)
        and isinstance(line.get("text"), str)
        and len(line["text"]) <= max_len
        and line.get("text_sha256") == _sha(line["text"])
        and line.get("origin") in ("model", "template")
        and isinstance(line.get("fact_ids"), list)
        and all(i in facts for i in line["fact_ids"])
        and not (line["origin"] == "model" and any(_fixed(facts[i]) for i in line["fact_ids"]))
    )


def unusable(kind: str, body: Any, sheet: dict[str, Any]) -> tuple[str, str] | None:
    """Why an inference answer may not be stored, as a JSON pointer into it and the check that failed
    (``("/sentences/3/fact_ids", "citation")``); None when it may. Never the text."""
    if not isinstance(body, dict) or body.get("mode") not in MODES:
        return "/mode", "enum"
    sentences = body.get("sentences")
    if not isinstance(sentences, list) or not sentences:
        return "/sentences", "minItems"
    facts = {f["id"]: f for f in sheet["facts"]}
    signed = {(tuple(t["fact_ids"]), t["text"]) for t in sheet_lines(sheet)}
    for n, s in enumerate(sentences, start=1):
        where = f"/sentences/{n - 1}"
        if not _line_ok(s, facts, 12000) or not s["fact_ids"]:
            return where, "line"
        if s.get("n") != n:
            return where + "/n", "order"
        if not isinstance(s.get("recordable"), bool) or not isinstance(s.get("step"), str):
            return where, "type"
        if s["origin"] == "template" and (tuple(s["fact_ids"]), s["text"]) not in signed:
            return where + "/text", "signed_template"
    if {i for s in sentences for i in s["fact_ids"]} != set(facts):
        return "/sentences", "coverage"
    if body.get("fact_polarity") != _polarity(sheet, sentences):
        return "/fact_polarity", "polarity"
    if kind == "note":
        oyku = note_text((s["step"], s["text"]) for s in sentences)
        meta = body.get("note")
        if not _line_ok(body.get("yakinma"), facts, MAX_COMPLAINT):
            return "/yakinma", "line"
        if body.get("oyku") != oyku or body.get("oyku_sha256") != _sha(oyku):
            return "/oyku", "hash"
        if not isinstance(meta, dict) or meta.get("mode") != body["mode"]:
            return "/note/mode", "const"
        return None
    text = " ".join(s["text"] for s in sentences)
    if body.get("text") != text or body.get("story_sha256") != _sha(text):
        return "/text", "hash"
    return None


def usable(kind: str, body: Any, sheet: dict[str, Any]) -> bool:
    """Whether an inference answer may be stored: shape, hashes, citations, the fixed classes, coverage."""
    return unusable(kind, body, sheet) is None


def for_record(kind: str, body: dict[str, Any], identifiers: list[str]) -> dict[str, Any]:
    """``body`` as it is stored and written to the row: every sentence on one line and scrubbed for the
    record (:func:`~onvizit_api.anonymise.scrub_for_record`; a medicine or allergy sentence keeps its
    numbers, so a confirmed dose is never altered), and the whole text and every hash made
    again from those sentences, so what the patient approves is exactly what is kept."""

    def kept(text: str, fact_ids: Iterable[str] = ()) -> str:
        keep_numbers = states_a_dose(fact_ids)
        return " ".join(scrub_for_record(text, identifiers, keep_numbers=keep_numbers).split())

    sentences = [
        {**s, "text": (text := kept(s["text"], s.get("fact_ids") or ())), "text_sha256": _sha(text)}
        for s in body["sentences"]
    ]
    out = {**body, "sentences": sentences}
    if kind == "note":
        complaint = cut_words(kept(body["yakinma"]["text"]), MAX_COMPLAINT).rstrip(".")
        oyku = note_text((s["step"], s["text"]) for s in sentences)
        out |= {
            "yakinma": {**body["yakinma"], "text": complaint, "text_sha256": _sha(complaint)},
            "oyku": oyku,
            "oyku_sha256": _sha(oyku),
        }
    else:
        text = " ".join(s["text"] for s in sentences)
        out |= {"text": text, "story_sha256": _sha(text)}
    return out


def _agree(texts: dict[str, dict[str, Any]], sheets: dict[str, dict[str, Any]]) -> bool:
    """Whether the note and the story state the same polarity for every fact both sheets hold. A fact
    of the note sheet alone is a staff-only fact the patient is never shown; each text was already
    checked to state exactly the facts of its own sheet."""
    shared = {f["id"] for f in sheets["story"]["facts"]}
    return [p for p in texts["note"]["fact_polarity"] if p[0] in shared] == texts["story"]["fact_polarity"]


class TextStore(Protocol):
    async def get(self, session_id: uuid.UUID, key: str) -> dict[str, Any] | None: ...

    async def put(self, session_id: uuid.UUID, key: str, value: dict[str, Any]) -> None: ...


class MemoryTextStore:
    """For tests and tools: the same first-write-wins rule as the vault store."""

    def __init__(self) -> None:
        self._texts: dict[tuple[uuid.UUID, str], dict[str, Any]] = {}

    async def get(self, session_id: uuid.UUID, key: str) -> dict[str, Any] | None:
        return self._texts.get((session_id, key))

    async def put(self, session_id: uuid.UUID, key: str, value: dict[str, Any]) -> None:
        self._texts.setdefault((session_id, key), value)


class VaultTextStore:
    """Texts sealed in the vault, found through ``readback_texts`` (session, key → vault reference).
    The caller owns the transaction."""

    def __init__(self, db: AsyncSession, vault: PiiVault) -> None:
        self.db = db
        self.vault = vault

    async def _row(self, session_id: uuid.UUID, key: str) -> ReadbackText | None:
        found = await self.db.execute(
            select(ReadbackText).where(
                ReadbackText.session_id == session_id, ReadbackText.summary_hash == key
            )
        )
        return found.scalar_one_or_none()

    async def get(self, session_id: uuid.UUID, key: str) -> dict[str, Any] | None:
        row = await self._row(session_id, key)
        if row is None:
            return None
        value = await self.vault.get(self.db, row.text_ref)
        return value if isinstance(value, dict) else None

    async def put(self, session_id: uuid.UUID, key: str, value: dict[str, Any]) -> None:
        if await self._row(session_id, key) is not None:
            return  # stored once: the first text stays
        ref = await self.vault.put(self.db, session_id, VAULT_KIND, value)
        try:
            run_id = uuid.UUID(str(value.get("run_id")))
        except ValueError:
            run_id = None
        self.db.add(ReadbackText(session_id=session_id, summary_hash=key, text_ref=ref, run_id=run_id))
        await self.db.flush()

    async def replace(self, session_id: uuid.UUID, key: str, value: dict[str, Any]) -> None:
        """Site N7 backfill: the model's text in place of the templates written while it did not answer.
        The templates stay sealed in the vault (the earlier revision of the row was written from them)."""
        row = await self._row(session_id, key)
        if row is None:
            await self.put(session_id, key, value)
            return
        row.text_ref = await self.vault.put(self.db, session_id, VAULT_KIND, value)
        try:
            row.run_id = uuid.UUID(str(value.get("run_id")))
        except ValueError:
            row.run_id = None
        await self.db.flush()


async def model_texts(
    store: VaultTextStore,
    client: InferenceClient,
    session_id: uuid.UUID,
    sheets: dict[str, dict[str, Any]],
    identifiers: list[str],
    *,
    judge_votes: int = 1,
) -> dict[str, dict[str, Any]] | None:
    """Site N7 backfill: both texts from the model now, for a visit whose texts are the templates written
    while the model did not answer. Kept under the keys :func:`note_and_story` reads, so the next write
    of the row takes them. None, with nothing kept, when a lane still does not answer or its texts do not
    hold (the templates stay)."""
    results = await asyncio.gather(
        client.note(session_id, sheets["note"], identifiers, judge_votes=judge_votes),
        client.story(session_id, sheets["story"], identifiers, judge_votes=judge_votes),
    )
    texts: dict[str, dict[str, Any]] = {}
    for kind, result in zip(KINDS, results, strict=True):
        if result.ok and unusable(kind, result.body, sheets[kind]) is None:
            texts[kind] = result.body or {}
    if len(texts) < len(KINDS) or not _agree(texts, sheets):
        return None
    marked = child_reported_note(sheets["note"])
    if marked is not None:
        texts["note"] = {**texts["note"], "child_reported": marked}
    out: dict[str, dict[str, Any]] = {}
    for kind in KINDS:
        key = text_key(kind, sheets[kind])
        await store.replace(session_id, key, for_record(kind, texts[kind], identifiers))
        out[kind] = await store.get(session_id, key) or texts[kind]
    return out


async def note_and_story(
    store: TextStore,
    client: InferenceClient,
    session_id: uuid.UUID,
    sheets: dict[str, dict[str, Any]],
    identifiers: list[str],
    *,
    judge_votes: int = 1,
    story_language: str = "tr",
) -> dict[str, dict[str, Any]]:
    """``{"note": ..., "story": ...}`` for the confirmed facts of ``sheets`` (the staff-voice sheet
    under ``"note"``, the patient-voice sheet under ``"story"``). Never raises for a model failure.

    A story in another language than Turkish (``story_language``, the session's) is always the signed
    template lines in that language (the packs' signed translations): the model lanes and their checks
    read Turkish, so only the doctor's note (Turkish) is asked of a model then."""
    keys = {kind: text_key(kind, sheets[kind]) for kind in KINDS}
    stored = {kind: await store.get(session_id, keys[kind]) for kind in KINDS}
    if all(v is not None for v in stored.values()):
        return {kind: value for kind, value in stored.items() if value is not None}

    asked = KINDS if story_language == "tr" else ("note",)
    lanes = {"note": client.note, "story": client.story}
    results = await asyncio.gather(
        *(lanes[kind](session_id, sheets[kind], identifiers, judge_votes=judge_votes) for kind in asked)
    )
    texts: dict[str, dict[str, Any]] = {}
    for kind, result in zip(asked, results, strict=True):
        why = unusable(kind, result.body, sheets[kind]) if result.ok else None
        if result.ok and why is None:
            texts[kind] = result.body or {}
        body = result.body if isinstance(result.body, dict) else {}
        rejected = body.get("rejected") if isinstance(body.get("rejected"), dict) else {}
        codes = ",".join(f"{c}:{n}" for c, n in sorted(rejected.items()) if isinstance(n, int)) or "-"
        log.log(
            logging.WARNING if why is not None or body.get("degraded") else logging.INFO,
            "model_text lane=%s outcome=%s mode=%s pointer=%s keyword=%s rejected=%s",
            kind,
            ("invalid" if why is not None else "responded") if result.ok else result.outcome,
            body.get("mode", "-"),
            why[0] if why else "-",
            why[1] if why else "-",
            codes,
        )
    if story_language != "tr":
        texts["story"] = local_template("story", sheets["story"], identifiers)
    if len(texts) < len(KINDS) or not _agree(texts, sheets):
        # One text did not arrive or does not hold, or the two disagree on what was confirmed:
        # both are the signed templates.
        texts = {kind: local_template(kind, sheets[kind], identifiers, degraded=True) for kind in KINDS}
        if any(not r.ok and r.outcome != "no_consent" for r in results):
            # Site N7: a lane did not answer (the model service down, a deadline, an open breaker): the
            # visit ran without the model, and its row says so (``_onvizit.degraded.model``).
            texts = {kind: {**text, MODEL_UNAVAILABLE: True} for kind, text in texts.items()}
    marked = child_reported_note(sheets["note"])
    if marked is not None:
        # RB-47: stored with the note, whoever worded it (the model or the signed templates).
        texts["note"] = {**texts["note"], "child_reported": marked}
    out: dict[str, dict[str, Any]] = {}
    for kind in KINDS:
        await store.put(session_id, keys[kind], for_record(kind, texts[kind], identifiers))
        out[kind] = await store.get(session_id, keys[kind]) or texts[kind]
    return out
