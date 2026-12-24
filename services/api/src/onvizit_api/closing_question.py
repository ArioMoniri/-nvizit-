"""The closing question (owner decision 106, pod only): before the story read-back, the booth asks
"Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım." (signed phrase
``closing_question``, clinician role, 2026-12-20).

The patient types or says one or more questions, or "yok" / "hayır" (or taps skip). The words are never
read as a clinical answer and never set red; they are kept in the vault and written at the top of the
pre-visit record with the side questions asked during the interview (``_onvizit.patient_questions``).
In a session not in Turkish each is written with a Turkish machine translation for the doctor beside
the patient's own words (owner decision 118), when the model lane gives one that passes
``onvizit_protocols.translation.check`` within :data:`TRANSLATE_DEADLINE_MS`. Never asked in a red
session. Viva asks it when the clip of this exact text exists; else Vela, the off-screen voice
(decision 103), never Vida.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from onvizit_protocols import patient_questions, translation
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.phrases import PhraseFileError, cached_phrases
from onvizit_protocols.understand import tokens

from onvizit_api import side_replies, voice_identity
from onvizit_api.canonical import hash_obj, iso
from onvizit_api.consent import AI_CROSS_BORDER
from onvizit_api.engine_adapter import get, to_plain
from onvizit_api.model_text import VaultTextStore

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

ASKED_ID = "dq-1"
ANSWERED = "closing_question_answered"
PHRASE = "closing_question"
_NO_WORDS = frozenset({"yok", "yoktur", "yoo", "hayir", "no", "нет", "لا"})
#: The longest the write waits for the translations (owner decision 118); late is no translation.
TRANSLATE_DEADLINE_MS = 2500


def is_closing(item_id: str) -> bool:
    return item_id == ASKED_ID


def answered(loaded: Loaded) -> Any | None:
    return next((e for e in loaded.events if e.type == ANSWERED), None)


def due(svc: BoothService, loaded: Loaded, screen: str | None) -> bool:
    """The question is on screen: the pod flow at the story read-back, not answered, no red."""
    from onvizit_api import previsit_flow

    return (
        screen == "story"
        and previsit_flow.flow_of(loaded) == previsit_flow.FLOW
        and answered(loaded) is None
        and get(loaded.state, "red") is None
        and not (to_plain(get(loaded.state, "red_marks")) or [])  # the pod latches red here
    )


def says_none(text: str) -> bool:
    """ "yok", "hayır", "yok, teşekkürler", "Ek bilgim yok.": nothing to ask (a "?" is always a question)."""
    words = [w for w in tokens(text) if w != "?"]
    return "?" not in text and len(words) <= 5 and any(w in _NO_WORDS for w in words)


def text(svc: BoothService, language: str) -> str:
    directory = getattr(svc.s.registry, "phrases_dir", None)
    for lang in dict.fromkeys((language, "tr")):
        try:
            found = cached_phrases(directory, lang)
        except (PhraseFileError, TypeError):
            continue
        line = next((p.text for p in found.phrases if p.id == PHRASE), None)
        if line is not None:
            return line
    raise LookupError(PHRASE)


async def answer(
    svc: BoothService, db: AsyncSession, loaded: Loaded, value: Any, said: str | None, skipped: bool
) -> None:
    """The reply: kept (vault) unless it says there is nothing to ask; never an answer, never red."""
    from onvizit_api.booth_service import conflict

    if answered(loaded) is not None:
        raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
    words = said if isinstance(said, str) and said.strip() else value if isinstance(value, str) else ""
    words = " ".join(words.split())[:2000]
    none = skipped or not words or says_none(words)
    ref = None if none else await svc.s.vault.put_text(db, loaded.session_id, "patient_question", words)
    await svc.append(db, loaded, ANSWERED, {"text_ref": ref, "skipped": none})


def overlay(svc: BoothService, loaded: Loaded, state: dict[str, Any]) -> None:
    """The closing question in place of the story screen, until it is answered."""
    if not due(svc, loaded, state.get("screen")):
        return
    language = svc.language_of(loaded)
    words = text(svc, language)
    # Owner decision 103, the single rule: Viva asks it with her own cloud clip; otherwise Vela, with her
    # clip when it was made with her pinned voice, else live.
    spoken, clip = voice_identity.session_line(
        svc, loaded, clip_sha256(normalise_clip_text(words, language), language), language
    )
    state["screen"] = "question"
    state["question"] = {
        "item_id": ASKED_ID,
        "kind": "free_text",
        "language": language,
        "text_tr": words,
        "label_tr": None,
        "help_tr": None,
        "why_tr": None,
        "why_section": None,
        "options": [],
        "unit": None,
        "allow_skip": True,
        "allow_unknown": False,
        "tier": "T2",
        "clip_url": clip,
        "speaker": spoken.speaker,
        "group_id": None,
    }
    if spoken.speaker != "viva":
        # Vela says it, off screen; Viva asks it as any signed question (no utterance of its own).
        state["utterance"] = {
            "id": ASKED_ID,
            "source": "side",
            "text": words,
            "audio": voice_identity.utterance_audio(loaded.session_id, clip),
            "mascot": {"state": "listening_notes", "video_url": None},
            "interruptible": True,
            "speaker": spoken.speaker,
        }
    state["can_finish_early"] = False


async def told(svc: BoothService, db: AsyncSession, loaded: Loaded) -> str:
    """Form audit 2026-12-24 (C-FORM item 2): the closing reply when it tells something and asks nothing
    ("Dün akşam da biraz kan gördüm."), else "": the öykü ends with it
    (:func:`onvizit_protocols.patient_questions.with_closing`), the same words :func:`records` gives."""
    done = answered(loaded)
    if done is None or not done.payload.get("text_ref") or svc.language_of(loaded) != "tr":
        return ""
    words = await svc.s.vault.resolve_refs(db, done.payload["text_ref"])
    if not (isinstance(words, str) and words.strip()):
        return ""
    return patient_questions.split_closing([{"source": "closing", "text": words.strip()}])[1]


async def _entries(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """The side questions asked during the interview (not ``off_topic``), then the closing answer, each in the
    patient's own stored words, before any filtering."""
    out: list[dict[str, Any]] = []
    for e in side_replies.given(loaded):
        if e.payload.get("topic") == "off_topic":
            continue
        words = await svc.s.vault.resolve_refs(db, e.payload["said_ref"])
        if isinstance(words, str) and words.strip():
            out.append(
                {"source": "side", "text": words.strip(), "at": iso(e.at), "topic": e.payload.get("topic")}
            )
    done = answered(loaded)
    if done is not None and done.payload.get("text_ref"):
        words = await svc.s.vault.resolve_refs(db, done.payload["text_ref"])
        if isinstance(words, str) and words.strip():
            out.append({"source": "closing", "text": words.strip(), "at": iso(done.at)})
    return out


async def records(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """``_onvizit.patient_questions``: the side questions asked during the interview, then the closing
    answer, each in the patient's own words, without the queue, logistics, irritated answers and repeats
    (:func:`onvizit_protocols.patient_questions.for_doctor`); in a session not in Turkish, each with its
    Turkish translation when there is one (:func:`translated`)."""
    # Form audit 2026-12-24 (C-FORM item 3): only the questions for the doctor, once each.
    out = patient_questions.for_doctor(await _entries(svc, db, loaded))
    language = svc.language_of(loaded)
    return await translated(svc, db, loaded, out, language) if out and language != "tr" else out


async def own_words(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[str]:
    """Owner decision (2026-12-24): the questions for the doctor shown on the patient's own end summary.
    C-MED gate: exactly the doctor's list, in the patient's own stored words and order and with no
    translation. That is :func:`records`' entries, and in a Turkish session without a closing reply that
    tells something (that reply goes into the öykü, ``previsit_output`` / ``split_closing``)."""
    out = patient_questions.for_doctor(await _entries(svc, db, loaded))
    if svc.language_of(loaded) == "tr":
        out = patient_questions.split_closing(out)[0]
    return [str(e["text"]) for e in out]


async def translated(
    svc: BoothService, db: AsyncSession, loaded: Loaded, entries: list[dict[str, Any]], language: str
) -> list[dict[str, Any]]:
    """Owner decision 118: each question with ``text_tr`` and ``machine_translated: true`` when the
    model lane gave a translation that passes the check (here again), else ``machine_translated: false``
    and the patient's words alone. A translation is kept for the session (sealed in the vault), so a
    later write of the same question asks no more. No AI consent, a lane that is off, down, late or
    refused: no translation, and the write goes on."""
    store = VaultTextStore(db, svc.s.vault)
    keys = [
        hash_obj({"kind": "patient_question_tr", "language": language, "text": e["text"]}) for e in entries
    ]
    found: dict[str, str] = {}
    for key in keys:
        kept = await store.get(loaded.session_id, key)
        if kept is not None and isinstance(kept.get("text_tr"), str):
            found[key] = kept["text_tr"]
    missing = {key: e["text"] for key, e in zip(keys, entries, strict=True) if key not in found}
    if missing and AI_CROSS_BORDER in await svc.scopes(db, loaded.session_id):
        identifiers = await svc.s.previsit.identifiers(db, loaded)
        result = await svc.s.inference.translate(
            loaded.session_id,
            language=language,
            texts=list(missing.values()),
            identifiers=identifiers,
            deadline_ms=TRANSLATE_DEADLINE_MS,
        )
        proposed = (result.body or {}).get("translations") if result.ok else None
        proposed = proposed if isinstance(proposed, list) and len(proposed) == len(missing) else []
        for (key, said), text in zip(missing.items(), proposed, strict=False):
            if isinstance(text, str) and not translation.check(said, text, identifiers=identifiers):
                found[key] = translation.clean(text)
                await store.put(loaded.session_id, key, {"text_tr": found[key], "run_id": str(result.run_id)})
    return [
        {**e, "text_tr": found[key], "machine_translated": True}
        if key in found
        else {**e, "machine_translated": False}
        for key, e in zip(keys, entries, strict=True)
    ]
