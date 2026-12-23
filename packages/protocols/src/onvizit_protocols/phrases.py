"""Fixed booth phrases in every patient language (content/phrases/ui_phrases_<lang>.yaml), keyed by id.

Turkish is the source. A translation file is used only while its ``source_sha256`` matches the Turkish
phrases; a stale or incomplete file is refused, so a patient never hears an outdated translation.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

LANGUAGES = ("tr", "en", "ar", "ru")


class PhraseFileError(ValueError):
    """A phrase file is missing, stale or does not match the Turkish ids."""


@dataclass(frozen=True)
class Phrase:
    id: str
    kind: str
    text: str
    # Wording not yet clinically reviewed (Turkish ``review: pending``); no pre-rendered clip expected.
    pending_review: bool
    # A template with ``{label}``/``{value}`` slots filled from signed pack texts (Turkish
    # ``template: true``, pack revision 10): spoken by on-demand TTS, never pre-rendered.
    template: bool = False


@dataclass(frozen=True)
class PhraseSet:
    language: str
    draft: bool  # an unsigned machine translation
    phrases: tuple[Phrase, ...]


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise PhraseFileError(f"missing {path.name}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("phrases"), list):
        raise PhraseFileError(f"{path.name}: no phrases list")
    return doc


def source_sha256(turkish: list[dict]) -> str:
    """Hash of the Turkish ids and texts a translation was made from."""
    rows = [{"id": p["id"], "text_tr": p["text_tr"]} for p in turkish]
    canon = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_phrases(directory: Path, language: str) -> PhraseSet:
    if language not in LANGUAGES:
        raise PhraseFileError(f"unknown language {language!r}")
    turkish = _read(directory / "ui_phrases_tr.yaml")["phrases"]
    ids = [p["id"] for p in turkish]
    if len(set(ids)) != len(ids):
        raise PhraseFileError("ui_phrases_tr.yaml: duplicate ids")
    if language == "tr":
        phrases = tuple(
            Phrase(p["id"], p["kind"], p["text_tr"], p.get("review") == "pending", p.get("template") is True)
            for p in turkish
        )
        return PhraseSet("tr", False, phrases)
    doc = _read(directory / f"ui_phrases_{language}.yaml")
    name = f"ui_phrases_{language}.yaml"
    if doc.get("language") != language:
        raise PhraseFileError(f"{name}: language does not match the file name")
    if doc.get("draft") is not (doc.get("signoff") is None):
        raise PhraseFileError(f"{name}: draft must be true exactly when signoff is null")
    if doc.get("source_sha256") != source_sha256(turkish):
        raise PhraseFileError(f"{name}: stale (translated from other Turkish wording)")
    texts = {p["id"]: p["text"] for p in doc["phrases"]}
    if sorted(texts) != sorted(ids):
        raise PhraseFileError(f"{name}: ids do not match ui_phrases_tr.yaml")
    phrases = tuple(
        Phrase(p["id"], p["kind"], texts[p["id"]], p.get("review") == "pending", p.get("template") is True)
        for p in turkish
    )
    return PhraseSet(language, bool(doc["draft"]), phrases)


@cache
def cached_phrases(directory: Path, language: str) -> PhraseSet:
    return load_phrases(directory, language)


def phrases_dir_for(packs_dir: Path) -> Path:
    """content/phrases beside content/packs."""
    return packs_dir.parent / "phrases"


#: The signed told-confirm template (pack revision 10, round-8 F7).
TOLD_CONFIRM = "told_confirm"


def told_confirm_text(directory: Path, language: str, label: str, value: str) -> str | None:
    """The question put as a check of a told fact: "Anlattığınıza göre: {label}: {value}. Doğru mu?" in
    ``language`` (Turkish when that language's phrases cannot be used), filled only with the item's
    signed label and the signed text of the told value. None when no phrase file has the template."""
    for lang in dict.fromkeys((language, "tr")):
        try:
            found = cached_phrases(directory, lang)
        except PhraseFileError:
            continue
        template = next((p.text for p in found.phrases if p.id == TOLD_CONFIRM), None)
        if template is not None:
            return template.replace("{label}", label).replace("{value}", value)
    return None


#: Pack revision 22 (sign-off item SC8): the check of a told "no" on a yes/no item that is no red flag.
TOLD_CONFIRM_ABSENT = "told_confirm_absent"


def _lower_first(label: str, language: str) -> str:
    """The label with its first letter in lower case, as the read-back of revision 20 ("İ" → "i" in
    Turkish, never the dotless "ı" Python gives "I")."""
    if not label or (len(label) > 1 and label[1].isupper()):
        return label  # an acronym ("KOAH")
    first = label[0]
    if language == "tr":
        first = {"İ": "i", "I": "ı"}.get(first, first.lower())
    else:
        first = first.lower()
    return first + label[1:]


def told_absent_text(directory: Path, language: str, label: str) -> str | None:
    """Pack revision 22 (sign-off item SC8): "Anlattığınıza göre {label} yok, doğru mu?" in ``language``
    (Turkish when that language's phrases cannot be used), with the item's signed label, first letter in
    lower case. None when no phrase file has the template."""
    for lang in dict.fromkeys((language, "tr")):
        try:
            found = cached_phrases(directory, lang)
        except PhraseFileError:
            continue
        template = next((p.text for p in found.phrases if p.id == TOLD_CONFIRM_ABSENT), None)
        if template is not None:
            return template.replace("{label}", _lower_first(label, lang))
    return None


#: The signed templates of the told confirmations (the check of what the story told): owner decision 202
#: has them said by Vida. The told-list check is ``told_confirm`` too.
TOLD_CONFIRM_TEMPLATES: tuple[str, ...] = (TOLD_CONFIRM, TOLD_CONFIRM_ABSENT)
_SLOT = re.compile(r"\\\{(label|value)\\\}")


@functools.lru_cache(maxsize=16)
def _told_patterns(directory: Path, language: str) -> tuple[re.Pattern[str], ...]:
    try:
        found = cached_phrases(directory, language)
    except PhraseFileError:
        return ()
    out = []
    for phrase in found.phrases:
        if phrase.id in TOLD_CONFIRM_TEMPLATES:
            body = _SLOT.sub(".+?", re.escape(" ".join(phrase.text.split())))
            out.append(re.compile(rf"^{body}$", re.DOTALL))
    return tuple(out)


def is_told_confirm(directory: Path, language: str, text: str) -> bool:
    """Owner decision 202: ``text`` is a told confirmation built from a signed template (``told_confirm``,
    ``told_confirm_absent``) in ``language`` or in Turkish (the templates fall back to Turkish). Matched on
    the template's fixed words; the slots are the signed label and value."""
    said = " ".join(text.split())
    return any(
        p.match(said) for lang in dict.fromkeys((language, "tr")) for p in _told_patterns(directory, lang)
    )
