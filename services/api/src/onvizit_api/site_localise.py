"""Localising a complaint told without a body site (live bug, owner 2026-12-12).

"ağrım var", "kızarıklık var", "şişlik var", "uyuşma var": a generic symptom word never fills a site item
or a told fact for one; the symptom waits for a site ("site pending"), which a later story turn or reply
names ("dizim", "karın, biraz", "iki elimde") or the booth asks. The words are read by
``narrative_fill.site_facts_from_text`` with the draft body-site table (``content/lexicon/
body_sites_tr.yaml``, doctor panel); this module keeps the pending note in the log and turns readings
into pending told facts (P2).

The note rides on the ``facts_extracted`` event of the turn or reply that changed it (``site``: the
symptoms still pending, the symptoms localised, the ambiguous forms waiting for a question, the site
questions already asked). The engine ignores the field; the API reads the latest one back, so replay
never depends on anything but the log (P15). Never logged, never shown: symptom and site codes only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from onvizit_protocols.body_sites import BodySites, SiteHit, load_body_sites
from onvizit_protocols.narrative_fill import SiteReading, site_facts_from_text, site_unsupported

#: The payload key of the note on a ``facts_extracted`` event.
NOTE_KEY = "site"
#: The site question answered on the booth (ONVIZIT_SITE_ASK): its ``facts_extracted`` ``reply_to``.
SITE_ASK_REPLY = "site_ask"
_FALLBACK = frozenset({"diger", "other"})
#: The site items' codes for "somewhere else" ("Diğer", "Başka bir yer").
FALLBACK_CODES = _FALLBACK
#: Draft side words (sim review r11b m1, ONVIZIT_SITE_ASK only, like the site labels).
_SIDE_TR = {"sag": "Sağ", "sol": "Sol"}
_LOWER_FIRST = {"İ": "i", "I": "ı"}


def side_label(table: BodySites, hit: SiteHit) -> str:
    """The site's neutral label with its side when one side was said ("Sağ diz"), else the label."""
    label = table.label(hit.code)
    if len(hit.sides) != 1 or not label:
        return label
    side = _SIDE_TR.get(next(iter(hit.sides)))
    if side is None:
        return label
    return f"{side} {_LOWER_FIRST.get(label[0], label[0].lower())}{label[1:]}"


@dataclass(frozen=True)
class SiteNote:
    """The site state of a session, from its log: symptoms waiting for a site (``pending``), symptoms
    localised (``localised``), ``(symptom, ask, site)`` ambiguous forms waiting for a question
    (``unsettled``), and the site questions already asked (``asked``)."""

    pending: tuple[str, ...] = ()
    localised: tuple[str, ...] = ()
    unsettled: tuple[tuple[str, str, str], ...] = ()
    asked: tuple[str, ...] = ()

    def payload(self) -> dict[str, Any]:
        return {
            "pending": list(self.pending),
            "localised": list(self.localised),
            "unsettled": [list(u) for u in self.unsettled],
            "asked": list(self.asked),
        }


def note_of(events: Iterable[Any]) -> SiteNote:
    """The latest site note of the log (an empty note when none was written)."""
    last: Mapping[str, Any] | None = None
    for e in events:
        if getattr(e, "type", None) == "facts_extracted":
            note = (getattr(e, "payload", None) or {}).get(NOTE_KEY)
            if isinstance(note, Mapping):
                last = note
    if last is None:
        return SiteNote()
    unsettled = tuple(
        (str(u[0]), str(u[1]), str(u[2]))
        for u in last.get("unsettled") or []
        if isinstance(u, list | tuple) and len(u) == 3
    )
    return SiteNote(
        tuple(str(x) for x in last.get("pending") or []),
        tuple(str(x) for x in last.get("localised") or []),
        unsettled,
        tuple(str(x) for x in last.get("asked") or []),
    )


def told_values(pending_confirmations: Iterable[Any]) -> dict[str, Any]:
    """``{item: value}`` of the pending told facts (the last one per item)."""
    return {
        str(f.get("item_id")): f.get("value")
        for f in pending_confirmations or []
        if isinstance(f, Mapping) and f.get("item_id")
    }


def next_note(old: SiteNote, reading: SiteReading, asked: Sequence[str] = ()) -> SiteNote:
    """The note after ``reading``: its pending symptoms, every symptom localised so far, the ambiguous
    forms of symptoms still pending (and of "boğrum", asked once), the questions asked."""
    localised = tuple(dict.fromkeys([*old.localised, *(s for s, _ in reading.localised)]))
    unsettled = tuple(dict.fromkeys([*old.unsettled, *reading.unsettled]))
    pending = reading.pending
    asked_all = tuple(dict.fromkeys([*old.asked, *asked]))
    unsettled = tuple(
        u for u in unsettled if u[1] not in asked_all and (u[0] in pending or u[1] in {"chest_flank", "side"})
    )
    return SiteNote(pending, localised, unsettled, asked_all)


def site_label(table: BodySites, reading: SiteReading) -> str | None:
    """The neutral label(s) of the sites a reading localised ("Makat bölgesi"), never the patient's
    word; None when it localised none."""
    labels = list(dict.fromkeys(table.label(site) for _s, site in reading.localised))
    return ", ".join(labels) if labels else None


def read(
    text: str,
    specs: Sequence[Mapping[str, Any]],
    note: SiteNote,
    told: Mapping[str, Any],
    pediatric: bool,
    correction: bool = False,
    reply: bool = False,
) -> SiteReading:
    """``site_facts_from_text`` with the session's pending note (``reply``: the words answer a question,
    sim review r14 M3)."""
    return site_facts_from_text(
        text, specs, note.pending, note.localised, told, pediatric, correction=correction, reply=reply
    )


def fact_dicts(
    reading: SiteReading,
    taken: set[str],
    ref: str,
    filled_by: str,
    new_id: Any,
    table: BodySites | None = None,
) -> list[dict[str, Any]]:
    """The reading's facts as ``facts_extracted`` facts, never over an item ``taken`` by this turn (a
    model fact or an earlier fill) unless it corrects a told site. A "Diğer"/"Başka bir yer" fact keeps
    the site's neutral label (``site_label``) for the check (ONVIZIT_SITE_ASK; the engine ignores it)."""
    table = table or load_body_sites()
    label = site_label(table, reading)
    out = []
    for item_id, value, start, end, replaces in reading.facts:
        if item_id in taken and not replaces:
            continue
        fact: dict[str, Any] = {
            "fact_id": str(new_id()),
            "item_id": item_id,
            "value": value,
            "spans": [{"start": start, "end": end}],
            "source_text_ref": ref,
            "run_id": None,
            "filled_by": filled_by,
        }
        if replaces:
            fact["replaces"] = True
        fallback = value in _FALLBACK if isinstance(value, str) else bool(set(value or []) & _FALLBACK)
        if fallback and label:
            fact["site_label"] = label
        out.append(fact)
    return out


def drop_unsupported(facts: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Model facts for a site item whose words name no site that gives the value ("ağrım var" read as
    back pain or a headache): dropped before the turn's event (P15)."""
    out = []
    for f in facts:
        spans = [s for s in f.get("spans") or [] if isinstance(s, Mapping)]
        quote = " ".join(text[int(s["start"]) : int(s["end"])] for s in spans) if spans else text
        if site_unsupported(str(f.get("item_id")), f.get("value"), quote or text):
            continue
        out.append(f)
    return out


@dataclass
class SiteLabels:
    """``{fact_id: neutral site label}`` of the "Diğer" site facts of a log (for the check display)."""

    labels: dict[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, events: Iterable[Any]) -> SiteLabels:
        out: dict[str, str] = {}
        for e in events:
            if getattr(e, "type", None) != "facts_extracted":
                continue
            for f in (getattr(e, "payload", None) or {}).get("facts") or []:
                if isinstance(f, Mapping) and isinstance(f.get("site_label"), str):
                    out[str(f.get("fact_id"))] = f["site_label"]
        return cls(out)


def ask_for(note: SiteNote, location_items: Iterable[str], table: BodySites | None = None) -> str | None:
    """The site question the booth asks now (ONVIZIT_SITE_ASK), or None: an ambiguous form first
    ("kalçam" → ``hip``), then ``where`` for a symptom still pending when no signed location item can
    take it (``location_items``: those eligible now). Each question is asked once."""
    table = table or load_body_sites()
    for _symptom, ask, _site in note.unsettled:
        if ask not in note.asked and ask in table.asks:
            return ask
    if note.pending and not list(location_items) and "where" not in note.asked:
        return "where"
    return None


@dataclass(frozen=True)
class AskAnswer:
    """What a tap on a site question gives: ``{item: value}`` pending told facts, the new note, and the
    neutral label of the sites chosen (for a "Diğer" fact)."""

    values: dict[str, Any]
    note: SiteNote
    label: str | None


def answer_ask(
    note: SiteNote,
    ask: str,
    keys: Sequence[str],
    specs: Sequence[Mapping[str, Any]],
    table: BodySites | None = None,
) -> AskAnswer:
    """The answer to the site question ``ask`` (ONVIZIT_SITE_ASK): the options ``keys`` tapped, read
    with the same table as the words, for the symptoms the question was for (an ambiguous form's own
    symptom, else every pending symptom). Options with no site ("Başka bir yer", "Söylemek
    istemiyorum") fill nothing: the symptom stays pending and the signed location question, if any, is
    asked as usual. A limb with no side asks the side next (once). Raises ``KeyError`` for an unknown
    question or option."""
    table = table or load_body_sites()
    options = {o.key: o for o in table.asks[ask]}
    chosen = [options[k] for k in keys]
    usable = [c for c in specs if not c.get("red_flag") and not c.get("derived_from")]
    own = [u for u in note.unsettled if u[1] == ask]
    symptoms = tuple(dict.fromkeys(u[0] for u in own)) or note.pending or ("pain",)
    if ask == "side":
        sides = frozenset(s for o in chosen for s in o.sides)
        hits = [SiteHit(u[2], sides, 0, 0) for u in own]
    else:
        hits = [SiteHit(s, frozenset(), 0, 0) for o in chosen for s in o.sites]
    values: dict[str, Any] = {}
    for symptom in symptoms:
        for item, value in table.fills(symptom, hits, usable).items():
            old = values.get(item)
            if isinstance(old, list) and isinstance(value, list):
                values[item] = list(dict.fromkeys([*old, *value]))
            else:
                values.setdefault(item, value)
    items = [str(c.get("item_id")) for c in usable]
    unsettled = [u for u in note.unsettled if u[1] != ask]
    if ask != "side":
        limb = next((h.code for h in hits if h.code in table.limbs and table.needs_side(h.code, items)), None)
        if limb is not None:
            unsettled.append((symptoms[0], "side", limb))
    localised = symptoms if hits else ()
    after = SiteNote(
        tuple(s for s in note.pending if s not in localised),
        tuple(dict.fromkeys([*note.localised, *localised])),
        tuple(unsettled),
        tuple(dict.fromkeys([*note.asked, ask])),
    )
    labels = list(dict.fromkeys(table.label(h.code) for h in hits))
    return AskAnswer(values, after, ", ".join(labels) if labels else None)


def ask_view(
    note: SiteNote, location_items: Iterable[str], table: BodySites | None = None
) -> dict[str, Any] | None:
    """The booth's site question (ONVIZIT_SITE_ASK) as keys only: the question and its option keys.
    Every patient text (question, options) is the booth's draft i18n text, never the server's."""
    table = table or load_body_sites()
    ask = ask_for(note, location_items, table)
    if ask is None:
        return None
    multi = ask in {"where", "lower"}
    return {"ask": ask, "options": [o.key for o in table.asks[ask]], "multiple": multi}
