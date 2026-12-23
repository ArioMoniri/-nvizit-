"""RB-58 / RB-59: where a told pain or complaint is (``content/overlays/localisation_tr.yaml``, draft).

When the patient tells a pain or a complaint that needs a place (the head, the face, an eye or an ear, the
neck, the chest, the back, the abdomen, the groin, a limb or a joint by side, the skin), the booth asks
where it is, before the department's other questions and never before a due red flag (the API applies
the order, owner decision 111). The answer is a tap on the body map (RB-59) or the patient's own words.

This module is pure (no I/O but the file, no clock, no model) and reads only the overlay:

- :func:`active_localisation`: the file, or None unless it is switched on and signed over exactly its
  words (``approved_sha256``), like the RB-22 follow prompts. The code never reads a draft.
- :func:`read`: the regions a spoken or typed answer (or a story clause) names, from the overlay's reading
  words: a side ("sağ", "sol", "iki tarafı da", "tek taraf") and a zone ("şakak", "göbeğin etrafı").
- :func:`due`: the question to ask now from what is known (confirmed answers and told facts), the story's
  readings and the questions already asked: a ``place`` question, a ``side`` question (a zone told
  without its side) or a ``check`` of a place the story told completely (told facts are checked, never
  asked cold again).
- :func:`fills`: the pack items an answer fills as told facts (only items the pack has and that are open).
- :func:`place_tr`, :func:`record_lines`, :func:`complaint_suffix`: the record text for Öykü and Yakınma in
  the doctor's anatomical terms ("sağ temporal bölge, tek taraflı"); the patient only ever sees and hears
  the plain names (``label``: "Sağ şakak"), owner decision 122.

Region and zone codes only: nothing here logs or stores the patient's words.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .answer_support import fold
from .open_prompts import RoleSignOff

__all__ = [
    "LANGUAGES",
    "LOCALISATION_FILE",
    "Ask",
    "LocalisationError",
    "LocalisationFile",
    "Note",
    "Reading",
    "FINE_PARENTS",
    "BodyMapWords",
    "active_body_map_words",
    "active_localisation",
    "approved_sha256",
    "body_map_fine",
    "body_map_ui",
    "body_map_words_sha256",
    "complaint_suffix",
    "due",
    "fills",
    "load_localisation",
    "place_label",
    "place_tr",
    "apply_to_note",
    "read",
    "read_side",
    "side_value",
    "record_lines",
    "story_note",
]

LOCALISATION_FILE = "localisation_tr.yaml"
LANGUAGES = ("tr", "en", "ar", "ru")
SIDES = ("sag", "sol", "orta")
KINDS = ("pain", "skin", "eye", "ear")
VIEWS = ("front", "back", "head", "abdomen", "arm", "leg", "hand", "foot")
#: Short reading words match a whole token or the token with one of these endings ("el" → "elim", never
#: "elbette"; "sağ" → "sağda").
_SHORT = 3
_POSSESSIVE = (
    "",
    "i",
    "u",
    "im",
    "um",
    "in",
    "un",
    "imiz",
    "umuz",
    "iniz",
    "unuz",
    "ler",
    "lar",
    "leri",
    "lari",
    "lerim",
    "larim",
)
_CASE = (
    "", "de", "da", "den", "dan", "e", "a", "i", "u", "in", "un", "nin", "nun", "nde", "nda", "ne", "na",
    "ni", "nu", "deki", "daki", "ndeki", "ndaki", "nden", "ndan", "te", "ta", "ten", "tan", "teki", "taki",
)  # fmt: skip
_ENDINGS = frozenset(p + c for p in _POSSESSIVE for c in _CASE)
_CLAUSE = re.compile(r"[.,!?;\n]|\b(?:ama|fakat|bir de)\b", re.IGNORECASE)
_TOKEN = re.compile(r"[^\W_]+")


class LocalisationError(ValueError):
    """The file is malformed. A missing file is no error: there is no localisation then."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Words = tuple[tuple[str, ...], ...]
Texts = dict[Literal["tr", "en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=240)]]


def _all_languages(texts: Mapping[str, str], where: str) -> None:
    if set(texts) != set(LANGUAGES):
        raise ValueError(f"{where}: needs tr, en, ar and ru")


class Region(_Strict):
    code: str
    view: Literal["front", "back", "head", "abdomen", "arm", "leg", "hand", "foot"]
    side: Literal["sag", "sol", "orta"]
    #: The patient's plain name, per language (booth labels, Viva/Vela lines, read-backs).
    label: Texts
    #: The doctor's anatomical Turkish name (the record: JSON, Öykü, Yakınma, the pre-visit card;
    #: owner decision 122).
    anat_tr: Annotated[str, Field(min_length=1, max_length=80)]
    #: Complaint kind → pack item → value (a list for a multi-choice item).
    fills: dict[Literal["pain", "skin", "eye", "ear"], dict[str, str | list[str]]] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def _ok(self) -> Region:
        _all_languages(self.label, self.code)
        return self


class Zone(_Strict):
    words: Words
    sag: str | None = None
    sol: str | None = None
    orta: str | None = None

    @property
    def sided(self) -> bool:
        return self.sag is not None and self.sol is not None


class Trigger(_Strict):
    item: str | None = None
    eq: str | None = None
    contains: str | None = None
    department: str | None = None
    #: The side the trigger's value already says ("sag_kol": the right arm).
    side: Literal["sag", "sol"] | None = None
    #: The trigger holds only while this item has no known value.
    unless_known: str | None = None

    @model_validator(mode="after")
    def _ok(self) -> Trigger:
        if (self.item is None) == (self.department is None):
            raise ValueError("a trigger names an item or a department")
        if self.item is not None and (self.eq is None) == (self.contains is None):
            raise ValueError("an item trigger has eq or contains")
        return self

    def holds(self, department: str, known: Mapping[str, Any]) -> bool:
        if self.department is not None:
            return department == self.department
        if self.unless_known is not None and _given(known.get(self.unless_known)):
            return False
        value = known.get(str(self.item))
        if self.eq is not None:
            return value == self.eq
        return isinstance(value, list | tuple) and self.contains in value


class SideItem(_Strict):
    item: str
    one: str | None = None
    both: str | None = None
    sag: str | None = None
    sol: str | None = None


class Area(_Strict):
    id: str
    kind: Literal["pain", "skin", "eye", "ear"]
    view: Literal["front", "back", "head", "abdomen", "arm", "leg", "hand", "foot"]
    question: Texts
    #: The same question when a parent answers for a child ("çocuğunuzun") or a relative for an adult
    #: ("yakınınızın"): spoken live by Vela (no clip). Formal "siz" everywhere (owner decision 125).
    question_child: Texts | None = None
    question_relative: Texts | None = None
    triggers: tuple[Trigger, ...] = ()
    words: Words = ()
    default_zone: str | None = None
    settled_by: tuple[str, ...] = ()
    side_item: SideItem | None = None
    laterality_text: bool = False
    zones: dict[str, Zone] = Field(default_factory=dict)
    regions: tuple[str, ...]

    @model_validator(mode="after")
    def _ok(self) -> Area:
        _all_languages(self.question, self.id)
        for variant in (self.question_child, self.question_relative):
            if variant is not None:
                _all_languages(variant, self.id)
        if self.default_zone is not None and self.default_zone not in self.zones:
            raise ValueError(f"{self.id}: default_zone is not a zone")
        return self


class Record(_Strict):
    pain: str
    skin: str
    eye: str
    ear: str
    unilateral: str
    bilateral: str
    side_unknown: str
    not_sure: str


class Sides(_Strict):
    sag: Words
    sol: Words
    both: Words
    one: Words
    not_sure: Words


class Switch(_Strict):
    enabled: bool = False


_UI_KEYS = (
    "map_invite",
    "told_check",
    "side_question",
    "thanks",
    "front",
    "back",
    "your_right",
    "your_left",
    "view_head",
    "view_abdomen",
    "view_arm",
    "view_leg",
    "view_hand",
    "view_foot",
    "whole_figure",
    "picked",
    "unpicked",
    "confirm",
    "not_sure",
    "none_yet",
    "side_right",
    "side_left",
    "side_both",
    "map_label",
)


#: The body map's own words (owner decision 135), keys of :class:`BodyMapWords` ``ui``: the hand's
#: (decision 142) and those the map shows once a later round signs them (the foot views' names and edges,
#: "which one?", the undo, "your child's right"); until then the map falls back to the signed words.
_BODY_MAP_UI_KEYS = frozenset(
    {
        "bm_thumb_side",
        "bm_little_side",
        "bm_your_right_hand",
        "bm_your_left_hand",
        "bm_child_right_hand",
        "bm_child_left_hand",
        "bm_palm",
        "bm_back_of_hand",
        "bm_which",
        "bm_undo",
        "bm_kept",
        "bm_child_right_side",
        "bm_child_left_side",
        "bm_foot_top",
        "bm_foot_sole",
        "bm_foot_inner",
        "bm_foot_outer",
        "bm_foot_inner_edge",
        "bm_foot_outer_edge",
        "bm_tag_top",
        "bm_tag_sole",
        "bm_tag_inner",
        "bm_tag_outer",
    }
)
#: The finer hand parts the body map draws and the booth region each records as (the prototype's ROLLUP).
FINE_PARENTS = {
    "el_parmak2": "parmaklar",
    "el_parmak3": "parmaklar",
    "el_parmak4": "parmaklar",
    "el_parmak5": "parmaklar",
    "el_tenar": "basparmak",
    "el_hipotenar": "el_avuc",
}
#: A word signed in some languages only (the owner signs Turkish and Arabic first; the others fall back).
SomeTexts = dict[Literal["tr", "en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=80)]]


class FineLabel(_Strict):
    #: The booth region the finer part records as (``parmaklar``: the code keeps its side).
    parent: str
    label: SomeTexts


class BodyMapWords(_Strict):
    """RB-59, owner decisions 135 and 142: the body map's finer hand names and its words around them,
    signed on their own (``approved_sha256`` = :func:`body_map_words_sha256`), so the signed region list
    keeps its hash. Shown only while this block is signed over exactly these words; until then the map
    shows the signed broader names ("Sağ elin parmakları")."""

    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^([0-9a-f]{64}|PENDING)$")] | None = None
    fine: dict[str, FineLabel]
    ui: dict[str, SomeTexts]

    @model_validator(mode="after")
    def _ok(self) -> BodyMapWords:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("body_map_words: approved exactly when signoff and approved_sha256 are present")
        if not set(self.ui) <= _BODY_MAP_UI_KEYS:
            raise ValueError(f"body_map_words.ui: unknown keys {sorted(set(self.ui) - _BODY_MAP_UI_KEYS)}")
        for code, fine in self.fine.items():
            if FINE_PARENTS.get(code) != fine.parent:
                raise ValueError(f"body_map_words.fine.{code}: records as {FINE_PARENTS.get(code)}")
            if "tr" not in fine.label:
                raise ValueError(f"body_map_words.fine.{code}: needs tr")
        for key, texts in self.ui.items():
            if "tr" not in texts:
                raise ValueError(f"body_map_words.ui.{key}: needs tr")
        return self


class LocalisationFile(_Strict):
    overlay_version: Literal[1]
    language: Literal["tr"]
    localisation: Switch = Switch()
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^([0-9a-f]{64}|PENDING)$")] | None = None
    record: Record
    symptom_words: dict[Literal["pain", "skin", "eye", "ear"], Words]
    sides: Sides
    ui: dict[str, Texts]
    areas: tuple[Area, ...]
    regions: tuple[Region, ...]
    #: Signed on its own (owner decision 142): not part of ``approved_sha256``.
    body_map_words: BodyMapWords | None = None

    @model_validator(mode="after")
    def _ok(self) -> LocalisationFile:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("approved must be true exactly when signoff and approved_sha256 are present")
        if set(self.ui) != set(_UI_KEYS):
            raise ValueError(f"ui needs exactly {sorted(_UI_KEYS)}")
        for key, texts in self.ui.items():
            _all_languages(texts, f"ui.{key}")
        codes = [r.code for r in self.regions]
        if len(set(codes)) != len(codes):
            raise ValueError("a region code is given twice")
        ids = [a.id for a in self.areas]
        if len(set(ids)) != len(ids):
            raise ValueError("an area id is given twice")
        known = set(codes)
        for area in self.areas:
            missing = [c for c in area.regions if c not in known]
            for zone in area.zones.values():
                missing += [c for c in (zone.sag, zone.sol, zone.orta) if c is not None and c not in known]
            if missing:
                raise ValueError(f"{area.id}: unknown regions {missing}")
        if self.body_map_words is not None:
            for fine in self.body_map_words.fine.values():
                if not any(c in known for c in (fine.parent, fine.parent + "_sag", fine.parent + "_sol")):
                    raise ValueError(f"body_map_words: unknown region {fine.parent}")
        return self

    # -- lookups
    def area(self, area_id: str) -> Area:
        return next(a for a in self.areas if a.id == area_id)

    def region(self, code: str) -> Region:
        return next(r for r in self.regions if r.code == code)

    def has_area(self, area_id: str) -> bool:
        return any(a.id == area_id for a in self.areas)


def approved_sha256(doc: LocalisationFile) -> str:
    """Hash of the signed words: everything but the switch and the sign-off record (NFC, sorted keys)."""
    body = doc.model_dump(
        mode="json", exclude={"localisation", "approved", "signoff", "approved_sha256", "body_map_words"}
    )
    canon = unicodedata.normalize("NFC", json.dumps(body, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def body_map_words_sha256(words: BodyMapWords) -> str:
    """Hash of the body map's signed words: the finer names and the words around them (NFC, sorted keys)."""
    body = words.model_dump(mode="json", include={"fine", "ui"})
    canon = unicodedata.normalize("NFC", json.dumps(body, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def active_body_map_words(doc: LocalisationFile | None) -> BodyMapWords | None:
    """The body map's words only when the file is active and the block is signed over exactly its words."""
    doc = active_localisation(doc)
    words = doc.body_map_words if doc is not None else None
    if (
        words is None
        or not words.approved
        or words.signoff is None
        or words.approved_sha256 != body_map_words_sha256(words)
    ):
        return None
    return words


def body_map_fine(
    doc: LocalisationFile | None, regions: Iterable[str], language: str
) -> list[dict[str, str]]:
    """The finer hand names for the offered regions, in the session's language (signed words only):
    one entry per finer part and side, ``{"code": "el_parmak2_sag", "label": "İşaret parmağı"}``.
    Empty until signed or when the language has no signed word."""
    words = active_body_map_words(doc)
    if words is None:
        return []
    offered = set(regions)
    out = []
    for code, fine in words.fine.items():
        label = fine.label.get(language)  # type: ignore[call-overload]
        if not label:
            continue
        for side in ("sag", "sol"):
            if f"{fine.parent}_{side}" in offered:
                out.append({"code": f"{code}_{side}", "label": label})
    return out


def body_map_ui(doc: LocalisationFile | None, language: str) -> dict[str, str]:
    """The body map's own signed words in the session's language (empty until signed)."""
    words = active_body_map_words(doc)
    if words is None:
        return {}
    return {k: v[language] for k, v in words.ui.items() if language in v}  # type: ignore[index]


def load_localisation(path: Path) -> LocalisationFile | None:
    """The file, or None when there is none. A malformed file raises :class:`LocalisationError`."""
    if not path.is_file():
        return None
    try:
        return LocalisationFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise LocalisationError(f"{path.name}: {exc}") from exc


def active_localisation(doc: LocalisationFile | None) -> LocalisationFile | None:
    """``doc`` only when it is switched on, approved with a sign-off and its words are the signed ones."""
    if (
        doc is None
        or not doc.localisation.enabled
        or not doc.approved
        or doc.signoff is None
        or doc.approved_sha256 != approved_sha256(doc)
    ):
        return None
    return doc


# --------------------------------------------------------------------------------------------- reading


def _given(value: Any) -> bool:
    return value not in (None, "", [], "unknown")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text))


def _word_hit(token: str, word: str) -> bool:
    """A short word with a Turkish ending only; a longer one as a prefix, also with its final k softened
    before a vowel ("şakak" → "şakağım", "parmak" → "parmağım")."""
    if len(word) <= _SHORT:
        return token[len(word) :] in _ENDINGS and token.startswith(word)
    return token.startswith(word) or (word.endswith("k") and token.startswith(word[:-1] + "g"))


def _spans(tokens: Sequence[str], words: Words) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for phrase in sorted(words, key=len, reverse=True):
        n = len(phrase)
        for i in range(len(tokens) - n + 1):
            if any(s <= i < e or s < i + n <= e for s, e in out):
                continue
            if all(_word_hit(t, w) for t, w in zip(tokens[i : i + n], phrase, strict=True)):
                out.append((i, i + n))
    return out


@dataclass(frozen=True)
class Reading:
    """What some words say about the place: region ``codes``; zones told without their side
    (``unsided``); ``laterality`` "one" (one side, maybe not which) or "both"; ``not_sure``; and the
    ``areas`` the words mention with a symptom word (story clauses only)."""

    codes: tuple[str, ...] = ()
    unsided: tuple[str, ...] = ()
    laterality: str | None = None
    not_sure: bool = False
    areas: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.codes or self.unsided or self.laterality or self.not_sure)


def _sides_in(doc: LocalisationFile, tokens: Sequence[str]) -> tuple[set[str], str | None, bool]:
    both = bool(_spans(tokens, doc.sides.both))
    one = bool(_spans(tokens, doc.sides.one))
    sides = {s for s in ("sag", "sol") if _spans(tokens, getattr(doc.sides, s))}
    if both or sides == {"sag", "sol"}:
        return {"sag", "sol"}, "both", False
    unsure = bool(_spans(tokens, doc.sides.not_sure))
    return sides, ("one" if sides or one else None), unsure


def _zone_codes(zone: Zone, sides: set[str]) -> tuple[list[str], bool]:
    """The zone's codes for the sides said; True when a sided zone still needs its side."""
    if zone.sided:
        if sides:
            return [c for s in ("sag", "sol") if s in sides for c in [getattr(zone, s)]], False
        if zone.orta is not None:
            return [zone.orta], False
        return [], True
    return ([zone.orta] if zone.orta else []), False


def read(doc: LocalisationFile, text: str, area_id: str, known_side: str | None = None) -> Reading:
    """The place an answer to ``area_id``'s question names. A side said alone takes the area's
    ``default_zone``; a zone said alone takes ``known_side`` (the side its trigger said), else waits for its
    side (``unsided``). Several clauses ("sağ şakakta, bir de alında") add up."""
    area = doc.area(area_id)
    codes: list[str] = []
    unsided: list[str] = []
    laterality: str | None = None
    unsure = False
    carried: set[str] = set()
    for clause in _CLAUSE.split(text):
        tokens = _tokens(clause)
        if not tokens:
            continue
        sides, lat, clause_unsure = _sides_in(doc, tokens)
        unsure = unsure or clause_unsure
        # A clause with no side word keeps the side of the clause before it ("sağ üstte, kaburgaların
        # altında"), else the side the trigger said.
        if not sides:
            sides = set(carried) or ({known_side} if known_side is not None else set())
        carried = sides
        # Zone phrases across all zones, longest first, never overlapping ("kaburgaların altı" is the upper
        # abdomen, not also "alt").
        found: list[tuple[int, int, str]] = []
        for zone_id, zone in area.zones.items():
            found += [(s, e, zone_id) for s, e in _spans(tokens, zone.words)]
        taken: list[tuple[int, int]] = []
        zones: list[str] = []
        for s, e, zone_id in sorted(found, key=lambda f: (f[0] - f[1], f[0])):
            if any(s < te and ts < e for ts, te in taken):
                continue
            taken.append((s, e))
            zones.append(zone_id)
        for zone_id in dict.fromkeys(zones):
            got, needs = _zone_codes(area.zones[zone_id], sides)
            codes += got
            if needs:
                unsided.append(zone_id)
        if not zones and sides and area.default_zone is not None:
            got, _ = _zone_codes(area.zones[area.default_zone], sides)
            codes += got
        laterality = laterality or lat
    codes = list(dict.fromkeys(c for c in codes if c in area.regions))
    side_set = {doc.region(c).side for c in codes} - {"orta"}
    if len(side_set) == 2:
        laterality = "both"
    elif len(side_set) == 1:
        laterality = "one"
    return Reading(tuple(codes), tuple(dict.fromkeys(unsided)), laterality, unsure and not codes)


def story_note(doc: LocalisationFile, text: str) -> dict[str, dict[str, Any]]:
    """Per area the story's clauses mention with a symptom word of its kind (or any word for an eye or an
    ear): the codes they name, the zones told without a side, the laterality. Codes only."""
    out: dict[str, dict[str, Any]] = {}
    for clause in _CLAUSE.split(text):
        tokens = _tokens(clause)
        if not tokens:
            continue
        for area in doc.areas:
            if not area.words or not _spans(tokens, area.words):
                continue
            symptom = doc.symptom_words.get(area.kind, ())
            if symptom and not _spans(tokens, symptom):
                continue
            r = read(doc, clause, area.id)
            entry = out.setdefault(area.id, {"codes": [], "unsided": [], "laterality": None})
            entry["codes"] = list(dict.fromkeys([*entry["codes"], *r.codes]))
            entry["unsided"] = list(dict.fromkeys([*entry["unsided"], *r.unsided]))
            entry["laterality"] = entry["laterality"] or r.laterality
    # An area the story placed in a more exact one (a hand told as "sağ elimin parmakları" is the hand,
    # not also the arm) keeps only the exact one.
    for broad, exact in (("arm", "hand"), ("leg", "foot"), ("face", "eye"), ("face", "ear")):
        if broad in out and exact in out and set(out[exact]["codes"]) and not out[broad]["unsided"]:
            if set(out[broad]["codes"]) <= set(out[exact]["codes"]) | _broad_twins(doc, out[exact]["codes"]):
                out.pop(broad)
    return out


def _broad_twins(doc: LocalisationFile, codes: Iterable[str]) -> set[str]:
    """The coarse region of the same side for exact hand and foot regions ("el_sag" for "parmaklar_sag")."""
    out: set[str] = set()
    for c in codes:
        side = doc.region(c).side
        view = doc.region(c).view
        if view == "hand":
            out.add(f"el_{side}")
        elif view == "foot":
            out.add(f"ayak_{side}")
    return out


# --------------------------------------------------------------------------------------------- the ask


@dataclass(frozen=True)
class Note:
    """The localisation state of a session from its log: ``places`` (area → codes, laterality, source:
    ``map``, ``words``, ``check`` or ``not_sure``), the areas already asked, and the story's readings."""

    places: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    asked: tuple[str, ...] = ()
    story: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    #: RB-60: the new localisation questions answered (question id → yes, no, unknown) and told.
    answers: Mapping[str, str] = field(default_factory=dict)
    told: Mapping[str, str] = field(default_factory=dict)

    def payload(self) -> dict[str, Any]:
        return {
            "places": {k: dict(v) for k, v in self.places.items()},
            "asked": list(self.asked),
            "story": {k: dict(v) for k, v in self.story.items()},
            "answers": dict(self.answers),
            "told": dict(self.told),
        }

    @classmethod
    def of(cls, raw: Mapping[str, Any] | None) -> Note:
        if not isinstance(raw, Mapping):
            return cls()
        return cls(
            {str(k): dict(v) for k, v in (raw.get("places") or {}).items() if isinstance(v, Mapping)},
            tuple(str(x) for x in raw.get("asked") or []),
            {str(k): dict(v) for k, v in (raw.get("story") or {}).items() if isinstance(v, Mapping)},
            {str(k): str(v) for k, v in (raw.get("answers") or {}).items()},
            {str(k): str(v) for k, v in (raw.get("told") or {}).items()},
        )


@dataclass(frozen=True)
class Ask:
    """The question to ask now. ``kind``: ``place`` (where), ``side`` (which side of a told zone) or
    ``check`` (a place the story told, preselected, to confirm). ``regions``: the codes to offer;
    ``preset``: the codes already told; ``view``: the body-map view to open."""

    kind: str
    area: str
    regions: tuple[str, ...]
    preset: tuple[str, ...] = ()
    view: str = "front"
    side: str | None = None


def _triggered(area: Area, department: str, known: Mapping[str, Any]) -> tuple[bool, str | None]:
    sides = [t.side for t in area.triggers if t.holds(department, known)]
    if not sides:
        return False, None
    one = {s for s in sides if s is not None}
    return True, (next(iter(one)) if len(one) == 1 else None)


def _view_of(doc: LocalisationFile, area: Area, codes: Sequence[str]) -> str:
    views = {doc.region(c).view for c in codes}
    return next(iter(views)) if len(views) == 1 else area.view


def due(
    doc: LocalisationFile,
    department: str,
    known: Mapping[str, Any],
    note: Note,
    pack_items: Iterable[str] = (),
) -> Ask | None:
    """The localisation question to ask now, or None. An area is due when a trigger holds on ``known``
    (confirmed answers and told facts) or the story told a symptom there, it was not asked yet and no
    item of its ``settled_by`` is known. The story's own reading decides the kind: complete → ``check``,
    a zone without its side → ``side``, otherwise ``place``. Areas in file order; one question at a time."""
    items = set(pack_items)
    # Areas a told item or the story names come first; one a department names (an eye in the eye
    # clinic, the skin in dermatology) only when none of those is due.
    by_department = [a for a in doc.areas if a.triggers and all(t.department for t in a.triggers)]
    for area in [a for a in doc.areas if a not in by_department] + by_department:
        if area.id in note.asked or area.id in note.places:
            continue
        if any(_given(known.get(i)) for i in area.settled_by):
            continue
        hit, side = _triggered(area, department, known)
        story = note.story.get(area.id)
        if not hit and story is None:
            continue
        if (
            area.side_item is not None
            and area.side_item.item in items
            and _given(known.get(area.side_item.item))
        ):
            continue
        told = tuple(story.get("codes") or []) if story else ()
        unsided = tuple(story.get("unsided") or []) if story else ()
        if unsided:
            zone = area.zones[unsided[0]]
            pair = (str(zone.sag), str(zone.sol))
            if side is not None:
                # The trigger already said the side ("sağ kolum", then "dirseğim"): a complete place.
                return Ask(
                    "check", area.id, pair, (str(getattr(zone, side)),), _view_of(doc, area, pair), side
                )
            return Ask("side", area.id, pair, (), _view_of(doc, area, pair))
        if told:
            return Ask("check", area.id, area.regions, told, _view_of(doc, area, told), side)
        regions = area.regions
        if side is not None:
            regions = tuple(c for c in regions if doc.region(c).side in {side, "orta"})
        return Ask("place", area.id, regions, (), area.view, side)
    return None


# --------------------------------------------------------------------------------------------- answers


def side_value(area: Area, codes: Sequence[str], laterality: str | None, doc: LocalisationFile) -> str | None:
    """The value of the area's side item for these codes ("tek taraflı" → ``headache_side`` yes)."""
    si = area.side_item
    if si is None:
        return None
    sides = {doc.region(c).side for c in codes} - {"orta"}
    if len(sides) == 2 or laterality == "both" or (codes and not sides and si.both is not None):
        return si.both
    if len(sides) == 1:
        s = next(iter(sides))
        return getattr(si, s, None) or si.one
    if laterality == "one":
        return si.one
    return None


def fills(
    doc: LocalisationFile,
    area_id: str,
    codes: Sequence[str],
    laterality: str | None,
    open_items: Mapping[str, str],
) -> dict[str, Any]:
    """``{item: value}`` the answer gives as told facts: the regions' fills for the area's complaint kind
    and its side item, only for ``open_items`` (item → its kind: ``multi_choice``, ``single_choice`` or
    ``yes_no``). Multi-choice values are merged; a single-choice item is filled only when every region
    gives the same value."""
    area = doc.area(area_id)
    out: dict[str, Any] = {}
    singles: dict[str, set[str]] = {}
    for code in codes:
        for item, value in doc.region(code).fills.get(area.kind, {}).items():
            kind = open_items.get(item)
            if kind is None:
                continue
            if kind == "multi_choice":
                values = value if isinstance(value, list) else [value]
                out[item] = list(dict.fromkeys([*out.get(item, []), *values]))
            elif kind == "single_choice" and isinstance(value, str):
                singles.setdefault(item, set()).add(value)
    out |= {item: next(iter(v)) for item, v in singles.items() if len(v) == 1}
    side = side_value(area, codes, laterality, doc)
    if side is not None and area.side_item is not None and area.side_item.item in open_items:
        out[area.side_item.item] = side
    return out


def _lower_first(text: str) -> str:
    return ({"I": "ı", "İ": "i"}.get(text[0], text[0].lower()) + text[1:]) if text else text


def place_tr(doc: LocalisationFile, area_id: str, place: Mapping[str, Any]) -> str:
    """The doctor's record phrase in anatomical terms (owner decision 122): "sağ temporal bölge, tek
    taraflı"; "umbilikal bölge ve sağ iliak bölge (sağ alt kadran)"."""
    area = doc.area(area_id)
    codes = [str(c) for c in place.get("codes") or []]
    if place.get("source") == "not_sure" and not codes:
        return doc.record.not_sure
    words = [_lower_first(doc.region(c).anat_tr) for c in codes]
    phrase = " ve ".join(words) if len(words) <= 2 else ", ".join(words[:-1]) + " ve " + words[-1]
    lat = place.get("laterality")
    if area.laterality_text:
        if lat == "both":
            phrase = ", ".join(filter(None, [phrase, doc.record.bilateral]))
        elif lat == "one":
            phrase = ", ".join(
                filter(None, [phrase, doc.record.unilateral if codes else doc.record.side_unknown])
            )
    return phrase


def place_label(doc: LocalisationFile, codes: Sequence[str], language: str) -> str:
    """The regions' names in the session's language, for the read-back ("Sağ şakak, Alın")."""
    lang = language if language in LANGUAGES else "tr"
    return ", ".join(doc.region(c).label[lang] for c in codes)  # type: ignore[index]


def record_lines(doc: LocalisationFile, note: Note) -> list[tuple[str, str]]:
    """``(area, sentence)`` for Öykü, one per answered area, in file order ("Ağrı lokalizasyonu: sağ
    temporal bölge, tek taraflı.")."""
    out = []
    for area in doc.areas:
        place = note.places.get(area.id)
        if not place:
            continue
        phrase = place_tr(doc, area.id, place)
        if phrase:
            out.append((area.id, getattr(doc.record, area.kind).replace("{place}", phrase)))
    return out


def complaint_suffix(doc: LocalisationFile, note: Note) -> str:
    """What Yakınma gains: the places in brackets, "(sağ temporal bölge, tek taraflı)"; empty when none."""
    phrases = [
        place_tr(doc, a.id, note.places[a.id])
        for a in doc.areas
        if a.id in note.places and note.places[a.id].get("codes")
    ]
    phrases = [p for p in phrases if p]
    return f" ({'; '.join(phrases)})" if phrases else ""


def apply_to_note(
    note: Mapping[str, Any], lines: Sequence[tuple[str, str]], suffix: str, max_complaint: int
) -> dict[str, Any]:
    """The doctor's note with the localisation added: each ``(step, sentence)`` as a fixed sentence of
    Öykü under its heading (no fact of the pack: the place was answered on the booth's own question) and
    ``suffix`` after Yakınma, both hashes made again. Unchanged with nothing to add."""
    from .story import cut_words, note_text, sentence_record

    if not lines and not suffix:
        return dict(note)
    sentences = [dict(s) for s in note.get("sentences") or []]
    n = max((int(s.get("n") or 0) for s in sentences), default=0)
    for step, text in lines:
        n += 1
        sentences.append({**sentence_record(n, text, ()), "step": step})
    oyku = note_text((str(s.get("step") or "other"), str(s["text"])) for s in sentences)
    out = {
        **note,
        "sentences": sentences,
        "oyku": oyku,
        "oyku_sha256": hashlib.sha256(oyku.encode("utf-8")).hexdigest(),
    }
    yakinma = note.get("yakinma")
    if suffix and isinstance(yakinma, Mapping) and yakinma.get("text"):
        text = cut_words(f"{yakinma['text']}{suffix}", max_complaint)
        out["yakinma"] = {
            **yakinma,
            "text": text,
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    return out


def read_side(doc: LocalisationFile, text: str, regions: Sequence[str]) -> tuple[str, ...]:
    """The answer to a ``side`` question: the offered ``regions`` on the side(s) the words say ("sağda",
    "ikisinde de")."""
    sides, _lat, _unsure = _sides_in(doc, _tokens(text))
    return tuple(c for c in regions if doc.region(c).side in sides)
