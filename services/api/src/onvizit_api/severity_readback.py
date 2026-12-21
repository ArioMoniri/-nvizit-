"""Sim review r27 N12, owner decision of 2026-12-21 (option b): the 0-10 severity question after a told
verbal severity.

The patient told how much the complaint bothers them in words ("orta şiddette", "hafif": ``severity_verbal``,
a told fact checked at the end). The 0-10 question (``severity``) is then not asked cold: one read-back
line confirms the told severity and asks for the number, the told word filled from the fact. The number
answers ``severity`` as usual; the told verbal severity stays recorded either way.

The line is a draft (``content/overlays/severity_readback_tr.yaml``): it is used only while the switch is
on (``ONVIZIT_SEVERITY_READBACK``, default off) and the file is signed over exactly its words
(``approved_sha256``, :func:`words_sha256`). Otherwise the signed question is asked as before. Each filled
line has Viva's rendered clip (owner decisions 103, 120); without one it is spoken live by Vela."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.severity_readback import (
    FILE,
    SLOT,
    ReadbackFile,
    Translation,
    line_for,
    signed,
    words_sha256,
)
from onvizit_protocols.severity_readback import load as _read

from onvizit_api import voice_identity
from onvizit_api.engine_adapter import get, to_plain

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

__all__ = ["FILE", "SLOT", "ReadbackFile", "Translation", "active", "line_for", "overlay", "words_sha256"]

SEVERITY_ITEM = "severity"
VERBAL_ITEM = "severity_verbal"


def path_of(settings: Any) -> Path:
    given = str(getattr(settings, "severity_readback_path", "") or "")
    if given:
        return Path(given)
    return Path(str(getattr(settings, "packs_dir", "content/packs"))).parent / "overlays" / FILE


@lru_cache(maxsize=8)
def _load(path: str, mtime: float) -> ReadbackFile | None:
    return _read(Path(path))


def active(settings: Any) -> ReadbackFile | None:
    """The signed read-back, or None: the switch off, no file, or words not signed exactly."""
    if not getattr(settings, "severity_readback", False):
        return None
    path = path_of(settings)
    try:
        doc = _load(str(path), path.stat().st_mtime)
    except OSError:
        return None
    return signed(doc)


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
    # Owner decisions 103 and 120: each filled line is a fixed signed text with Viva's rendered clip, keyed
    # by its text hash like any signed overlay line; without one, Vela says it live.
    sha = clip_sha256(normalise_clip_text(words, language), language)
    spoken, clip = voice_identity.session_line(svc, loaded, sha, language)
    q |= {
        "text_tr": words,
        "clip_url": clip,
        "clip_sha256": sha if clip else None,
        "speaker": spoken.speaker,
        "confirm_tr": None,
        "readback": VERBAL_ITEM,
    }
