"""Medicine, allergy and condition capture for the list items (``medicine_list``, ``allergy_list``,
``chronic_illness_list``): the parsed entries on the interpret response, and the patient-confirmed
entries kept with the answer for staff.

The signed item is unchanged: the confirmed answer is still its free text (the value the patient
confirmed, vaulted as before). The structured entries ride along: names in the vault
(``entries_ref``), the lexicon version and each entry's match result and decision in the event
itself (P15: a replay reads them back, never re-matches against a newer lexicon). They never reach
triage (P2) and never the signed document. Nothing here logs; metrics carry counts and reasons only.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols import medicines as med
from onvizit_protocols.icd10 import normalise_code, valid_code
from onvizit_protocols.medicines import (
    CATEGORY_TR,
    UNITS,
    Entry,
    LexiconError,
    Lexicons,
    allergen_display,
    apply_stt,
    entry_line_tr,
    frequency_tr,
    list_kind,
    load_lexicons,
    low_words,
    numbers_unsure,
    parse_list,
)

from onvizit_api.metrics import LIST_ENTRIES, LIST_ENTRY_DECISIONS, LIST_REPLIES, STT_UNSURE

__all__ = [
    "DECISION_TR",
    "panel_name",
    "MAX_ENTRIES",
    "checks_for",
    "clarify_notes",
    "clarify_step",
    "mark_clarify",
    "mark_uncertain",
    "confirmed_entries",
    "event_meta",
    "interpret_entries",
    "lexicons_for",
    "list_reply",
    "model_reply",
    "model_words",
    "staff_lines",
    "unconfirmed_entries",
    "unsure_numbers",
    "as_told_entries",
]

logger = logging.getLogger("onvizit.lists")
MAX_ENTRIES = 30
#: Static staff labels (Turkish, staff only, not patient-facing): how each entry came to be.
DECISION_TR = {
    "confirmed": "hasta onayladı",
    "corrected": "hasta düzeltti",
    "typed": "hasta yazdı",
    "dont_know": "hasta adını bilmiyor",
    "picked": "hasta seçeneklerden seçti",
    "unconfirmed": "doğrulanmadı",
    "as_told": "hastanın sözleri (sözlükte yok)",
}
#: Decisions only the server gives (never accepted from the booth).
_SERVER_DECISIONS = frozenset({"unconfirmed", "as_told"})
_DECISIONS = tuple(DECISION_TR)
#: Item kinds whose low-confidence numbers are checked with the patient.
NUMBER_KINDS = frozenset({"number", "scale", "duration"})


@cache
def lexicons_for(lexicon_dir: str, packs_dir: str) -> Lexicons | None:
    """The signed lexicons (``ONVIZIT_LEXICON_DIR``, else ``content/lexicon`` beside the packs), or
    None when they are missing or invalid: the booth then works as before, without entries."""
    root = Path(lexicon_dir) if lexicon_dir else Path(packs_dir).parent / "lexicon"
    try:
        return load_lexicons(root)
    except (OSError, LexiconError) as exc:
        logger.warning("lexicon_unavailable", extra={"reason": type(exc).__name__})
        return None


def _wire(e: Entry) -> dict[str, Any]:
    d = e.as_dict()
    d.pop("start", None)
    d.pop("end", None)
    return d


def interpret_entries(
    lex: Lexicons | None, item_id: str, language: str, text: str, stt_words: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]] | None:
    """The entries of a list answer with status ``ok`` / ``check`` / ``unknown`` (a name heard with
    low speech-to-text confidence is ``check``), or None for any other item. Conditions are read
    in Turkish sessions only (the conditions lexicon is Turkish); drug names are international."""
    kind = list_kind(item_id)
    if lex is None or kind is None or (kind == "conditions" and language != "tr"):
        return None
    entries = apply_stt(parse_list(kind, text, lex), low_words(stt_words))[:MAX_ENTRIES]
    for e in entries:
        LIST_ENTRIES.labels(kind=kind, status=e.status, reason=e.reason or "none").inc()
    return [_wire(e) for e in entries]


def _reply_wire(r: med.ListReply, lex: Lexicons, source: str) -> dict[str, Any]:
    LIST_REPLIES.labels(kind=r.kind, source=source).inc()
    return {
        "list_item_id": r.list_item_id,
        "kind": r.kind,
        "entries": [_wire(e) for e in r.entries][:MAX_ENTRIES],
        "lexicon_version": lex.version,
        "source": source,
    }


def list_reply(
    lex: Lexicons | None, item_id: str, language: str, text: str, stt_words: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """A list-opening (or single-diagnosis) yes/no reply that is only entries ("metoklioprit",
    "parol 500", "E11"): the list item it opens and the entries (a name heard with low speech-to-text
    confidence is ``check``), or None. Offered as "yes plus these"; nothing is recorded here."""
    if lex is None:
        return None
    found = med.list_reply(item_id, text, lex, language)
    if found is None:
        return None
    entries = tuple(apply_stt(found.entries, low_words(stt_words)))
    return _reply_wire(med.ListReply(found.item_id, found.list_item_id, found.kind, entries), lex, "rules")


def model_words(lex: Lexicons, item_id: str, language: str, text: str) -> tuple[str, str, list[str]] | None:
    """What the list-name lane may be asked: the reply's unmatched words, the list kind and the
    lexicon's nearest names; None when the reply is not a bare unknown name."""
    opener = med.list_opener(item_id)
    words = med.unknown_words(item_id, text, lex, language)
    if opener is None or not words:
        return None
    phrase = " ".join(words)
    kind = opener[1]
    return phrase, kind, med.nearest_names(phrase, lex, 20, kind)


def model_reply(lex: Lexicons, item_id: str, phrase: str, name: str | None) -> dict[str, Any] | None:
    """The list-name lane's pick as a one-entry reply: the lexicon name when it passes
    ``medicines.model_entry``'s guard, else the patient's words, unverified."""
    opener = med.list_opener(item_id)
    if opener is None:
        return None
    entry = med.model_entry(phrase, name, lex, opener[1])
    return _reply_wire(med.ListReply(item_id, opener[0], opener[1], (entry,)), lex, "llm")


def unsure_numbers(kind: str | None, text: str, stt_words: Sequence[Mapping[str, Any]]) -> bool:
    """A number item whose number was heard with low speech-to-text confidence (only when the relay
    sent word probabilities)."""
    if kind not in NUMBER_KINDS or not stt_words:
        return False
    unsure = numbers_unsure(text, low_words(stt_words))
    if unsure:
        STT_UNSURE.labels(kind=kind).inc()
    return unsure


def _number(v: Any) -> int | float | None:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or v < 0:
        return None
    return v


def confirmed_entries(
    lex: Lexicons | None,
    item_id: str,
    raw: Iterable[Mapping[str, Any]],
    checks: mc.Checks | None = None,
) -> list[dict[str, Any]]:
    """The patient-confirmed entries sent with ``POST /answers``, checked against the lexicon: an
    ingredient or condition code the lexicon does not know is dropped (the name the patient typed
    stays). A medicine the booth clarified (``clarify``, with ``checks``) is recomputed from the
    patient's taps (:func:`_clarified`). Raises ``ValueError`` for a malformed entry."""
    kind = list_kind(item_id)
    out: list[dict[str, Any]] = []
    for e in list(raw)[:MAX_ENTRIES]:
        decision = e.get("decision")
        if decision not in _DECISIONS or decision in _SERVER_DECISIONS:
            raise ValueError("decision")
        name = e.get("name")
        said = e.get("said")
        if name is not None and not isinstance(name, str) or said is not None and not isinstance(said, str):
            raise ValueError("text")
        ingredient = e.get("ingredient") if kind != "conditions" else None
        # A condition code, or (allergy list) an allergen code of the allergen lexicon.
        code = e.get("code") if kind in ("conditions", "allergies") else None
        allergens = lex.allergens if lex is not None and kind == "allergies" else None
        if lex is not None and isinstance(ingredient, str) and ingredient not in lex.medicines.ingredients:
            ingredient = None
        if lex is not None and isinstance(code, str):
            known = (
                {c.code for c in lex.conditions.conditions}
                if kind == "conditions"
                else {a.code for a in allergens.allergens if a.medicine is None}
                if allergens is not None
                else set()
            )
            if code not in known:
                code = None
        if allergens is not None and code is None and isinstance(name, str):
            code = allergens.code_of(name)
        if (
            lex is not None
            and kind != "conditions"
            and code is None
            and ingredient is None
            and isinstance(name, str)
        ):
            ingredient = lex.medicines.ingredient_of(name)
        if lex is not None and kind == "conditions" and code is None and isinstance(name, str):
            code = lex.conditions.code_of(name)
        category = None
        if kind == "allergies":
            category = (
                allergens.category_of(code) if allergens is not None and code is not None else None
            ) or ("drug_class" if ingredient is not None else None)
        unit = e.get("unit") if e.get("unit") in UNITS else None
        freq = e.get("frequency") if isinstance(e.get("frequency"), Mapping) else None
        match = e.get("match") if e.get("match") in ("exact", "fuzzy", "unknown") else "unknown"
        score = _number(e.get("score"))
        icd = e.get("icd") if kind == "conditions" else None
        icd = normalise_code(icd) if isinstance(icd, str) and valid_code(icd) else None
        row = {
            "said": (said or "").strip()[:200],
            "name": (name or "").strip()[:120] or None,
            "ingredient": ingredient if isinstance(ingredient, str) else None,
            "code": code if isinstance(code, str) else None,
            "dose": _number(e.get("dose")),
            "unit": unit,
            "frequency": dict(freq) if freq else None,
            "match": match,
            "score": round(float(score), 3) if score is not None else 0.0,
            "icd": icd,
            "category": category,
            "decision": decision,
        }
        if decision == "picked" or e.get("clarify") is not None:
            row = _clarified(lex, checks, kind, row, e.get("clarify"))
        out.append(row)
        LIST_ENTRY_DECISIONS.labels(kind=kind or "none", outcome=row["decision"]).inc()
    return out


def unconfirmed_entries(lex: Lexicons | None, item_id: str, language: str, text: str) -> list[dict[str, Any]]:
    """An older booth sent no entries: the server's own reading, every entry marked
    ``unconfirmed`` for staff (never a silent guess)."""
    found = interpret_entries(lex, item_id, language, text, ())
    return [
        {
            **{
                k: e.get(k)
                for k in (
                    "said",
                    "name",
                    "ingredient",
                    "code",
                    "dose",
                    "unit",
                    "frequency",
                    "match",
                    "score",
                    "icd",
                    "category",
                )
            },
            # Sim review r12 M5: an ambiguous fuzzy match keeps every name it is close to, so staff see
            # "Glucobay / Glucophage? (doğrulayınız)", never only the first.
            **({"suggestions": list(e["suggestions"])} if e.get("reason") == "ambiguous" else {}),
            "decision": "unconfirmed",
        }
        for e in found or []
    ]


def mark_uncertain(
    lex: Lexicons | None,
    item_id: str,
    entries: list[dict[str, Any]],
    said: str | None,
    names: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Sim review r14 M8: the medicine entries whose name the patient hedged in ``said`` ("belok
    galiba"; ``medicines.parse_medicines`` marks the entry ``uncertain``) keep the flag, matched by the
    lexicon name, whatever the booth's card sent (the stored text drops the hedge). ``names``: names
    hedged earlier (an answer's entries, when the end check confirms the same list). Any other list or
    entry unchanged."""
    if lex is None or list_kind(item_id) != "medicines" or not entries:
        return entries
    hedged = {med.fold(n) for n in names if n}
    if said:
        hedged |= {med.fold(e.name) for e in med.parse_medicines(said, lex) if e.uncertain and e.name}
    if not hedged:
        return entries
    return [
        {**e, "uncertain": True} if isinstance(e.get("name"), str) and med.fold(e["name"]) in hedged else e
        for e in entries
    ]


def as_told_entries(text: str, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The parts of a list or free-text answer that no entry names (``medicines.unmatched_parts``), each
    an entry in the patient's words as typed, decision ``as_told``: staff read the patient's own words,
    never a guess, and nothing the patient said is left out because the lexicon has no match."""
    return [
        {
            "said": part[:200],
            "name": None,
            "ingredient": None,
            "code": None,
            "dose": None,
            "unit": None,
            "frequency": None,
            "match": "unknown",
            "score": 0.0,
            "icd": None,
            "category": None,
            "decision": "as_told",
        }
        for part in med.unmatched_parts(text, entries)[:MAX_ENTRIES]
    ]


def event_meta(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """What the event itself records per entry (no names): the match, its score and the decision (and,
    for a clarified medicine, how the clarification ended and its number of taps)."""
    out = []
    for e in entries:
        meta = {"match": e.get("match"), "score": e.get("score"), "decision": e.get("decision")}
        c = e.get("clarify")
        if isinstance(c, Mapping):
            meta["clarify"] = {"outcome": c.get("outcome"), "turns": c.get("turns")}
        out.append(meta)
    return out


def panel_name(entry: Mapping[str, Any]) -> str:
    """The name an entry shows in the patient's panel: an allergen with the patient's own word when it
    is another word ("Domates (pamador)"), else the name as confirmed."""
    name = str(entry.get("name") or "")
    if entry.get("code") and entry.get("category") and name:
        return allergen_display(name, entry.get("said"))
    return name


def staff_lines(
    entries: Sequence[Mapping[str, Any]], lexicons: Lexicons | None = None, kind: str | None = None
) -> list[dict[str, Any]]:
    """Staff view of the entries (Turkish): the line, the fields and how it came to be. Revision 14: with
    the lexicons, the signed ATC code of a medicine's ingredient and the signed ICD-10 categories of a
    condition (``kind`` "conditions"), staff only: never on the patient's entries or the interpret reply."""
    out = []
    for e in entries:
        decision = str(e.get("decision") or "unconfirmed")
        ingredient, code = e.get("ingredient"), e.get("code")
        atc = icd10 = None
        if lexicons is not None and isinstance(ingredient, str) and kind != "conditions":
            atc = lexicons.medicines.atc_of(ingredient)
        if lexicons is not None and isinstance(code, str) and kind == "conditions":
            icd10 = lexicons.conditions.icd10_of(code)
        out.append(
            {
                "line_tr": clarified_line_tr(e) or entry_line_tr(e),
                "said": e.get("said"),
                "name": e.get("name"),
                "ingredient": e.get("ingredient"),
                "code": e.get("code"),
                "dose": e.get("dose"),
                "unit": e.get("unit"),
                "frequency_tr": frequency_tr(e.get("frequency")),
                "icd": e.get("icd"),
                "atc": atc,  # revision 14: staff only
                "icd10": icd10,  # revision 14: staff only, "E10–E14"
                # Allergy list: the allergen category ("besin", "temas / ev ürünü", "ilaç").
                "category": e.get("category"),
                "category_tr": CATEGORY_TR.get(str(e.get("category"))),
                "decision": decision,
                "decision_tr": DECISION_TR.get(decision, DECISION_TR["unconfirmed"]),
                # Sim review r14 M8: the patient hedged the name ("belok galiba"); the line says
                # "(doğrulayınız)".
                "uncertain": bool(e.get("uncertain")),
            }
        )
    return out


# --------------------------------------------------------------------------- medicine clarification
# Kept apart from the list reading above (medicines only; the allergy and condition lists are untouched).

#: Clarification modes of an entry on the interpret response (``medicine_clarify.eligible``).
CLARIFY_MODES = ("dig", "verify")


@cache
def checks_for(lexicon_dir: str, packs_dir: str) -> mc.Checks | None:
    """The signed medicine checks (``medicine_checks_tr.yaml`` beside the lexicons), or None when the
    lexicons or the checks are missing or invalid: the booth then works without clarification."""
    lex = lexicons_for(lexicon_dir, packs_dir)
    if lex is None:
        return None
    root = Path(lexicon_dir) if lexicon_dir else Path(packs_dir).parent / "lexicon"
    try:
        return mc.load_checks(lex, root)
    except (OSError, LexiconError) as exc:
        logger.warning("medicine_checks_unavailable", extra={"reason": type(exc).__name__})
        return None


def mark_clarify(
    item_id: str, text: str, entries: list[dict[str, Any]] | None
) -> list[dict[str, Any]] | None:
    """A medicine list's entries with each one's clarification mode (``clarify``: ``dig`` for anything
    but an exact, unambiguous hit, ``verify`` for an exact hit while the list is short); a reply the
    reader found nothing in that still names a medicine ("beyaz küçük hap", "glif") becomes one
    nameless entry to dig. Any other list is returned as it is."""
    if entries is None or list_kind(item_id) != "medicines":
        return entries
    out = [dict(e) for e in entries]
    if not out:
        found = mc.described_entry(text)
        out = [found] if found is not None else []
    else:
        out += _described_beside(text, out)
    for e, mode in zip(out, mc.clarify_modes(out), strict=True):
        e["clarify"] = mode
    return out


#: A pill said as one of its own ("hap", "tablet", "kapsül"), folded word starts.
_PILL_STARTS = ("hap", "tablet", "kapsul")
#: A list reply's own pieces: punctuation and "bir de" ("Ator; hap içiyorum", "tansiyonum var, hap içiyorum").
_PIECE = re.compile(r"[.;,!?]+|\b(?:bi|bir)\s*de\b", re.IGNORECASE)


def _described_beside(text: str, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Sim review r17 M3: a piece of the reply that names no entry but describes a medicine of its own
    ("Ator; hap içiyorum", "beyaz hap da içiyorum": a pill word) is a nameless entry to dig, next to the named
    ones, so the medicine clarification asks for its name. A parenthesis is the note of the entry before it,
    never a medicine of its own; a piece with any entry's word in it is that entry's."""
    covered = {
        t.key
        for e in entries
        for f in ("said", "heard", "name")
        for t in med._tokens(str(e.get(f) or ""))  # noqa: SLF001
    }
    plain = re.sub(r"\([^()]*\)", " ", text)
    out: list[dict[str, Any]] = []
    for piece in _PIECE.split(plain):
        keys = {t.key for t in med._tokens(piece)}  # noqa: SLF001
        if not keys or keys & covered or any(e.get("said") == piece.strip() for e in out):
            continue
        if not any(k.startswith(_PILL_STARTS) for k in keys):
            continue  # "ilacımı düzenli içiyorum" after a name speaks of that one
        found = mc.described_entry(piece)
        if found is not None and found["said"]:
            out.append(found)
    return out


def _clarify_entry(raw: Mapping[str, Any], lex: Lexicons) -> dict[str, Any]:
    """The list reader's entry as the booth sends it back, kept to what the clarification reads."""
    cls = raw.get("drug_class")
    ingredient = raw.get("ingredient")
    freq = raw.get("frequency")
    return {
        "said": str(raw.get("said") or "")[:200],
        "heard": str(raw.get("heard") or raw.get("said") or "")[:200],
        "status": raw.get("status") if raw.get("status") in ("ok", "check", "unknown") else "unknown",
        "match": raw.get("match") if raw.get("match") in ("exact", "fuzzy", "unknown") else "unknown",
        "reason": raw.get("reason") if isinstance(raw.get("reason"), str) else None,
        "ingredient": ingredient
        if isinstance(ingredient, str) and ingredient in lex.medicines.ingredients
        else None,
        "drug_class": cls if isinstance(cls, str) and cls in lex.medicines.classes else None,
        "frequency": dict(freq) if isinstance(freq, Mapping) else None,
        "dose": _number(raw.get("dose")),
    }


def clarify_step(
    lex: Lexicons, checks: mc.Checks, raw_entry: Mapping[str, Any], history: Sequence[Any], mode: str
) -> dict[str, Any]:
    """The next step of a medicine's clarification (``medicine_clarify.next_step``) and, at the end,
    what it leaves (``result``: outcome, lexicon name and ingredient of a fitting pick). Records
    nothing; the booth sends the taps back with the answer."""
    mode = mode if mode in CLARIFY_MODES else "dig"
    entry = _clarify_entry(raw_entry, lex)
    step = mc.next_step(entry, history, lex, checks, mode)
    out = step.as_dict()
    if step.kind == "done":
        res = mc.result(entry, history, lex, checks, mode)
        out["result"] = {"outcome": res["outcome"], "name": res["name"], "ingredient": res["ingredient"]}
        LIST_ENTRY_DECISIONS.labels(kind="medicines", outcome=f"clarify_{res['outcome']}").inc()
    return out


def _clarified(
    lex: Lexicons | None, checks: mc.Checks | None, kind: str | None, row: dict[str, Any], raw: Any
) -> dict[str, Any]:
    """A clarified medicine as kept: recomputed from the patient's taps, never taken from the booth. A
    fitting pick keeps the lexicon name (the one shown, when it is the ingredient's) and ingredient
    (``picked``; ``confirmed`` for a verified exact hit); anything else is nameless (``dont_know``) with
    the details gathered and every pick that did not fit, for staff only (P2). Raises ``ValueError``
    for ``picked`` without a clarification the server can recompute."""
    if lex is None or checks is None or kind != "medicines" or not isinstance(raw, Mapping):
        if row["decision"] == "picked":
            raise ValueError("decision")
        return row
    history = raw.get("history")
    if not isinstance(history, list):
        raise ValueError("clarify")
    mode = raw.get("mode") if raw.get("mode") in CLARIFY_MODES else "dig"
    entry = _clarify_entry({**raw, **{k: row[k] for k in ("said", "frequency", "dose")}}, lex)
    if mode == "verify":
        entry["ingredient"] = row["ingredient"]
    res = mc.result(entry, history, lex, checks, mode, row["name"])
    picked = res["outcome"] == "picked" and res["name"] is not None
    return {
        **row,
        "said": row["said"] or entry["heard"],
        "name": res["name"] if picked else None,
        "ingredient": res["ingredient"] if picked else None,
        "decision": ("confirmed" if mode == "verify" else "picked") if picked else "dont_know",
        "clarify": {
            "mode": mode,
            "outcome": res["outcome"],
            "details": res["details"],
            "conflicts": res["conflicts"],
            "turns": res["turns"],
            "offered": res["offered"],
        },
    }


def clarified_line_tr(e: Mapping[str, Any]) -> str | None:
    """Staff line of a clarified medicine: a pick as the lexicon name with the patient's words
    ("Glifor (glif) · metformin · şeker için"), an unidentified one with everything gathered
    ("Tanımlanamayan ilaç: “beyaz küçük hap” — tansiyon için, …"); None for any other entry."""
    c = e.get("clarify")
    if not isinstance(c, Mapping):
        return None
    d = c.get("details") if isinstance(c.get("details"), Mapping) else {}
    said = str(e.get("said") or "").strip()
    name = e.get("name")
    if not name:
        return mc.unidentified_line_tr(said, d)
    head = f"{name} ({said})" if said and med.fold(said) != med.fold(str(name)) else str(name)
    ing = e.get("ingredient")
    parts = [
        head,
        *([str(ing)] if ing and med.fold(str(ing)) != med.fold(str(name)) else []),
        *mc.details_tr(d),
    ]
    return " · ".join(parts)


def clarify_notes(entries: Iterable[Mapping[str, Any]]) -> list[str]:
    """The "doğrulayınız" note of each unidentified medicine whose pick did not fit what the patient
    said (staff only)."""
    out: list[str] = []
    for e in entries:
        c = e.get("clarify")
        if not isinstance(c, Mapping) or e.get("name"):
            continue
        d = c.get("details") if isinstance(c.get("details"), Mapping) else {}
        out += [mc.mismatch_note_tr(x, d) for x in c.get("conflicts") or [] if isinstance(x, Mapping)]
    return list(dict.fromkeys(out))
