"""The signed Turkish overlay texts the booth speaks as the host (owner decision 103): one list for the
clip build, the manifest gate and the static speech set.

Read through the same loaders and sign-off gates the engine uses, so a draft, an edited entry or a stale
source is never listed:

* the department opening prompts and the follow prompts (RB-22, ``registry.open_prompts``:
  ``content/overlays/open_prompts_tr.yaml`` and ``open_prompts_follow_tr.yaml``);
* the parent and child wordings of the paediatric questions and the child option labels (RB-47,
  ``registry.answerer_wordings``: ``content/overlays/answerer_wording_tr.yaml``);
* the fixed lines of the previous-visit context questions (RB-46,
  ``content/phrases/context_questions_tr.yaml``) that have no slot to fill: only from a signed file.

Vela's lines (``dialogue.VELA_PHRASES``) are never here: none of these sources holds one.
"""

from __future__ import annotations

from pathlib import Path

from . import context_questions as cq
from .registry import PackRegistry

__all__ = ["signed_overlay_texts"]


def _add(out: dict[str, list[str]], text: str | None, source: str) -> None:
    if isinstance(text, str) and text.strip() and source not in out.setdefault(text, []):
        out[text].append(source)


def signed_overlay_texts(registry: PackRegistry, phrases_dir: Path | None = None) -> dict[str, list[str]]:
    """Turkish text → its sources (``overlay:<file>.<key>``), for the signed and active overlays only."""
    out: dict[str, list[str]] = {}
    active = registry.open_prompts
    for code, text in sorted(active.prompts.items()):
        _add(out, text, f"overlay:open_prompts.{code}")
    for code, follows in sorted(active.follow.items()):
        for n, follow in enumerate(follows, 1):
            _add(out, follow.prompt_tr, f"overlay:open_prompts_follow.{code}.{n}")
    words = registry.answerer_wordings
    for who, texts in (("parent", words.parent), ("child", words.child)):
        for item_id, text in sorted(texts.items()):
            _add(out, text, f"overlay:answerer.{item_id}.{who}")
    for item_id, labels in sorted(words.child_options.items()):
        for code, text in sorted(labels.items()):
            _add(out, text, f"overlay:answerer.{item_id}.child_options.{code}")
    where = phrases_dir or registry.phrases_dir
    frames_file = where / cq.FRAMES_FILE if where is not None else None
    if frames_file is not None and frames_file.is_file():
        frames = cq.load_frames(frames_file)
        if frames.signed:
            for key, text in sorted(frames.questions.items()):
                if not cq.has_slots(text):
                    _add(out, text, f"overlay:context_questions.{key}")
            _add(out, frames.why, "overlay:context_questions.why")
    return out
