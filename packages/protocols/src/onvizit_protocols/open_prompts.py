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
    "OPEN_PROMPTS_FILE",
    "OPENING_ITEM",
    "EMPTY_OPEN_PROMPTS",
    "ActiveOpenPrompts",
    "OpenPromptsError",
    "OpenPromptsFile",
    "active_open_prompts",
    "approved_sha256",
    "load_open_prompts",
]

OPEN_PROMPTS_FILE = "open_prompts_tr.yaml"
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


class OpenPromptsFile(_Strict):
    overlay_version: Literal[1]
    language: Literal["tr"]
    approved: bool
    signoff: RoleSignOff | None = None
    approved_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    ask_direct: tuple[Ident, ...] = ()
    departments: dict[Ident, DepartmentPrompt] = Field(default_factory=dict)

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

    def overlays(self) -> tuple[Overlay, ...]:
        """The prompts as Turkish wording overlays of the opening item's text."""
        return tuple(
            Overlay(
                department=code, language="tr", key=_OPENING_KEY, signed_sha256=self.source[code], text=text
            )
            for code, text in sorted(self.prompts.items())
        )


EMPTY_OPEN_PROMPTS = ActiveOpenPrompts()


def active_open_prompts(doc: OpenPromptsFile | None, packs: Iterable[CompiledPack]) -> ActiveOpenPrompts:
    """Nothing unless ``doc`` is approved with a sign-off and its words are exactly the signed ones; then
    the departments whose signed opening text is still ``source_sha256`` and whose covers are all in the
    pack, and per pack the ask-direct items it has."""
    if doc is None or not doc.approved or doc.signoff is None or doc.approved_sha256 != approved_sha256(doc):
        return EMPTY_OPEN_PROMPTS
    prompts: dict[str, str] = {}
    covers: dict[str, tuple[str, ...]] = {}
    source: dict[str, str] = {}
    direct: dict[str, frozenset[str]] = {}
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
    return ActiveOpenPrompts(prompts, covers, direct, doc.approved_sha256, source)
