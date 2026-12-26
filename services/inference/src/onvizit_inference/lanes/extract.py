"""Extraction lane: narrative → candidate facts for patient confirmation (P1, P2).

* The narrative is anonymised before it leaves the service (``pii.scrub``).
* A value is kept only if its quote holds the words that state it (``answer_support.supports``):
  "basim agriyo" yields the complaint, never an onset or a severity the patient did not say.
* Output is JSON-schema constrained: ``item_id`` is an enum over the catalogue.
* The model returns a verbatim ``quote`` per fact (models count characters badly); the server
  locates the quote in the text it sent, maps it back to the original text and emits character
  spans. Facts whose quote cannot be found, that touch a redacted identifier, or whose value does
  not fit the item kind are dropped.
* A yes/no "no" is kept only when its quote holds a negation, an "unknown" only when it holds an
  uncertainty cue, in the session language (``lanes.polarity``): an item the patient never
  mentioned is not proposed as "no" or "unknown".
* Deterministic guards (``lanes.guards``) then drop a "no" whose quote does not name the item in
  its negated clause (an "unknown" likewise in its uncertain clause), a second "no" (or "unknown")
  from the same span, any "no" or "unknown" on a red flag, a "yes" that does
  not name the item, and facts about another person ("babam şeker hastası"); a Turkish free-text
  value is the normalised quote unless the model's value is the patient's own words.
* A weight lost or gained ("altı kilo vermek") is never the body weight, and "başım dönüyo" (dizziness)
  is never the head as a pain site (sim review r5, R5-M4 and R5-m12).
* A catalogue longer than ``extract_fanout_items`` (off in the cloud profile) is read in parallel
  chunks against the same text, each call naming only the items it was shown; the answers are merged
  before the gates above run. An item named by a chunk that was not shown it is dropped, and so is an
  item two chunks give different values for (``chunk_conflict``). A chunk that fails or is late is
  left out and the result is marked ``partial``; the booth then asks those questions as usual. At most
  ``extract_fanout_parallel`` chunks (on-prem 2) are asked at once.
* Sim review r31 F2: every call sends the lane's output token budget (``model.max_output.extraction``,
  256 by default; the opening story, which names many items, gets four times it, at most 1,500) and a
  schema whose lists are no longer than they can be: at most one fact per item shown, and a reply
  (``origin="reply"``: the words of one answer) at most :data:`MAX_REPLY_FACTS` facts with shorter quotes.
  An answer cut at the budget (``finish_reason: length``) keeps the complete facts written before the cut;
  with none, the lane asks once more for fewer and shorter facts. A cut answer is never waited out.
* The model can only propose ``YELLOW_REVIEW`` candidates. RED/YELLOW never come from here: triage
  levels are produced exclusively by the rules engine over confirmed answers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from onvizit_protocols import item_vocab as _vocab
from onvizit_protocols.answer_support import Support, supports
from onvizit_protocols.narrative_fill import (
    is_medicine_item,
    medicine_clauses,
    merge_medicine_text,
    site_unsupported,
)
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish, within
from onvizit_inference.lanes.guards import (
    ago_unanchored,
    as_needed_not_regular,
    clauses,
    has_terms,
    head_is_dizziness,
    height_tail,
    is_negative,
    is_pediatric,
    is_unknown,
    negated_term_score,
    other_person,
    term_score,
    tokens,
    turkish_free_text,
    uncertain_term_score,
    weight_change,
    yes_cue_missing,
)
from onvizit_inference.lanes.polarity import has_negation, has_uncertainty, polarity_drop_reason
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.pii import ScrubResult, scrub, tr_lower
from onvizit_inference.prompts import Prompt, load_prompt

YES_NO = {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"}
MAX_FACTS = 40
MAX_REVIEW = 5
MAX_QUOTE = 300
MAX_VALUE = 200
#: A reply to one question (``origin="reply"``): what one answer can hold beside its own value.
MAX_REPLY_FACTS = 6
MAX_REPLY_REVIEW = 2
MAX_REPLY_QUOTE = 160
#: The opening story's budget, as a multiple of the lane's budget, and its ceiling.
NARRATIVE_TOKENS_FACTOR = 4
MAX_NARRATIVE_TOKENS = 1500
#: The second ask after an answer cut with no complete fact: fewer and shorter facts (fixed text).
SHORTER = (
    "\n\nÖnceki yanıtın uzunluk sınırında kesildi. Yalnızca en açık en fazla 3 bilgiyi ver; her alıntı "
    "hastanın sözlerinden en fazla 8 sözcük olsun. Başka hiçbir şey yazma."
)
SHORTER_FACTS = 3


class ExtractRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=20000)
    department: str = Field(min_length=1, max_length=64)
    catalogue: list[CatalogueItem] = Field(min_length=1, max_length=500)
    # Transient identifiers (patient name tokens, protocol no) used only for scrubbing.
    # Never stored or logged.
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    # Session language of the narrative. Values stay codes; free text gets a Turkish machine translation.
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    # ``reply``: the words of one answer (a few facts at most); ``narrative``: the opening story.
    origin: Literal["narrative", "reply"] = "narrative"
    # The booth's interactive budget (services/api ``model.interactive_budget_ms``) when the patient waits on
    # this reading (a reply between questions); None: the lane's own timeout (the story, decision 159).
    deadline_ms: int | None = Field(default=None, ge=100, le=120000)


log = logging.getLogger("onvizit.inference.extraction")


def extraction_schema(
    item_ids: list[str],
    *,
    max_facts: int = MAX_FACTS,
    max_review: int = MAX_REVIEW,
    max_quote: int = MAX_QUOTE,
) -> dict[str, Any]:
    """The answer's schema. Its lists are no longer than they can usefully be: one fact per item shown
    (a second fact for an item is dropped as a duplicate anyway), and ``max_facts`` at most."""
    facts = max(1, min(max_facts, len(set(item_ids))))
    return {
        "type": "object",
        "properties": {
            "facts": {
                "type": "array",
                "maxItems": facts,
                "items": {
                    "type": "object",
                    "properties": {
                        "item_id": {"type": "string", "enum": item_ids},
                        "value": {"anyOf": [{"type": "string", "maxLength": MAX_VALUE}, {"type": "number"}]},
                        "quote": {"type": "string", "minLength": 1, "maxLength": max_quote},
                        "value_tr": {"type": "string", "maxLength": MAX_VALUE},
                    },
                    "required": ["item_id", "value", "quote"],
                    "additionalProperties": False,
                },
            },
            "yellow_review_candidates": {
                "type": "array",
                "maxItems": max_review,
                "items": {
                    "type": "object",
                    "properties": {
                        "quote": {"type": "string", "minLength": 1, "maxLength": max_quote},
                        "item_id": {"anyOf": [{"type": "string", "enum": item_ids}, {"type": "null"}]},
                    },
                    "required": ["quote"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["facts", "yellow_review_candidates"],
        "additionalProperties": False,
    }


def salvage_facts(text: str) -> dict[str, Any] | None:
    """The complete fact objects of an answer cut at its token budget (``{"facts": [{…}, {…}, {"item_``):
    every object of the ``facts`` list that was written to its end, in order. None when no list starts."""
    found = re.search(r'"facts"\s*:\s*\[', text)
    if found is None:
        return None
    decoder = json.JSONDecoder()
    facts: list[Any] = []
    pos = found.end()
    while True:
        while pos < len(text) and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(text) or text[pos] != "{":
            break
        try:
            value, pos = decoder.raw_decode(text, pos)
        except ValueError:
            break  # the object the budget cut
        facts.append(value)
    return {"facts": facts, "yellow_review_candidates": []}


def locate(haystack: str, quote: str) -> tuple[int, int] | None:
    """Find ``quote`` in ``haystack``: exact, then Turkish case-insensitive, then whitespace-flexible."""
    quote = quote.strip()
    if not quote:
        return None
    idx = haystack.find(quote)
    if idx >= 0:
        return idx, idx + len(quote)
    low_hay, low_quote = tr_lower(haystack), tr_lower(quote)
    idx = low_hay.find(low_quote)
    if idx >= 0:
        return idx, idx + len(low_quote)
    tokens = low_quote.split()
    if not tokens:
        return None
    m = re.search(r"\s+".join(re.escape(t) for t in tokens), low_hay)
    return (m.start(), m.end()) if m else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and re.fullmatch(r"-?\d+(?:[.,]\d+)?", value.strip()):
        return float(value.strip().replace(",", "."))
    return None


def _fmt_number(n: float) -> str:
    return str(int(n)) if n == int(n) else f"{n:g}".replace(".", ",")


def normalise_value(item: CatalogueItem, value: Any) -> tuple[Any, str] | None:
    """Typed value and Turkish display text, or None when the value does not fit the item kind."""
    if item.kind == "yes_no":
        v = str(value).strip().lower()
        return (v, YES_NO[v]) if v in YES_NO else None
    if item.kind == "single_choice":
        options = {o.code: o.text_tr or o.code for o in item.options}
        v = str(value).strip()
        return (v, options[v]) if v in options else None
    if item.kind == "multi_choice":
        options = {o.code: o.text_tr or o.code for o in item.options}
        codes = [c.strip() for c in str(value).split(",") if c.strip()]
        if not codes or any(c not in options for c in codes):
            return None
        codes = list(dict.fromkeys(codes))
        return codes, ", ".join(options[c] for c in codes)
    if item.kind == "number":
        n = _number(value)
        if n is None or n < 0:
            return None
        unit = f" {item.unit.text_tr or item.unit.code}" if item.unit else ""
        typed: float | int = int(n) if n == int(n) else n
        return typed, _fmt_number(n) + unit
    if item.kind == "scale":
        n = _number(value)
        if n is None or n != int(n) or not 0 <= n <= 10:
            return None
        return int(n), f"{int(n)}/10"
    text = str(value).strip()
    return (text, text) if 0 < len(text) <= 200 else None


def machine_translated(original: str, translated: Any, language: str) -> dict[str, Any]:
    """Free text from a non-Turkish narrative: Turkish for clinicians, the patient's words alongside.
    Without a usable translation the original is shown, still marked as not Turkish."""
    text = translated.strip() if isinstance(translated, str) else ""
    return {
        "value_tr": text if 0 < len(text) <= 200 else original,
        "value_original": original,
        "original_language": language,
        "value_machine_translated": bool(text) and len(text) <= 200,
    }


@dataclass
class Validated:
    facts: list[dict[str, Any]]
    review: list[dict[str, Any]]
    schema_valid: bool
    dropped: dict[str, int]
    # Free-text values replaced by the normalised quote, by reason (counts only).
    replaced: dict[str, int] = field(default_factory=dict)


def _located(
    scrubbed: ScrubResult, quote: Any
) -> tuple[dict[str, int] | None, tuple[int, int] | None, str | None]:
    """Original-text span, scrubbed-text span, or a drop reason."""
    if not isinstance(quote, str):
        return None, None, "bad_quote"
    found = locate(scrubbed.text, quote)
    if found is None:
        return None, None, "span_not_found"
    if scrubbed.span_touches_redaction(*found):
        return None, None, "span_pii"
    start, end = scrubbed.to_original(*found)
    if end <= start:
        return None, None, "span_not_found"
    return {"start": start, "end": end}, found, None


def _span(scrubbed: ScrubResult, quote: Any) -> tuple[dict[str, int] | None, str | None]:
    span, _, reason = _located(scrubbed, quote)
    return span, reason


def _guard_reason(
    item: CatalogueItem,
    value: Any,
    quote: str,
    scrubbed: ScrubResult,
    found: tuple[int, int],
    language: str,
    pediatric: bool,
) -> str | None:
    """Drop reason from ``lanes.guards`` (C7/C8 of the 2026-12-11 simulation review), else None."""
    if yes_cue_missing(item.item_id, value, scrubbed.text, [found]):
        return "cue_missing"  # round 8, F6: "uyku mafi" is no drowsiness
    if ago_unanchored(item, value, scrubbed.text, *found):
        return "ago_unanchored"  # round 8, F5: "4-5 saat sonra yine çıkıyo" is no last dose
    if as_needed_not_regular(item, value, scrubbed.text, *found):
        return "as_needed_not_regular"  # round 8, F5: "ateş çıkınca şurup veriyorum"
    named = has_terms(item, language)
    if is_negative(item, value):
        if item.red_flag:
            return "red_flag_no"
        if named and negated_term_score(item, quote, language) == 0:
            return "no_without_item_term"
    elif is_unknown(item, value):
        if item.red_flag:
            return "red_flag_unknown"
        if named and uncertain_term_score(item, quote, language) == 0:
            return "unknown_without_item_term"
    elif item.kind == "yes_no" and value == "yes" and named and term_score(item, tokens(quote)) == 0:
        return "yes_without_item_term"
    if site_unsupported(item.item_id, value, quote):
        # Live bug 2026-12-12: "ağrım var" read as a throbbing headache, a back pain or "Göğüs": a site
        # item needs the site in the quoted words (body-site table), never a generic symptom word.
        return "site_not_named"
    if height_tail(item, value, scrubbed.text, *found):
        return "number_in_height"
    if weight_change(item, value, scrubbed.text, *found):
        return "weight_change_not_weight"
    if other_person(scrubbed.text, *found, pediatric):
        return "other_person"
    return None


def _medicines(
    value: str, scrubbed: ScrubResult, found: tuple[int, int], pediatric: bool
) -> tuple[str, list[dict[str, int]]]:
    """The medicine list plus every other medicine clause of the text (not redacted, not about someone
    else), with the added clauses' original-text spans (round 3, m3)."""
    text = scrubbed.text
    blocked = [
        (a, b)
        for a, b in medicine_clauses(text)
        if scrubbed.span_touches_redaction(a, b) or other_person(text, a, b, pediatric)
    ]
    merged, added = merge_medicine_text(value, text, [found, *blocked])
    spans = []
    for a, b in added:
        start, end = scrubbed.to_original(a, b)
        if end > start:
            spans.append({"start": start, "end": end})
    return merged, spans


def _one_no_per_span(
    facts: list[dict[str, Any]],
    scores: dict[str, int],
    drop: Callable[[str], None],
    reason: str = "no_span_shared",
) -> list[dict[str, Any]]:
    """Of several "no" (or "unknown") facts on overlapping spans keep the best term match (the
    first on a tie)."""
    negatives = [f for f in facts if f["fact_id"] in scores]
    losers: set[str] = set()
    for f in negatives:
        s = f["spans"][0]
        rivals = [
            g
            for g in negatives
            if g is not f and g["spans"][0]["start"] < s["end"] and s["start"] < g["spans"][0]["end"]
        ]
        if any(
            scores[g["fact_id"]] > scores[f["fact_id"]]
            or (scores[g["fact_id"]] == scores[f["fact_id"]] and facts.index(g) < facts.index(f))
            for g in rivals
        ):
            losers.add(f["fact_id"])
    for _ in losers:
        drop(reason)
    return [f for f in facts if f["fact_id"] not in losers]


def fanout_chunks(catalogue: list[CatalogueItem], max_items: int) -> list[list[CatalogueItem]]:
    """The catalogue in order, as evenly sized chunks of at most ``max_items`` (0 = one chunk)."""
    if max_items <= 0 or len(catalogue) <= max_items:
        return [catalogue]
    count = math.ceil(len(catalogue) / max_items)
    size, extra = divmod(len(catalogue), count)
    chunks: list[list[CatalogueItem]] = []
    start = 0
    for i in range(count):
        end = start + size + (1 if i < extra else 0)
        chunks.append(catalogue[start:end])
        start = end
    return chunks


@dataclass
class Merged:
    parsed: dict[str, Any]
    dropped: dict[str, int]
    schema_valid: bool


def merge_chunks(outputs: Sequence[tuple[list[CatalogueItem], dict[str, Any] | None]]) -> Merged:
    """One model output from the outputs of the chunks, for ``validate_output``.

    A fact is kept only for an item its own chunk was shown. An item that chunks give different
    values for is dropped altogether; the same value twice is kept once.
    """
    dropped: dict[str, int] = {}
    schema_valid = True
    by_item: dict[str, list[dict[str, Any]]] = {}
    review: list[Any] = []
    for chunk, parsed in outputs:
        if parsed is None or not isinstance(parsed.get("facts"), list):
            dropped["unparseable"] = dropped.get("unparseable", 0) + 1
            schema_valid = False
            continue
        shown = {c.item_id for c in chunk}
        for raw in parsed["facts"][:MAX_FACTS]:
            if not isinstance(raw, dict):
                schema_valid = False
                continue
            item_id = raw.get("item_id")
            if not isinstance(item_id, str) or item_id not in shown:
                dropped["unknown_item"] = dropped.get("unknown_item", 0) + 1
                schema_valid = False
                continue
            by_item.setdefault(item_id, []).append(raw)
        candidates = parsed.get("yellow_review_candidates", [])
        if isinstance(candidates, list):
            review.extend(candidates[:MAX_REVIEW])
        else:
            schema_valid = False
    facts: list[Any] = []
    for raws in by_item.values():
        values = {json.dumps(r.get("value"), ensure_ascii=False, sort_keys=True) for r in raws}
        if len(values) > 1:
            dropped["chunk_conflict"] = dropped.get("chunk_conflict", 0) + len(raws)
            continue
        facts.append(raws[0])
    return Merged({"facts": facts, "yellow_review_candidates": review}, dropped, schema_valid)


#: Words that put a told symptom in the past or make it come and go ("dün akşam oldu", "ara ara oluyor",
#: "şimdi yok ama vardı"): a "now" denial beside one still tells the symptom (site round 5).
_EPISODE = frozenset(
    "dun dunden aksam gece sabah bazen arada ara gecen oldu oluyor oluyordu olmustu olmus vardi gecti "
    "geciyor geldi geliyor tuttu tutuyor".split()
)
#: Words that deny the symptom outright ("göğsümde ağrı yok", "hiç olmadı").
_ABSENT = frozenset("yok yoktu degil olmadi olmuyor olmaz hayir".split())


def _cue_entries(item: CatalogueItem) -> tuple[tuple[str, ...], ...]:
    return (*_vocab.RED_FLAG_CUES.get(item.item_id, ()), *_vocab.cue_stems(item.item_id))


def _says(entry: tuple[str, ...], words: Sequence[str]) -> bool:
    return all(any(w.startswith(stem) for w in words) for stem in entry)


def _told_clauses(item: CatalogueItem, quote: str) -> list[list[str]]:
    """The clauses of ``quote`` that say the item in the reader's own cue words."""
    entries = _cue_entries(item)
    return [w for w in (tokens(c) for c in clauses(quote)) if any(_says(e, w) for e in entries)]


def _episode(words: Sequence[str]) -> bool:
    return any(w in _EPISODE for w in words)


def _red_flag_named(item: CatalogueItem, value: Any, quote: str, language: str) -> bool:
    """A told "yes" on a yes/no item with the reader's own cue words (a red flag: ``item_vocab.RED_FLAG_CUES``
    and the story cue stems; "balgamımda kan var", "göğsümde sıkışma oluyor") said in the quote: kept as a
    told "yes" to check with the patient although the whole-quote check found no label word. Never doubted
    words, never a denial ("balgamımda kan yok"), unless the denial is of now beside an episode ("şimdi yok,
    dün akşam oldu"). Never a word that only names the complaint ("başım ağrıyor" says no sudden headache)."""
    if not (item.kind == "yes_no" and value == "yes") or has_uncertainty(quote, language):
        return False
    said = _told_clauses(item, quote)
    if not said:
        return False
    if not has_negation(quote, language):
        return True
    return any(_episode(w) for w in said) or _episode(tokens(quote))


def _denied_outright(item: CatalogueItem, value: Any, quote: str) -> bool:
    """A "yes" whose every clause that says the item denies it with no episode beside it ("göğsümde ağrı
    yok"): never a told symptom (site round 5: a told flag the patient then denies is named for staff, so a
    misread denial would name a symptom the patient never told)."""
    if not (item.kind == "yes_no" and value == "yes"):
        return False
    said = _told_clauses(item, quote)
    if not said or _episode(tokens(quote)):
        return False
    return all(any(w in _ABSENT for w in words) for words in said)


def validate_output(
    parsed: dict[str, Any] | None,
    catalogue: list[CatalogueItem],
    scrubbed: ScrubResult,
    language: str = "tr",
    department: str | None = None,
    max_facts: int = MAX_FACTS,
) -> Validated:
    dropped: dict[str, int] = {}
    replaced: dict[str, int] = {}
    pediatric = is_pediatric(department)
    no_scores: dict[str, int] = {}
    unknown_scores: dict[str, int] = {}

    def drop(reason: str) -> None:
        dropped[reason] = dropped.get(reason, 0) + 1

    if parsed is None or not isinstance(parsed.get("facts"), list):
        return Validated([], [], False, {"unparseable": 1})
    schema_valid = True
    by_id = {c.item_id: c for c in catalogue}
    facts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in parsed["facts"][:max_facts]:
        if not isinstance(raw, dict) or set(raw) - {"item_id", "value", "quote", "value_tr"}:
            schema_valid = False
        item = by_id.get(raw.get("item_id")) if isinstance(raw, dict) else None
        if item is None:
            schema_valid = False
            drop("unknown_item")
            continue
        if item.item_id in seen:
            drop("duplicate")
            continue
        span, found, reason = _located(scrubbed, raw.get("quote"))
        if span is None or found is None:
            drop(reason or "span_not_found")
            continue
        quote = scrubbed.text[found[0] : found[1]]
        norm = normalise_value(item, raw.get("value"))
        if norm is None:
            drop("value_invalid")
            continue
        if _denied_outright(item, norm[0], quote):
            drop("yes_denied")
            continue
        support = supports(item.terms(), norm[0], str(raw.get("quote")), scrubbed.text)
        if support is None and _red_flag_named(item, norm[0], quote, language):
            # Site test 2026-12-22, finding 3: a red flag the whole one-clause story names in the reader's
            # words ("Kanlı balgam çıkarıyorum." for "Öksürükle kan gelmesi") is kept as a told "yes"
            # to check with the patient, never dropped: the booth asks it first (P6/P9), never answers it.
            support = Support(confirm_explicitly=True)
        if support is None:
            drop("value_unsupported")
            continue
        polarity = (
            polarity_drop_reason(norm[0], str(raw.get("quote")), language) if item.kind == "yes_no" else None
        )
        if polarity is not None:
            drop(polarity)
            continue
        guard = _guard_reason(item, norm[0], quote, scrubbed, found, language, pediatric)
        if guard is not None:
            drop(guard)
            continue
        if head_is_dizziness(item, norm[0], scrubbed.text, *found):
            # "başım dönüyo": dizziness, not the head as a pain site (sim review r5, R5-m12)
            rest = [c for c in norm[0] if c != "bas"] if isinstance(norm[0], list) else []
            norm = normalise_value(item, ",".join(rest)) if rest else None
            if norm is None:
                drop("dizziness_not_head_pain")
                continue
            replaced["head_site_dizziness"] = replaced.get("head_site_dizziness", 0) + 1
        spans = [span]
        if item.kind == "free_text":
            if language == "tr":
                free = turkish_free_text(str(norm[0]), quote)
                if free.replaced:
                    replaced["free_text_rewrite"] = replaced.get("free_text_rewrite", 0) + 1
                norm = (free.value, free.value)
                if is_medicine_item(item.item_id, [item.label_tr]):
                    merged, added = _medicines(free.value, scrubbed, found, pediatric)
                    if added:
                        replaced["medicine_clauses_added"] = replaced.get("medicine_clauses_added", 0) + 1
                        norm, spans = (merged, merged), [span, *added]
            elif has_negation(str(norm[0]), language) != has_negation(quote, language):
                drop("free_text_negation_flip")
                continue
        seen.add(item.item_id)
        fact = {
            "fact_id": uuid7(),
            "item_id": item.item_id,
            "label_tr": item.label_tr,
            "value_tr": norm[1],
            "value": norm[0],
            "spans": spans,
            "source_text_ref": "narrative",
            # Ask "Yani … doğru mu?" with yes/no rather than a plain confirm.
            "confirm_explicitly": support.confirm_explicitly or item.red_flag,
        }
        if language != "tr" and item.kind == "free_text":
            fact |= machine_translated(norm[1], raw.get("value_tr"), language)
        if is_negative(item, norm[0]) and has_terms(item, language):
            no_scores[fact["fact_id"]] = negated_term_score(item, quote, language)
        elif is_unknown(item, norm[0]) and has_terms(item, language):
            unknown_scores[fact["fact_id"]] = uncertain_term_score(item, quote, language)
        facts.append(fact)
    facts = _one_no_per_span(facts, no_scores, drop)
    facts = _one_no_per_span(facts, unknown_scores, drop, "unknown_span_shared")
    review: list[dict[str, Any]] = []
    raw_review = parsed.get("yellow_review_candidates", [])
    if not isinstance(raw_review, list):
        schema_valid = False
        raw_review = []
    for raw in raw_review[:MAX_REVIEW]:
        if not isinstance(raw, dict):
            schema_valid = False
            continue
        span, reason = _span(scrubbed, raw.get("quote"))
        if span is None:
            drop(f"review_{reason}")
            continue
        item_id = raw.get("item_id")
        review.append(
            {
                "level": "YELLOW_REVIEW",
                "item_id": item_id if item_id in by_id else None,
                "spans": [span],
                "source_text_ref": "narrative",
            }
        )
    return Validated(facts, review, schema_valid, dropped, replaced)


def build_messages(
    system_prompt: str, text: str, department: str, catalogue: list[CatalogueItem], language: str = "tr"
) -> list[dict[str, str]]:
    # Booth latency: the department and its catalogue first, the patient's words last, so the model server's
    # prefix cache holds the prompt and the catalogue across calls (tests/test_prompt_prefix.py).
    user: dict[str, Any] = {"bolum": department, "katalog": [c.prompt_view() for c in catalogue]}
    if language != "tr":
        user["dil"] = language
    user["metin"] = text
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


async def extract(deps: LaneDeps, req: ExtractRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("extraction")
    text = req.text[: deps.settings.extract_max_chars]
    scrubbed = scrub(text, req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)
    # MEDLOG input_ref is over the anonymised text actually sent, plus the catalogue ids.
    input_obj = {
        "text": scrubbed.text,
        "department": req.department,
        "catalogue": [c.item_id for c in req.catalogue],
        "language": req.language,
    }
    empty = {"facts": [], "yellow_review_candidates": []}

    def done(
        body: dict[str, Any], outcome: str, valid: bool, resolved: Any = None, code: int = 200
    ) -> LaneOutcome:
        return finish(
            deps,
            lane="extraction",
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj={k: v for k, v in body.items() if k != "run_id"},
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=code,
            body={**body, "run_id": run_id},
        )

    if not req.ai_processing_cross_border:
        return done({**empty, "degraded": True}, "no_consent", True)
    cfg = await deps.registry.lane("extraction")
    if not cfg.enabled:
        return done({**empty, "degraded": True}, "disabled", True)
    resolved = await deps.registry.resolve("extraction")
    if resolved is None:
        return done({**empty, "degraded": True}, "degraded", True)
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    chunks = fanout_chunks(req.catalogue, deps.settings.extract_fanout_items)
    reply = req.origin == "reply"
    budget = deps.llm.max_tokens("extraction", deps.settings.llm_max_tokens_extraction)
    if not reply:
        budget = max(budget, min(MAX_NARRATIVE_TOKENS, NARRATIVE_TOKENS_FACTOR * budget))
    limits = (
        {"max_facts": MAX_REPLY_FACTS, "max_review": MAX_REPLY_REVIEW, "max_quote": MAX_REPLY_QUOTE}
        if reply
        else {}
    )

    async def ask(chunk: list[CatalogueItem]) -> dict[str, Any] | None:
        item_ids = list(dict.fromkeys(c.item_id for c in chunk))
        user = build_messages(prompt.text, scrubbed.text, req.department, chunk, req.language)
        result = await deps.llm.chat(
            resolved, user, structured={"json": extraction_schema(item_ids, **limits)}, max_tokens=budget
        )
        if result.finish_reason != "length":
            return parse_json_object(result.text)
        # Cut at the budget (sim review r31 F2): the facts written to their end are kept.
        partial = salvage_facts(result.text)
        if partial is not None and partial["facts"]:
            deps.metrics.extraction_truncated.labels(action="partial").inc()
            return partial
        deps.metrics.extraction_truncated.labels(action="retry").inc()
        shorter = [{**user[0], "content": user[0]["content"] + SHORTER}, *user[1:]]
        result = await deps.llm.chat(
            resolved,
            shorter,
            structured={
                "json": extraction_schema(
                    item_ids, max_facts=SHORTER_FACTS, max_review=MAX_REPLY_REVIEW, max_quote=MAX_REPLY_QUOTE
                )
            },
            max_tokens=budget,
        )
        if result.finish_reason != "length":
            return parse_json_object(result.text)
        partial = salvage_facts(result.text)
        if partial is None or not partial["facts"]:
            deps.metrics.extraction_truncated.labels(action="empty").inc()
            return None
        deps.metrics.extraction_truncated.labels(action="partial").inc()
        return partial

    def record(validated: Validated) -> dict[str, Any]:
        for reason, count in validated.dropped.items():
            deps.metrics.extraction_dropped.labels(reason=reason).inc(count)
        for reason, count in validated.replaced.items():
            deps.metrics.extraction_replaced.labels(reason=reason).inc(count)
        return {"facts": validated.facts, "yellow_review_candidates": validated.review}

    if len(chunks) == 1:
        try:
            parsed = await within(req.deadline_ms, ask(req.catalogue))
        except LlmError as exc:
            outcome = "timeout" if exc.code == "timeout" else "error"
            return done({**empty, "degraded": True}, outcome, True, resolved)
        validated = validate_output(
            parsed,
            req.catalogue,
            scrubbed,
            req.language,
            req.department,
            MAX_REPLY_FACTS if reply else MAX_FACTS,
        )
        body = record(validated)
        return done(body, "ok" if validated.schema_valid else "invalid", validated.schema_valid, resolved)

    # Fan-out: the chunks read the same text, at most ``extract_fanout_parallel`` at once (the rest wait
    # their turn here, not in the model server's queue). Whatever has answered by the deadline is used;
    # the rest is cancelled (its pool slot is given back) and never waited for.
    parallel = deps.settings.extract_fanout_parallel
    gate = asyncio.Semaphore(parallel) if parallel > 0 else None

    async def gated(chunk: list[CatalogueItem]) -> dict[str, Any] | None:
        if gate is None:
            return await ask(chunk)
        async with gate:
            return await ask(chunk)

    tasks = [asyncio.create_task(gated(chunk)) for chunk in chunks]
    deadline_ms = deps.settings.extract_fanout_deadline_ms
    if req.deadline_ms:
        deadline_ms = min(deadline_ms, req.deadline_ms) if deadline_ms > 0 else req.deadline_ms
    finished, late = await asyncio.wait(tasks, timeout=deadline_ms / 1000.0 if deadline_ms > 0 else None)
    for task in late:
        task.cancel()
    if late:
        await asyncio.gather(*late, return_exceptions=True)
    if late:
        log.warning(
            "extraction_chunks_late", extra={"lane": "extraction", "late": len(late), "chunks": len(tasks)}
        )
    outputs: list[tuple[list[CatalogueItem], dict[str, Any] | None]] = []
    codes: list[str] = ["timeout"] * len(late)
    for chunk, task in zip(chunks, tasks, strict=True):
        if task not in finished:
            continue
        failure = task.exception()
        if failure is None:
            outputs.append((chunk, task.result()))
        elif isinstance(failure, LlmError):
            codes.append(failure.code)
        else:
            raise failure
    if not outputs:
        outcome = "timeout" if codes and all(code == "timeout" for code in codes) else "error"
        return done({**empty, "degraded": True}, outcome, True, resolved)
    merged = merge_chunks(outputs)
    for reason, count in merged.dropped.items():
        deps.metrics.extraction_dropped.labels(reason=reason).inc(count)
    validated = validate_output(
        merged.parsed, req.catalogue, scrubbed, req.language, req.department, MAX_FACTS * len(chunks)
    )
    body = record(validated)
    valid = validated.schema_valid and merged.schema_valid
    if codes:
        return done({**body, "partial": True}, "partial", valid, resolved)
    return done(body, "ok" if valid else "invalid", valid, resolved)
