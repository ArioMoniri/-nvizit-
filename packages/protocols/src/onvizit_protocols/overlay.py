"""Approved wording overlays: the one seam through which wording changed in the admin panel reaches a
patient.

The signed packs stay the source of truth. An overlay replaces the wording of one text of one department
in one language, and nothing else: it is applied to the :class:`~onvizit_protocols.i18n.LocalizedPack`
(the text view the engine shows and speaks from) and never to the compiled pack, so ids, rules, red-flag
marks, thresholds, option codes and the pack hash cannot change. The clip key of an overlaid text is the
hash of the new text, so audio rendered for the old wording is never played for the new one.

An overlay names the hash of the signed text it replaces. When the signed text is no longer that text (the
pack was re-signed with other wording), the overlay no longer applies and the signed text is used.

Only approved overlays are ever handed to :meth:`PackRegistry.set_overlays`; a draft lives in the
database of the service that edits it and is never loaded here.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from .compiler import CompiledPack
from .i18n import LANGUAGES, LocalClip, LocalizedPack, localized_clip

__all__ = [
    "FIELDS",
    "MAX_TEXT_LENGTH",
    "Overlay",
    "OverlayKey",
    "apply_overlays",
    "editable_keys",
    "parse_key",
    "text_problem",
    "text_sha256",
]

#: The wordings of an item an overlay may replace. A RED script, a triage text, a label, a unit and a
#: section title are not among them.
FIELDS = ("text", "help", "why", "simple", "proxy", "variant", "option", "clarify")
MAX_TEXT_LENGTH = 600
_ID = r"[a-z][a-z0-9_]{0,63}"
_KEY = re.compile(
    rf"^(?:item:(?P<item>{_ID}):(?:(?P<plain>text|help|why|simple|proxy)|variant:(?P<variant>[0-9]{{1,2}})"
    rf"|option:(?P<option>{_ID}))|clarify:(?P<clarify>{_ID}))$"
)
_FORBIDDEN = re.compile(r"[<>{}\x00-\x1f\x7f]")


@dataclass(frozen=True)
class OverlayKey:
    """One wording of one item: ``field`` is one of :data:`FIELDS`; ``part`` is the option code or the
    variant number, else empty."""

    item_id: str
    field: str
    part: str = ""


@dataclass(frozen=True)
class Overlay:
    department: str
    language: str
    #: The clip key of the wording (``item:<id>:text``, ``item:<id>:option:<code>``, ``clarify:<id>`` …).
    key: str
    #: :func:`text_sha256` of the signed text this wording replaces.
    signed_sha256: str
    text: str


def text_sha256(text: str) -> str:
    """Hash of a wording as written (NFC), used to tie a draft and a sign-off to exact texts."""
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()


def parse_key(key: str) -> OverlayKey | None:
    """The item and field an overlay key names; None for anything an overlay may not touch."""
    m = _KEY.match(key)
    if m is None:
        return None
    if m["clarify"]:
        return OverlayKey(m["clarify"], "clarify")
    if m["plain"]:
        return OverlayKey(m["item"], m["plain"])
    if m["variant"] is not None:
        return OverlayKey(m["item"], "variant", m["variant"])
    return OverlayKey(m["item"], "option", m["option"])


def editable_keys(pack: CompiledPack) -> tuple[str, ...]:
    """Every wording of ``pack`` an overlay may replace, in pack order. A derived item is never asked and
    has no editable wording."""
    return tuple(
        key
        for key in pack.clips
        if (parsed := parse_key(key)) is not None and not pack.is_derived(parsed.item_id)
    )


def text_problem(text: str) -> str | None:
    """Why ``text`` may not be an overlay wording (a closed code), or None. The same form rules as a pack
    text: one line, 1 to 600 characters, at most one question mark, no markup or placeholder."""
    if not isinstance(text, str) or not text.strip():
        return "empty"
    if len(text) > MAX_TEXT_LENGTH:
        return "too_long"
    if text != text.strip() or _FORBIDDEN.search(text):
        return "bad_characters"
    if sum(text.count(mark) for mark in "?؟") > 1:
        return "several_questions"
    return None


def _usable(overlay: Overlay, loc: LocalizedPack, keys: frozenset[str]) -> bool:
    signed = loc.clips.get(overlay.key)
    return (
        overlay.language == loc.language
        and overlay.language in LANGUAGES
        and overlay.key in keys
        and signed is not None
        and text_sha256(signed.text) == overlay.signed_sha256
        and text_problem(overlay.text) is None
    )


def apply_overlays(pack: CompiledPack, loc: LocalizedPack, overlays: Iterable[Overlay]) -> LocalizedPack:
    """``loc`` (the signed texts of ``pack`` in one language) with the usable overlays applied.

    An overlay for another department or language, for a key that is not an editable wording of this
    pack, for a signed text that has changed since, or with a text that breaks the form rules is passed
    over. With nothing to apply ``loc`` itself is returned."""
    keys = frozenset(editable_keys(pack))
    chosen = {o.key: o for o in overlays if o.department == pack.department_code and _usable(o, loc, keys)}
    if not chosen:
        return loc
    clips: dict[str, LocalClip] = dict(loc.clips)
    help_: dict[str, str] = dict(loc.help)
    why: dict[str, str] = dict(loc.why)
    options: dict[str, Mapping[str, str]] = dict(loc.options)
    for key, overlay in chosen.items():
        parsed = parse_key(key)
        assert parsed is not None  # noqa: S101 - _usable checked the key
        clips[key] = localized_clip(overlay.text, loc.language)
        if parsed.field == "help":
            help_[parsed.item_id] = overlay.text
        elif parsed.field == "why":
            why[parsed.item_id] = overlay.text
        elif parsed.field == "option":
            options[parsed.item_id] = {**options[parsed.item_id], parsed.part: overlay.text}
    return replace(loc, clips=clips, help=help_, why=why, options=options)
