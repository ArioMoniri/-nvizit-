"""Cache key and file layout for mascot videos.

A line video is identified by the hash of the spoken text, the language, the fingerprint of the voice that
rendered its audio, the speaking rate baked into that audio, the animation state, the expression and the
character revision. Change any of them and the key changes, so a stale video is never played with a new
voice: the lookup simply misses and the booth falls back (``onvizit_protocols.mascot_states``).

Layout, relative to the mascot file root (file names carry hashes and closed-set names only):

    mascot/<rev>/poster.<expression>.webp              rest pose, also the video poster
    mascot/<rev>/plate.speaking.<expression>.mp4       silent input for the lip-sync step, never shown
    mascot/<rev>/loop.<state>[.<expression>].mp4       silent loop or one-shot
    mascot/<rev>/lines/<key[:2]>/<key>.mp4             one line
"""

from __future__ import annotations

import re

from onvizit_protocols.expression import EXPRESSIONS
from onvizit_protocols.mascot_states import LOOP_STATES, MascotState

from onvizit_inference.hashing import sha256_json

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_REV_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")
_LANG_RE = re.compile(r"^[a-z]{2,3}$")
_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{8,64}$")
RATE_MIN, RATE_MAX = 0.5, 2.0
PREFIX = "mascot/"
_STATES = frozenset(s.value for s in MascotState)
_LOOPS = frozenset(s.value for s in LOOP_STATES)


def format_rate(rate: float | str) -> str:
    """Two decimals, so 1, 1.0 and "1.00" are the same rate."""
    value = float(rate)
    if not RATE_MIN <= value <= RATE_MAX:
        raise ValueError(f"rate {value} is outside [{RATE_MIN}, {RATE_MAX}]")
    return f"{value:.2f}"


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise ValueError(f"bad {what}")


def _rev(character_rev: str) -> str:
    _need(bool(_REV_RE.match(character_rev)), "character revision")
    return character_rev


def _expression(expression: str) -> str:
    _need(expression in EXPRESSIONS, "expression")
    return expression


def key_fields(
    *,
    text_sha256: str,
    language: str,
    voice_fingerprint: str,
    rate: float | str,
    state: str,
    expression: str,
    character_rev: str,
) -> dict[str, str]:
    _need(bool(SHA_RE.match(text_sha256)), "text hash")
    _need(bool(_LANG_RE.match(language)), "language")
    _need(bool(_FINGERPRINT_RE.match(voice_fingerprint)), "voice fingerprint")
    _need(state in _STATES, "state")
    return {
        "text_sha256": text_sha256,
        "language": language,
        "voice_fingerprint": voice_fingerprint,
        "rate": format_rate(rate),
        "state": state,
        "expression": _expression(expression),
        "character_rev": _rev(character_rev),
    }


def video_key(**fields: str | float) -> str:
    """sha256 of the canonical JSON of the seven key fields (see ``key_fields``)."""
    return sha256_json(key_fields(**fields))  # type: ignore[arg-type]


def line_object_key(character_rev: str, key: str) -> str:
    _need(bool(SHA_RE.match(key)), "video key")
    return f"{PREFIX}{_rev(character_rev)}/lines/{key[:2]}/{key}.mp4"


def master_object_key(character_rev: str, key: str, digest: str, ext: str = "mp4") -> str:
    """Where a line video's master is kept (owner decision 110): the provider's original download, or a
    copy scaled to the chosen quality. Content-addressed, outside ``lines/`` (the booth's copies)."""
    _need(bool(SHA_RE.match(key)) and bool(SHA_RE.match(digest)), "video key")
    _need(ext in ("mp4", "mov", "webm"), "master extension")
    return f"{PREFIX}{_rev(character_rev)}/masters/{key[:2]}/{key}.{digest[:16]}.{ext}"


def loop_object_key(character_rev: str, state: str, expression: str = "") -> str:
    _need(state in _LOOPS, "loop state")
    suffix = f".{_expression(expression)}" if expression else ""
    return f"{PREFIX}{_rev(character_rev)}/loop.{state}{suffix}.mp4"


def plate_object_key(character_rev: str, expression: str) -> str:
    return f"{PREFIX}{_rev(character_rev)}/plate.speaking.{_expression(expression)}.mp4"


def poster_object_key(character_rev: str, expression: str) -> str:
    return f"{PREFIX}{_rev(character_rev)}/poster.{_expression(expression)}.webp"
