"""RB-22: the department's open opening prompt and the ask-direct list
(``content/overlays/open_prompts_tr.yaml``).

- **Open prompt.** Per department, the Turkish wording of the opening question (``chief_complaint``), a
  "tell me what brings you" prompt that also invites the facts it ``covers`` (item ids of that pack the story
  can fill: the start, the severity, the department's own items). It reaches a session as a wording overlay
  of ``item:chief_complaint:text`` (:mod:`onvizit_protocols.overlay`): only the text changes, never an id, a
  rule or the pack hash; its clip key is the hash of the new words. An approved admin-panel overlay of the
  same text still wins.
- **Ask-direct list.** Items asked directly even when the story told them: their told value is put to the
  patient as its own question, first, never left to the batched end check. Every red flag and every item a
  RED rule reads is already asked so (:meth:`SessionEngine.urgent_items`, P6/P9/P10); the list adds the
  safety items a told value must not settle alone (pregnancy, allergies, a blood thinner).

The gate is the one of the answerer overlay: nothing reaches a session unless the file is ``approved`` with
a ``signoff`` record (a role, a date and the owner decision; never a person's name) and its words hash to
``approved_sha256`` (exactly what was signed). A department entry is used only while its ``source_sha256``
is still the signed opening text of its pack and every ``covers`` item is in that pack; an ask-direct item
counts only in packs that have it. The api can switch it all off (``ONVIZIT_OPEN_PROMPTS=false``).

- **Follow prompts** (``content/overlays/open_prompts_follow_tr.yaml``). Up to two more open prompts per
  department, asked in order after the first story turn, each only while the story so far leaves one of its
  ``covers`` items untold (:meth:`SessionEngine.follow_prompt`); then the normal questions continue. A follow
  prompt never covers the opening item, a red flag or an item a RED rule reads (the engine passes such an
  entry over). The file has its own gate: ``follow.enabled`` and an approved sign-off over exactly its words,
  and a department gets follow prompts only while its first open prompt is active.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .compiler import CompiledPack
from .dsl import Ident
from .overlay import Overlay, text_problem, text_sha256

__all__ = [
    "FOLLOW_PROMPTS_FILE",
    "MAX_FOLLOW_PROMPTS",
    "OPEN_PROMPTS_FILE",
    "OPENING_ITEM",
    "EMPTY_OPEN_PROMPTS",
    "ActiveOpenPrompts",
    "FollowPrompt",
    "FollowVariant",
    "FollowPromptsFile",
    "OpenPromptsError",
    "OpenPromptsFile",
    "PromptTranslation",
    "PromptTranslations",
    "REVIEW_PENDING",
    "active_open_prompts",
    "approved_sha256",
    "follow_sha256",
    "load_follow_prompts",
    "load_open_prompts",
    "translations_sha256",
]

OPEN_PROMPTS_FILE = "open_prompts_tr.yaml"
FOLLOW_PROMPTS_FILE = "open_prompts_follow_tr.yaml"
#: Most follow prompts after the first one (owner: up to three opening prompts per department).
MAX_FOLLOW_PROMPTS = 2
#: The item whose wording the open prompt replaces.
OPENING_ITEM = "chief_complaint"
_OPENING_KEY = f"item:{OPENING_ITEM}:text"
#: Most characters of one prompt (a spoken opening must stay short).
MAX_PROMPT_LENGTH = 240


class OpenPromptsError(ValueError):
    """The file is malformed. A missing file is no error: there are no open prompts then."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RoleSignOff(_Strict):
    """Who signed, by role only, when, and under which owner decision."""

    role: Annotated[str, Field(min_length=1)]
    at: dt.date
    decision: Annotated[int, Field(ge=1)]

    @field_validator("at", mode="before")
    @classmethod
    def _parse_date(cls, v: Any) -> Any:
        return dt.date.fromisoformat(v) if isinstance(v, str) else v


class DepartmentPrompt(_Strict):
    #: :func:`onvizit_protocols.overlay.text_sha256` of the signed opening text this prompt replaces.
    source_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    prompt_tr: Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    covers: tuple[Ident, ...]

    @field_validator("covers", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        if text_problem(self.prompt_tr) is not None:
            raise ValueError(f"prompt_tr: {text_problem(self.prompt_tr)}")
        if OPENING_ITEM not in self.covers or len(set(self.covers)) != len(self.covers):
            raise ValueError("covers must name chief_complaint and no item twice")
        return self


class FollowVariant(_Strict):
    """C-SIM verify-5 finding 14 (owner sign-off 2026-12-26): the prompt's own sentence without the clause
    for an item the story already told ("… Ne kadar şiddetli olduğunu da anlatabilirsiniz." once the onset is
    told). Used while every ``when_told`` item is told and a ``covers`` item is still untold."""

    when_told: Annotated[tuple[Ident, ...], Field(min_length=1)]
    prompt_tr: Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    translations: dict[
        Literal["en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    ] = Field(default_factory=dict)

    def text(self, language: str) -> str | None:
        return self.prompt_tr if language == "tr" else self.translations.get(language)  # type: ignore[call-overload]

    @field_validator("when_told", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        for lang, text in {"tr": self.prompt_tr, **self.translations}.items():
            if text_problem(text) is not None:
                raise ValueError(f"{lang}: {text_problem(text)}")
        return self


class FollowPrompt(_Strict):
    """One follow prompt: asked while the story leaves one of ``covers`` untold. ``after_red_flags``: it
    waits until no red-flag question is due (owner decision 111: the background prompt comes after the
    complaint's red flags); the story is then opened again for it. ``translations``: the signed wording in
    the other booth languages (a session in a language it lacks gets no follow prompt)."""

    prompt_tr: Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    covers: Annotated[tuple[Ident, ...], Field(min_length=1)]
    after_red_flags: bool = False
    translations: dict[
        Literal["en", "ar", "ru"], Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    ] = Field(default_factory=dict)
    #: Finding 14: the shorter signed wordings once part of ``covers`` is told (the first that applies).
    variants: tuple[FollowVariant, ...] = ()

    def text(self, language: str) -> str | None:
        return self.prompt_tr if language == "tr" else self.translations.get(language)  # type: ignore[call-overload]

    def variant(self, told: set[str]) -> int | None:
        """Finding 14: the number (from 1) of the first variant whose ``when_told`` items are all told while
        a ``covers`` item is still untold, or None (the prompt's own wording)."""
        if set(self.covers) <= told:
            return None
        return next((k for k, v in enumerate(self.variants, 1) if set(v.when_told) <= told), None)

    def worded(self, language: str, told: set[str]) -> tuple[str | None, int | None]:
        """The words to say for what is told so far, in ``language``, with the variant's number (None: the
        prompt's own). A variant without the session language is not used (the prompt's own words are)."""
        k = self.variant(told)
        if k is not None and (text := self.variants[k - 1].text(language)) is not None:
            return text, k
        return self.text(language), None

    @field_validator("variants", mode="before")
    @classmethod
    def _variants(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @field_validator("covers", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        for lang, text in {"tr": self.prompt_tr, **self.translations}.items():
            if text_problem(text) is not None:
                raise ValueError(f"{lang}: {text_problem(text)}")
        if OPENING_ITEM in self.covers or len(set(self.covers)) != len(self.covers):
            raise ValueError("a follow prompt never covers chief_complaint and names no item twice")
        for v in self.variants:
            if not set(v.when_told) < set(self.covers):
                raise ValueError("a variant names only some of the prompt's covers as told")
            if set(v.translations) != set(self.translations):
                raise ValueError("a variant is translated into the prompt's languages")
        return self


_Follows = Annotated[tuple[FollowPrompt, ...], Field(max_length=MAX_FOLLOW_PROMPTS)]


class FollowSwitch(_Strict):
    enabled: bool = False


class FollowPromptsFile(_Strict):
    """``default``: the follow prompts of every department with an active open prompt; ``departments``:
    a department's own list instead (an empty list: none for it)."""

    overlay_version: Literal[1]
    language: Literal["tr"]
    follow: FollowSwitch = FollowSwitch()
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^([0-9a-f]{64}|PENDING)$")] | None = None
    default: _Follows = ()
    departments: dict[Ident, _Follows] = Field(default_factory=dict)

    @field_validator("default", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @field_validator("departments", mode="before")
    @classmethod
    def _tuples(cls, v: Any) -> Any:
        return {k: tuple(x) if isinstance(x, list) else x for k, x in v.items()} if isinstance(v, dict) else v

    @model_validator(mode="after")
    def _approved_iff_signed(self) -> Self:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("approved must be true exactly when signoff and approved_sha256 are present")
        return self

    def for_department(self, code: str) -> tuple[FollowPrompt, ...]:
        return self.departments.get(code, self.default)


#: A translation signed before a native speaker reviewed it (owner decision 144): tracked until reviewed.
REVIEW_PENDING = "ai_draft_native_review_pending"


class PendingSignOff(_Strict):
    """The sign-off a pending translation waits for: the role, and no decision or date until it is signed."""

    role: Annotated[str, Field(min_length=1)]
    at: dt.date | None = None
    decision: Annotated[int, Field(ge=1)] | None = None

    @field_validator("at", mode="before")
    @classmethod
    def _parse_date(cls, v: Any) -> Any:
        return dt.date.fromisoformat(v) if isinstance(v, str) else v


class PromptTranslation(_Strict):
    """One department's prompt in another booth language. ``source_sha256``: the hash
    (:func:`~onvizit_protocols.overlay.text_sha256`) of that language's signed opening text it replaces."""

    source_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    prompt: Annotated[str, Field(min_length=1, max_length=MAX_PROMPT_LENGTH)]
    #: ``pending_owner``: re-drafted after the Turkish changed and not signed yet; never used and not part
    #: of the signed hash, with ``signoff`` naming the role and no decision until the owner signs it.
    status: Literal["pending_owner"] | None = None
    #: A translation signed after the block (its own decision), or the sign-off a pending one waits for.
    signoff: PendingSignOff | None = None
    review: Literal["ai_draft_native_review_pending"] | None = None

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        if text_problem(self.prompt) is not None:
            raise ValueError(f"prompt: {text_problem(self.prompt)}")
        pending = self.status == "pending_owner"
        if pending and (self.signoff is None or self.signoff.decision is not None):
            raise ValueError("a pending translation names its signoff role and no decision")
        own = self.signoff
        if not pending and own is not None and (own.decision is None or own.at is None):
            raise ValueError("a translation signed on its own names its decision and date")
        return self


class PromptTranslations(_Strict):
    """The prompts in en, ar and ru, signed on their own (the Turkish words and their hash are untouched).
    Nothing here is used unless ``signoff`` is present and the words hash to ``approved_sha256``
    (:func:`translations_sha256`); a department's translation only while its Turkish prompt is active.
    ``review``: :data:`REVIEW_PENDING` while a native review of the signed AI draft is still owed."""

    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    review: Literal["ai_draft_native_review_pending"] | None = None
    departments: dict[Ident, dict[Literal["en", "ar", "ru"], PromptTranslation]] = Field(default_factory=dict)


class OpenPromptsFile(_Strict):
    overlay_version: Literal[1]
    language: Literal["tr"]
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^([0-9a-f]{64}|PENDING)$")] | None = None
    ask_direct: tuple[Ident, ...] = ()
    departments: dict[Ident, DepartmentPrompt] = Field(default_factory=dict)
    translations: PromptTranslations | None = None

    @field_validator("ask_direct", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        return tuple(v) if isinstance(v, list) else v

    @model_validator(mode="after")
    def _approved_iff_signed(self) -> Self:
        if self.approved != (self.signoff is not None and self.approved_sha256 is not None):
            raise ValueError("approved must be true exactly when signoff and approved_sha256 are present")
        return self


def approved_sha256(doc: OpenPromptsFile) -> str:
    """Hash of the signed words: the ask-direct list and every department's prompt and covers (NFC)."""
    words = {
        "ask_direct": list(doc.ask_direct),
        "departments": {
            code: {"prompt_tr": d.prompt_tr, "covers": list(d.covers)}
            for code, d in sorted(doc.departments.items())
        },
    }
    canon = unicodedata.normalize("NFC", json.dumps(words, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def translations_sha256(found: PromptTranslations) -> str:
    """Hash of the signed translated words: each department's prompt and the signed text it replaces."""
    words = {
        code: {
            lang: {"prompt": t.prompt, "source_sha256": t.source_sha256}
            for lang, t in sorted(by.items())
            if t.status is None
        }
        for code, by in sorted(found.departments.items())
    }
    canon = unicodedata.normalize("NFC", json.dumps(words, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def follow_sha256(doc: FollowPromptsFile) -> str:
    """Hash of the signed follow words: every prompt and its covers, default and per department (NFC)."""

    def words(follows: tuple[FollowPrompt, ...]) -> list[dict[str, Any]]:
        return [
            {
                "prompt_tr": f.prompt_tr,
                "covers": list(f.covers),
                "after_red_flags": f.after_red_flags,
                "translations": dict(sorted(f.translations.items())),
                # Finding 14: only when present, so a file without variants keeps its signed hash.
                **(
                    {
                        "variants": [
                            {
                                "when_told": list(v.when_told),
                                "prompt_tr": v.prompt_tr,
                                "translations": dict(sorted(v.translations.items())),
                            }
                            for v in f.variants
                        ]
                    }
                    if f.variants
                    else {}
                ),
            }
            for f in follows
        ]

    body = {
        "default": words(doc.default),
        "departments": {code: words(f) for code, f in sorted(doc.departments.items())},
    }
    canon = unicodedata.normalize("NFC", json.dumps(body, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_follow_prompts(path: Path) -> FollowPromptsFile | None:
    """The follow-prompt file, or None when there is none. Malformed: :class:`OpenPromptsError`."""
    if not path.is_file():
        return None
    try:
        return FollowPromptsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise OpenPromptsError(f"{path.name}: {exc}") from exc


def load_open_prompts(path: Path) -> OpenPromptsFile | None:
    """The file, or None when there is none. A malformed file raises :class:`OpenPromptsError`."""
    if not path.is_file():
        return None
    try:
        return OpenPromptsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValueError, yaml.YAMLError) as exc:
        raise OpenPromptsError(f"{path.name}: {exc}") from exc


@dataclass(frozen=True)
class ActiveOpenPrompts:
    """What sessions use: department → (prompt, covers), department → ask-direct items of its pack."""

    prompts: Mapping[str, str] = field(default_factory=dict)
    covers: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    ask_direct: Mapping[str, frozenset[str]] = field(default_factory=dict)
    #: The approved hash (empty when nothing is active): part of the engine's cache keys.
    version: str = ""
    #: Department → the signed opening text's hash each prompt replaces.
    source: Mapping[str, str] = field(default_factory=dict, repr=False)
    #: Department → its approved follow prompts, in order (empty unless ``follow.enabled`` and signed).
    follow: Mapping[str, tuple[FollowPrompt, ...]] = field(default_factory=dict)
    #: Department → language → its signed translation (only for an active Turkish prompt).
    translated: Mapping[str, Mapping[str, PromptTranslation]] = field(default_factory=dict)

    def overlays(self) -> tuple[Overlay, ...]:
        """The prompts as wording overlays of the opening item's text: Turkish, and each signed translation
        over that language's signed opening (the overlay is passed over when that text has changed)."""
        turkish = tuple(
            Overlay(
                department=code, language="tr", key=_OPENING_KEY, signed_sha256=self.source[code], text=text
            )
            for code, text in sorted(self.prompts.items())
        )
        other = tuple(
            Overlay(
                department=code, language=lang, key=_OPENING_KEY, signed_sha256=t.source_sha256, text=t.prompt
            )
            for code, by in sorted(self.translated.items())
            for lang, t in sorted(by.items())
        )
        return turkish + other


EMPTY_OPEN_PROMPTS = ActiveOpenPrompts()


def _follow_on(doc: FollowPromptsFile | None) -> bool:
    return (
        doc is not None
        and doc.follow.enabled
        and doc.approved
        and doc.signoff is not None
        and doc.approved_sha256 == follow_sha256(doc)
    )


def active_open_prompts(
    doc: OpenPromptsFile | None,
    packs: Iterable[CompiledPack],
    follow: FollowPromptsFile | None = None,
) -> ActiveOpenPrompts:
    """Nothing unless ``doc`` is approved with a sign-off and its words are exactly the signed ones; then
    the departments whose signed opening text is still ``source_sha256`` and whose covers are all in the
    pack, and per pack the ask-direct items it has. Follow prompts only for those departments, only when
    ``follow`` is switched on and signed, and only the entries whose covers are all in the pack."""
    if doc is None or not doc.approved or doc.signoff is None or doc.approved_sha256 != approved_sha256(doc):
        return EMPTY_OPEN_PROMPTS
    prompts: dict[str, str] = {}
    covers: dict[str, tuple[str, ...]] = {}
    source: dict[str, str] = {}
    direct: dict[str, frozenset[str]] = {}
    follows: dict[str, tuple[FollowPrompt, ...]] = {}
    for pack in packs:
        code = pack.department_code
        direct[code] = frozenset(i for i in doc.ask_direct if i in pack.items)
        entry = doc.departments.get(code)
        opening = pack.items.get(OPENING_ITEM)
        if entry is None or opening is None or text_sha256(opening.text_tr) != entry.source_sha256:
            continue
        if not set(entry.covers) <= set(pack.items):
            continue
        prompts[code], covers[code], source[code] = entry.prompt_tr, entry.covers, entry.source_sha256
        if follow is not None and _follow_on(follow):
            kept = tuple(f for f in follow.for_department(code) if set(f.covers) <= set(pack.items))
            if kept:
                follows[code] = kept
    version = doc.approved_sha256
    if follows and follow is not None:
        version = f"{version}+{follow_sha256(follow)}"
    found = doc.translations
    translated: dict[str, Mapping[str, PromptTranslation]] = {}
    signed = found is not None and found.signoff is not None
    if found is not None and signed and found.approved_sha256 == translations_sha256(found):
        translated = {
            code: {lang: t for lang, t in by.items() if t.status is None}
            for code, by in found.departments.items()
            if code in prompts
        }
        translated = {code: by for code, by in translated.items() if by}
        if translated:
            version = f"{version}+{found.approved_sha256}"
    return ActiveOpenPrompts(prompts, covers, direct, version, source, follows, translated)
