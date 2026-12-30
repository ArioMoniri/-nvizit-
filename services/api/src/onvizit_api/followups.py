"""Model-phrased follow-up questions on the pod (RB-41, owner decision 2; onprem-v1 sections 7.3, 10.3).

After an answer in the patient's own words, the model may propose ONE question to clarify it (a medicine's
name, an unclear part of the story). It is asked before the next signed question and never in place of
one: signed questions are not reworded, skipped or reordered. Nothing is proposed before an open red-flag
or core (T0, T1) question, in the cloud flow, without the AI consent, past ``followup.max_per_session``,
for a question listed in ``followup.blocked_items`` or while ``followup.enabled`` is off. The booth never
waits past ``followup.deadline_ms``; a late or refused proposal is simply none.

Every proposal passes :func:`onvizit_protocols.followup.check` again here. The question is spoken by the
off-screen character Vela in her on-prem voice (owner decisions 103, 104: ``utterance.source: followup``,
``speaker: vela``, mascot ``checking_notes``, never a lip-synced video). Its answer is read like any reply
(told facts go to the batched check) and never sets red by itself. The words are in the vault; the events
hold the vault reference, the hash, the cited facts and the validator version, so a replay never calls the
model; ``records`` is ``_onvizit.followups``.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from onvizit_protocols import followup as guard
from onvizit_protocols.answer_support import CAREFUL_RED_INPUTS as CAREFUL

from onvizit_api import settings_store, traces
from onvizit_api.canonical import iso, sha256_hex
from onvizit_api.engine_adapter import department_code, get, to_plain

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

ASKED = "followup_asked"
ANSWERED = "followup_answered"
_ID = re.compile(r"^fu-[0-9]{1,3}$")
_AI_SCOPE = "ai_processing_cross_border"
_CORE_TIERS = frozenset({"T0", "T1"})


def is_followup(item_id: str) -> bool:
    return bool(_ID.match(item_id))


def asked(loaded: Loaded) -> list[Any]:
    return [e for e in loaded.events if e.type == ASKED]


def pending(loaded: Loaded) -> Any | None:
    """The follow-up on screen: asked and not yet answered or skipped."""
    done = {e.payload.get("followup_id") for e in loaded.events if e.type == ANSWERED}
    return next((e for e in reversed(asked(loaded)) if e.payload["followup_id"] not in done), None)


def _value(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)[:600]
    return str(value)[:600]


async def propose(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    item_id: str,
    question: dict[str, Any],
    said: str | None,
) -> bool:
    """After the answer to ``item_id`` (``said``: the patient's own words): ask one follow-up when every
    condition holds and the model proposes one that passes the guard. True when one was put on screen."""
    from onvizit_api import previsit_flow

    if previsit_flow.flow_of(loaded) != previsit_flow.FLOW or svc.s.previsit is None:
        return False
    if svc.language_of(loaded) != "tr":
        # The follow-up lane writes a Turkish question and its guard reads Turkish: a visit in another
        # language gets the signed questions only, never a Turkish line it cannot read.
        return False
    if not isinstance(said, str) or not said.strip() or pending(loaded) is not None or is_followup(item_id):
        return False
    v = (await settings_store.snapshot(db)).values
    count = len(asked(loaded))
    dept = department_code(loaded.state) or ""
    if not v["followup.enabled"] or count >= int(v["followup.max_per_session"]):
        return False
    # C-MED P3 on decision 218: never on the exertional chest pain follow-ups either (read as red flags).
    if f"{dept}/{item_id}" in v["followup.blocked_items"] or question.get("red_flag") or item_id in CAREFUL:
        return False
    following = to_plain(get(loaded.state, "question")) or {}
    if get(loaded.state, "screen") != "question" or not following.get("item_id"):
        return False
    upcoming = svc.item_spec(loaded, following["item_id"])
    if upcoming.get("red_flag") or upcoming.get("tier") in _CORE_TIERS:
        return False
    if _AI_SCOPE not in await svc.scopes(db, loaded.session_id):
        return False
    answers = to_plain(get(loaded.state, "answers")) or {}
    facts, labels = [], []
    for answered, value in answers.items():
        try:
            spec = svc.item_spec(loaded, answered)
        except SafeError:
            spec = {}  # an item this pack does not list: its id stands for its label
        facts.append({"id": str(answered), "label": str(spec.get("label_tr") or ""), "value": _value(value)})
        labels.append(str(spec.get("label_tr") or ""))
    earlier = [await svc.s.vault.resolve_refs(db, e.payload["text_ref"]) for e in asked(loaded)]
    identifiers = await svc.s.previsit.identifiers(db, loaded)
    result = await svc.s.inference.followup(
        loaded.session_id,
        facts=facts[-60:],
        last_question=str(question.get("text_tr") or ""),
        said=said,
        asked=[*labels, *earlier],
        identifiers=identifiers,
        deadline_ms=int(v["followup.deadline_ms"]),
    )
    body = result.body or {}
    text = body.get("question")
    cites = [c for c in body.get("fact_ids") or [] if isinstance(c, str) and c in answers]
    if not result.ok or not isinstance(text, str) or not cites:
        await traces.model_call(svc, db, loaded, result, "invalid")
        return False
    text = " ".join(text.split())
    if guard.check(
        text, said=said, asked=[str(question.get("text_tr") or ""), *earlier], identifiers=identifiers
    ):
        await traces.model_call(svc, db, loaded, result, "refused")
        return False
    await traces.model_call(svc, db, loaded, result, "accepted")
    ref = await svc.s.vault.put_text(db, loaded.session_id, "followup_question", text)
    await svc.append(
        db,
        loaded,
        ASKED,
        {
            "followup_id": f"fu-{count + 1}",
            "text_ref": ref,
            "text_sha256": sha256_hex(text.encode("utf-8")),
            "fact_ids": cites,
            "after_item": item_id,
            "validator": guard.VERSION,
        },
    )
    return True


async def answer(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    item_id: str,
    value: Any,
    text: str | None,
    mode: str,
    skipped: bool,
) -> None:
    """The reply to the follow-up on screen. Its words are kept (vault) and read like any reply: what it
    tells about signed items goes to the batched check. It never sets or clears red by itself."""
    from onvizit_api.booth_service import conflict

    on_screen = pending(loaded)
    if on_screen is None or on_screen.payload["followup_id"] != item_id:
        raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
    words = text if isinstance(text, str) and text.strip() else value if isinstance(value, str) else None
    ref = (
        None
        if skipped or not words
        else await svc.s.vault.put_text(db, loaded.session_id, "followup_answer", words)
    )
    await svc.append(
        db, loaded, ANSWERED, {"followup_id": item_id, "text_ref": ref, "skipped": bool(skipped or not words)}
    )
    if ref is not None and words is not None and get(loaded.state, "red") is None:
        after = str(on_screen.payload.get("after_item") or "")
        await svc.optional(
            db, loaded, "followup_reply_facts", None, svc._reply_facts, db, loaded, after, words, mode
        )  # noqa: SLF001


async def overlay(svc: BoothService, db: AsyncSession, loaded: Loaded, state: dict[str, Any]) -> None:
    """The follow-up on screen, put in the session state as the question and its spoken line."""
    on_screen = pending(loaded)
    if on_screen is None or state.get("screen") != "question":
        return
    fid = on_screen.payload["followup_id"]
    text = await svc.s.vault.resolve_refs(db, on_screen.payload["text_ref"])
    state["question"] = {
        "item_id": fid,
        "kind": "free_text",
        "text_tr": text,
        "help_tr": None,
        "options": [],
        "unit": None,
        "allow_skip": True,
        "allow_unknown": True,
        "tier": "T2",
        "clip_url": None,
        "speaker": "vela",
        "group_id": None,
    }
    state["utterance"] = {
        "id": fid,
        "source": "followup",
        "text": text,
        "audio": {"kind": "live", "url": f"/api/v1/sessions/{loaded.session_id}/tts"},
        "mascot": {"state": "checking_notes", "video_url": None},
        "interruptible": True,
        "speaker": "vela",
    }
    state["can_finish_early"] = False


async def records(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """``_onvizit.followups``: each follow-up asked, its hash, the facts it followed from, the answer."""
    replies = {
        e.payload["followup_id"]: e.payload.get("text_ref") for e in loaded.events if e.type == ANSWERED
    }
    out = []
    for e in asked(loaded):
        fid = e.payload["followup_id"]
        reply = replies.get(fid)
        out.append(
            {
                "id": fid,
                "text": await svc.s.vault.resolve_refs(db, e.payload["text_ref"]),
                "text_sha256": e.payload["text_sha256"],
                "fact_ids": list(e.payload["fact_ids"]),
                "answer": await svc.s.vault.resolve_refs(db, reply) if reply else None,
                "asked_at": iso(e.at),
                "validator": e.payload["validator"],
            }
        )
    return out
