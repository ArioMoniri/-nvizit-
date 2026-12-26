"""RB-58 / RB-59 / RB-60 on the booth: where a told pain is, the body map, and the next questions it opens.

Used only while the runtime setting ``localisation.enabled`` is on AND the overlay
``content/overlays/localisation_tr.yaml`` is signed (``onvizit_protocols.localisation.active_localisation``);
the body map needs ``localisation.body_map`` too, and the differential lane (RB-60)
``localisation.ddx`` with its own signed overlay. The overlays are signed (owner
decision 123) and the three settings default to on, in the cloud and on the pod alike; a changed word
breaks the hash and switches it all off.

- The question (:func:`view`, ``state.localise``) is shown on the question screen, never in the RED
  flow or the end check, and only while no red flag, RED-rule input or told fact is first in the engine's
  slice; meanwhile the next question waits (:func:`hold`), so the place is asked before the department's
  other questions and after the red flags (owner decision 111 order kept).
- The answer (:func:`answer`) is a tap on the body map or the patient's words. It is written as one
  ``facts_extracted`` event (origin ``reply``, ``reply_to: "localise"``): told facts for the pack's own
  location items (checked at the end, P2) and the note (region codes only, never the words; P15).
- The record (:func:`note_additions`): the place in Öykü and Yakınma ("sağ şakakta, tek taraflı").
- RB-60 (:func:`ddx_item`, and the ``question`` kind of :func:`view`): the next signed item or new question
  the place opens; the differential never leaves ``onvizit_protocols.localisation_ddx``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from onvizit_protocols import body_map_modes as bmm
from onvizit_protocols import body_spot, ddx
from onvizit_protocols import localisation as loc
from onvizit_protocols import localisation_ddx as lddx
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.understand import yes_no_reply

from onvizit_api import settings_store, voice_identity
from onvizit_api.engine_adapter import catalogue, department_code, eligible_ids, get, to_plain
from onvizit_api.ids import uuid7

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded

#: The runtime settings (Settings › Interview); all off by default.
ENABLED, BODY_MAP, DDX = "localisation.enabled", "localisation.body_map", "localisation.ddx"
#: RB-59b: Kramer's rule and the burned surface area (default off; its own signed overlay).
MODES = "localisation.modes"
MODE_KINDS = ("kramer", "burns")
#: The payload key of the note on a ``facts_extracted`` event, and its ``reply_to``.
NOTE_KEY = "localisation"
REPLY_TO = "localise"
#: Most characters of a spoken or typed answer read here (it is never stored).
MAX_TEXT = 500


async def _knobs(db: AsyncSession) -> tuple[bool, bool, bool]:
    v = (await settings_store.snapshot(db)).values
    return bool(v.get(ENABLED)), bool(v.get(BODY_MAP)), bool(v.get(DDX))


async def active(svc: BoothService, db: AsyncSession) -> loc.LocalisationFile | None:
    """The signed localisation file when the setting is on, else None."""
    doc = loc.active_localisation(getattr(svc.s.registry, "localisation", None))
    if doc is None or not (await _knobs(db))[0]:
        return None
    return doc


async def active_ddx(svc: BoothService, db: AsyncSession) -> lddx.LocalisationDdxFile | None:
    if await active(svc, db) is None or not (await _knobs(db))[2]:
        return None
    return lddx.active(getattr(svc.s.registry, "localisation_ddx", None))


def note_of(events: Iterable[Any]) -> loc.Note:
    """The latest localisation note of the log (an empty note when none was written)."""
    last: Mapping[str, Any] | None = None
    for e in events:
        if getattr(e, "type", None) == "facts_extracted":
            note = (getattr(e, "payload", None) or {}).get(NOTE_KEY)
            if isinstance(note, Mapping):
                last = note
    return loc.Note.of(last)


def _plain_answers(state: Any) -> dict[str, Any]:
    return {
        str(k): (v.get("value") if isinstance(v, dict) else v)
        for k, v in (to_plain(get(state, "answers")) or {}).items()
    }


def _told(state: Any) -> dict[str, Any]:
    return {
        str(f.get("item_id")): f.get("value")
        for f in to_plain(get(state, "pending_confirmations")) or []
        if isinstance(f, Mapping) and f.get("item_id")
    }


def _guard(svc: BoothService, loaded: Loaded) -> bool:
    """The question screen, no RED, no end check, no question open, and nothing that must come first at
    the head of the engine's slice (a red flag, a RED-rule input or a told fact being checked)."""
    state = loaded.state
    if get(state, "screen") != "question" or get(state, "red") is not None or get(state, "final_check"):
        return False
    if loaded.outstanding_question():
        return False
    eligible = eligible_ids(state)
    if not eligible:
        return False
    dept = department_code(state) or ""
    try:
        pack = svc.s.registry.pack(dept)  # type: ignore[attr-defined]
    except (AttributeError, KeyError):
        return False
    # As the signed scorer: nothing while a red flag, a RED-rule input that must come first or a told fact
    # under check is eligible (P6, P10; owner decision 111: the complaint's red flags come first).
    return not ddx._first_must(pack, state, to_plain(get(state, "answers")) or {})  # noqa: SLF001


def _open_kinds(svc: BoothService, loaded: Loaded) -> dict[str, str]:
    """The pack's items an answer may fill: active, not answered, skipped or waiting, never a red flag."""
    state = loaded.state
    dept = department_code(state) or ""
    answers = to_plain(get(state, "answers")) or {}
    closed = set(answers) | set(to_plain(get(state, "skipped")) or []) | set(_told(state))
    return {
        str(c["item_id"]): str(c.get("kind"))
        for c in catalogue(svc.s.registry, dept, [])
        if not c.get("red_flag") and not c.get("derived_from") and c["item_id"] not in closed
    }


def _pack_items(svc: BoothService, loaded: Loaded) -> set[str]:
    try:
        return set(svc.s.registry.pack(department_code(loaded.state) or "").items)  # type: ignore[attr-defined]
    except (AttributeError, KeyError):
        return set()


async def active_modes(svc: BoothService, db: AsyncSession) -> bmm.BodyMapModesFile | None:
    """The signed Kramer / burns file when the localisation and ``localisation.modes`` are on, else None."""
    mdoc = bmm.active(getattr(svc.s.registry, "body_map_modes", None))
    if mdoc is None or await active(svc, db) is None:
        return None
    return mdoc if (await settings_store.snapshot(db)).values.get(MODES) else None


async def _place_ask(svc: BoothService, db: AsyncSession, loaded: Loaded) -> tuple[Any, Any] | None:
    doc = await active(svc, db)
    if doc is None or not _guard(svc, loaded):
        return None
    note = note_of(loaded.events)
    if await active_modes(svc, db) is not None:
        # RB-59b: a told jaundice (children's department) or burn: its own map question first.
        for mode in MODE_KINDS:
            if (
                (note.story.get(mode) or {}).get("told")
                and mode not in note.asked
                and mode not in note.places
            ):
                return doc, loc.Ask(mode, mode, tuple(r.code for r in doc.regions), (), "front")
    known = {**_told(loaded.state), **_plain_answers(loaded.state)}
    ask = loc.due(
        doc, department_code(loaded.state) or "", known, note_of(loaded.events), _pack_items(svc, loaded)
    )
    return (doc, ask) if ask is not None else None


async def _ddx_step(svc: BoothService, db: AsyncSession, loaded: Loaded) -> lddx.Step | None:
    ddoc = await active_ddx(svc, db)
    doc = await active(svc, db)
    if ddoc is None or doc is None or not _guard(svc, loaded):
        return None
    note = note_of(loaded.events)
    if not note.places:
        return None
    try:
        pack = svc.s.registry.pack(department_code(loaded.state) or "")  # type: ignore[attr-defined]
    except (AttributeError, KeyError):
        return None
    fills: dict[str, Any] = {}
    every = {i: str(it.kind) for i, it in pack.items.items()}
    for area, place in note.places.items():
        if doc.has_area(area):
            fills |= loc.fills(doc, area, list(place.get("codes") or []), place.get("laterality"), every)
    signed = getattr(getattr(svc.s, "ddx", None), "model", None)
    return lddx.next_step(
        ddoc,
        note,
        pack=pack,
        answers=to_plain(get(loaded.state, "answers")) or {},
        eligible=eligible_ids(loaded.state),
        pending=list(_told(loaded.state)),
        signed_model=signed,
        place_fills=fills,
    )


async def hold(svc: BoothService, db: AsyncSession, loaded: Loaded) -> bool:
    """True when the booth's localisation question is due now: the next pack question then waits."""
    if await _place_ask(svc, db, loaded) is not None:
        return True
    step = await _ddx_step(svc, db, loaded)
    return step is not None and step.kind == "question"


async def ddx_item(svc: BoothService, db: AsyncSession, loaded: Loaded) -> str | None:
    """RB-60: the signed pack item the told place asks next (inside the engine's slice), or None."""
    step = await _ddx_step(svc, db, loaded)
    return step.id if step is not None and step.kind == "item" else None


#: Paediatric departments, as the booth reads them (the parent tells the child's story).
_PAEDIATRIC = re.compile(r"pediatri|cocuk")


def _question_for(area: loc.Area, loaded: Loaded) -> Mapping[str, str]:
    """The place question for who answers (owner decision 125, formal "siz"): a parent for a child
    ("çocuğunuzun"): in a paediatric department unless the child answers (RB-47), a relative for an adult
    ("yakınınızın"), else the patient ("başınızın")."""
    paediatric = _PAEDIATRIC.search(department_code(loaded.state) or "") is not None
    if paediatric and get(loaded.state, "answerer") != "child" and area.question_child is not None:
        return area.question_child
    if get(loaded.state, "informant") == "proxy" and area.question_relative is not None:
        return area.question_relative
    return area.question


def _lang(svc: BoothService, loaded: Loaded) -> str:
    lang = svc.language_of(loaded)
    return lang if lang in loc.LANGUAGES else "tr"


async def view(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, Any] | None:
    """The booth's localisation question now, in the session's language (signed texts only), or None."""
    lang = _lang(svc, loaded)
    found = await _place_ask(svc, db, loaded)
    _, body_map, _ = await _knobs(db)
    if found is not None and found[1].kind in MODE_KINDS:
        doc, ask = found
        mdoc = await active_modes(svc, db)
        assert mdoc is not None
        spec = mdoc.kramer if ask.kind == "kramer" else mdoc.burns
        zone_of = {c: z for z, zs in mdoc.kramer.zones.items() for c in zs.regions}
        return {
            "kind": ask.kind,
            "area": ask.area,
            "question_id": None,
            "text": spec.question[lang],  # type: ignore[index]
            "help": None,
            "regions": [
                {
                    "code": c,
                    "label": doc.region(c).label[lang],
                    "view": doc.region(c).view,
                    "side": doc.region(c).side,
                    **({"zone": zone_of[c]} if ask.kind == "kramer" and c in zone_of else {}),
                }
                for c in ask.regions
                if ask.kind == "burns" or c in zone_of
            ],
            "preset": [],
            "view": "front",
            "side": None,
            "multiple": True,
            "map": True,
            "ui": {**{k: v[lang] for k, v in doc.ui.items()}, **loc.body_map_ui(doc, lang)},
            "fine": loc.body_map_fine(doc, ask.regions, lang),
            "speaker": "vela",
        }
    if found is not None:
        doc, ask = found
        ui = {k: v[lang] for k, v in doc.ui.items()}
        area = doc.area(ask.area)
        text = ui["side_question"] if ask.kind == "side" else _question_for(area, loaded)[lang]
        help_text = None
        if ask.kind == "check":
            help_text = ui["told_check"].replace("{place}", loc.place_label(doc, ask.preset, lang))
        elif body_map:
            help_text = ui["map_invite"]
        return {
            "kind": ask.kind,
            "area": ask.area,
            "question_id": None,
            "text": text,
            "help": help_text,
            "regions": [
                {
                    "code": c,
                    "label": doc.region(c).label[lang],
                    "view": doc.region(c).view,
                    "side": doc.region(c).side,
                }
                for c in ask.regions
            ],
            "preset": list(ask.preset),
            "view": ask.view,
            "side": ask.side,
            "multiple": True,
            "map": body_map,
            # owner decision 135: the body map's finer hand names and its own words, once signed on their own
            "ui": {**ui, **loc.body_map_ui(doc, lang)} if body_map else ui,
            "fine": loc.body_map_fine(doc, ask.regions, lang) if body_map else [],
            # The told-place check carries the place itself: never a clip, always live (decision 103).
            **_voiced(svc, loaded, text, help_text, lang, help_live=ask.kind == "check"),
        }
    step = await _ddx_step(svc, db, loaded)
    ddoc = await active_ddx(svc, db)
    if step is None or step.kind != "question" or ddoc is None:
        return None
    q = ddoc.question(step.id)
    words = (q.check if step.told else q.text)[lang]  # type: ignore[index]
    return {
        "kind": "question",
        "area": None,
        "question_id": q.id,
        "text": words,
        "help": None,
        "regions": [],
        "preset": [],
        "view": "front",
        "side": None,
        "multiple": False,
        "map": False,
        "ui": {},
        **_voiced(svc, loaded, words, None, lang),
    }


def _spoken(
    svc: BoothService, loaded: Loaded, text: str, lang: str, *, live: bool = False
) -> tuple[str, str | None, str | None]:
    """(speaker, clip_url, clip_sha256) of one signed line, by the session's single rule (owner decision 103):
    Viva with her rendered cloud clip (and its lip-sync video, keyed by the same hash, when there is one);
    without a clip (the told-place check carries the place, or a line not rendered) Vela says it live."""
    sha = None if live else clip_sha256(normalise_clip_text(text, lang), lang)
    spoken, clip = voice_identity.session_line(svc, loaded, sha, lang)
    return spoken.speaker, clip, sha if clip else None


def _voiced(
    svc: BoothService,
    loaded: Loaded,
    text: str,
    help_text: str | None,
    lang: str,
    *,
    help_live: bool = False,
) -> dict[str, Any]:
    speaker, clip, sha = _spoken(svc, loaded, text, lang)
    out: dict[str, Any] = {"speaker": speaker, "clip_url": clip, "clip_sha256": sha}
    if help_text:
        h_speaker, h_clip, h_sha = _spoken(svc, loaded, help_text, lang, live=help_live)
        out |= {"help_speaker": h_speaker, "help_clip_url": h_clip, "help_clip_sha256": h_sha}
    else:
        out |= {"help_speaker": None, "help_clip_url": None, "help_clip_sha256": None}
    return out


#: The pack questions whose options are body places: on the stage they open the body map (the pack's own codes
#: and signed labels; the map only draws them), its controls in the localisation overlay's signed words.
BODY_SITE_ITEMS = frozenset({"pain_sites", "skin_sites"})


async def body_map_words(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, str] | None:
    """The signed words of the body map's controls in the session's language, when the map is on,
    else None."""
    doc = await active(svc, db)
    if doc is None or not (await _knobs(db))[1]:
        return None
    lang = _lang(svc, loaded)
    return {**{k: v[lang] for k, v in doc.ui.items()}, **loc.body_map_ui(doc, lang)}


async def overlay(svc: BoothService, db: AsyncSession, loaded: Loaded, out: dict[str, Any]) -> None:
    """``state.localise``: the question on screen (null otherwise)."""
    out["localise"] = await svc.optional(None, loaded, "localise_view", None, view, svc, db, loaded)
    if out["localise"] is not None:
        # One question at a time: the place question, not the engine's next one (it waits, :func:`hold`),
        # nor the booth's older site question.
        out["question"] = None
        out["site_ask"] = None
        return
    q = out.get("question")
    if isinstance(q, dict) and q.get("item_id") in BODY_SITE_ITEMS and q.get("kind") == "multi_choice":
        words = await svc.optional(None, loaded, "localise_body_map", None, body_map_words, svc, db, loaded)
        if words:
            q = out["question"] = {**q, "body_map": {"ui": words}}
            # v1.0.1 spot step: offered only where the server records `AnswerBody.spot` and has the step's
            # signed words in the session's language (Turkish); an old server never sends it.
            if _lang(svc, loaded) == "tr":
                out["question"] = {**q, "spot_step": {"ui": dict(body_spot.STEP_UI_TR)}}


def _refused(code: str, message: str, status: int) -> SafeError:
    return SafeError(code, message, status_code=status)


async def answer(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    *,
    area: str | None,
    question_id: str | None,
    codes: list[str],
    text: str | None,
    not_sure: bool,
    value: str | None,
) -> None:
    """Record the answer to the question :func:`view` shows (409 when another one is open; 422 when the
    codes are not offered or the words name no place). One ``facts_extracted`` event: the told facts the
    place fills and the new note."""
    shown = await view(svc, db, loaded)
    if shown is None or shown["area"] != area or shown["question_id"] != question_id:
        raise _refused("localise_not_open", "Bu adım şu an yapılamaz.", 409)
    note = note_of(loaded.events)
    facts: list[dict[str, Any]] = []
    if shown["kind"] == "question":
        if value not in ("yes", "no", "unknown"):
            raise _refused("localise_value_unknown", "Bu seçenek bulunamadı.", 422)
        after = loc.Note(
            note.places, note.asked, note.story, {**note.answers, str(question_id): str(value)}, note.told
        )
    elif shown["kind"] in MODE_KINDS:
        offered = {r["code"] for r in shown["regions"]}
        if (codes and any(c not in offered for c in codes)) or (not codes and not not_sure):
            raise _refused("localise_region_unknown", "Bu seçenek bulunamadı.", 422)
        place = {"codes": list(codes), "laterality": None, "source": "map" if codes else "not_sure"}
        after = loc.Note(
            {**note.places, str(area): place},
            tuple(dict.fromkeys([*note.asked, str(area)])),
            note.story,
            note.answers,
            note.told,
        )
    else:
        doc = await active(svc, db)
        assert doc is not None and area is not None
        offered = [r["code"] for r in shown["regions"]]
        laterality: str | None = None
        if codes:
            if any(c not in offered for c in codes):
                raise _refused("localise_region_unknown", "Bu seçenek bulunamadı.", 422)
            source = "check" if shown["kind"] == "check" and set(codes) == set(shown["preset"]) else "map"
        elif text and shown["kind"] == "check" and yes_no_reply(text[:MAX_TEXT]) == "yes":
            codes, source = list(shown["preset"]), "check"
        elif text:
            words = text[:MAX_TEXT]
            if shown["kind"] == "side":
                codes = list(loc.read_side(doc, words, offered))
                reading = loc.Reading(tuple(codes))
            else:
                reading = loc.read(doc, words, area, shown.get("side"))
                codes = [c for c in reading.codes if c in offered]
            laterality = reading.laterality
            if not codes and not laterality:
                if not reading.not_sure:
                    raise _refused("localise_not_understood", "Bu seçenek bulunamadı.", 422)
                not_sure = True
            source = "words"
        elif not not_sure:
            raise _refused("localise_region_unknown", "Bu seçenek bulunamadı.", 422)
        else:
            source = "not_sure"
        if not codes and not_sure:
            source = "not_sure"
        sides = {doc.region(c).side for c in codes} - {"orta"}
        laterality = "both" if len(sides) == 2 else ("one" if sides else laterality)
        place = {"codes": codes, "laterality": laterality, "source": source}
        after = loc.Note(
            {**note.places, area: place},
            tuple(dict.fromkeys([*note.asked, area])),
            note.story,
            note.answers,
            note.told,
        )
        validate = getattr(svc.s.engine, "validate_answer", None)
        for item_id, v in loc.fills(doc, area, codes, laterality, _open_kinds(svc, loaded)).items():
            if callable(validate) and not validate(loaded.state, item_id, v):
                continue
            facts.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": item_id,
                    "value": v,
                    "spans": [],
                    "source_text_ref": None,
                    "run_id": None,
                    "filled_by": "localise",
                }
            )
    await svc.append(
        db,
        loaded,
        "facts_extracted",
        {
            "run_id": None,
            "facts": facts,
            "yellow_review": [],
            "skipped": None,
            "origin": "reply",
            "reply_to": REPLY_TO,
            "text_ref": None,
            "source": "typed",
            NOTE_KEY: after.payload(),
        },
    )


async def story(svc: BoothService, db: AsyncSession, loaded: Loaded, text: str) -> dict[str, Any] | None:
    """The note after a story turn: the areas it told a symptom in, with what it said of the place, and
    the new RB-60 questions it already said yes to. None when nothing changed (or the setting is off)."""
    doc = await active(svc, db)
    if doc is None or not text:
        return None
    note = note_of(loaded.events)
    found = loc.story_note(doc, text)
    stories = {k: dict(v) for k, v in note.story.items()}
    for area, entry in found.items():
        old = stories.get(area, {"codes": [], "unsided": [], "laterality": None})
        stories[area] = {
            "codes": list(dict.fromkeys([*old.get("codes", []), *entry["codes"]])),
            "unsided": list(dict.fromkeys([*old.get("unsided", []), *entry["unsided"]])),
            "laterality": old.get("laterality") or entry["laterality"],
        }
    mdoc = await active_modes(svc, db)
    if mdoc is not None:
        for mode, told_it in bmm.story_modes(mdoc, text, department_code(loaded.state) or "").items():
            if told_it:
                stories[mode] = {"told": True}
    told = dict(note.told)
    ddoc = await active_ddx(svc, db)
    if ddoc is not None:
        told |= lddx.story_told(ddoc, text)
    after = loc.Note(note.places, note.asked, stories, note.answers, told)
    return after.payload() if after != note else None


async def note_additions(
    svc: BoothService, db: AsyncSession, loaded: Loaded
) -> tuple[list[tuple[str, str]], str]:
    """``(lines, suffix)`` for the doctor's note: Öykü sentences (step, text) and the Yakınma suffix."""
    doc = await active(svc, db)
    if doc is None:
        return [], ""
    note = note_of(loaded.events)
    lines = [("complaint", text) for _area, text in loc.record_lines(doc, note)]
    ddoc = await active_ddx(svc, db)
    if ddoc is not None:
        lines += lddx.record_lines(ddoc, note)
    mdoc = await active_modes(svc, db)
    if mdoc is not None:
        lines += _mode_lines(
            mdoc, note, {**_told(loaded.state), **_plain_answers(loaded.state)}.get("age_years")
        )
    return lines, loc.complaint_suffix(doc, note)


def _mode_lines(mdoc: bmm.BodyMapModesFile, note: loc.Note, age: Any) -> list[tuple[str, str]]:
    """RB-59b record lines: the Kramer zone and the burned surface area (record only, never triage)."""
    out: list[tuple[str, str]] = []
    kramer = note.places.get("kramer")
    zone = bmm.kramer_zone(mdoc, (kramer or {}).get("codes") or [])
    if zone is not None:
        out.append(("complaint", bmm.kramer_record(mdoc, zone)))
    burns = note.places.get("burns")
    if burns and burns.get("codes"):
        years = float(age) if isinstance(age, int | float) else None
        out.append(("complaint", bmm.burns_record(mdoc, *bmm.tbsa(mdoc, burns["codes"], years))))
    return out
