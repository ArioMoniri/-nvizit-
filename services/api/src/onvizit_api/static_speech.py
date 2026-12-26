"""The signed static speech set: texts the booth may have spoken without the AI / cross-border consent.

Speech is rendered by a provider abroad, so session text (chat bubbles, the read-back) needs that
consent (owner decisions on gaps G3 and G14, 2026-12-14). Without it only fixed, signed texts are
spoken: the booth phrases (content/phrases, not the templates filled per session), the pack texts
(questions, options, clarify texts, RED scripts in content/packs and their translations) and the signed,
active Turkish overlay lines (``onvizit_protocols.overlay_texts``: the texts the clip build renders). None of
them carries anything of the patient.
"""

from __future__ import annotations

import logging
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from onvizit_api import languages

logger = logging.getLogger("onvizit.api")

_READBACK = "overlay:severity_readback."


def norm(text: str) -> str:
    return " ".join(text.split())


def _walk_text_tr(node: Any, out: set[str]) -> None:
    if isinstance(node, dict):
        if node.get("template") is True:
            return
        for key, value in node.items():
            if key == "text_tr" and isinstance(value, str) and value.strip():
                out.add(norm(value))
            else:
                _walk_text_tr(value, out)
    elif isinstance(node, list):
        for value in node:
            _walk_text_tr(value, out)


def _translation(doc: dict[str, Any], out: set[str]) -> None:
    for item in (doc.get("items") or {}).values():
        if not isinstance(item, dict):
            continue
        texts = [item.get("text"), item.get("clarify"), *(item.get("options") or {}).values()]
        out.update(norm(t) for t in texts if isinstance(t, str) and t.strip())
    for text in (doc.get("red_scripts") or {}).values():
        if isinstance(text, str) and text.strip():
            out.add(norm(text))


def _yaml_docs(path: Path) -> list[Any]:
    try:
        return list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError):
        logger.warning("static_speech_file_unreadable")
        return []


@cache
def _texts(packs_dir: str, phrases_dir: str, language: str) -> frozenset[str]:
    from onvizit_protocols.phrases import load_phrases

    out: set[str] = set()
    try:
        out.update(norm(p.text) for p in load_phrases(Path(phrases_dir), language).phrases if not p.template)
    except (OSError, ValueError):
        logger.warning("static_speech_phrases_unreadable")
    packs = Path(packs_dir)
    if packs.is_dir():
        if language == "tr":
            for path in sorted([*packs.glob("*.yaml"), *packs.glob("*.yml")]):
                for doc in _yaml_docs(path):
                    _walk_text_tr(doc, out)
            out.update(_overlay_texts(packs, Path(phrases_dir)))
        else:
            for path in sorted((packs / "i18n" / language).glob("*.yaml")):
                for doc in _yaml_docs(path):
                    if isinstance(doc, dict):
                        _translation(doc, out)
            out.update(_translated_overlay_texts(packs, language))
    return frozenset(out)


def _translated_overlay_texts(packs: Path, language: str) -> set[str]:
    """The signed, active overlay lines of ``language`` (owner decision 144): the RB-22 prompts as the
    session reads them and the RB-47 parent and child wordings, both forms of the Arabic child lines."""
    if not (packs.parent / "overlays").is_dir():
        return set()
    from onvizit_protocols import PackRegistry

    try:
        registry = PackRegistry.load(packs)
    except (OSError, ValueError):
        logger.warning("static_speech_overlays_unreadable")
        return set()
    out = {
        norm(registry.localized(code, language).clips["item:chief_complaint:text"].text)
        for code in registry.open_prompts.translated
        if language in registry.open_prompts.translated[code]
    }
    for words in (registry.answerer_wordings.translated.get(language) or {}).values():
        texts = [words.parent, words.child, words.child_f, words.child_help, words.child_help_f]
        out.update(norm(t) for t in texts if t)
    return out


def _overlay_texts(packs: Path, phrases_dir: Path) -> set[str]:
    """The signed, active overlay lines (RB-22 prompts, RB-47 wordings, RB-46 fixed lines), the same list
    the clip build renders (``onvizit_protocols.overlay_texts``)."""
    if not (packs.parent / "overlays").is_dir():
        return set()
    from onvizit_protocols import PackRegistry
    from onvizit_protocols.overlay_texts import signed_overlay_texts

    try:
        texts = signed_overlay_texts(PackRegistry.load(packs), phrases_dir)
    except (OSError, ValueError):
        logger.warning("static_speech_overlays_unreadable")
        return set()
    # The N12 read-back lines are static only while the API's own switch is on too (:func:`is_static`).
    return {norm(t) for t, sources in texts.items() if not all(s.startswith(_READBACK) for s in sources)}


def is_static(settings: Any, language: str, text: str) -> bool:
    """True when ``text`` is a signed static text of ``language``. Sim review r27 N12: the severity
    read-back line, once signed and switched on, filled with each of its own words (never the patient's)."""
    if norm(text) in _texts(str(settings.packs_dir), str(languages.phrases_dir(settings)), language):
        return True
    from onvizit_api import severity_readback

    doc = severity_readback.active(settings)
    if doc is None:
        return False
    texts = doc.texts(language)
    return texts is not None and norm(text) in {
        norm(line) for code in texts[1] if (line := severity_readback.line_for(doc, code, language))
    }
