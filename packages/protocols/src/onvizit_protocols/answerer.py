"""Who answers in a paediatric visit (RB-47, owner decision 75): the one seam for wording by answerer.

A paediatric session is answered by a parent or by the child. The same question is then worded for
that person; ids, option codes, rules, thresholds and order never change (the engine reads none of
this for triage or for what is asked next).

* :func:`child_pack`: whether a department pack is a child pack, from pack metadata (the signed upper
  bound of its age item), never from a list of department names.
* :func:`select_wording`: the only place that picks a wording. Parent: the parent wording, else the
  signed relative's wording (``text_proxy_tr``), else the signed text. Child: the child wording, else the
  signed text. One source per question, never a mix.
* :class:`AnswererOverlay` / :func:`load_overlay`: the parent and child wordings live outside the signed
  packs (``content/overlays/answerer_wording_tr.yaml``). They reach a session only when the file says
  ``approved: true`` with a sign-off record and the entry still matches the signed text it rewords.
* :func:`decoration`: the closed vocabulary of child-mode decorations (emoji by topic, reward, mascot
  expression) so the booth never invents content.
* :func:`child_reported`: the answers a child gave that are marked "child-reported" for the doctor.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .compiler import ClipText, CompiledPack, clip_sha256
from .dsl import Ident, SignOff, TextTr
from .frontier import red_rule_inputs
from .i18n import LocalClip, LocalizedPack, localized_clip

__all__ = [
    "ADULT_AGE",
    "ANSWERERS",
    "AUDIENCES",
    "CELEBRATION_LEVELS",
    "CHILD_MODES",
    "CHILD_REPORTED_LABEL_TR",
    "CHILD_REPORTED_PARENT_LABEL_TR",
    "EMOJI",
    "EMPTY_WORDINGS",
    "MASCOT_EXPRESSIONS",
    "OVERLAY_FILE",
    "REWARDS",
    "AnswererOverlay",
    "AnswererWordings",
    "ItemWording",
    "OverlayError",
    "Wording",
    "active_wordings",
    "translation_sha256",
    "age_band",
    "celebration",
    "child_mode",
    "child_pack",
    "child_reported",
    "child_reported_line",
    "decoration",
    "load_overlay",
    "parent_check_items",
    "select_wording",
    "signed_sha256",
    "stale_entries",
    "wording_sha256",
]

#: Who answers. ``patient``: an adult visit, or nobody chose (every session before RB-47).
ANSWERERS = ("patient", "parent", "child")
#: Who an utterance is worded for (the clip lookup and the voice profile read it).
AUDIENCES = ("patient", "parent", "child")
CHILD_MODES = ("off", "playful", "teen")
REWARDS = ("star", "none")
#: ``clap``: the child cheer clip (owner decision 80), only at a playful celebration.
MASCOT_EXPRESSIONS = ("smile", "calm", "care", "clap")
#: ``celebrations.level`` (owner decisions 78-79; the setting itself belongs to the adult stage layer).
CELEBRATION_LEVELS = ("off", "subtle", "full")
#: The first age that is not a child's: a pack whose age item stops below it is a child pack.
ADULT_AGE = 18
#: The overlay file, beside ``content/packs`` (``content/overlays``).
OVERLAY_FILE = "answerer_wording_tr.yaml"

_AGE_ITEM = "age_years"
_MEDICATIONS = "medications"

#: Staff labels (Turkish, staff only, never spoken). Signed with the overlay (clinician, 2026-12-19).
CHILD_REPORTED_LABEL_TR = "çocuk bildirdi"
CHILD_REPORTED_PARENT_LABEL_TR = "çocuk bildirdi, ebeveyn onayladı"

#: Items always asked of the parent with the signed parent text, even when a child answers in child mode
#: (C-FLOW v1.0.1, C-MED draft 3: the owner's option (a) for ``child_colour``, "always ask the parent";
#: a child cannot judge their own skin or lip colour). Not an overlay entry: there is no child wording.
PARENT_ONLY_ITEMS: frozenset[str] = frozenset({"child_colour"})

#: The fixed safe emoji list, by topic. The server sends the topic and the character; a client shows
#: nothing for a topic it does not know. Red-flag questions carry none.
EMOJI: Mapping[str, str] = {
    "talk": "💬",
    "time": "📅",
    "feeling": "🙂",
    "birthday": "🎂",
    "child": "🧒",
    "fever": "🌡️",
    "ear": "👂",
    "cough": "😷",
    "skin": "🩹",
    "tummy": "🤢",
    "head": "🤕",
    "sleep": "😴",
    "food": "🍎",
    "drink": "🥤",
    "breath": "🌬️",
    "medicine": "💊",
    "allergy": "🤧",
    "shield": "🛡️",
}

#: Item id → topic. An item that is not listed gets its section's topic, else none.
_ITEM_TOPICS: Mapping[str, str] = {
    "chief_complaint": "talk",
    "onset": "time",
    "severity": "feeling",
    "age_years": "birthday",
    "sex": "child",
    "child_fever": "fever",
    "child_fever_max": "fever",
    "ear_pain": "ear",
    "ear_discharge": "ear",
    "ear_side": "ear",
    "cough": "cough",
    "rash": "skin",
    "vomiting_diarrhoea": "tummy",
    "antipyretic_given": "medicine",
    "antipyretic_hours_ago": "medicine",
    "current_medicines": "medicine",
    "medicine_list": "medicine",
    "allergies": "allergy",
    "allergy_list": "allergy",
    "child_vaccines": "shield",
}
_SECTION_TOPICS: Mapping[str, str] = {_MEDICATIONS: "medicine"}


class OverlayError(ValueError):
    """The overlay file is malformed. A missing file is no error: there is no overlay then."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class TranslationSignOff(_Strict):
    role: Annotated[str, Field(min_length=1)]
    at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    decision: Annotated[int, Field(ge=1)]


class WordingTranslation(_Strict):
    """An entry's words in another booth language (``parent``, ``child``, ``child_help``, ``child_options``).
    Arabic addresses a child in a gendered form: ``child_f``, ``child_help_f`` and ``child_options_f`` are
    the feminine ones, used for a child recorded as a girl (the masculine otherwise, the Arabic default).
    ``approved_sha256`` (:func:`translation_sha256`) records exactly the words signed for this language:
    until it matches, that language keeps its signed pack text."""

    parent: TextTr | None = None
    child: TextTr | None = None
    child_help: TextTr | None = None
    child_options: dict[Ident, TextTr] | None = None
    child_f: TextTr | None = None
    child_help_f: TextTr | None = None
    child_options_f: dict[Ident, TextTr] | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    #: Who signed this language, by role only, when, and the owner decision; without it nothing is used.
    signoff: TranslationSignOff | None = None
    #: ``ai_draft_native_review_pending`` while a native review of the signed AI draft is still owed.
    review: Literal["ai_draft_native_review_pending"] | None = None


class ItemWording(_Strict):
    """The parent and child wordings of one pack item. ``source_sha256``: the hash of the signed text
    the entry rewords (:func:`signed_sha256`); an entry whose signed text changed is stale and unused."""

    source_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    parent_tr: TextTr | None = None
    child_tr: TextTr | None = None
    #: Shown under the child wording in place of the signed help (which addresses the parent).
    child_help_tr: TextTr | None = None
    #: Option code → child-friendly label. Labels only: codes are the pack's and never change.
    child_options_tr: dict[Ident, TextTr] | None = None
    #: The same wordings in en, ar or ru, each signed on its own (:class:`WordingTranslation`).
    translations: dict[Literal["en", "ar", "ru"], WordingTranslation] = Field(default_factory=dict)
    #: For the reviewer; never shown.
    note: str | None = None
    #: The hash of exactly the wording that was signed (:func:`wording_sha256`). In an approved overlay an
    #: entry is used only while it matches: an edit after the sign-off (or an entry added later) is not
    #: approved and the signed pack text is used until it is signed again.
    approved_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None

    @model_validator(mode="after")
    def _child_parts_need_child_text(self) -> Self:
        if self.child_tr is None and (self.child_help_tr or self.child_options_tr):
            raise ValueError("child help and option labels need a child wording (never a mix)")
        return self


class AnswererOverlay(_Strict):
    """``content/overlays/answerer_wording_tr.yaml``. ``approved`` is true exactly when a sign-off record
    is present; an unapproved overlay never reaches a session (:func:`active_wordings`)."""

    overlay_version: Literal[1]
    language: Literal["tr"]
    approved: bool
    signoff: SignOff | None = None
    items: dict[Ident, ItemWording] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _approved_iff_signed(self) -> Self:
        if self.approved != (self.signoff is not None):
            raise ValueError("approved must be true exactly when a signoff record is present")
        return self


@dataclass(frozen=True)
class AnswererWordings:
    """The wordings a session may use: approved entries only. An entry belongs to the signed text it
    rewords (``source``): item ids are shared between packs (the adult and the child core both have
    ``allergies``), so the match is checked again where a wording is picked."""

    parent: Mapping[str, str] = field(default_factory=dict)
    child: Mapping[str, str] = field(default_factory=dict)
    child_help: Mapping[str, str] = field(default_factory=dict)
    child_options: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: Item id → ``signed_sha256`` of the signed text the entry rewords.
    source: Mapping[str, str] = field(default_factory=dict)
    #: Language → item id → the signed translation of the entry (:class:`WordingTranslation`).
    translated: Mapping[str, Mapping[str, WordingTranslation]] = field(default_factory=dict)

    @property
    def has_child(self) -> bool:
        return bool(self.child)

    def fits(self, item_id: str, signed_text: str, codes: Iterable[str]) -> bool:
        """Whether the entry of ``item_id`` rewords exactly ``signed_text`` and labels only its options."""
        if self.source.get(item_id) != signed_sha256(signed_text):
            return False
        return set(self.child_options.get(item_id) or ()) <= set(codes)


EMPTY_WORDINGS = AnswererWordings()


def signed_sha256(text: str) -> str:
    """Hash of a signed pack text an overlay entry rewords (NFC, as written)."""
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()


def wording_sha256(entry: ItemWording) -> str:
    """Hash of the words of one overlay entry (parent, child, child help and option labels; NFC), the
    value its ``approved_sha256`` records at sign-off."""
    words = {
        "parent_tr": entry.parent_tr,
        "child_tr": entry.child_tr,
        "child_help_tr": entry.child_help_tr,
        "child_options_tr": dict(sorted((entry.child_options_tr or {}).items())),
    }
    canon = unicodedata.normalize("NFC", json.dumps(words, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def translation_sha256(entry: WordingTranslation) -> str:
    """Hash of the words of one translation of an entry (every field but its own hash; NFC), the value
    its ``approved_sha256`` records at the sign-off of that language."""
    words = entry.model_dump(exclude={"approved_sha256", "signoff", "review"})
    words = {k: dict(sorted(v.items())) if isinstance(v, dict) else v for k, v in words.items()}
    canon = unicodedata.normalize("NFC", json.dumps(words, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_overlay(path: Path) -> AnswererOverlay | None:
    """The overlay file, or None when there is none. A malformed file raises :class:`OverlayError`."""
    if not path.is_file():
        return None
    try:
        return AnswererOverlay.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise OverlayError(f"{path.name}: {exc}") from exc


def stale_entries(overlay: AnswererOverlay, signed_texts: Mapping[str, str]) -> list[str]:
    """Entries that no longer match a signed item text (unknown item, changed text, unknown option)."""
    return sorted(
        item_id
        for item_id, entry in overlay.items.items()
        if item_id not in signed_texts or entry.source_sha256 != signed_sha256(signed_texts[item_id])
    )


def active_wordings(overlay: AnswererOverlay | None, packs: Iterable[CompiledPack]) -> AnswererWordings:
    """What a session may use. Nothing unless the overlay is approved with a sign-off record; an entry
    is kept only while its words are exactly the signed ones (``approved_sha256``), its ``source_sha256``
    matches the signed text of the item in some pack (and its option labels name only codes that item
    has). :func:`select_wording` checks the same match against the pack of the session."""
    if overlay is None or not overlay.approved or overlay.signoff is None:
        return EMPTY_WORDINGS
    items: dict[str, list[Any]] = {}
    for pack in packs:
        for item_id, item in pack.items.items():
            items.setdefault(item_id, []).append(item)
    parent: dict[str, str] = {}
    child: dict[str, str] = {}
    child_help: dict[str, str] = {}
    child_options: dict[str, Mapping[str, str]] = {}
    source: dict[str, str] = {}
    translated: dict[str, dict[str, WordingTranslation]] = {}
    for item_id, entry in overlay.items.items():
        if entry.approved_sha256 != wording_sha256(entry):
            continue  # not exactly the words that were signed
        labelled = set(entry.child_options_tr or ())
        if not any(
            entry.source_sha256 == signed_sha256(i.text_tr) and labelled <= {o.code for o in i.options}
            for i in items.get(item_id) or []
        ):
            continue
        source[item_id] = entry.source_sha256
        if entry.parent_tr:
            parent[item_id] = entry.parent_tr
        if entry.child_tr:
            child[item_id] = entry.child_tr
            if entry.child_help_tr:
                child_help[item_id] = entry.child_help_tr
            if entry.child_options_tr:
                child_options[item_id] = dict(entry.child_options_tr)
        for lang, words in entry.translations.items():
            if words.signoff is not None and words.approved_sha256 == translation_sha256(words):
                translated.setdefault(lang, {})[item_id] = words  # signed for this language
    return AnswererWordings(parent, child, child_help, child_options, source, translated)


def child_pack(pack: CompiledPack) -> bool:
    """A child pack: its signed age item stops below adulthood (``max`` under 18). Pack metadata, so a
    new children's department is recognised without a code change."""
    item = pack.items.get(_AGE_ITEM)
    return item is not None and item.max is not None and item.max < ADULT_AGE


def age_band(age: float | None, min_age: int, playful_max_age: int) -> str:
    """``none`` (too young to answer), ``playful`` (up to ``playful_max_age``), ``teen`` (above it) or
    ``unknown`` when no age is known yet."""
    if age is None:
        return "unknown"
    if age < min_age:
        return "none"
    return "playful" if age <= playful_max_age else "teen"


def child_mode(answerer: str, band: str) -> str:
    """The presentation mode: playful or teen only while the child answers. An unknown age is shown
    restrained (teen), never playful, until the age is known."""
    if answerer != "child" or band == "none":
        return "off"
    return "playful" if band == "playful" else "teen"


def celebration(mode: str, setting: object, red_told: bool) -> tuple[str | None, str | None]:
    """The celebration level of a child-mode session and the mascot expression of its cheer.

    ``setting`` is ``celebrations.level`` as stored, read defensively (the key may not exist on this
    install: any value other than the three levels counts as absent). Child mode uses ``full`` when
    playful and ``subtle`` when restrained (teen); a site that set ``off`` is obeyed. Nothing celebrates
    once a red-flag fact was told. ``(None, None)`` outside child mode: the adult layer decides there."""
    if mode not in ("playful", "teen"):
        return None, None
    if red_told or setting == "off":
        return "off", None
    if mode == "teen":
        return "subtle", None
    return "full", "clap"


@dataclass(frozen=True)
class Wording:
    """One question as it is worded for its audience."""

    text: str
    spoken: str
    sha256: str
    #: Who it addresses: ``patient`` | ``parent`` | ``child``.
    audience: str
    #: Where the words come from: ``signed`` | ``proxy`` | ``parent`` | ``child``.
    source: str
    help: str | None = None
    #: Option code → label, only with ``source == "child"`` and a label set for the item.
    options: Mapping[str, str] | None = None


def _clip_of(clip: LocalClip | ClipText) -> tuple[str, str, str]:
    if isinstance(clip, ClipText):
        return clip.text_tr, clip.spoken_tr, clip.sha256
    return clip.text, clip.spoken, clip.sha256


def select_wording(
    loc: LocalizedPack,
    item_id: str,
    base_key: str,
    answerer: str,
    wordings: AnswererWordings = EMPTY_WORDINGS,
    *,
    red_core: bool = False,
    girl: bool = False,
    source_tr: str | None = None,
) -> Wording:
    """The wording of ``item_id`` for ``answerer``. ``base_key`` is the clip key the engine chose (the
    signed text, a signed variant, the plain-language wording or the clarify text).

    * ``patient``: the signed wording, as before.
    * ``parent``: the parent wording if present, else the signed relative's wording, else the signed one.
    * ``child``: the child wording if present, else the signed one.
    * ``PARENT_ONLY_ITEMS`` (``child_colour``): always the parent's wording, addressed to the parent,
      even when a child answers.
    * ``red_core``: the RED core is always adult wording addressed to the parent when one is present
      (a parent or a child answers), never the child wording.

    A rephrasing or a conditional variant the engine chose (``base_key`` is not the item's plain text)
    stays signed: its condition or the patient's "I did not understand" picked exactly those words. In
    another session language the entry's signed translation is used while the entry rewords the item's
    signed Turkish text ``source_tr`` (an Arabic child recorded as a girl, ``girl``, gets the feminine
    form); with none, that language's signed (or relative's) wording."""
    text, spoken, sha = _clip_of(loc.clips[base_key])
    signed_help = loc.help.get(item_id)
    plain = base_key == f"item:{item_id}:text"
    if answerer not in ("parent", "child"):
        return Wording(text, spoken, sha, "patient", "signed", signed_help)
    as_parent = answerer == "parent" or red_core or (answerer == "child" and item_id in PARENT_ONLY_ITEMS)
    audience = "parent" if as_parent else "child"
    if not plain:
        return Wording(text, spoken, sha, audience, "signed", signed_help)
    # The overlay is used only for the very signed text it rewords, in the pack of this session; another
    # language reads its signed translation of the entry.
    lang = loc.language
    codes = loc.options.get(item_id) or ()
    turkish = lang == "tr" and wordings.fits(item_id, text, codes)
    words = None
    if lang != "tr" and source_tr is not None and wordings.fits(item_id, source_tr, codes):
        words = (wordings.translated.get(lang) or {}).get(item_id)
    if as_parent:
        own = wordings.parent.get(item_id) if turkish else (words.parent if words else None)
        if own:
            clip = localized_clip(own, lang)
            return Wording(clip.text, clip.spoken, clip.sha256, "parent", "parent", signed_help)
        proxy = loc.clips.get(f"item:{item_id}:proxy")
        if proxy is not None:
            p_text, p_spoken, p_sha = _clip_of(proxy)
            return Wording(p_text, p_spoken, p_sha, "parent", "proxy", signed_help)
        return Wording(text, spoken, sha, "parent", "signed", signed_help)
    if words is not None and words.child:
        feminine = girl and words.child_f is not None
        clip = localized_clip(words.child_f if feminine and words.child_f else words.child, lang)
        child_help_text = (words.child_help_f if feminine else None) or words.child_help
        options = (words.child_options_f if feminine else None) or words.child_options
        return Wording(clip.text, clip.spoken, clip.sha256, "child", "child", child_help_text, options)
    own = wordings.child.get(item_id) if turkish else None
    if own:
        clip = localized_clip(own, "tr")
        return Wording(
            clip.text,
            clip.spoken,
            clip_sha256(clip.spoken),
            "child",
            "child",
            wordings.child_help.get(item_id),
            wordings.child_options.get(item_id),
        )
    return Wording(text, spoken, sha, "child", "signed", signed_help)


def child_reported(pack: CompiledPack, item_id: str) -> bool:
    """Whether a child's answer to ``item_id`` is marked "child-reported": a red-flag item or an input
    of a RED rule, a medicine, allergy or dose item, and every numeric item."""
    item = pack.items.get(item_id)
    if item is None:
        return False
    return (
        item.red_flag
        or item_id in red_rule_inputs(pack)
        or item.section == _MEDICATIONS
        or item.kind in ("number", "scale")
    )


def parent_check_items(pack: CompiledPack, answers: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The child's answers a parent confirms before the session finishes: red-flag items (and RED-rule
    inputs), medicines and allergies, in pack order. Only answers the child gave."""
    inputs = red_rule_inputs(pack)
    out = []
    for item_id in pack.item_order:
        answer = answers.get(item_id)
        if not answer or answer.get("by") != "child":
            continue
        item = pack.items[item_id]
        if item.red_flag or item_id in inputs or item.section == _MEDICATIONS:
            out.append(item_id)
    return out


def child_reported_line(labels: Iterable[str], confirmed: bool = False) -> str | None:
    """The staff line of the doctor note for the answers a child gave ("Çocuk bildirdi: Ateş; Alerji.").
    None when there are none. Draft staff wording, Turkish only, never spoken."""
    names = [str(label).strip().rstrip(".:") for label in labels if str(label).strip()]
    if not names:
        return None
    label = CHILD_REPORTED_PARENT_LABEL_TR if confirmed else CHILD_REPORTED_LABEL_TR
    return f"{label[0].upper()}{label[1:]}: {'; '.join(names)}."


def decoration(pack: CompiledPack, item_id: str, mode: str) -> dict[str, Any] | None:
    """What the booth may show with a question in child mode, from the closed vocabulary. None when
    child mode is off.

    * ``playful``: the topic emoji and a star after the answer, except on a red-flag item or an input of
      a RED rule (no emoji, no reward, the caring expression): nothing playful sits on those.
    * ``teen``: no emoji and no reward, only the calm expression (the progress cue is the client's)."""
    if mode not in ("playful", "teen"):
        return None
    item = pack.items.get(item_id)
    serious = item is None or item.red_flag or item_id in red_rule_inputs(pack)
    if mode == "teen" or serious:
        return {
            "topic": None,
            "emoji": None,
            "reward": "none",
            "mascot_expression": "care" if serious else "calm",
        }
    assert item is not None
    topic = _ITEM_TOPICS.get(item_id) or _SECTION_TOPICS.get(item.section)
    return {
        "topic": topic,
        "emoji": EMOJI[topic] if topic else None,
        "reward": "star",
        "mascot_expression": "smile",
    }
