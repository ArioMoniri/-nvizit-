"""The booth's reply to a side question or an off-topic remark (owner decisions 98 and 99).

"Bu ciddi mi?", "ilacımı içebilir miyim?", "doktor ne zaman bakacak?" get one signed line that guides
the patient to the doctor (the queue: to the staff) and never answers the substance; "Fenerbahçe maçı"
gets the signed redirect. Then the booth asks its question again. On the pod, while
``dialogue.side_reply.enabled`` is on and the session is under ``dialogue.side_reply.max_per_session``,
the model may vary the signed line within the same intent; the variation passes
:func:`onvizit_protocols.dialogue.check_side_reply` here (and in the lane), else the signed line is
said. Never on a red-flag question, in a red session or outside the question screen; never waited past
``dialogue.side_reply.deadline_ms``. Spoken by Vela, the off-screen voice (owner decisions 103, 104, never
Vida), voice only (no video).

Each reply is a ``side_reply_given`` event (the patient's words and a model's text in the vault, their
hashes and the guard version in the event), so the doctor sees it in ``_onvizit.side_replies``. It
never records an answer and never sets or clears red.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from onvizit_protocols import dialogue, voices
from onvizit_protocols.answer_support import CAREFUL_RED_INPUTS

from onvizit_api import settings_store, traces, voice_identity
from onvizit_api.canonical import iso, sha256_hex
from onvizit_api.engine_adapter import get

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

GIVEN = "side_reply_given"
#: Owner decision 103: a side reply is written for Vela, off screen, no video, never Vida's colleague
#: voice; who says it is decided by the session's single rule (:func:`voice_identity.session_line`).
INTENDED = voices.OFFSCREEN
_AI_SCOPE = "ai_processing_cross_border"


def given(loaded: Loaded) -> list[Any]:
    return [e for e in loaded.events if e.type == GIVEN]


async def reply(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    item_id: str,
    spec: dict[str, Any],
    question: dict[str, Any],
    topic: str,
    said: str,
) -> dict[str, Any]:
    """The reply for ``topic`` (``dialogue.SIDE_TOPICS`` or ``off_topic``), recorded. A clarification
    request (``dialogue.clarify``, topic ``clarify``) never gets here: the caller re-asks the question."""
    before = given(loaded)
    if topic == "off_topic":
        phrase = dialogue.OFF_TOPIC_PHRASE
    else:
        phrase = dialogue.side_phrase(topic, len(before))
    text = None
    if topic != "off_topic":
        text = await svc.optional(
            db, loaded, "side_reply", None, _model_line, svc, db, loaded, spec, question, topic, said, before
        )
    said_ref = await svc.s.vault.put_text(db, loaded.session_id, "side_question", said[:600])
    text_ref = None if text is None else await svc.s.vault.put_text(db, loaded.session_id, "side_reply", text)
    await svc.append(
        db,
        loaded,
        GIVEN,
        {
            "item_id": item_id,
            "topic": topic,
            "phrase_id": phrase,
            "source": "model" if text is not None else "signed",
            "said_ref": said_ref,
            "text_ref": text_ref,
            "text_sha256": sha256_hex((text or dialogue.LINES_TR[phrase]).encode("utf-8")),
            "validator": dialogue.SIDE_VERSION,
        },
    )
    spoken, _ = voice_identity.session_line(
        svc, loaded, None, svc.language_of(loaded), intended=INTENDED, model_phrased=text is not None
    )
    return {
        "topic": topic,
        "phrase_id": phrase,
        "text": text,
        "source": "signed" if text is None else "model",
        "speaker": spoken.speaker,
    }


async def _model_line(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    spec: dict[str, Any],
    question: dict[str, Any],
    topic: str,
    said: str,
    before: list[Any],
) -> str | None:
    """The pod's variation of the signed line, or None (cloud, off, over the cap, a red-flag question, a
    red session, no AI consent, a late, refused or empty proposal)."""
    from onvizit_api import previsit_flow

    if previsit_flow.flow_of(loaded) != previsit_flow.FLOW or svc.s.previsit is None:
        return None
    careful = spec.get("red_flag") or spec.get("item_id") in CAREFUL_RED_INPUTS  # C-MED P3 on decision 218
    if svc.language_of(loaded) != "tr" or careful or get(loaded.state, "red") is not None:
        return None
    if get(loaded.state, "screen") != "question":
        return None  # the RED core and every other screen: the signed line only
    v = (await settings_store.snapshot(db)).values
    # The cap counts every side reply of the visit, so a session never asks the model more often.
    if not v["dialogue.side_reply.enabled"] or len(before) >= int(v["dialogue.side_reply.max_per_session"]):
        return None
    if _AI_SCOPE not in await svc.scopes(db, loaded.session_id):
        return None
    identifiers = await svc.s.previsit.identifiers(db, loaded)
    lines = [dialogue.LINES_TR[p] for p in dialogue.topic_phrases(topic)]
    result = await svc.s.inference.side_reply(
        loaded.session_id,
        topic=topic,
        question=str(question.get("text_tr") or ""),
        said=said,
        lines=lines,
        identifiers=identifiers,
        deadline_ms=int(v["dialogue.side_reply.deadline_ms"]),
    )
    text = (result.body or {}).get("reply")
    if not result.ok or not isinstance(text, str):
        await traces.model_call(svc, db, loaded, result, "invalid")
        return None
    text = " ".join(text.split())
    if dialogue.check_side_reply(text, said=said) or any(
        i.strip() and len(i.strip()) >= 2 and dialogue.fold(i.strip()) in dialogue.fold(text)
        for i in identifiers
    ):
        await traces.model_call(svc, db, loaded, result, "refused")
        return None
    await traces.model_call(svc, db, loaded, result, "accepted")
    return text


async def records(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """``_onvizit.side_replies``: each side question the patient asked, the booth's reply (Turkish) and
    whether it was the signed line or the checked variation, for the doctor."""
    out = []
    for e in given(loaded):
        p = e.payload
        text_ref = p.get("text_ref")
        out.append(
            {
                "item_id": str(p.get("item_id") or ""),
                "topic": p["topic"],
                "question": await svc.s.vault.resolve_refs(db, p["said_ref"]),
                "reply": await svc.s.vault.resolve_refs(db, text_ref)
                if text_ref
                else dialogue.LINES_TR[p["phrase_id"]],
                "source": p["source"],
                "at": iso(e.at),
                "validator": p["validator"],
            }
        )
    return out
