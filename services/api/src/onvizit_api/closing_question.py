"""The closing question (owner decision 106, pod only): before the story read-back, the booth asks
"Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım." (signed phrase
``closing_question``, clinician role, 2026-12-20).

The patient types or says one or more questions, or "yok" / "hayır" (or taps skip). The words are never
read as a clinical answer and never set red; they are kept in the vault and written at the top of the
pre-visit record with the side questions asked during the interview (``_onvizit.patient_questions``).
Never asked in a red session. Viva asks it when the clip of this exact text exists; else Vela, the
off-screen voice (decision 103), never Vida.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.phrases import PhraseFileError, cached_phrases
from onvizit_protocols.understand import tokens

from onvizit_api import side_replies, voice_identity
from onvizit_api.canonical import iso
from onvizit_api.engine_adapter import get, to_plain

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

ASKED_ID = "dq-1"
ANSWERED = "closing_question_answered"
PHRASE = "closing_question"
_NO_WORDS = frozenset({"yok", "yoktur", "yoo", "hayir", "no", "нет", "لا"})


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


async def records(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """``_onvizit.patient_questions``: the side questions asked during the interview, then the closing
    answer, each in the patient's own words."""
    out: list[dict[str, Any]] = []
    for e in side_replies.given(loaded):
        if e.payload.get("topic") == "off_topic":
            continue
        words = await svc.s.vault.resolve_refs(db, e.payload["said_ref"])
        if isinstance(words, str) and words.strip():
            out.append({"source": "side", "text": words.strip(), "at": iso(e.at)})
    done = answered(loaded)
    if done is not None and done.payload.get("text_ref"):
        words = await svc.s.vault.resolve_refs(db, done.payload["text_ref"])
        if isinstance(words, str) and words.strip():
            out.append({"source": "closing", "text": words.strip(), "at": iso(done.at)})
    return out
