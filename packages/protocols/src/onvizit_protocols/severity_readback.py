"""Sim review r27 N12 (owner decisions 120): the words of the severity read-back line
(``content/overlays/severity_readback_tr.yaml``), one reader for the API and the clip build.

The line confirms a told verbal severity and asks for the 0-10 number; ``{derece}`` is filled with the
file's own word for the told option code (never the patient's words), so each filled line is a fixed,
signed text. :func:`signed` gives the file only when it is approved with a sign-off over exactly its
words (:func:`words_sha256`) and every line carries the slot. The API adds its runtime switch
(``onvizit_api.severity_readback.active``).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "FILE",
    "SLOT",
    "ReadbackFile",
    "Translation",
    "filled_lines",
    "line_for",
    "load",
    "signed",
    "words_sha256",
]

FILE = "severity_readback_tr.yaml"
SLOT = "{derece}"


class Translation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    line: str
    words: dict[str, str]


class ReadbackFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    overlay_version: int
    language: str
    approved: bool = False
    signoff: dict[str, Any] | None = None
    approved_sha256: str | None = None
    line_tr: str = Field(min_length=1)
    words_tr: dict[str, str]
    translations: dict[str, Translation] = Field(default_factory=dict)

    def texts(self, language: str) -> tuple[str, dict[str, str]] | None:
        if language == "tr":
            return self.line_tr, self.words_tr
        t = self.translations.get(language)
        return (t.line, t.words) if t is not None else None


def words_sha256(doc: ReadbackFile) -> str:
    """Hash of the words to sign: the line, its fill words and their translations (NFC)."""
    words = {
        "line_tr": doc.line_tr,
        "words_tr": dict(sorted(doc.words_tr.items())),
        "translations": {
            k: {"line": t.line, "words": dict(sorted(t.words.items()))}
            for k, t in sorted(doc.translations.items())
        },
    }
    canon = unicodedata.normalize("NFC", json.dumps(words, ensure_ascii=False, sort_keys=True))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load(path: Path) -> ReadbackFile | None:
    """The file, or None when it is missing or malformed."""
    try:
        return ReadbackFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, yaml.YAMLError):
        return None


def signed(doc: ReadbackFile | None) -> ReadbackFile | None:
    """``doc`` only when approved with a sign-off over exactly its words, the slot in every line."""
    if doc is None or not doc.approved or doc.signoff is None or doc.approved_sha256 != words_sha256(doc):
        return None
    if SLOT not in doc.line_tr or any(SLOT not in t.line for t in doc.translations.values()):
        return None
    return doc


def line_for(doc: ReadbackFile, told: Any, language: str) -> str | None:
    """The read-back line for the told verbal severity (an option code) in ``language``; None when the
    file has no words for it or none in ``language`` (the signed 0-10 question is asked then, in the
    patient's language: the read-back is always in the patient's language, never a Turkish line instead)."""
    texts = doc.texts(language)
    if texts is None or not isinstance(told, str) or told not in texts[1]:
        return None
    return texts[0].replace(SLOT, texts[1][told])


def filled_lines(doc: ReadbackFile, language: str) -> dict[str, str]:
    """Option code → the line filled with the file's own word (every line the booth can say)."""
    texts = doc.texts(language)
    if texts is None:
        return {}
    return {code: line for code in sorted(texts[1]) if (line := line_for(doc, code, language))}
