"""The deterministic lanes of ``POST /answers/{item_id}/interpret`` (``BoothService.interpret``), in its
order, for the reader tests: the reader (``understand``), then a side question or a question put back to
the staff (``dialogue.side_question``, ``dialogue.question_back``) with the answer said beside it, then an
off-topic remark or narrative (``dialogue.off_topic``, ``understand.off_topic_narrative``), then the
keyword reader (``keyword_fallback``) when nothing was read. The model lane is left out: on site it never
answered in time (on-site round 17), so this is what the patient got."""

from __future__ import annotations

from typing import Any

from onvizit_protocols import dialogue
from onvizit_protocols import understand as reader
from onvizit_protocols.answer_support import ItemTerms, keyword_fallback


def lanes(item: ItemTerms, text: str, lexicon: Any = None) -> tuple[str, tuple[tuple[Any, str], ...]]:
    """(outcome, ((value, confidence), …)): outcome is the intent ("side_question", "off_topic",
    "why_asked", …), "abstain:<kind>", "answer" (candidates read) or "none" (asked again)."""
    got = reader.understand(item, text, (), lexicon)
    intent, abstain = got.intent, got.abstain
    found = tuple((u.value, u.confidence) for u in got.candidates)
    why = intent == "why_asked" and dialogue.asks_why(text)
    if got.premise is None and intent in (None, "why_asked") and not why:
        topic = dialogue.side_question(text)
        narrative = getattr(reader, "off_topic_narrative", None)
        if topic is None and intent is None:
            if dialogue.off_topic(text) or (narrative is not None and narrative(item, text)):
                return "off_topic", ()
        question_back = getattr(dialogue, "question_back", None)
        if topic is None and abstain != "question" and question_back is not None:
            topic = question_back(text)
        if topic is not None:
            rest = dialogue.answer_part(text)
            beside: tuple[tuple[Any, str], ...] = ()
            if rest and rest != text.strip():
                part = reader.understand(item, rest, (), lexicon)
                if part.intent is None and part.abstain is None and not part.corrects_item:
                    beside = tuple((u.value, "needs_check") for u in part.candidates)
            return "side_question", beside
    if intent is not None:
        return intent, found
    if found:
        return "answer", found
    if abstain is not None:
        return f"abstain:{abstain}", ()
    kept = tuple((c.value, "needs_check") for c in keyword_fallback(item, text))
    return ("answer", kept) if kept else ("none", ())


def values(item: ItemTerms, text: str, lexicon: Any = None) -> list[Any]:
    """The values the booth would offer (none for an intent other than ``why_asked``)."""
    outcome, found = lanes(item, text, lexicon)
    return [v for v, _ in found] if outcome in ("answer", "why_asked", "side_question") else []
