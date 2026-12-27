"""Owner decision 105: a denial that contradicts the patient's own earlier yes is checked once.

"Başınız ağrıyor mu?" was answered "Evet"; later, to a headache question, the patient says "başım
ağrımıyor". The earlier answer is the patient's own (P2), so loose words never overturn it silently and
the engine never passes the item over (``engine.premise_skip_allowed``). Instead Vela (the off-screen
voice, decisions 103 and 104) asks once: "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok
mu?" (signed: ``premise_confirm_headache``; other gates the ``premise_confirm`` template with the item's
signed label, first letter in lower case). "Evet" replaces the earlier answer with "no" by an audited
correction (``summary_edited``, ``via: "premise_check"``, as an edit in the summary), and what that pain
gate alone opened is taken back; "Hayır" keeps it and the item is asked as before. Never when the earlier
answer is a red flag or read by a RED rule (the item is asked as now), never twice for the same answer,
Turkish sessions only. Sim review r26 D1: the check comes at the first such denial, on a red-flag question
too ("başım ağrımıyor ki aslında" to the worst-headache question), never later; on a red-flag question (or
one a RED rule reads) the earlier yes stays whatever the check's answer (decision 105) and the red flag is
asked again (P6), never recorded as a "no" (P9).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from onvizit_protocols import dialogue, voices
from onvizit_protocols.frontier import TOLD_ARMED_GATES, red_rule_inputs
from onvizit_protocols.phrases import _lower_first
from onvizit_protocols.told_derivations import PAIN_GATES

from onvizit_api import voice_identity
from onvizit_api.engine_adapter import department_code, get, to_plain
from onvizit_api.metrics import ANSWER_CORRECTIONS

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

ASKED = "premise_check_asked"
ANSWERED = "premise_check_answered"
PREFIX = "pc-"
#: The check is written for Vela (decisions 103, 104, never Vida); who says it is decided by the
#: session's single rule (:func:`voice_identity.session_line`).
INTENDED = voices.OFFSCREEN
_HEADACHE = "headache_present"


def is_check(item_id: str) -> bool:
    return item_id.startswith(PREFIX)


def pending(loaded: Loaded) -> Any | None:
    done = {e.payload.get("check_id") for e in loaded.events if e.type == ANSWERED}
    return next(
        (e for e in reversed(loaded.events) if e.type == ASKED and e.payload["check_id"] not in done), None
    )


def gone(loaded: Loaded, premise_item: str | None) -> bool:
    """Sim review r27 D1: the check of ``premise_item``'s earlier yes was answered "yes, not now". Where that
    yes stayed (asked on a red-flag question, decision 105), an ordinary item whose premise the patient
    denies again is passed over (``engine.premise_skip_allowed``'s ``gone``); the red flags are asked."""
    if premise_item is None:
        return False
    asked = {
        e.payload.get("check_id")
        for e in loaded.events
        if e.type == ASKED and e.payload.get("item_id") == premise_item
    }
    return any(
        e.type == ANSWERED and e.payload.get("check_id") in asked and e.payload.get("value") == "yes"
        for e in loaded.events
    )


def reasked(loaded: Loaded, item_id: str) -> int:
    """How many times ``item_id`` was asked again after a premise denial (``not_understood`` recorded
    with ``premise_denied``)."""
    return sum(
        1
        for e in loaded.events
        if e.type == "answer_recorded"
        and e.payload.get("item_id") == item_id
        and e.payload.get("value") == "not_understood"
        and e.payload.get("premise_denied") is not None
    )


def offer(loaded: Loaded, state: dict[str, Any]) -> None:
    """Sim review r27 D1: a question the patient denied the premise of and that is asked again (a red flag,
    an item a RED rule reads, or a premise the patient kept) is asked at most twice: from then on its answer
    buttons are offered (``offer_answers``), never the same plain question again."""
    q = state.get("question")
    if not isinstance(q, dict) or is_check(str(q.get("item_id") or "")) or q.get("kind") == "free_text":
        return
    if reasked(loaded, str(q.get("item_id"))) >= 1:
        q["offer_answers"] = True


def eligible(svc: BoothService, loaded: Loaded, item_id: str, premise_item: str | None) -> bool:
    """The denial of ``item_id``'s premise contradicts the patient's own "yes" to ``premise_item``, and
    a check may be asked for it."""
    if premise_item is None or svc.language_of(loaded) != "tr" or get(loaded.state, "red") is not None:
        return False
    answer = (to_plain(get(loaded.state, "answers")) or {}).get(premise_item)
    if (answer.get("value") if isinstance(answer, dict) else answer) != "yes" or pending(loaded) is not None:
        return False
    if any(e.type == ASKED and e.payload.get("item_id") == premise_item for e in loaded.events):
        return False  # asked once
    urgent = _urgent(svc, loaded)
    # C-MED ruling on CI 51944787337 (finding 3): decision 218 made the chest pain a RED-rule input, which
    # must not take the premise check away from it: a denied chest pain is checked first, as before 218. The
    # earlier "yes" still stays on a red-flag question (``answer``).
    gates = frozenset(TOLD_ARMED_GATES)
    return (
        urgent is not None
        and item_id in urgent[1]
        and premise_item in urgent[1]
        and (premise_item not in urgent[0] or premise_item in gates)
    )


def _urgent(svc: BoothService, loaded: Loaded) -> tuple[frozenset[str], frozenset[str]] | None:
    """(the pack's red flags and RED-rule inputs, every item of the pack), or None without a pack."""
    try:
        pack = svc.s.registry.pack(department_code(loaded.state))  # type: ignore[attr-defined]
        red_inputs = red_rule_inputs(pack)
        items = pack.items
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    red = frozenset(i for i, item in items.items() if item.red_flag or i in red_inputs)
    return red, frozenset(items)


def text(svc: BoothService, loaded: Loaded, premise_item: str) -> tuple[str, str]:
    """(phrase id, the check's words)."""
    if premise_item == _HEADACHE:
        return "premise_confirm_headache", dialogue.LINES_TR["premise_confirm_headache"]
    label = str(svc.item_spec(loaded, premise_item).get("label_tr") or "")
    return "premise_confirm", dialogue.LINES_TR["premise_confirm"].replace(
        "{label}", _lower_first(label, "tr")
    )


async def ask(svc: BoothService, db: AsyncSession, loaded: Loaded, item_id: str, premise_item: str) -> None:
    phrase, _ = text(svc, loaded, premise_item)
    n = sum(1 for e in loaded.events if e.type == ASKED)
    await svc.append(
        db,
        loaded,
        ASKED,
        {"check_id": f"{PREFIX}{n + 1}", "item_id": premise_item, "after_item": item_id, "phrase_id": phrase},
    )


async def answer(
    svc: BoothService, db: AsyncSession, loaded: Loaded, check_id: str, value: Any, mode: str, client_ts: str
) -> None:
    """The reply to the check on screen: "yes" (no longer there) replaces the earlier answer, audited;
    anything else keeps it."""
    from onvizit_api.booth_service import conflict, invalid

    on_screen = pending(loaded)
    if on_screen is None or on_screen.payload["check_id"] != check_id:
        raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
    if value not in ("yes", "no", "unknown"):
        raise invalid("invalid_answer")
    premise_item = on_screen.payload["item_id"]
    await svc.append(db, loaded, ANSWERED, {"check_id": check_id, "value": value})
    urgent = _urgent(svc, loaded)
    if value != "yes" or urgent is None or on_screen.payload.get("after_item") in urgent[0]:
        return  # decision 105: on a red-flag question the earlier yes stays (sim review r26 D1)
    await svc.append(
        db,
        loaded,
        "summary_edited",
        {
            "item_id": premise_item,
            "value": "no",
            "via": "premise_check",
            "mode": mode,
            "client_ts": client_ts,
        },
    )
    ANSWER_CORRECTIONS.inc()
    if premise_item in PAIN_GATES:
        await svc.retract_after_gate(db, loaded, premise_item, "premise_check")


async def overlay(svc: BoothService, db: AsyncSession, loaded: Loaded, state: dict[str, Any]) -> None:
    """The check on screen, put in the session state as a yes/no question said by Vela."""
    on_screen = pending(loaded)
    if on_screen is None or state.get("screen") != "question":
        return
    cid = on_screen.payload["check_id"]
    _, words = text(svc, loaded, on_screen.payload["item_id"])
    state["question"] = {
        "item_id": cid,
        "kind": "yes_no",
        "text_tr": words,
        "label_tr": None,
        "help_tr": None,
        "why_tr": None,
        "why_section": None,
        "options": [],
        "unit": None,
        "allow_skip": False,
        "allow_unknown": True,
        "tier": "T1",
        "clip_url": None,
        "group_id": None,
    }
    spoken, _ = voice_identity.session_line(svc, loaded, None, svc.language_of(loaded), intended=INTENDED)
    state["utterance"] = {
        "id": cid,
        "source": "side",
        "text": words,
        "audio": voice_identity.utterance_audio(loaded.session_id, None),
        "mascot": {"state": "listening_notes", "video_url": None},
        "interruptible": True,
        "speaker": spoken.speaker,
    }
    state["can_finish_early"] = False
