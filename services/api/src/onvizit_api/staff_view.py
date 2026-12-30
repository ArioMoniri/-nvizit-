"""Staff handoff (sim review r2 2026-12-11, R2-C2): what staff see of a session.

Never part of the patient's own summary or signed document. Built from the engine's staff summary
(the patient summary plus facts the patient told but has not confirmed, "Hasta anlattı
(doğrulanmadı)"), the RED rule that fired, and red-flag mentions in the story that the patient then
answered "Hayır" (a conflict for staff to check; triage is not changed, P2). Turkish only: staff
read Turkish. Nothing here is logged.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from onvizit_protocols import declined, handover
from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols import previsit as previsit_lines
from onvizit_protocols.answer_support import fold
from onvizit_protocols.decision_model import alert_cues, alert_rows, match_alerts
from onvizit_protocols.frontier import active_modules
from onvizit_protocols.medicines import list_kind, parse_allergies, parse_conditions, parse_medicines
from onvizit_protocols.narrative_fill import (
    alert_fact_from_narrative,
    concerns_from_narrative,
    is_medicine_item,
)
from onvizit_protocols.previsit import own_language_row
from onvizit_protocols.red_detail import red_detail
from onvizit_protocols.staff_lines import staff_lines_tr, told_for_lines
from onvizit_protocols.story import TEMPLATES as STORY_TEMPLATES
from onvizit_protocols.summary import CONDITION_ITEMS, TOLD_UNCONFIRMED_TEXT, render_value, told_from_pending
from onvizit_protocols.triage import matched_items
from onvizit_protocols.understand import yes_no_reply

from onvizit_api import harm_view, list_capture
from onvizit_api.engine_adapter import catalogue, department_code, get, to_plain
from onvizit_api.vault import parse_text_ref

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from onvizit_api.booth_service import BoothService, Loaded
    from onvizit_api.eventstore import StoredEvent

logger = logging.getLogger(__name__)

__all__ = [
    "condition_once",
    "rest_not_in_note",
    "AI_NO_CONSENT",
    "ai_notice",
    "ai_record",
    "CONCERN_LABEL_TR",
    "CONFLICT_TEXT_TR",
    "BLEEDING_RISK_TR",
    "GLUCOSE_PROMPT_TR",
    "HAEMODYNAMIC_PROMPT_TR",
    "NOT_ASKED_TR",
    "ONSET_TOLD_TR",
    "NOTE_LABEL_TR",
    "RELATIVE_NOTE_LABEL_TR",
    "PACK_YEARS_TR",
    "PREMISE_NOTE_TR",
    "QUOTE_LABEL_TR",
    "STROKE_RED_FLAGS",
    "answer_residues",
    "apply_premise_notes",
    "handoff",
    "premise_notes",
    "staff_red_text",
    "list_entries",
    "panel_entries",
    "stored_list_entries",
    "staff_notes",
    "staff_prompts",
    "staff_summary",
    "told_bleeding_names",
    "told_span_text",
]

#: Static staff label (not patient-facing; signed, pack SIGNOFF.md revision 7, D10): a red flag told
#: in the story (a decision-table alert in the words, or a "yes" extracted from the story) and then
#: answered "Hayır".
CONFLICT_TEXT_TR = 'Hikâyede anlattı, soruya "Hayır" dedi: kontrol edin'

#: Static staff label (not patient-facing; sim review r3 m4; signed, SIGNOFF.md revision 7, D12): a
#: fear the patient stated in the story ("bu tümör mü?", "korkuyorum"), kept out of the complaint and
#: shown to staff only.
CONCERN_LABEL_TR = "Hastanın endişesi"
#: Static staff label (sim review r3 M3; signed, SIGNOFF.md revision 7, D13): the patient's own words
#: kept with an end-check edit whose code could not hold them ("evet kirk senedur iciyrum" → "Evet,
#: içiyorum").
NOTE_LABEL_TR = "Hastanın sözleri"
#: Pack revision 18 (sign-off item 7, sim review r21 C10): the same label for a story a relative wrote for
#: the patient (``informant: proxy``). Staff only.
RELATIVE_NOTE_LABEL_TR = "Yakınının sözleri"
#: Static staff prompt (round-4 sign-off A14, option (a); signed, SIGNOFF.md revision 8): on a RED from
#: the dahiliye or gastroenteroloji pack, staff ask about haemodynamic symptoms. Nothing is asked of the
#: patient after a RED (P10), so this is a prompt for staff, never patient text.
HAEMODYNAMIC_PROMPT_TR = "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun"
_HAEMODYNAMIC_PACKS = frozenset({"dahiliye", "gastroenteroloji"})
#: Static staff texts of pack revision 9 (docs/review/clinical-signoff-r4-defaults-2026-12-12.md;
#: SIGNOFF.md revision 9). Turkish, staff only, never patient text; they never change triage.
#: S3: age or sex not answered before a RED.
NOT_ASKED_TR = "Sorulmadı, lütfen hastaya sorun"
#: Pack revision 11, "shorten the core": examination-page items the booth never asks (``doctor_completes``).
DOCTOR_COMPLETES_TR = "Doktor tamamlar"
#: S4 (classes from P1): on every RED, the medicines of these lexicon classes the patient named.
BLEEDING_RISK_TR = "Kanama riskini artırabilecek ilaç (doğrulanmadı)"
_BLEEDING_CLASSES = frozenset({"antiplatelet", "anticoagulant", "nsaid"})
#: Sim review r8 F3: a class word said instead of a name ("ağrı kesici") may be an NSAID, so it counts
#: for S4 too; a named analgesic (paracetamol) is matched by name and never does.
_NSAID_POSSIBLE_CLASS_WORDS = frozenset({"analgesic"})
#: B9: a home glucose reading below 70 or at 300 and above, staff ask the patient.
GLUCOSE_PROMPT_TR = "Ev şeker ölçümü: {value} mg/dL — hastaya sorun"
_GLUCOSE_LOW, _GLUCOSE_HIGH = 70, 300
#: B4: pack-years = years smoked × cigarettes per day ÷ 20 (one pack = 20 cigarettes).
PACK_YEARS_TR = "Paket-yıl (hastanın yanıtlarından): {value}"

#: Sim review r23 C5: operational staff lines (Turkish, staff only, never patient text, never triage).
#: A session the model read nothing of ("rules-only intake"), with why, and the notice while a session
#: is opened that the AI will not read the story in time.
AI_RULES_ONLY_TR = "Görüşme yalnızca kurallarla okundu: yapay zekâ okuyucu devrede değildi"
AI_WHY_TR = {
    "warming": "ısınıyordu, tahmini {minutes} dk",
    "unavailable": "ulaşılamadı",
    "no_consent": "hasta yapay zekâ onayı vermedi",
}
AI_ETA_NOTICE_TR = (
    "Yapay zekâ okuyucu hazır değil (tahmini {minutes} dk): bu görüşme yalnızca kurallarla ilerleyecek"
)
AI_UNAVAILABLE_NOTICE_TR = "Yapay zekâ okuyucuya ulaşılamıyor: bu görüşme yalnızca kurallarla ilerleyecek"
#: The recorded state of a session whose patient did not allow the AI (never an outage).
AI_NO_CONSENT = "no_consent"

#: Static staff label (sim review r10 M4, the owner's wording): the patient's own clause behind a story
#: red flag, in the RED handoff and the staff RED text. Staff only, never patient text.
QUOTE_LABEL_TR = "Hastanın kendi sözleri"
#: Sim review r10 M3: story red flags of a possible stroke. Staff see them as a high-priority alert at
#: once, before the patient confirms them; the patient's triage still waits for the answer (P2).
STROKE_RED_FLAGS = frozenset({"sudden_one_side_weakness", "sudden_speech_difficulty", "sudden_vision_loss"})
#: Signed 2026-12-14 (revision 15, sign-off item 32; sim review r10 M2), behind ``ONVIZIT_PREMISE_NOTE``
#: (on by default): a red flag the booth had to ask again after the patient denied its premise ("Bel
#: ağrınızla birlikte …" answered "belim ağrımıyor"); its answer is labelled with what the patient said.
#: Turkish only.
PREMISE_NOTE_TR = "(hasta {what} olmadığını belirtti)"
#: The denied premise (``understand.Premise.denied``, folded) as the note words it.
_PREMISE_WHAT_TR = {
    "agri": "ağrısı",
    "bel": "bel ağrısı",
    "gogus": "göğüs ağrısı",
    "bas": "baş ağrısı",
    "karin": "karın ağrısı",
    "mide": "mide ağrısı",
    "boyun": "boyun ağrısı",
    "sirt": "sırt ağrısı",
    "diz": "diz ağrısı",
    "omuz": "omuz ağrısı",
    "kalca": "kalça ağrısı",
    "bogaz": "boğaz ağrısı",
    "kulak": "kulak ağrısı",
    "bacak": "bacak ağrısı",
    "dis": "diş ağrısı",
}

_COMPLAINT = "chief_complaint"
_MEDICINES = ("current_medicines", "medicine_list")
_AGE, _SEX = "age_years", "sex"


async def staff_summary(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, Any]:
    """The engine's staff summary (Turkish, told facts marked unverified), vault refs resolved. An
    engine without one gives its patient summary."""
    engine = svc.s.engine
    fn = getattr(engine, "staff_summary", None)
    proxy = getattr(svc, "proxy_informant", None)
    # Pack revision 18 (sign-off item 7): a relative's words are labelled as theirs.
    note_label = RELATIVE_NOTE_LABEL_TR if callable(proxy) and await proxy(db, loaded) else NOTE_LABEL_TR
    residues = await answer_residues(svc, db, loaded)
    if callable(fn):
        lists = await list_entries_by_item(svc, db, loaded)
        said = verbal_said(svc, loaded, residues, note_label)
        try:
            raw = fn(loaded.state, lists=lists, said=said) if said else fn(loaded.state, lists=lists)
        except TypeError:  # an engine without the words or the list entries in its story brief
            try:
                raw = fn(loaded.state, lists=lists)
            except TypeError:
                raw = fn(loaded.state)
    else:
        raw = engine.patient_summary(loaded.state)
    raw = to_plain(raw) or {}
    raw.pop("document_hash", None)
    out = await svc.s.vault.resolve_refs(db, raw)
    out.setdefault("sections", [])
    for section in out["sections"]:
        for item in section.get("items") or []:
            notes = [
                str(e["ref"])
                for e in item.get("evidence") or []
                if isinstance(e, Mapping) and e.get("kind") == "note" and isinstance(e.get("ref"), str)
            ]
            if notes:
                # Staff see the words an edit kept as a note next to the coded value (round 3, M3).
                item["note_tr"] = "; ".join(svc.display_text(loaded, n) for n in notes)
                item["value_tr"] = f"{item.get('value_tr')} ({note_label}: {item['note_tr']})"
    for section in out["sections"]:
        for item in section.get("items") or []:
            # Sim review r23 m9: the rest of a reply the note already shows (the note in standard
            # spelling, the rest verbatim: "… uyandım. ondan önce yoktu" twice) is not repeated.
            said = rest_not_in_note(
                residues.get(str(item.get("item_id"))),
                item.get("note_tr"),
                lambda t: svc.display_text(loaded, t),
            )
            if said:
                # Sim review r11b M4: what the patient's replies to this question said beyond the
                # answer ("kaşıntı var" with "Ağrı: Hayır"), verbatim, under the signed label.
                item["residue_tr"] = said
                item["value_tr"] = f"{item.get('value_tr')} ({note_label}: {said})"
    retold = await retold_entries(svc, db, loaded)
    if retold:
        # C-MED re-ask ruling (owner-approved for v1.0.1): each red flag or complaint gate whose «Hayır» the
        # patient's words later described, with that original answer, the reply's words, the status and
        # the answer since, beside the item's own row.
        out["retold_flags"] = retold
        by_item = {e["item_id"]: e for e in retold}
        for section in out["sections"]:
            for item in section.get("items") or []:
                found = by_item.get(str(item.get("item_id")))
                if found is not None:
                    item["retold"] = found
    words = await site_words(svc, db, loaded)
    for section in out["sections"]:
        for item in section.get("items") or []:
            said = words.get(str(item.get("item_id")))
            if said and not item.get("note_tr"):
                # Sim round 10 (m1): where the patient said it hurts, in their words ("kaburgaların
                # altı, ortası"), next to the coded site; staff only. A vulgar form is never quoted:
                # the neutral label stands in (doctor panel 1).
                item["site_words_tr"] = said
                item["value_tr"] = f"{item.get('value_tr')} ({note_label}: {said})"
    if svc.language_of(loaded) != "tr":
        # A session not held in Turkish: Turkish labels and coded answers, and the patient's own free-text
        # words as said, marked "(hastanın kendi dilinde)" as in the pre-visit note.
        dept = department_code(loaded.state)
        kinds = (
            {str(s["item_id"]): s.get("kind") for s in catalogue(svc.s.registry, dept, [])} if dept else {}
        )
        for section in out["sections"]:
            section["items"] = [
                own_language_row(kinds.get(str(item.get("item_id"))), item)
                for item in section.get("items") or []
            ]
    return out


def verbal_said(
    svc: BoothService, loaded: Loaded, residues: Mapping[str, str], note_label: str = NOTE_LABEL_TR
) -> dict[str, str]:
    """Sim review r30 (T5): ``{item_id: "Hastanın sözleri: orta"}`` for each 0-10 item whose answer is the
    "Bilmiyorum" a verbal severity word was recorded as (``verbal_shown``): the staff story brief reads it
    with the patient's words, under the signed label, never among the things the patient does not know.
    The words are the reply as said (standard spelling), else the signed option label of the word."""
    shown = getattr(svc, "verbal_shown", None)
    if not callable(shown):
        return {}
    out: dict[str, str] = {}
    for item_id, code in shown(loaded).items():
        words = residues.get(item_id)
        words = svc.display_text(loaded, words) if words else svc.verbal_label(loaded, code, "tr")
        if words:
            out[item_id] = f"{note_label}: {str(words).strip().rstrip('.')}"
    return out


def _word_list(text: str) -> list[str]:
    """The words of ``text`` in lower case (Turkish "I" → "ı", "İ" → "i"), accents kept."""
    return re.findall(r"\w+", text.translate(_TR_LOWER).lower())


#: Turkish upper case, lowered before ``str.lower`` (which would read "I" as "i").
_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})


def _same_word(said: str, held: str) -> bool:
    """``said`` is the word ``held``: written the same, or typed without its Turkish letters
    ("uyandim" for "uyandım"). A word written with them is taken as written: "açıyor" is not "acıyor"
    (review of r23 m9: two words that only fold the same)."""
    return said == held or (said.isascii() and said == fold(held))


def _holds(held: list[str], words: list[str]) -> bool:
    """``words`` stand in ``held`` as whole words, in order and side by side."""
    n = len(words)
    return n > 0 and any(
        all(_same_word(w, h) for w, h in zip(words, held[i : i + n], strict=True))
        for i in range(len(held) - n + 1)
    )


def rest_not_in_note(rest: str | None, note: Any, display: Any = None) -> str | None:
    """Sim review r23 m9: the parts of ``rest`` (the reply words an answer did not use, joined with
    ";") that ``note`` (the words kept with the same answer) does not already hold. Compared word by
    word without case or punctuation, as said and in standard spelling (``display``); a word typed
    without Turkish letters stands for the accented one, a word written with them only for itself. The
    parts kept stay verbatim. None when nothing is left."""
    if not rest or not rest.strip():
        return None
    held = _word_list(str(note)) if isinstance(note, str) else []
    if not held:
        return rest
    kept = []
    for part in (p.strip() for p in rest.split(";")):
        forms = [_word_list(part)] + ([_word_list(str(display(part)))] if callable(display) else [])
        if any(forms) and not any(_holds(held, words) for words in forms):
            kept.append(part)
    return "; ".join(kept) or None


async def answer_residues(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, str]:
    """``{item: the reply words its answers did not use}`` (sim review r11b M4: ``answer_recorded``
    ``residue``, vaulted by the API), every reply to the question in order, verbatim. Staff only, never
    logged."""
    found: dict[str, list[str]] = {}
    for e in loaded.events:
        if e.type != "answer_recorded" or not isinstance(e.payload.get("residue"), str):
            continue
        ref = parse_text_ref(str(e.payload["residue"]))
        text = await svc.s.vault.get(db, ref) if ref is not None else None
        if isinstance(text, str) and text.strip():
            said = found.setdefault(str(e.payload.get("item_id")), [])
            if text.strip() not in said:
                said.append(text.strip())
    return {item: "; ".join(parts) for item, parts in found.items()}


async def _retold_words(svc: BoothService, db: AsyncSession, said: Mapping[str, Any]) -> str | None:
    """The patient's words of a re-told item: the clause(s) of its spans in the vaulted reply, verbatim."""
    ref = parse_text_ref(str(said.get("text_ref") or ""))
    try:
        text = await svc.s.vault.get(db, ref) if ref is not None else None
    except Exception as exc:  # noqa: BLE001 - the row is written with the words-unreadable line
        logger.warning("retold_words_unreadable code=%s", type(exc).__name__)
        text = None
    if not isinstance(text, str):
        return None
    parts = [
        text[int(sp["start"]) : int(sp["end"])].strip()
        for sp in said.get("spans") or []
        if isinstance(sp, Mapping) and isinstance(sp.get("start"), int) and isinstance(sp.get("end"), int)
    ]
    return "; ".join(p for p in parts if p) or text.strip() or None


def _retold_marks(svc: BoothService, loaded: Loaded) -> list[tuple[Any, Mapping[str, Any]]]:
    marks = [r for r in to_plain(get(loaded.state, "retold_flags")) or [] if isinstance(r, Mapping)]
    dept = department_code(loaded.state)
    pack_fn = getattr(svc.s.registry, "pack", None)
    if not marks or not dept or not callable(pack_fn):
        return []
    try:
        items = pack_fn(dept).items
    except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
        return []
    return [(items[str(m.get("item_id"))], m) for m in marks if str(m.get("item_id")) in items]


def _ref(answer: Mapping[str, Any] | None) -> str | None:
    if not isinstance(answer, Mapping):
        return None
    return next((str(e.get("ref")) for e in answer.get("evidence") or [] if isinstance(e, Mapping)), None)


async def retold_entries(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """C-MED re-ask ruling (owner-approved for v1.0.1): the engine's ``retold_flags`` for staff, one entry
    per red flag or red-flag gate answered «Hayır» that a later reply's words described: ``item_id``, the
    signed ``label_tr``; ``denied_tr``, the original answer ("Hayır") and ``denied_ref`` its
    ``answer_recorded`` event (kept in the log); ``words_tr``, the reply's words verbatim (the clause that
    said it; staff only, never logged); ``status`` and ``reason`` (asked again, answered, left unanswered
    or not asked again, and why); ``answer_tr``, the re-ask's own answer, or (``answered_otherwise``) the
    patient's own answer the item got elsewhere (None otherwise), and ``answer_ref``. Coded values in their
    signed wording."""
    out: list[dict[str, Any]] = []
    for item, mark in _retold_marks(svc, loaded):
        denied = mark.get("denied") if isinstance(mark.get("denied"), Mapping) else {}
        answer = mark.get("answer") if isinstance(mark.get("answer"), Mapping) else None
        said = mark.get("said") if isinstance(mark.get("said"), Mapping) else {}
        out.append(
            {
                "item_id": item.id,
                "label_tr": item.label_tr,
                "gate": bool(mark.get("gate")),
                "denied_tr": render_value(item, denied.get("value", "no")),
                "denied_ref": _ref(denied),
                "words_tr": await _retold_words(svc, db, said),
                "status": mark.get("status"),
                "reason": mark.get("reason"),
                "answer_tr": render_value(item, answer["value"]) if answer is not None else None,
                "answer_ref": _ref(answer),
            }
        )
    return out


#: RB-63 stop of a session written before its end (``PrevisitFlow.stop``) -> the reason of a re-ask it left
#: pending. The abandonment write runs before ``session_closed`` is appended, so the engine still says
#: ``reasked``; the row says why it was never answered. ``timeout`` (the idle sweep) is its own reason.
_STOP_REASON = {"abandoned": "left", "timeout": "timeout"}


async def retold_row_entries(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    stop: str | None = None,
    previous: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The pod row's ``_onvizit.retold`` (flow 2, read by the admin panel's records): the entries of
    :func:`retold_entries` in the row's shape (``previsit-content.schema.json``); the approved staff line
    is written for each entry (``previsit.retold_lines``; history words are data only), in its
    words-unreadable form when the vault cannot give the words back now (``words`` null; the next write with
    the vault readable has the words' line: ``PrevisitFlow._write``'s basis).
    ``stop``: the session is written before its end (RB-63); a re-ask still pending is unanswered, for the
    stop's reason. ``previous``: the row's content as last written for this session. Verifier pass 4 (gate
    ruling): words it already holds are kept when the vault cannot give them back now (a transient read
    failure on a later write, the stop write above all, never takes words staff already had); the
    words-unreadable line is written only when no earlier revision had them."""
    kept = _kept_words(previous)
    out = []
    for e in await retold_entries(svc, db, loaded):
        status, reason = str(e["status"]), e["reason"]
        if stop is not None and status == "reasked":
            status, reason = "unanswered", _STOP_REASON.get(stop, stop)
        out.append(
            {
                "kind": "retold",
                "item_id": e["item_id"],
                "label": e["label_tr"],
                "gate": e["gate"],
                "denied": e["denied_tr"],
                "words": e["words_tr"] or kept.get(str(e["item_id"])),
                "status": status,
                "reason": reason,
                "answer": e["answer_tr"],
            }
        )
    return out


def _kept_words(previous: Mapping[str, Any] | None) -> dict[str, str]:
    """``{item: words}`` of the retold entries a previous revision of the row holds with their words."""
    found = ((previous or {}).get("_onvizit") or {}).get("retold") if isinstance(previous, Mapping) else None
    return {
        str(x["item_id"]): str(x["words"])
        for x in found or []
        if isinstance(x, Mapping) and x.get("item_id") and isinstance(x.get("words"), str) and x["words"]
    }


async def site_words(svc: BoothService, db: AsyncSession, loaded: Loaded) -> dict[str, str]:
    """``{site item: the patient's words}`` from the latest story or reply fact of each site item
    (its spans in the vaulted words), in the standard written form; the site's neutral label instead
    when the words hold a vulgar form. Staff only, never logged."""
    from onvizit_protocols.body_sites import load_body_sites
    from onvizit_protocols.understand import tokens

    table = load_body_sites()
    items = table.site_items()
    latest: dict[str, Mapping[str, Any]] = {}
    for e in loaded.events:
        if e.type != "facts_extracted" or e.payload.get("origin") == "implied":
            continue
        for f in e.payload.get("facts") or []:
            if isinstance(f, Mapping) and f.get("item_id") in items and f.get("spans"):
                latest[str(f["item_id"])] = f
    out: dict[str, str] = {}
    for item_id, f in latest.items():
        ref = parse_text_ref(str(f.get("source_text_ref") or ""))
        text = await svc.s.vault.get(db, ref) if ref is not None else None
        if not isinstance(text, str):
            continue
        spans = [(int(s["start"]), int(s["end"])) for s in f["spans"] if isinstance(s, Mapping)]
        if not spans:
            continue
        # The whole sentence: the sub-site words often follow in their own clause ("karnımın üstü
        # ağrıyor, kaburgaların altı").
        a, b = min(x for x, _ in spans), max(y for _, y in spans)
        a = max((m.end() for m in re.finditer(r"[.!?\n]", text[:a])), default=0)
        stop = re.search(r"[.!?\n]", text[b:])
        b = b + stop.start() if stop else len(text)
        quote = text[a:b].strip()
        if not quote:
            continue
        if table.speakable(tokens(quote)):
            out[item_id] = f"“{svc.display_text(loaded, quote)[:120]}”"
        elif isinstance(f.get("site_label"), str):
            out[item_id] = str(f["site_label"])
    return out


def _entry(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "item_id": str(item.get("item_id")),
        "label_tr": item.get("label_tr"),
        "value_tr": item.get("value_tr"),
        "status": item.get("status"),
    }


#: Answer-changing events: the latest one decides whether a list answer's entries still hold.
_ANSWER_EVENTS = frozenset({"answer_recorded", "summary_edited", "fact_decided"})
_LISTS = ("medicine_list", "allergy_list", "chronic_illness_list")


def free_text_answers(items: Mapping[str, Mapping[str, Any]], free_text: Iterable[str]) -> dict[str, str]:
    """``{item_id: shown text}`` of every answered free-text item of the summary but the complaint (the
    handoff has its own row for it), in summary order: the text the handoff's lists must carry."""
    kinds = set(free_text)
    return {
        item_id: str(row["value_tr"])
        for item_id, row in items.items()
        if item_id in kinds
        and item_id != _COMPLAINT
        and row.get("status") == "answered"
        and isinstance(row.get("value_tr"), str)
        and row["value_tr"].strip()
    }


async def list_entries_by_item(
    svc: BoothService, db: AsyncSession, loaded: Loaded
) -> dict[str, list[Mapping[str, Any]]]:
    """``{item_id: entries}`` of the list answers that still hold their entries, for the story brief."""
    return {item: entries for item, (_, entries) in (await stored_list_entries(svc, db, loaded)).items()}


async def stored_list_entries(
    svc: BoothService, db: AsyncSession, loaded: Loaded
) -> dict[str, tuple[StoredEvent, list[Mapping[str, Any]]]]:
    """Per list item (medicines, allergies, conditions), the latest answer event and the entries
    recorded with it, read back from the vault, never re-matched (P15). An answer, an end-check
    decision on a told list, a summary edit or a correction records them (sim review r10 C3); an older
    event without them, or a rejected told list, has none."""
    latest: dict[str, Any] = {}
    facts = {
        str(f.get("fact_id")): str(f.get("item_id"))
        for e in loaded.events
        if e.type == "facts_extracted"
        for f in e.payload.get("facts") or []
        if isinstance(f, Mapping)
    }
    for e in loaded.events:
        if e.type not in _ANSWER_EVENTS:
            continue
        item = e.payload.get("item_id") or facts.get(str(e.payload.get("fact_id")))
        if item in _LISTS:
            latest[str(item)] = e
    checked = {
        str(e.payload.get("fact_id"))
        for e in loaded.events
        if e.type == "fact_decided" and e.payload.get("decision") == "confirm"
    }
    out: dict[str, tuple[StoredEvent, list[Mapping[str, Any]]]] = {}
    for item in _LISTS:
        e = latest.get(item)
        if e is None or not e.payload.get("entries_ref"):
            continue
        ref = parse_text_ref(str(e.payload["entries_ref"]))
        stored = await svc.s.vault.get(db, ref) if ref is not None else None
        entries = stored.get("entries") if isinstance(stored, Mapping) else None
        if entries:
            rows = [x for x in entries if isinstance(x, Mapping)]
            confirmed = (e.type == "fact_decided" and e.payload.get("decision") == "confirm") or (
                e.type == "answer_recorded" and f"check:event:{e.seq}" in checked
            )
            if confirmed:
                # Sim review r18 M7: the patient confirmed this list (the told list, or the answer's own
                # check) at the end check: the entries the server read exactly from those words are
                # confirmed too, so the "Doktor dikkatine" line no longer says "doğrulanmadı".
                rows = [
                    {**x, "decision": "confirmed"}
                    if x.get("decision") == "unconfirmed" and x.get("match") == "exact"
                    else x
                    for x in rows
                ]
            out[item] = (e, rows)
    return out


async def list_entries(
    svc: BoothService,
    db: AsyncSession,
    loaded: Loaded,
    answered: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """The structured entries of each list answer (medicines, allergies, conditions) as recorded
    with it, for staff: name, ingredient, dose, frequency and how the patient left it ("hasta
    yazdı", "hasta düzeltti").

    ``answered``: ``{item_id: shown text}`` of every answered free-text item (``surgery_list`` and the
    list items too). Each gets a row, and every part of its text that no entry names is an entry of its
    own in the patient's words as typed (``as_told``, "hastanın sözleri (sözlükte yok)"): a name the
    lexicon does not know ("yumos" before v1.1.0, a surgery) is never left out of the handoff."""
    stored = await stored_list_entries(svc, db, loaded)
    answered = answered or {}
    order = list(dict.fromkeys([*answered, *stored]))
    out = []
    for item in order:
        e, entries = stored.get(item, (None, []))
        # Revision 14: with the lexicons, staff see each entry's ATC or ICD-10 code (never the patient).
        lex, kind = getattr(svc, "lexicons", None), list_kind(item)
        rows = list_capture.staff_lines(entries, lex, kind)
        if item in answered:
            rows += list_capture.staff_lines(list_capture.as_told_entries(answered[item], entries), lex, kind)
        if not rows:
            continue
        out.append(
            {
                "item_id": item,
                "label_tr": None,
                "lexicon_version": e.payload.get("lexicon_version") if e is not None else None,
                "entries": rows,
            }
        )
    return out


#: Decisions whose name the patient confirmed, corrected or typed: the only ones the panel shows.
_PANEL_DECISIONS = frozenset({"confirmed", "corrected", "typed", "picked"})


async def panel_entries(
    svc: BoothService, db: AsyncSession, loaded: Loaded
) -> dict[str, list[dict[str, Any]]]:
    """Per list item, the entries the patient confirmed, corrected or typed, for the patient's own
    "collected information" panel: name, dose, unit, frequency (structured; the booth words them in
    the session language) and the decision as ``status``. Never logged; display only."""
    out: dict[str, list[dict[str, Any]]] = {}
    for item, (_, entries) in (await stored_list_entries(svc, db, loaded)).items():
        rows = [
            {
                "name": list_capture.panel_name(x),
                "dose": x.get("dose"),
                "unit": x.get("unit"),
                "frequency": x.get("frequency"),
                "status": x.get("decision"),
            }
            for x in entries
            if x.get("decision") in _PANEL_DECISIONS and isinstance(x.get("name"), str) and x.get("name")
        ]
        if rows:
            out[item] = rows
    return out


async def _turns(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[tuple[int, str, str]]:
    """``(seq, text_ref, text)`` of every story turn, from the vault."""
    out = []
    for e in loaded.events:
        if e.type != "narrative_submitted":
            continue
        raw = str(e.payload.get("text_ref") or "")
        ref = parse_text_ref(raw)
        text = await svc.s.vault.get(db, ref) if ref is not None else ""
        out.append((e.seq, raw, str(text or "")))
    return out


def staff_prompts(dept: str, level: str | None) -> list[dict[str, str]]:
    """Static prompts for staff on this handoff (A14): the haemodynamic line on a RED from dahiliye or
    gastroenteroloji. Read from the department and the triage level only; never changes triage."""
    if level == "RED" and dept in _HAEMODYNAMIC_PACKS:
        return [{"code": "orthostatic", "text_tr": HAEMODYNAMIC_PROMPT_TR}]
    return []


#: Sim review r13 M8: the red flag a told dizziness or blackout on standing fills (``abd_faint``).
_ORTHOSTATIC_ITEM = "abd_faint"


def told_prompts(
    prompts: list[dict[str, str]], story_red_flags: Iterable[Mapping[str, Any]]
) -> list[dict[str, str]]:
    """Sim review r13 M8: the haemodynamic prompt names what the patient told ("kalkınca da başım dönüyor
    biraz") for staff to confirm, in the signed pattern of the onset note (:data:`ONSET_TOLD_TR`, sim
    review r12 M11), instead of "hastaya sorun". Staff only; triage unchanged."""
    quote = next(
        (
            str(r["quote_tr"])
            for r in story_red_flags
            if r.get("item_id") == _ORTHOSTATIC_ITEM and r.get("quote_tr")
        ),
        None,
    )
    if quote is None:
        return prompts
    out = []
    for p in prompts:
        text = p.get("text_tr") or ""
        if p.get("code") == "orthostatic" and text.endswith(_ONSET_NOTE_ASK):
            p = {**p, "text_tr": text[: -len(_ONSET_NOTE_ASK)] + ONSET_TOLD_TR.format(episode=quote)}
        out.append(p)
    return out


def _number(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _fmt(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def staff_notes(
    pack: Any,
    answers: Mapping[str, Any],
    rules_fired: Any,
    level: str | None,
    bleeding_names: list[str] | None = None,
    told: Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Static staff lines of pack revisions 9 and 10, from confirmed answers, the rules that fired and
    the level only (never triage): F19 the staff prompt of a fired RED rule, A13 the staff note of a
    fired YELLOW rule, B9 a home glucose reading
    below 70 or at 300 and above, B4 pack-years, S4 bleeding-risk medicines on a RED."""
    out: list[dict[str, str]] = []
    fired = set(rules_fired or ())
    # Pack revision 10 (round-8 F19): the staff prompt of a fired RED rule (the time of onset / last
    # seen well on a neuro RED), on a RED only.
    for rule in get(pack, "red_rules") or ():
        note = get(rule, "staff_note_tr")
        if note and level == "RED" and get(rule, "id") in fired:
            out.append({"code": "red_note", "text_tr": str(note)})
    for rule in get(pack, "yellow_rules") or ():
        note = get(rule, "staff_note_tr")
        if note and get(rule, "id") in fired:
            text = str(note)
            if ANSWERS_SLOT_TR in text:
                text = text.replace(ANSWERS_SLOT_TR, _matched_answers_tr(pack, rule, answers))
            out.append({"code": "rule_note", "text_tr": text})

    def value(item_id: str) -> float | None:
        a = answers.get(item_id)
        return _number(a.get("value") if isinstance(a, Mapping) else a)

    glucose = value("known_glucose")
    if glucose is not None and (glucose < _GLUCOSE_LOW or glucose >= _GLUCOSE_HIGH):
        out.append({"code": "glucose", "text_tr": GLUCOSE_PROMPT_TR.format(value=_fmt(glucose))})
    years, per_day = value("smoking_years"), value("smoking_per_day")
    if years is not None and per_day is not None:
        out.append({"code": "pack_years", "text_tr": PACK_YEARS_TR.format(value=_fmt(years * per_day / 20))})
    if level == "RED" and bleeding_names:
        names = ", ".join(dict.fromkeys(bleeding_names))
        out.append({"code": "bleeding_risk", "text_tr": f"{BLEEDING_RISK_TR}: {names}"})
    # Pack revision 18 (sign-off item 4, sim review r21 C12): the pack's signed "Doktor dikkatine" lines.
    out += [
        {"code": "staff_line", "text_tr": t} for t in staff_lines_tr(pack, answers, told, red=level == "RED")
    ]
    return out


#: Pack revision 16 (sign-off item 2, sim review r17 M8): a YELLOW staff note may name the answers that
#: made its rule fire ("Kafa içi basınç artışı bulguları: {yanitlar}"): each item's signed label, an
#: option's text after a colon, "(bilinmiyor)" for an unknown. Staff only, Turkish, never triage.
ANSWERS_SLOT_TR = "{yanitlar}"
UNKNOWN_MARK_TR = "bilinmiyor"


def _matched_answers_tr(pack: Any, rule: Any, answers: Mapping[str, Any]) -> str:
    values = {k: (a.get("value") if isinstance(a, Mapping) else a) for k, a in answers.items()}
    items = get(pack, "items") or {}
    shown: list[str] = []
    for item_id, value in matched_items(get(rule, "when"), values):
        item = items.get(item_id)
        label = str(get(item, "label_tr") or item_id) if item is not None else item_id
        if value == "unknown":
            shown.append(f"{label} ({UNKNOWN_MARK_TR})")
        elif value in ("yes", None) or isinstance(value, bool):
            shown.append(label)
        else:
            codes = value if isinstance(value, list) else [value]
            opts = {get(o, "code"): get(o, "text_tr") for o in get(item, "options") or ()} if item else {}
            shown.append(f"{label}: {', '.join(str(opts.get(c) or c) for c in codes)}")
    return ", ".join(shown)


_CONFIRMED = frozenset({"confirmed", "corrected", "typed", "picked"})


async def medicine_prompts(
    svc: BoothService,
    db: AsyncSession,
    stored: Mapping[str, tuple[Any, list[Mapping[str, Any]]]],
    told: Mapping[str, Any],
    answers: Mapping[str, Any] | None = None,
    label: Any = None,
) -> list[dict[str, str]]:
    """Medicine clarification, staff only (ONVIZIT_MED_CLARIFY): the "doğrulayınız" note of each
    medicine whose pick did not fit what the patient said, and the "Doktor dikkatine" lines of a
    confirmed or told medicine against a confirmed or told drug allergy or chronic condition
    (``medicine_clarify.staff_checks``). Pack revision 16 (sign-off item 3): also against a symptom of
    a signed symptom check answered yes (``answers``, confirmed) or told yes (``told``, "doğrulanmadı"),
    named by its signed label (``label``). Never in the patient's summary or panel, never triage."""
    checks = getattr(svc, "med_checks", None)
    lex = getattr(svc, "lexicons", None)
    if checks is None or lex is None:
        return []
    out = [
        {"code": "medicine_mismatch", "text_tr": t}
        for item in _MEDICINES
        if item in stored
        for t in list_capture.clarify_notes(stored[item][1])
    ]
    out += [
        {"code": "medicine_check", "text_tr": e["text_tr"]}
        for e in await medicine_check_entries(svc, db, stored, told, answers, label)
    ]
    return out


async def medicine_check_entries(
    svc: BoothService,
    db: AsyncSession,
    stored: Mapping[str, tuple[Any, list[Mapping[str, Any]]]],
    told: Mapping[str, Any],
    answers: Mapping[str, Any] | None = None,
    label: Any = None,
) -> list[dict[str, Any]]:
    """The "Doktor dikkatine" medicine checks of :func:`medicine_prompts` (code ``medicine_check``), each
    with its own ``rule_id`` and ``item_ids`` (``medicine_clarify.staff_check_entries``): the staff
    summary shows their text, the row's ``_onvizit.staff_lines`` carries them as they are (kit 3e.1).
    Empty without the signed checks."""
    checks = getattr(svc, "med_checks", None)
    lex = getattr(svc, "lexicons", None)
    if checks is None or lex is None:
        return []
    meds: list[mc.Named] = []
    allergies: list[mc.Named] = []
    conditions: list[mc.Named] = []
    for item, (_, entries) in stored.items():
        for x in entries:
            # Sim review r10 C3: the server's own exact reading of words the patient confirmed (an
            # end-check edit, a confirmed told list, an older booth) counts too, marked "doğrulanmadı".
            sure = x.get("decision") in _CONFIRMED
            if not sure and not (x.get("decision") == "unconfirmed" and x.get("match") == "exact"):
                continue
            name = str(x.get("name") or x.get("said") or "")
            if item in _MEDICINES and isinstance(x.get("ingredient"), str):
                meds.append(mc.Named(str(x["ingredient"]), name, sure, item))
            elif item == "allergy_list" and isinstance(x.get("ingredient") or x.get("code"), str):
                # a drug allergy: its ingredient (medicine path) or its allergen code (allergen lexicon)
                allergies.append(mc.Named(str(x.get("ingredient") or x["code"]), name, sure, item))
            elif item == "chronic_illness_list" and isinstance(x.get("code"), str):
                conditions.append(mc.Named(str(x["code"]), name, sure, item))
    for item_id, value in told.items():
        if item_id in stored or not isinstance(value, str):
            continue
        text = await svc.s.vault.resolve_refs(db, value)
        if not isinstance(text, str):
            continue
        if item_id == "chronic_illness_list":
            conditions += [
                mc.Named(str(e.code), str(e.name or e.heard), False, item_id)
                for e in parse_conditions(text, lex)
                if e.match == "exact" and e.code
            ]
            continue
        if item_id == "allergy_list":
            # the allergy reader (allergen lexicon, drug allergies through the medicine lexicon)
            allergies += [
                mc.Named(str(e.ingredient or e.code), str(e.name), False, item_id)
                for e in parse_allergies(text, lex)
                if e.match == "exact" and (e.ingredient or e.code) and e.name
            ]
        elif item_id in _MEDICINES:
            meds += [
                mc.Named(str(e.ingredient), str(e.name), False, item_id)
                for e in parse_medicines(text, lex)
                if e.match == "exact" and e.ingredient and e.name
            ]
    symptoms: list[mc.Named] = []
    wanted = {i for c in getattr(checks, "symptom_checks", ()) for i in c.items}
    for item_id in sorted(wanted):
        a = (answers or {}).get(item_id)
        given = a.get("value") if isinstance(a, Mapping) else a
        name = str(label(item_id)) if callable(label) else item_id
        if given == "yes":
            symptoms.append(mc.Named(item_id, name, True, item_id))
        elif given is None and told.get(item_id) == "yes":
            symptoms.append(mc.Named(item_id, name, False, item_id))
    return mc.staff_check_entries(meds, allergies, conditions, lex, checks, symptoms)


async def row_medicine_checks(svc: BoothService, db: AsyncSession, loaded: Loaded) -> list[dict[str, Any]]:
    """Kit 3e.1 (MED-VERIFY / MED-DIRECTOR ruling A): the medicine checks the staff summary shows for this
    session (:func:`medicine_check_entries`, read as :func:`handoff` reads them: the stored list entries,
    the told facts still pending, the answers, the pack's signed labels), for the row's
    ``_onvizit.staff_lines``. Text only, never a level."""
    state = loaded.state
    dept = department_code(state) or ""
    labels = {
        str(spec["item_id"]): str(spec.get("label_tr") or spec["item_id"])
        for spec in (catalogue(svc.s.registry, dept, []) if dept else [])
    }
    return await medicine_check_entries(
        svc,
        db,
        await stored_list_entries(svc, db, loaded),
        told_from_pending(to_plain(get(state, "pending_confirmations")) or []),
        to_plain(get(state, "answers")) or {},
        lambda item_id: labels.get(item_id) or item_id,
    )


def told_bleeding_names(text: str, lexicon: Any = None) -> list[str]:
    """S4 on a RED (sim review r8 F3): the medicines of a told (unconfirmed) medicine text that may
    raise bleeding risk: antiplatelet, anticoagulant and NSAID names of the signed lexicon, and the
    class word "ağrı kesici" (an NSAID is possible). The name as the lexicon writes it, else the words
    said. Deterministic, never logged."""
    out: list[str] = []
    for e in parse_medicines(text, lexicon):
        named = e.match == "exact" and e.drug_class in _BLEEDING_CLASSES
        class_word = e.reason == "class_only" and (
            e.drug_class in _BLEEDING_CLASSES or e.drug_class in _NSAID_POSSIBLE_CLASS_WORDS
        )
        if named or class_word:
            name = (e.name if named else None) or e.heard or e.said
            if name:
                out.append(str(name))
    return out


def _alert_affirmed(table: Any, item_id: str, turns: list[tuple[int, str]], pediatric: bool) -> bool:
    """Sim review r18 M2: does any story turn say the alert of ``item_id`` in a clause that does not deny
    it (``alert_fact_from_narrative``)? A cue said only in denied clauses ("bayılma falan da olmadı") is
    no story mention for a conflict with a "no" answer; an affirmed one always is."""
    cues = alert_cues(table, item_id)
    rows = alert_rows(table, item_id)  # pack revision 21: each row with its own conditions
    return not cues or any(
        alert_fact_from_narrative(text, item_id, cues, pediatric, rows=rows) for _, text in turns
    )


def _rejected_facts(loaded: Loaded) -> set[Any]:
    """Sim review r21 C7: the fact ids the patient rejected at the end check."""
    return {
        e.payload.get("fact_id")
        for e in loaded.events
        if e.type == "fact_decided" and e.payload.get("decision") == "reject"
    }


def _told_yes_rejected(loaded: Loaded, item_id: str) -> bool:
    """Sim review r21 C7: every story or reply "yes" told for ``item_id`` was rejected at the end check."""
    rejected = _rejected_facts(loaded)
    ids = [
        f.get("fact_id")
        for e in loaded.events
        if e.type == "facts_extracted"
        for f in e.payload.get("facts") or []
        if isinstance(f, Mapping) and f.get("item_id") == item_id and f.get("value") == "yes"
    ]
    return bool(ids) and all(i in rejected for i in ids)


def _told_list(loaded: Loaded, item_id: str, not_reply_to: str | None = None) -> bool:
    """Sim review r18 C1: was the list ``item_id`` told with a value (any extracted fact)? Sim review r21
    C7: never by a fact the patient rejected at the end check (a told "kullanabiliyorum" taken back). Sim
    review r22 minor: never by the reply to ``not_reply_to`` itself ("yok düzenli bişey kullanmıyom, dün bi
    ağrı kesici içtim o kadar": the single dose said with the "no" is no other account of it)."""
    rejected = _rejected_facts(loaded)
    return any(
        isinstance(f, Mapping)
        and f.get("item_id") == item_id
        and f.get("value")
        and f.get("fact_id") not in rejected
        for e in loaded.events
        if e.type == "facts_extracted"
        and not (
            not_reply_to and e.payload.get("origin") == "reply" and e.payload.get("reply_to") == not_reply_to
        )
        for f in e.payload.get("facts") or []
    )


def _story_yes_facts(
    loaded: Loaded, red_flags: set[str]
) -> list[tuple[int, str, str | None, list[tuple[int, int]]]]:
    """``(seq, item_id, text_ref, spans)`` of red-flag items extracted as "yes" from the story."""
    out = []
    for e in loaded.events:
        if e.type != "facts_extracted" or e.payload.get("origin", "narrative") != "narrative":
            continue
        ref = e.payload.get("text_ref")
        for f in e.payload.get("facts") or []:
            if isinstance(f, Mapping) and f.get("item_id") in red_flags and f.get("value") == "yes":
                spans = [
                    (int(x["start"]), int(x["end"]))
                    for x in f.get("spans") or []
                    if isinstance(x, Mapping)
                    and isinstance(x.get("start"), int)
                    and isinstance(x.get("end"), int)
                ]
                out.append((e.seq, str(f["item_id"]), str(ref) if isinstance(ref, str) else None, spans))
    return out


#: Sim review r8 F19: neurological red flags whose onset time matters to staff (the told words with
#: their time words go with the handoff row; no new staff prompt, that needs sign-off).
NEURO_RED_FLAGS = frozenset(
    {"sudden_one_side_weakness", "sudden_speech_difficulty", "sudden_vision_loss", "worst_headache"}
)
_SENTENCE = re.compile(r"[^.!?;\n]+")
#: Folded time words ("bu sabah", "15 dakika", "dün akşam", "saat 8"): a sentence holding one is kept.
_TIME_WORD = re.compile(
    r"^(?:sabah\w*|aksam\w*|ogle\w*|gece\w*|dun\w*|bugun\w*|saat\w*|dakika\w*|dk|saniye\w*|sn"
    r"|gun\w*|hafta\w*|demin|uyan\w*|kalkinca)$"
)
_SAID_MAX = 300


def told_span_text(
    text: str, spans: Iterable[tuple[int, int]] = (), alert: Any = None, item_id: str | None = None
) -> str | None:
    """The patient's own sentences of a story turn behind a neurological red flag, for staff (r8 F19):
    the sentences holding the fact's spans (or, for an alert in the words, the sentences the alert
    matches) and every sentence with a time word ("bu sabah", "15 dakika sürdü"). The caller applies
    the standard written form (``display_text``). Never model text; None when nothing is found. Staff
    only, never logged."""
    spans = list(spans)
    kept: list[str] = []
    for m in _SENTENCE.finditer(text):
        sentence = m.group().strip()
        if not sentence:
            continue
        words = re.findall(r"[^\W\d_]+", fold(sentence))
        own = any(a < m.end() and m.start() < b for a, b in spans) or (
            alert is not None and item_id is not None and item_id in match_alerts(alert, sentence)
        )
        timed = any(_TIME_WORD.match(w) for w in words)
        if own or timed:
            kept.append(sentence)
    if not kept:
        return None
    return ". ".join(kept)[:_SAID_MAX]


#: Sim review r24 F4: the signed label of the RED core's closing question (pack revision 20, item 6),
#: by item id; the row's own ``label_tr`` is used when present.
CLOSING_ITEM = "red_core_anything_else"


def _span_sentences(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """The sentences of ``text`` that hold a fact's spans (the whole reply without spans), capped."""
    spans = list(spans)
    if not spans:
        return text.strip()[:_SAID_MAX]
    kept = [
        m.group().strip()
        for m in _SENTENCE.finditer(text)
        if m.group().strip() and any(a < m.end() and m.start() < b for a, b in spans)
    ]
    return ". ".join(kept)[:_SAID_MAX] if kept else text.strip()[:_SAID_MAX]


async def told_core_lines(
    svc: BoothService, db: AsyncSession, loaded: Loaded, label: Any
) -> list[dict[str, Any]]:
    """Sim review r24 F4 (P1 fever, P2 headache, P3 breathlessness, all said inside the RED core): every
    fact a RED-core reply told and the patient has not confirmed (still pending), with the patient's own
    words, one line per reply sentence: "Hasta anlattı (doğrulanmadı): Baş ağrısı; Ağrının yeri: “…”".
    Staff only, Turkish; no clinical rule reads it and nothing is added to triage or the staff lines
    (P2). Empty outside a RED core."""
    started = next((e.seq for e in loaded.events if e.type == "red_core_started"), None)
    if started is None:
        return []
    pending = {
        str(f.get("fact_id")): f
        for f in to_plain(get(loaded.state, "pending_confirmations")) or []
        if isinstance(f, Mapping) and not f.get("conflict") and f.get("origin") != "answer_check"
    }
    grouped: dict[str, dict[str, Any]] = {}
    for e in loaded.events:
        if e.type != "facts_extracted" or e.seq <= started:
            continue
        ref = parse_text_ref(str(e.payload.get("text_ref") or ""))
        text = await svc.s.vault.get(db, ref) if ref is not None else None
        if not isinstance(text, str) or not text.strip():
            continue
        for f in e.payload.get("facts") or []:
            if not isinstance(f, Mapping) or str(f.get("fact_id")) not in pending:
                continue
            spans = [
                (int(x["start"]), int(x["end"]))
                for x in f.get("spans") or []
                if isinstance(x, Mapping)
                and isinstance(x.get("start"), int)
                and isinstance(x.get("end"), int)
            ]
            said = svc.display_text(loaded, _span_sentences(text, spans))
            if not said:
                continue
            row = grouped.setdefault(said, {"item_ids": [], "labels": [], "said_tr": said, "core": True})
            item_id = str(f.get("item_id"))
            if item_id not in row["item_ids"]:
                row["item_ids"].append(item_id)
                row["labels"].append(str(label(item_id)))
    told = TOLD_UNCONFIRMED_TEXT["tr"]
    return [
        {
            "item_ids": r["item_ids"],
            "said_tr": r["said_tr"],
            "core": True,
            "text_tr": f"{told}: {'; '.join(r['labels'])}: “{r['said_tr']}”",
        }
        for r in grouped.values()
    ]


def _trigger_module_items(
    svc: BoothService, dept: str, found: Mapping[str, Any], shown: Mapping[str, Any]
) -> list[str]:
    """Sim review r21 C12: the items staff see beside a RED trigger (data only, signed labels and the
    recorded values): every other answered or told item of the trigger items' modules and of the modules
    a trigger over those items opens ("Başa darbeden sonra kusma: Evet" beside "Düşme ya da çarpmada
    başa darbe"), red flags first, then pack order. Never triage."""
    pack_fn = getattr(svc.s.registry, "pack", None)
    try:
        pack = pack_fn(dept) if callable(pack_fn) and dept else None
        pack_items = pack.items if pack is not None else {}
    except (AttributeError, KeyError, TypeError, ValueError):
        return []
    ids = [str(i) for i in found.get("item_ids") or []]
    modules = {pack_items[i].module for i in ids if i in pack_items and pack_items[i].module}
    for t in getattr(pack, "triggers", ()) or ():
        if any(i in ids for i in _predicate_ids(t.when)):
            modules |= set(t.activate_modules)
    if not modules:
        return []
    out = [
        i
        for i, item in pack_items.items()
        if item.module in modules and i not in ids and i in shown and item.derived_from is None
    ]
    return sorted(out, key=lambda i: (not pack_items[i].red_flag, list(pack_items).index(i)))


def _rule_alerts(loaded: Loaded, trigger_rule: Any, triage: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Sim review r22 C2: the rule-level story pre-alerts (``story_red_flag_alerted`` with a ``rule_id``)
    whose rule is neither the RED trigger nor fired on confirmed answers: ``rule_id`` and the signed text."""
    fired = set(triage.get("rules_fired") or ())
    out: list[dict[str, Any]] = []
    for e in loaded.events:
        rule = e.payload.get("rule_id") if e.type == "story_red_flag_alerted" else None
        if rule and rule != trigger_rule and rule not in fired and e.payload.get("text_tr"):
            if all(a["rule_id"] != rule for a in out):
                out.append({"rule_id": rule, "text_tr": str(e.payload["text_tr"])})
    return out


def _predicate_ids(p: Any) -> set[str]:
    out: set[str] = set()
    if p is None:
        return out
    if getattr(p, "item", None) is not None:
        out.add(p.item)
    for sub in (getattr(p, "all_", None) or []) + (getattr(p, "any_", None) or []):
        out |= _predicate_ids(sub)
    return out | _predicate_ids(getattr(p, "not_", None))


async def handoff(
    svc: BoothService, db: AsyncSession, loaded: Loaded, summary: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Staff handoff: trigger, complaint, medicines, age and sex, every told (unverified) fact, the
    red-flag mention that closed the story, alert-said/answer-denied conflicts, the patient's
    stated fears ("Hastanın endişesi") and static staff prompts (A14)."""
    summary = summary if summary is not None else await staff_summary(svc, db, loaded)
    items = {str(i.get("item_id")): i for s in summary.get("sections") or [] for i in s.get("items") or []}
    shown = {k: v for k, v in items.items() if v.get("status") != "not_asked"}
    state = loaded.state
    dept = department_code(state) or ""
    labels: dict[str, str] = {}
    red_flags: set[str] = set()
    free_text: set[str] = set(_LISTS) | {"surgery_list"}
    for spec in catalogue(svc.s.registry, dept, []) if dept else []:
        labels[str(spec["item_id"])] = str(spec.get("label_tr") or spec["item_id"])
        if spec.get("red_flag"):
            red_flags.add(str(spec["item_id"]))
        if spec.get("kind") == "free_text":
            free_text.add(str(spec["item_id"]))

    def label(item_id: str) -> str:
        return str((items.get(item_id) or {}).get("label_tr") or labels.get(item_id) or item_id)

    trigger = None
    fn = getattr(svc.s.engine, "red_trigger", None)
    found = to_plain(fn(state)) if callable(fn) else None
    if found:
        trigger = {
            "rule_id": found.get("rule_id"),
            "items": [
                _entry(items[i]) if i in items else {"item_id": i, "label_tr": label(i), "value_tr": None}
                for i in found.get("item_ids") or []
            ],
            "module_items": [_entry(shown[i]) for i in _trigger_module_items(svc, dept, found, shown)],
            # Sim review r22 C2: a RED rule the told facts would fire, pre-alerted in the story
            # (``story_red_flag_alerted`` with a ``rule_id``, its signed "Doğrulanmamış kırmızı bayrak
            # (hikâyeden): …" text), stays beside the trigger while that rule has not fired on confirmed
            # answers ("Kan sulandırıcı …; Düşme …" beside a RED on the vomiting). Data only.
            "story_alerts": _rule_alerts(loaded, found.get("rule_id"), to_plain(get(state, "triage")) or {}),
        }

    # Red-flag mentions in the story: alerts in the words, "yes" extracted for a red-flag item.
    entry = svc.s.decision.get(dept) if dept else None
    alerted: list[tuple[int, str]] = []
    turn_rows = await _turns(svc, db, loaded)
    turns = [(seq, text) for seq, _, text in turn_rows]
    if entry is not None:
        for seq, text in turns:
            alerted += [(seq, i) for i in match_alerts(entry[0], text)]
    # A fear stated in the story, left out of the complaint (sim review r3 m4): staff only.
    concerns = [svc.display_text(loaded, c) for _, text in turns for c in concerns_from_narrative(text)]
    yes_facts = _story_yes_facts(loaded, red_flags)
    said_yes = [(seq, i) for seq, i, _, _ in yes_facts]
    closed = next(
        (
            e.seq
            for e in loaded.events
            if e.type == "narrative_finished" and e.payload.get("reason") == "red_flag"
        ),
        None,
    )
    closing: list[str] = []
    if closed is not None:
        last_turn = max(
            (e.seq for e in loaded.events if e.type == "narrative_submitted" and e.seq < closed), default=None
        )
        closing = [i for seq, i in alerted if seq == last_turn]
        closing += [i for seq, i in said_yes if seq < closed and i not in closing]
    answers = to_plain(get(state, "answers")) or {}
    conflicts = []
    said = {i: "alert" for _, i in alerted}
    for _, i in said_yes:
        said.setdefault(i, "story_yes")
    pediatric = bool(re.search(r"pediatri|cocuk", fold(dept)))
    for item_id, how in said.items():
        denied_only = how == "alert" and item_id not in {i for _, i in said_yes}
        if denied_only and entry is not None and not _alert_affirmed(entry[0], item_id, turns, pediatric):
            continue  # sim review r18 M2: the story denied it ("bayılma falan da olmadı"), as the answer does
        if how == "story_yes" and _told_yes_rejected(loaded, item_id):
            continue  # sim review r21 C7: the patient took the told "yes" back at the end check
        if (answers.get(item_id) or {}).get("value") == "no":
            conflicts.append(
                {
                    "item_id": item_id,
                    "label_tr": label(item_id),
                    "said": how,
                    "answer_tr": (items.get(item_id) or {}).get("value_tr") or "Hayır",
                    "text_tr": CONFLICT_TEXT_TR,
                }
            )
    if (answers.get("current_medicines") or {}).get("value") == "no" and _told_list(
        loaded, "medicine_list", not_reply_to="current_medicines"
    ):
        # Sim review r18 C1: medicines told ("kalp için kumadin içiyorum") beside a "no" to regular use.
        conflicts.append(
            {
                "item_id": "current_medicines",
                "label_tr": label("current_medicines"),
                "said": "story_list",
                "answer_tr": (items.get("current_medicines") or {}).get("value_tr") or "Hayır",
                "text_tr": CONFLICT_TEXT_TR,
            }
        )
    triage = to_plain(get(state, "triage")) or {}
    level = triage.get("level") or (summary.get("triage") or {}).get("level")
    stored = await stored_list_entries(svc, db, loaded)
    bleeding = [
        str(x.get("name") or x.get("said"))
        for item, (_, entries) in stored.items()
        if item in _MEDICINES
        for x in entries
        if x.get("drug_class") in _BLEEDING_CLASSES and (x.get("name") or x.get("said"))
    ]
    told = told_from_pending(to_plain(get(state, "pending_confirmations")) or [])
    if level == "RED":
        # Sim review r8 F3: on a RED there is no end check, so the medicines told in the story stay
        # unconfirmed; their bleeding-risk names count too (the line says "doğrulanmadı").
        for item_id, value in told.items():
            if item_id in stored or not isinstance(value, str):
                continue
            if item_id in _MEDICINES or is_medicine_item(item_id, [labels.get(item_id, "")]):
                text = await svc.s.vault.resolve_refs(db, value)
                if isinstance(text, str):
                    bleeding += told_bleeding_names(text, getattr(svc, "lexicons", None))
    pack_fn = getattr(svc.s.registry, "pack", None)
    pack = pack_fn(dept) if dept and callable(pack_fn) else None
    rules_fired = triage.get("rules_fired") or (summary.get("triage") or {}).get("rules_fired") or ()
    # Pack revision 22 (sign-off item SC6): in a RED session a ``told_in_red`` line may read the told,
    # unconfirmed values (never one in conflict, a "no" or an "unknown").
    told_values = told_for_lines(to_plain(get(state, "pending_confirmations")) or [])
    notes = staff_notes(pack, answers, rules_fired, level, bleeding, told_values) if pack is not None else []
    notes += await medicine_prompts(svc, db, stored, told, answers, label)
    # Owner (site retest 2026-12-22): a red flag the story told and the patient then denied, both sides.
    if pack is not None:
        entries = previsit_lines.told_denied(pack, to_plain(get(state, "told_denied_marks")) or [])
        # First of the staff's prompts (owner decision 148: shown at the top, next to the severity).
        notes[:0] = [
            {"code": "told_denied", "text_tr": previsit_lines.told_denied_line(e["label"])} for e in entries
        ]
        # C-FLOW v1.0.1 (onvizit_protocols.handover): a proxy visit's «Dikkat» lines, beside the existing
        # notes and right after the told-then-denied prompts (the same lines as the pod's row).
        proxy_lines = [
            # C-FLOW v1.0.1 (harm_view): the words a signed harm-words table read, verbatim, first.
            *await harm_view.said_lines(svc, db, state),
            *handover.unasked_lines(pack, (to_plain(get(state, "handover")) or {}).get("unasked") or []),
            *handover.unknown_lines(pack, answers, get(state, "informant")),
        ]
        notes[len(entries) : len(entries)] = [
            {"code": "attention", "rule_id": x["rule_id"], "text_tr": x["text_tr"]} for x in proxy_lines
        ]
    if any(
        e.type == "finish_early_requested" and (e.payload or {}).get("reason") == declined.REASON
        for e in loaded.events
    ):
        # Pack revision 33 (signed, owner decision 160; on-site sim item 6): the gentle path was taken.
        notes.append({"code": "staff_line", "text_tr": declined.STAFF_LINE_TR})

    def missing(item_id: str) -> dict[str, Any] | None:
        # S3: on a RED, age and sex the booth did not ask are named for staff to ask.
        if item_id in shown:
            return _entry(shown[item_id])
        if level != "RED":
            return None
        return {
            "item_id": item_id,
            "label_tr": label(item_id),
            "value_tr": NOT_ASKED_TR,
            "status": "not_asked",
        }

    # Sim review r8 F2/F19: every red flag the story told as "yes" (not only the one that closed the
    # story), each its own row; a neurological one carries the patient's sentences with their time
    # words ("bu sabah … 15 dakika sürdü"). A red flag answered "no" is a conflict instead.
    by_ref = {ref: text for _, ref, text in turn_rows}
    table = entry[0] if entry is not None else None

    def said_for(item_id: str) -> str | None:
        if item_id not in NEURO_RED_FLAGS:
            return None
        for _, i, ref, spans in yes_facts:
            if i == item_id and ref in by_ref and (said := told_span_text(by_ref[ref], spans)):
                return said
        for seq, i in alerted:
            text = next((t for s_, t in turns if s_ == seq), "")
            if i == item_id and (said := told_span_text(text, (), table, item_id)):
                return said
        return None

    def detail_for(item_id: str) -> Any:
        # Sim review r10 M4: the patient's own clause, the episode and the side, from the span the
        # story reader recorded for the fact, else the clauses a decision-table alert matches.
        for _, i, ref, spans in yes_facts:
            if i == item_id and ref in by_ref and spans:
                d = red_detail(by_ref[ref], spans)
                if d.quote is not None:
                    return d
        if table is not None:
            for seq, i in alerted:
                if i != item_id:
                    continue
                text = next((t for s_, t in turns if s_ == seq), "")
                d = red_detail(text, (), lambda c: item_id in match_alerts(table, c))
                if d.quote is not None:
                    return d
        return None

    def alert_row(item_id: str) -> dict[str, Any]:
        row: dict[str, Any] = {"item_id": item_id, "label_tr": label(item_id)}
        said = said_for(item_id)
        if said is not None:
            row["said_tr"] = svc.display_text(loaded, said)
        d = detail_for(item_id)
        if d is not None:
            row["quote_tr"] = svc.display_text(loaded, d.quote)
            if d.episode is not None:
                row["episode_tr"] = svc.display_text(loaded, d.episode)
            if d.side is not None:
                row["side_tr"] = svc.display_text(loaded, d.side)
        if item_id in STROKE_RED_FLAGS:
            row["priority"] = "high"
        return row

    # The RED core (owner instruction 2026-12-12): the core answers collected while staff were on the way.
    core = to_plain(get(state, "red_core"))
    core_rows: list[dict[str, Any]] = []
    for slot in (core or {}).get("slots") or []:
        done = next((i for i in slot if i in shown), None)
        todo = next((i for i in slot if i in items), None)
        if done is not None:
            core_rows.append(_entry(shown[done]))
        elif todo is not None:
            core_rows.append(
                {"item_id": todo, "label_tr": label(todo), "value_tr": NOT_ASKED_TR, "status": "not_asked"}
            )
    # Pack revision 20 (sign-off item 6): what the patient (or the relative) added to the open closing
    # question, word for word, under its signed label; no row while it is not answered.
    closing_item = (core or {}).get("closing_item")
    if isinstance(closing_item, str) and (shown.get(closing_item) or {}).get("status") == "answered":
        core_rows.append(_entry(shown[closing_item]))
    core_status = None
    if core is not None:
        core_status = "asking" if core.get("item_id") else (core.get("closed_reason") or "done")

    # Pack revision 11 ("shorten the core"): the examination-page items the doctor or nurse fills at the
    # visit, named for staff; a module item only when its module was open in this session.
    doctor_rows: list[dict[str, Any]] = []
    if pack is not None and hasattr(pack, "triggers") and isinstance(getattr(pack, "items", None), dict):
        open_modules, _ = active_modules(
            pack, {k: v.get("value") if isinstance(v, dict) else v for k, v in answers.items()}
        )
        for item_id, item in pack.items.items():
            if not item.doctor_completes or (item.module is not None and item.module not in open_modules):
                continue
            if item_id in shown:
                doctor_rows.append(_entry(shown[item_id]))
            else:
                doctor_rows.append(
                    {
                        "item_id": item_id,
                        "label_tr": label(item_id),
                        "value_tr": DOCTOR_COMPLETES_TR,
                        "status": "doctor_completes",
                    }
                )

    # Sim review r10 M3: a possible stroke the words alerted on (speech is never a told fact) is a story
    # red flag too, so staff see it at once, before the patient confirms it.
    told_flags = [i for _, i in said_yes] + [i for _, i in alerted if i in STROKE_RED_FLAGS]
    # Sim review r21 C2: the inputs of a RED rule the told facts would fire (``story_red_flag_alerted`` with
    # a ``rule_id``: "kan sulandırıcı" + "başa darbe"), each its own row, as a told red flag's.
    told_flags += [
        str(i)
        for e in loaded.events
        if e.type == "story_red_flag_alerted" and e.payload.get("rule_id")
        for i in e.payload.get("item_ids") or []
        if isinstance(i, str)
    ]
    story_red_flags = [
        alert_row(i) for i in dict.fromkeys(told_flags) if (answers.get(i) or {}).get("value") != "no"
    ]
    rows = story_red_flags + [alert_row(i) for i in dict.fromkeys(closing)]

    out = {
        "level": level,
        "trigger": trigger,
        "complaint": _entry(shown[_COMPLAINT]) if _COMPLAINT in shown else None,
        "medicines": [_entry(shown[i]) for i in _MEDICINES if i in shown],
        "age": missing(_AGE),
        "sex": missing(_SEX),
        "told": [_entry(i) for i in items.values() if i.get("status") == "told_unconfirmed"],
        "narrative_alert": [alert_row(i) for i in dict.fromkeys(closing)],
        "story_red_flags": story_red_flags,
        "priority": "high" if any(r.get("priority") == "high" for r in rows) else None,
        "conflicts": conflicts,
        "concerns": [{"label_tr": CONCERN_LABEL_TR, "text_tr": c} for c in dict.fromkeys(concerns)],
        "lists": [
            {**x, "label_tr": label(x["item_id"])}
            for x in await list_entries(svc, db, loaded, free_text_answers(items, free_text))
        ],
        # Owner decision 148: a told red flag the patient denied is the first prompt staff read.
        "prompts": [n for n in notes if n.get("code") in ("told_denied", "attention")]
        + told_prompts(staff_prompts(dept, level), story_red_flags)
        + [n for n in notes if n.get("code") not in ("told_denied", "attention")],
        "core": core_rows,
        "core_status": core_status,
        # Sim review r24 F4: what the RED-core replies told beside their answers, in the patient's words.
        "told_lines": await told_core_lines(svc, db, loaded, label) if level == "RED" else [],
        "doctor_completes": doctor_rows,
    }
    onset = onset_for(summary, trigger, level)
    if onset is not None:
        out["onset"] = onset
    return out


#: Pack revision 15 (sign-off item 19, sim review r15 m3): staff wording only. On a RED, the onset the
#: patient gave belongs to the complaint they came with, not to the red flag ("Birkaç gün önce (baş
#: dönmesi için)" beside a weakness that started this morning).
ONSET_FOR_TR = "({complaint} için)"


def onset_for(
    summary: Mapping[str, Any], trigger: Mapping[str, Any] | None, level: Any
) -> dict[str, Any] | None:
    """The onset row with the complaint it was given for, on a RED whose trigger is not that complaint:
    the first confirmed "yes" of the summary's complaint section that is not a red flag of the trigger.
    None otherwise. Staff only, never triage."""
    if level != "RED" or not trigger:
        return None
    rows = {str(i.get("item_id")): i for s in summary.get("sections") or [] for i in s.get("items") or []}
    onset = rows.get("onset")
    if not onset or onset.get("status") in ("not_asked", "unknown"):
        return None
    fired = {str(i.get("item_id")) for i in trigger.get("items") or [] if isinstance(i, Mapping)}
    complaint = next(
        (
            i
            for s in summary.get("sections") or []
            if s.get("section_id") == "complaint"
            for i in s.get("items") or []
            if i.get("value_tr") == "Evet"
            and i.get("status") == "answered"
            and str(i.get("item_id")) not in fired
            and i.get("label_tr")
        ),
        None,
    )
    if complaint is None:
        return None
    label = str(complaint["label_tr"])
    label = label[:1].lower() + label[1:] if label[:1] != "İ" else "i" + label[1:]
    return {**_entry(onset), "context_tr": ONSET_FOR_TR.format(complaint=label)}


#: Sim review r12 M11: the signed onset staff note ("Belirtilerin başlama saati / son normal görülme:
#: hastaya sorun") and its ending; with an episode the patient told, the ending gives way to that
#: episode for staff to confirm (:data:`ONSET_TOLD_TR`). Staff only, never triage.
_ONSET_NOTE_PREFIX = "Belirtilerin başlama saati"
_ONSET_NOTE_ASK = ": hastaya sorun"
ONSET_TOLD_TR = " — Hasta: {episode} (teyit edin)"


def staff_red_text(handoff: Mapping[str, Any], proxy: bool = False) -> str | None:
    """The staff RED text (sim review r10 m9), never the patient's script: the fired rule's items with
    their values ("Tek tarafta ani güçsüzlük veya uyuşma: Evet"), the patient's own clause behind it
    ("Hastanın kendi sözleri: …") and the rule's staff note. Sim review r12 M11: every story red flag
    (weakness and slurred speech) with its own clause and episode in the patient's words ("bu sabah · 15
    dakika · geçti": when and whether it passed), and, with a neurological episode told, the onset note
    names it for staff to confirm instead of "hastaya sorun". Turkish, staff only; None without a
    trigger (the caller keeps the script). Sim review r23 m9: in a session a relative wrote for the
    patient (``proxy``) the clause is theirs: the signed "Yakınının sözleri" (pack revision 18, item 7),
    never "Hastanın kendi sözleri"."""
    quote_label = RELATIVE_NOTE_LABEL_TR if proxy else QUOTE_LABEL_TR
    trigger = handoff.get("trigger") or {}
    items = [i for i in trigger.get("items") or [] if isinstance(i, Mapping)]
    if not items:
        return None
    parts = [
        "; ".join(f"{i.get('label_tr') or i.get('item_id')}: {i.get('value_tr') or 'Evet'}" for i in items)
    ]
    # Sim review r24 F4 (P3: "konusurken nefesim yetmiyo. uzun konusamıyorum" only mid-paragraph in the
    # story text): the RED core's closing reply, word for word under its signed label, right after the
    # rule's own items; then what the core replies told beside their answers, marked unconfirmed.
    for row in handoff.get("core") or []:
        if (
            isinstance(row, Mapping)
            and row.get("item_id") == CLOSING_ITEM
            and row.get("status") == "answered"
        ):
            said = str(row.get("value_tr") or "").strip()
            # Sim review r25 M5: a bare "yok" / "hayır" adds nothing for the staff on the way.
            if said and yes_no_reply(said) != "no":
                parts.append(f"{row.get('label_tr') or CLOSING_ITEM}: “{said}”")
    parts += [
        str(x["text_tr"])
        for x in handoff.get("told_lines") or []
        if isinstance(x, Mapping) and x.get("core") and x.get("text_tr")
    ]
    ids = [i.get("item_id") for i in items]
    rows: dict[str, Mapping[str, Any]] = {}
    for r in [*(handoff.get("story_red_flags") or []), *(handoff.get("narrative_alert") or [])]:
        if isinstance(r, Mapping) and r.get("quote_tr") and str(r.get("item_id")) not in rows:
            rows[str(r.get("item_id"))] = r
    # The trigger's own row first (its label leads the text already), then every other story red flag.
    ordered = sorted(rows.values(), key=lambda r: r.get("item_id") not in ids)
    for n, row in enumerate(ordered):
        said = f"{quote_label}: “{row['quote_tr']}”"
        if row.get("episode_tr"):
            said += f" ({row['episode_tr']})"
        if n > 0 or row.get("item_id") not in ids:
            said = f"{row.get('label_tr') or row.get('item_id')} — {said}"
        parts.append(said)
    # Sim review r22 C2: a rule-level story pre-alert not (yet) confirmed, beside the trigger.
    parts += [str(a["text_tr"]) for a in trigger.get("story_alerts") or [] if isinstance(a, Mapping)]
    episode = next(
        (
            str(r["episode_tr"])
            for r in ordered
            if r.get("item_id") in NEURO_RED_FLAGS and r.get("episode_tr")
        ),
        None,
    )
    for p in handoff.get("prompts") or []:
        if not (isinstance(p, Mapping) and p.get("code") == "red_note" and p.get("text_tr")):
            continue
        note = str(p["text_tr"])
        if episode and note.startswith(_ONSET_NOTE_PREFIX) and note.endswith(_ONSET_NOTE_ASK):
            note = note[: -len(_ONSET_NOTE_ASK)] + ONSET_TOLD_TR.format(episode=episode)
        parts.append(note)
    return ". ".join(p.rstrip(". ") for p in dict.fromkeys(parts))


#: Label words that name no condition on their own (as ``summary.condition_list_shown``).
_CONDITION_GLUE = frozenset({"yuksek", "hastaligi", "hastalik", "seker"})
_SENTENCE_GAP = re.compile(r"(?<=[.!?])(\s+)")


def condition_once(story: str, summary: Mapping[str, Any]) -> str:
    """Sim review r23 m9 ("… şunları belirtiyor: Yüksek tansiyon. Yüksek tansiyon olduğunu belirtiyor"):
    a known condition answered "yes" that the answered condition list already names is said by the
    list; a "… olduğunu belirtiyor" sentence that says nothing else is left out of the staff story (the
    engine cannot: the list's words are vaulted when it writes the story). The rows and every other
    sentence stay. Turkish, staff only."""
    rows = {
        str(i.get("item_id")): i
        for sec in summary.get("sections") or []
        for i in sec.get("items") or []
        if isinstance(i, Mapping)
    }
    listed = rows.get("chronic_illness_list") or {}
    if listed.get("status") != "answered" or not isinstance(listed.get("value_tr"), str):
        return story
    said = fold(str(listed["value_tr"]))
    named: set[str] = set()
    for item_id in CONDITION_ITEMS:
        row = rows.get(item_id) or {}
        label = row.get("label_tr")
        if row.get("status") != "answered" or row.get("value_tr") != "Evet" or not label:
            continue
        words = [
            w for w in re.findall(r"[^\W\d_]+", fold(str(label))) if w not in _CONDITION_GLUE and len(w) >= 4
        ]
        if any(w[:5] in said for w in words):
            named.add(fold(str(label)))
    if not named:
        return story
    templates = [STORY_TEMPLATES["staff"]["tr"][k].split("{value}") for k in ("yes_also", "yes")]
    parts = _SENTENCE_GAP.split(story)
    for n in range(0, len(parts), 2):
        for head, tail in templates:
            sentence = parts[n]
            if not (sentence.startswith(head) and sentence.endswith(tail)) or len(sentence) <= len(
                head + tail
            ):
                continue
            said_yes = re.split(r", | ve ", sentence[len(head) : len(sentence) - len(tail)])
            # Only a sentence that says nothing but listed conditions goes. One that joins a listed
            # condition with anything else stays whole (sim review r18 m11 reads it as one sentence).
            if all(fold(w) in named for w in said_yes):
                parts[n] = ""
                if n + 1 < len(parts):
                    parts[n + 1] = ""
            break
    return "".join(parts).rstrip()


def _minutes(eta_s: int) -> int:
    return max(1, -(-int(eta_s) // 60))


def ai_notice(state: str | None, eta_s: int | None, story_cap_s: int | None) -> dict[str, Any] | None:
    """Sim review r23 C5: the staff notice for the AI as a session sees it now (pure): unreachable, or
    warming with an estimate beyond the signed story time limit (the model cannot read the story before
    it closes). None otherwise, and without a story limit to compare with."""
    if state == "unavailable":
        return {"code": "ai_unavailable", "eta_s": None, "text_tr": AI_UNAVAILABLE_NOTICE_TR}
    if state == "warming" and eta_s is not None and story_cap_s is not None and eta_s > story_cap_s:
        return {
            "code": "eta_over_story_cap",
            "eta_s": eta_s,
            "story_cap_s": story_cap_s,
            "text_tr": AI_ETA_NOTICE_TR.format(minutes=_minutes(eta_s)),
        }
    return None


def ai_record(events: Iterable[StoredEvent]) -> dict[str, Any] | None:
    """Sim review r23 C5: the AI in one session, from its log alone (pure): how many story turns the
    model read (at once or late), whether it read any reply, and the state recorded with the last
    story turn. ``intake`` is ``rules_only`` when the model read nothing; its staff line says why.
    None before any story turn."""
    turns: list[str] = []
    state: str | None = None
    eta_s: int | None = None
    read: set[str] = set()
    replies = 0
    for e in events:
        p = e.payload or {}
        if e.type == "narrative_submitted":
            turns.append(str(p.get("text_ref")))
            if "ai_state" in p:
                state, eta_s = p.get("ai_state"), p.get("ai_eta_s")
        elif e.type == "facts_extracted" and p.get("run_id") is not None and p.get("skipped") is None:
            origin = p.get("origin", "narrative")
            if origin in ("narrative", "late"):
                read.add(str(p.get("text_ref")))
            elif origin == "reply":
                replies += 1
    if not turns:
        return None
    by_ai = len(read & set(turns))
    intake = "ai" if by_ai or replies else "rules_only"
    notice = None
    if intake == "rules_only":
        why = AI_WHY_TR.get(str(state))
        if why is not None and state == "warming":
            why = why.format(minutes=_minutes(eta_s)) if isinstance(eta_s, int) else "ısınıyordu"
        notice = f"{AI_RULES_ONLY_TR} ({why})" if why else AI_RULES_ONLY_TR
    return {
        "intake": intake,
        "state": state,
        "eta_s": eta_s,
        "story_turns": len(turns),
        "story_turns_read_by_ai": by_ai,
        "notice_tr": notice,
    }


def premise_notes(loaded: Loaded) -> dict[str, str]:
    """Sim review r10 M2: per item asked again after the patient denied its premise (``answer_recorded``
    ``not_understood`` with ``premise_denied``, recorded by the API, P15), the denied premise as the
    note words it ("bel ağrısı"). Only while a later answer to that item stands."""
    out: dict[str, str] = {}
    for e in loaded.events:
        if e.type != "answer_recorded":
            continue
        item = str(e.payload.get("item_id") or "")
        part = e.payload.get("premise_denied")
        if e.payload.get("value") == "not_understood" and isinstance(part, str) and part in _PREMISE_WHAT_TR:
            out[item] = _PREMISE_WHAT_TR[part]
    return out


def apply_premise_notes(summary: dict[str, Any], notes: Mapping[str, str]) -> dict[str, Any]:
    """Label each answered item of ``notes`` with :data:`PREMISE_NOTE_TR` (Turkish summaries only; the
    caller checks the flag and the language). Display only; the coded answer is unchanged."""
    if not notes:
        return summary
    for section in summary.get("sections") or []:
        for item in section.get("items") or []:
            what = notes.get(str(item.get("item_id")))
            if what and item.get("status") == "answered" and isinstance(item.get("value_tr"), str):
                item["value_tr"] = f"{item['value_tr']} {PREMISE_NOTE_TR.format(what=what)}"
    return summary
