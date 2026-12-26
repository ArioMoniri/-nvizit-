"""Who answers in a paediatric visit (RB-47, owner decision 75): the booth service's side.

The wording itself is picked in one place, ``onvizit_protocols.answerer.select_wording`` (the engine
calls it). Here: the settings, the age band, the choice at the start, the switch from the menu, the
child-mode presentation contract, the child-reported marks and the parent check at the end.

Nothing here runs unless the department's pack is a child pack (pack metadata) and
``child.mode_enabled`` is on. It is off by default in every profile, so a session of today's cloud
flow is exactly as before: no setting is read for an adult department.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from onvizit_protocols import answerer as wording
from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.frontier import red_rule_inputs
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import eventstore, settings_store
from onvizit_api import settings_registry as reg
from onvizit_api.engine_adapter import department_code, get, to_plain, triage_of

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

#: API-only events (never replayed by the engine).
APPOINTMENT_BOUND = "appointment_bound"
PARENT_CHECK_CONFIRMED = "parent_check_confirmed"
ANSWERER_SET = "answerer_set"
REASONS = ("start", "menu", "parent_check")
_AGE_ITEM = "age_years"
_COMPLAINT_ITEM = "chief_complaint"
#: Screens on which the answerer may still be changed from the menu.
_SWITCH_SCREENS = frozenset({"narrative", "confirm", "question", "summary"})


def pack_of(svc: BoothService, loaded: Loaded) -> Any | None:
    """The session's pack when it is a child pack, else None."""
    dept = department_code(loaded.state)
    pack_fn = getattr(svc.s.registry, "pack", None)
    if not dept or not callable(pack_fn):
        return None
    try:
        pack = pack_fn(dept)
    except KeyError:
        return None
    # Only a compiled pack carries the metadata (a registry facade without one has no child packs).
    return pack if isinstance(pack, CompiledPack) and wording.child_pack(pack) else None


async def settings(db: AsyncSession) -> dict[str, Any]:
    values = (await settings_store.snapshot(db)).values
    # ``celebrations.level`` belongs to the adult stage layer (another branch): read it defensively, as
    # absent when this install's registry does not have it or holds something else.
    level = values.get("celebrations.level")
    return reg.child_settings(values) | {
        "celebrations": level if level in wording.CELEBRATION_LEVELS else None
    }


def age_of(loaded: Loaded) -> tuple[float | None, str | None]:
    """The child's age and where it comes from: the appointment service when the session was bound to an
    appointment (never asked then, owner decision 15), else the age already answered in the flow."""
    for e in reversed(loaded.events):
        if e.type == APPOINTMENT_BOUND and isinstance(e.payload.get("age_years"), int):
            return float(e.payload["age_years"]), "appointment"
    answer = (to_plain(get(loaded.state, "answers")) or {}).get(_AGE_ITEM) or {}
    value = answer.get("value")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), "answer"
    return None, None


def _has_child_wording(svc: BoothService) -> bool:
    return bool(getattr(svc.s.registry, "answerer_wordings", wording.EMPTY_WORDINGS).has_child)


def options(svc: BoothService, loaded: Loaded, cfg: Mapping[str, Any], band: str) -> list[str]:
    """Who may answer. The child option needs an age at or above the minimum (or none known yet), a
    Turkish session and an approved child wording: without one a child would be read the parent's
    question."""
    child = band != "none" and get(loaded.state, "language", "tr") == "tr" and _has_child_wording(svc)
    return ["parent", "child"] if child else ["parent"]


def _opening(svc: BoothService, loaded: Loaded, pack: Any) -> tuple[str | None, str | None]:
    """The child wording of the opening question (the pack's complaint item) and its help, when an
    approved wording rewords exactly the signed text of this pack; else nothing."""
    words = getattr(svc.s.registry, "answerer_wordings", wording.EMPTY_WORDINGS)
    item = pack.items.get(_COMPLAINT_ITEM)
    if item is None or get(loaded.state, "language", "tr") != "tr":
        return None, None
    if not words.fits(_COMPLAINT_ITEM, item.text_tr, ()) or _COMPLAINT_ITEM not in words.child:
        return None, None
    return words.child[_COMPLAINT_ITEM], words.child_help.get(_COMPLAINT_ITEM)


def _red_told(loaded: Loaded, pack: Any) -> bool:
    """A red-flag fact was told: RED decided, or a red-flag item (or an input of a RED rule) answered or
    told other than "no". Nothing celebrates from then on."""
    state = loaded.state
    if get(state, "red") is not None or triage_of(state)["level"] == "RED":
        return True
    serious = {i for i, item in pack.items.items() if item.red_flag} | set(red_rule_inputs(pack))
    answers = to_plain(get(state, "answers")) or {}
    for item_id in serious:
        item = pack.items[item_id]
        value = (answers.get(item_id) or {}).get("value")
        if item.kind == "yes_no" and value in ("yes", "unknown"):
            return True
    for fact in to_plain(get(state, "pending_confirmations")) or []:
        if fact.get("item_id") in serious and fact.get("value") in ("yes", "unknown"):
            return True
    return False


def confirmed_by_parent(loaded: Loaded) -> set[str]:
    return {
        str(i)
        for e in loaded.events
        if e.type == PARENT_CHECK_CONFIRMED
        for i in e.payload.get("item_ids") or []
    }


def parent_check_ids(loaded: Loaded, pack: Any) -> list[str]:
    """The child's red-flag, medicine and allergy answers no parent has confirmed or corrected yet."""
    answers = to_plain(get(loaded.state, "answers")) or {}
    done = confirmed_by_parent(loaded)
    return [i for i in wording.parent_check_items(pack, answers) if i not in done]


async def view(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, Any]:
    """``answerer``, ``presentation`` and ``parent_check`` of the session state, and what the question
    carries (``audience``, ``decoration``). All null outside a child pack or with child mode off."""
    nothing: dict[str, Any] = {"answerer": None, "presentation": None, "parent_check": None, "question": {}}
    pack = pack_of(svc, loaded)
    if pack is None:
        return nothing
    cfg = await settings(db)
    if not cfg["enabled"]:
        return nothing
    state = loaded.state
    screen = get(state, "screen")
    answerer = get(state, "answerer")
    age, source = age_of(loaded)
    band = wording.age_band(age, cfg["min_age"], cfg["playful_max_age"])
    offered = options(svc, loaded, cfg, band)
    started = any(e.type == "narrative_submitted" for e in loaded.events)
    red = screen in ("red_core", "red")
    mode = "off" if red else wording.child_mode(answerer or "patient", band)
    level, cheer = wording.celebration(mode, cfg["celebrations"], mode != "off" and _red_told(loaded, pack))
    question = to_plain(get(state, "question")) or {}
    extra: dict[str, Any] = {}
    if question.get("item_id"):
        extra = {
            "audience": question.get("audience") or "patient",
            "decoration": wording.decoration(pack, str(question["item_id"]), mode),
        }
    pending = parent_check_ids(loaded, pack) if cfg["confirm_with_parent"] else []
    prompt = _opening(svc, loaded, pack) if answerer == "child" and screen == "narrative" else (None, None)
    return {
        "answerer": {
            "value": answerer,
            # The choice screen: before the first words of the visit, while a child may answer.
            "required": answerer is None and not started and screen == "narrative" and "child" in offered,
            "options": offered,
            "age_band": band,
            "age_source": source,
            "can_switch": answerer is not None and screen in _SWITCH_SCREENS and len(offered) > 1,
        },
        "presentation": {
            "child_mode": mode,
            "audience": "parent" if red and answerer else (answerer or "patient"),
            # The speaking rate for a child (pitch kept); null: the booth's own rate.
            "voice_rate": cfg["voice_rate"] if mode != "off" else None,
            # Section-complete and star rewards are allowed only while no red-flag fact was told.
            "celebrate": level in ("subtle", "full"),
            # ``celebrations.level`` for this session (child mode: full when playful, subtle for a teen,
            # off once a red-flag fact was told or where the site set off); null outside child mode.
            "celebration_level": level,
            # The mascot expression of the cheer (``clap``, the child cheer clip): playful and full only.
            "cheer_expression": cheer,
            # The opening question in the child's wording (approved overlay); null: the booth's phrase.
            "narrative_prompt_tr": prompt[0],
            "narrative_help_tr": prompt[1],
        },
        "parent_check": {
            "required": bool(pending) and screen == "summary",
            "item_ids": pending,
        }
        if cfg["confirm_with_parent"]
        else None,
        "question": extra,
    }


async def ensure(svc: BoothService, db: AsyncSession, loaded: Loaded) -> None:
    """Before the first words of a paediatric visit: the choice must be made (409 ``answerer_required``)
    when a child may answer; when only the parent may, the parent is recorded as the answerer."""
    if get(loaded.state, "answerer") is not None:
        return
    if any(e.type == "narrative_submitted" for e in loaded.events):
        return  # the visit began before child mode was switched on: it stays as it began
    pack = pack_of(svc, loaded)
    if pack is None:
        return
    cfg = await settings(db)
    if not cfg["enabled"]:
        return
    age, _ = age_of(loaded)
    band = wording.age_band(age, cfg["min_age"], cfg["playful_max_age"])
    if "child" in options(svc, loaded, cfg, band):
        raise SafeError(
            "answerer_required",
            "Önce soruları kimin yanıtlayacağını seçin.",
            status_code=409,
        )
    await svc.append(db, loaded, ANSWERER_SET, {"answerer": "parent", "reason": "auto"})


async def choose(
    svc: BoothService, db: AsyncSession, session_id: uuid.UUID, answerer: str, reason: str
) -> dict[str, Any]:
    """``POST /sessions/{id}/answerer``: the choice at the start, a switch from the menu, or the parent
    taking over for the parent check. Recorded as an ``answerer_set`` event; answers keep who gave them."""
    from onvizit_api import consent
    from onvizit_api.booth_service import conflict, invalid

    loaded = await svc.load_open(db, session_id)
    await svc.require_scope(db, session_id, consent.HEALTH_DATA)
    pack = pack_of(svc, loaded)
    cfg = await settings(db) if pack is not None else None
    if pack is None or cfg is None or not cfg["enabled"]:
        raise SafeError("answerer_not_applicable", "Bu görüşmede yanıtlayan seçilmez.", status_code=404)
    if get(loaded.state, "screen") not in _SWITCH_SCREENS:
        raise conflict("invalid_screen")
    age, _ = age_of(loaded)
    band = wording.age_band(age, cfg["min_age"], cfg["playful_max_age"])
    if get(loaded.state, "answerer") == answerer:
        return await svc.render_state(db, loaded)  # the same choice again: nothing to record
    if answerer not in options(svc, loaded, cfg, band):
        raise invalid("answerer_not_offered", "Bu seçenek bu görüşmede sunulmuyor.")
    before = triage_of(loaded.state), get(loaded.state, "screen")
    await svc.append(db, loaded, ANSWERER_SET, {"answerer": answerer, "reason": reason})
    return await svc.finish(db, loaded, *before)


async def bind_appointment(
    svc: BoothService,
    db: AsyncSession,
    session_id: uuid.UUID,
    lookup_id: uuid.UUID,
    choice_id: str,
    kiosk: str,
) -> dict[str, Any]:
    """``POST /sessions/{id}/answerer/appointment``: the age and the sex of the confirmed appointment, read
    on the server from the lookup ticket (the client never sends them). Kept as an API-only event with the
    age in whole years and the sex code and nothing else of the appointment; once the department is set,
    both are recorded for the engine (``identity_verified``) and never asked (gap (b), owner 2026-12-26)."""
    from onvizit_api import consent
    from onvizit_api.booth_service import not_found

    loaded = await svc.load_open(db, session_id)
    await svc.require_scope(db, session_id, consent.HEALTH_DATA)
    ticket = await svc.s.lookup.open_ticket(db, lookup_id, kiosk)
    choice = ticket.choice(choice_id) if ticket is not None else None
    if choice is None:
        raise not_found()
    patient = (choice.get("identifiers") or {}).get("patient") or {}
    age = patient.get("age_years")
    age = age if isinstance(age, int) and not isinstance(age, bool) and 0 <= age <= 130 else None
    sex = _SEX_CODE.get(str(patient.get("sex")))
    if age is not None or sex is not None:
        payload: dict[str, Any] = {"source": "appointment"}
        if age is not None:
            payload["age_years"] = age
        if sex is not None:
            payload["sex"] = sex
        event = await eventstore.append(db, loaded.session_id, APPOINTMENT_BOUND, payload)
        loaded.events.append(event)
    before = triage_of(loaded.state), get(loaded.state, "screen")
    if await record_identity(svc, db, loaded):
        return await svc.finish(db, loaded, *before)
    return await svc.render_state(db, loaded)


#: The appointment service's sex codes as the packs' answers.
_SEX_CODE = {"F": "kadin", "M": "erkek"}


async def record_identity(svc: BoothService, db: AsyncSession, loaded: Loaded) -> bool:
    """Gap (b), owner 2026-12-26: once the booth's session has its department and a bound appointment, the
    appointment's age and sex are recorded as answers (``identity_verified``, source "appointment"), so
    neither is asked. Once per session; flow 2 records its own at the verification screen. True when
    recorded."""
    from onvizit_api import previsit_flow

    if previsit_flow.flow_of(loaded) == previsit_flow.FLOW or department_code(loaded.state) is None:
        return False
    if any(e.type == "identity_verified" for e in loaded.events):
        return False
    bound = next((e.payload for e in reversed(loaded.events) if e.type == APPOINTMENT_BOUND), None)
    if bound is None:
        return False
    age, sex = bound.get("age_years"), bound.get("sex")
    if not isinstance(age, int) and sex not in ("kadin", "erkek"):
        return False
    await svc.append(
        db,
        loaded,
        "identity_verified",
        {
            "age_years": age if isinstance(age, int) and not isinstance(age, bool) else None,
            "sex": sex if sex in ("kadin", "erkek") else None,
        },
    )
    return True


async def confirm_parent_check(svc: BoothService, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
    """``POST /sessions/{id}/parent-check``: a parent has read the child's red-flag, medicine and allergy
    answers and confirms them as they stand (a correction goes through the summary's own edit path
    first). The parent is the answerer from here on."""
    from onvizit_api import consent
    from onvizit_api.booth_service import conflict

    loaded = await svc.load_open(db, session_id)
    await svc.require_scope(db, session_id, consent.HEALTH_DATA)
    pack = pack_of(svc, loaded)
    if pack is None or get(loaded.state, "screen") != "summary":
        raise conflict("invalid_screen")
    pending = parent_check_ids(loaded, pack)
    if get(loaded.state, "answerer") == "child":
        await svc.append(db, loaded, ANSWERER_SET, {"answerer": "parent", "reason": "parent_check"})
    if pending:
        event = await eventstore.append(
            db, loaded.session_id, PARENT_CHECK_CONFIRMED, {"item_ids": pending, "by": "parent"}
        )
        loaded.events.append(event)
    return await svc.render_state(db, loaded)


async def require_parent_check(svc: BoothService, db: AsyncSession, loaded: Loaded) -> None:
    """The summary is not approved while a child's red-flag, medicine or allergy answer waits for a
    parent (``child.confirm_with_parent``): 409 ``parent_check_required``."""
    pack = pack_of(svc, loaded)
    if pack is None or not get(loaded.state, "answerer_log"):
        return
    cfg = await settings(db)
    if cfg["enabled"] and cfg["confirm_with_parent"] and parent_check_ids(loaded, pack):
        raise SafeError(
            "parent_check_required",
            "Önce bir ebeveynin çocuğun yanıtlarını kontrol etmesi gerekiyor.",
            status_code=409,
        )


def reported(svc: BoothService, loaded: Loaded) -> dict[str, str]:
    """Item → the staff mark of an answer a child gave ("çocuk bildirdi", or "çocuk bildirdi, ebeveyn
    onayladı" once a parent confirmed it): red-flag items, medicines, allergies, doses and numbers."""
    pack = pack_of(svc, loaded)
    if pack is None:
        return {}
    answers = to_plain(get(loaded.state, "answers")) or {}
    done = confirmed_by_parent(loaded)
    return {
        item_id: wording.CHILD_REPORTED_PARENT_LABEL_TR
        if item_id in done
        else wording.CHILD_REPORTED_LABEL_TR
        for item_id, answer in answers.items()
        if (answer or {}).get("by") == "child" and wording.child_reported(pack, item_id)
    }


def mark_staff_summary(svc: BoothService, loaded: Loaded, summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Mark the child's answers in the staff summary rows and return them as a list for the handoff.
    Staff view only: the patient's signed summary is not touched."""
    marks = reported(svc, loaded)
    out: list[dict[str, Any]] = []
    if not marks:
        return out
    for section in summary.get("sections") or []:
        for item in section.get("items") or []:
            mark = marks.get(str(item.get("item_id")))
            if mark is None or item.get("status") not in ("answered", "unknown"):
                continue
            item["reported_by"] = "child"
            item["value_tr"] = f"{item.get('value_tr')} ({mark})"
            out.append(
                {
                    "item_id": item.get("item_id"),
                    "label_tr": item.get("label_tr"),
                    "confirmed_by_parent": mark == wording.CHILD_REPORTED_PARENT_LABEL_TR,
                }
            )
    return out


def note_line(rows: list[dict[str, Any]]) -> str | None:
    """The doctor-note line of the child's answers, unconfirmed first: "Çocuk bildirdi: …"."""
    open_ = wording.child_reported_line(r["label_tr"] for r in rows if not r["confirmed_by_parent"])
    done = wording.child_reported_line((r["label_tr"] for r in rows if r["confirmed_by_parent"]), True)
    return " ".join(line for line in (open_, done) if line) or None
