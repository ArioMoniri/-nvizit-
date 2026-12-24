"""Every scripted line with where it comes from, for expression tagging and video eligibility.

The same walk as the audio build (``clipbuild.collect_texts``): every ``text_tr`` in the packs and the
fixed booth phrases, templates excluded, and the signed overlay lines, so the two builds always see the
same set of texts. Here each text also keeps its sources (pack item metadata or phrase kind), which
is all the tagging rules read.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml
from onvizit_protocols import PackRegistry
from onvizit_protocols.dialogue import VELA_PHRASES
from onvizit_protocols.expression import LineSource, combine_expressions, expression_for
from onvizit_protocols.mascot_states import video_eligible
from onvizit_protocols.open_prompts import OPENING_ITEM
from onvizit_protocols.overlay_texts import signed_overlay_texts

# When one text is spoken in several places, the class it is planned and counted under.
_CLASS_ORDER = ("phrase", "red_script", "clarify_template", "question", "option", "other")


@dataclass
class Line:
    text: str
    sources: list[LineSource] = field(default_factory=list)


def expression_of(line: Line) -> str:
    return combine_expressions(expression_for(s) for s in line.sources)


def eligible(line: Line) -> bool:
    return any(video_eligible(s) for s in line.sources)


#: The spoken fields, the same as the audio build's (``clipbuild._SPOKEN_KEYS``).
_SPOKEN_KEYS = frozenset({"text_tr", "text_proxy_tr", "text_told_tr", "text_told_proxy_tr"})


def line_class(line: Line) -> str:
    origins = {s.origin for s in line.sources if video_eligible(s)} or {s.origin for s in line.sources}
    return next(c for c in _CLASS_ORDER if c in origins)


def _walk(node: Any, ctx: LineSource, out: dict[str, Line]) -> None:
    if isinstance(node, dict):
        if node.get("template") is True:
            return  # filled in per session, never pre-rendered
        if node.get("id") in VELA_PHRASES and "text_tr" in node:
            return  # Vela's lines (owner decisions 103-105): off screen, never lip-synced
        for key, value in node.items():
            # ``text_proxy_tr``: the relative's wording of a question (pack revision 20, sign-off item
            # 7), spoken like the question itself; ``text_told_tr``/``text_told_proxy_tr``: the told
            # confirmations of decision 152 (pack revisions 33 and 38), as the audio build collects them.
            if key in _SPOKEN_KEYS and isinstance(value, str) and value.strip():
                out.setdefault(value, Line(value)).sources.append(ctx)
            elif key == "options" and ctx.origin == "question":
                _walk(value, replace(ctx, origin="option"), out)
            else:
                _walk(value, ctx, out)
    elif isinstance(node, list):
        for value in node:
            _walk(value, ctx, out)


def _item_source(item: dict[str, Any], origin: str = "question") -> LineSource:
    return LineSource(
        origin,
        kind=str(item.get("kind") or ""),
        section=str(item.get("section") or ""),
        module=str(item.get("module") or ""),
        red_flag=item.get("red_flag") is True,
        ref=str(item.get("id") or ""),
    )


def _clarify_source(item_id: str, items: dict[str, list[dict[str, Any]]]) -> LineSource:
    """A clarify template takes the metadata of the item it re-asks; if several packs define that id,
    the careful reading wins."""
    found = items.get(item_id) or [{}]
    careful = next((i for i in found if i.get("red_flag") is True), None)
    careful = careful or next((i for i in found if i.get("section") == "warning_signs"), found[0])
    return replace(_item_source(careful, "clarify_template"), ref=item_id)


def _dicts(node: Any) -> list[dict[str, Any]]:
    return [n for n in node if isinstance(n, dict)] if isinstance(node, list) else []


def collect_lines(packs_dir: Path, phrase_files: Iterable[Path]) -> dict[str, Line]:
    """text_tr → line with its sources."""
    files = sorted([*packs_dir.rglob("*.yaml"), *packs_dir.rglob("*.yml")]) if packs_dir.is_dir() else []
    docs = [
        doc
        for path in [*files, *phrase_files]
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict)
    ]
    items: dict[str, list[dict[str, Any]]] = {}
    for doc in docs:
        for item in _dicts(doc.get("items")):
            items.setdefault(str(item.get("id") or ""), []).append(item)
    out: dict[str, Line] = {}
    for doc in docs:
        for key, value in doc.items():
            if key == "items" and isinstance(value, list):
                for item in value:
                    _walk(item, _item_source(item) if isinstance(item, dict) else LineSource("other"), out)
            elif key == "clarify_templates" and isinstance(value, list):
                for entry in value:
                    item_id = str(entry.get("item_id") or "") if isinstance(entry, dict) else ""
                    _walk(entry, _clarify_source(item_id, items), out)
            elif key == "red_scripts":
                _walk(value, LineSource("red_script"), out)
            elif key == "phrases" and isinstance(value, list):
                for phrase in value:
                    source = (
                        LineSource(
                            "phrase", kind=str(phrase.get("kind") or ""), ref=str(phrase.get("id") or "")
                        )
                        if isinstance(phrase, dict)
                        else LineSource("other")
                    )
                    _walk(phrase, source, out)
            elif key == "text_tr" and isinstance(value, str) and value.strip():
                out.setdefault(value, Line(value)).sources.append(LineSource("other"))
            else:
                _walk(value, LineSource("other"), out)
    if (packs_dir.parent / "overlays").is_dir():
        for text, labels in signed_overlay_texts(PackRegistry.load(packs_dir)).items():
            line = out.setdefault(text, Line(text))
            line.sources.extend(_overlay_source(label, items) for label in labels)
    return out


def _overlay_source(label: str, items: dict[str, list[dict[str, Any]]]) -> LineSource:
    """The source of a signed overlay line (``overlay:<file>.<key>``): the metadata of the pack item it
    rewords (the opening prompt rewords ``chief_complaint``), an option label as an option."""
    parts = label.removeprefix("overlay:").split(".")
    item_id = {"open_prompts": OPENING_ITEM, "answerer": parts[1]}.get(parts[0])
    if item_id is None:
        return LineSource("question", kind="free_text", ref=parts[0])
    found = (items.get(item_id) or [{}])[0]
    return _item_source(found, "option" if "child_options" in parts else "question")
