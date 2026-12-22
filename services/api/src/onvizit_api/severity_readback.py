"""Sim review r27 N12, owner decision of 2026-12-21 (option b): the 0-10 severity question after a told
verbal severity.

The patient told how much the complaint bothers them in words ("orta şiddette", "hafif": ``severity_verbal``,
a told fact checked at the end). The 0-10 question (``severity``) is then not asked cold: one read-back
line confirms the told severity and asks for the number, the told word filled from the fact. The number
answers ``severity`` as usual; the told verbal severity stays recorded either way.

The line is a draft (``content/overlays/severity_readback_tr.yaml``): it is used only while the switch is
on (``ONVIZIT_SEVERITY_READBACK``, default off) and the file is signed over exactly its words
(``approved_sha256``, :func:`words_sha256`). Otherwise the signed question is asked as before. The line
has no clip: it is spoken live by the session's rule (decision 103)."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from onvizit_api import voice_identity
from onvizit_api.engine_adapter import get, to_plain

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

FILE = "severity_readback_tr.yaml"
SEVERITY_ITEM = "severity"
VERBAL_ITEM = "severity_verbal"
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


def path_of(settings: Any) -> Path:
    given = str(getattr(settings, "severity_readback_path", "") or "")
    if given:
        return Path(given)
    return Path(str(getattr(settings, "packs_dir", "content/packs"))).parent / "overlays" / FILE


@lru_cache(maxsize=8)
def _load(path: str, mtime: float) -> ReadbackFile | None:
    try:
        return ReadbackFile.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, yaml.YAMLError):
        return None


def active(settings: Any) -> ReadbackFile | None:
    """The signed read-back, or None: the switch off, no file, or words not signed exactly."""
    if not getattr(settings, "severity_readback", False):
        return None
    path = path_of(settings)
    try:
        doc = _load(str(path), path.stat().st_mtime)
    except OSError:
        return None
    if doc is None or not doc.approved or doc.signoff is None or doc.approved_sha256 != words_sha256(doc):
        return None
    if SLOT not in doc.line_tr or any(SLOT not in t.line for t in doc.translations.values()):
        return None
    return doc


def line_for(doc: ReadbackFile, told: Any, language: str) -> str | None:
    """The read-back line for the told verbal severity (an option code) in ``language``; None when the
    file has no words for it or none in ``language`` (the signed 0-10 question is asked then, in the
    patient's language: never a Turkish line instead)."""
    texts = doc.texts(language)
    if texts is None or not isinstance(told, str) or told not in texts[1]:
        return None
    return texts[0].replace(SLOT, texts[1][told])


def overlay(svc: BoothService, loaded: Loaded, state: dict[str, Any]) -> None:
    """The 0-10 severity question on screen, with a verbal severity told and still to check: asked with
    the read-back line (signed words only), never the cold question."""
    q = state.get("question")
    if state.get("screen") != "question" or not isinstance(q, dict) or q.get("item_id") != SEVERITY_ITEM:
        return
    doc = active(svc.s.settings)
    if doc is None:
        return
    pending = to_plain(get(loaded.state, "pending_confirmations")) or []
    told = next((f.get("value") for f in pending if f.get("item_id") == VERBAL_ITEM), None)
    language = svc.language_of(loaded)
    words = line_for(doc, told, language)
    if words is None:
        return
    spoken, _ = voice_identity.session_line(svc, loaded, None, language)
    q |= {
        "text_tr": words,
        "clip_url": None,
        "clip_sha256": None,
        "speaker": spoken.speaker,
        "confirm_tr": None,
        "readback": VERBAL_ITEM,
    }
