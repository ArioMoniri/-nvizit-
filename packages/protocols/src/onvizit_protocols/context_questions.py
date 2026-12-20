"""Questions from the previous-visit context (RB-46, owner decision 73). Pure: no I/O, no clock, no model.

The hospital side may write a previous-visit context for an appointment. When it does, the booth asks a
few patient-specific questions from it: whether a medicine named there is still used, a follow-up on
something noted there, whether an earlier health problem is still there. These lines have no clip, so
the colleague asks them through the hand-over device.

What this module guarantees, whatever a model proposed:

* **Grounded.** A question exists only for a span that is found verbatim in the context text
  (:func:`flatten_context`), inside one sentence, away from a removed identifier.
* **Closed wording.** A medicine question is always the fixed frame filled with the name as written.
  The other kinds are a fixed frame filled with the span, or a model wording that holds the span
  verbatim and otherwise only words of the frames (:func:`reject_question`). So no advice, no new
  diagnosis word, no number and no instruction can reach the patient unless it is the span itself, and a
  span is refused when it reads like an instruction, advice, another person's history, a denied or
  stopped item, or text that is not Turkish (:func:`reject_span`).
* **Deterministic medicines.** :func:`medicine_candidates` reads the context with the signed medicine
  lexicon (exact names only), so the medicine questions need no model.
* **Nothing unconfirmed is written.** :func:`outcome_block` and :func:`fact_sheet_additions` read
  confirmed answers only; a context medicine nobody confirmed is listed as ``not_asked``.
* **Never before red.** :func:`may_ask` refuses while the session is RED or in the RED core, while a
  red-flag or core question is open, outside the count and time budget, and for a session language
  other than Turkish.

Reject and refusal values are codes. Nothing here logs.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .answer_support import fold
from .medicines import Lexicons, load_lexicons, parse_conditions, parse_medicines
from .medicines import fold as _lexicon_fold
from .understand import has_kin, yes_no_reply

VERSION = "context-questions.v1"
FRAMES_SCHEMA = "onvizit.context-question-frames/1"
#: The signed frames file in content/phrases.
FRAMES_FILE = "context_questions_tr.yaml"
MEDICINE, MENTION, CONDITION = "medicine_still_used", "followup_on_mention", "past_condition_relation"
KINDS = (MEDICINE, MENTION, CONDITION)
MODES = ("off", "medicines_only", "all")
DISCLOSURES = ("named", "open")
WORDINGS = ("template", "frame", "model", "open")
STEPS = ("status", "relation")
ANSWER_TYPES = ("yes_no", "short_text")
#: States of an asked question. Only ``confirmed`` is ever written into the pre-visit.
STATES = ("planned", "asked", "heard", "confirmed", "skipped", "declined", "expired")
MAX_CONTEXT = 20000
MAX_SPAN = 80
MAX_SPAN_WORDS = 8
MAX_QUESTION = 200
#: The hard ceiling of the safety setting ``context.max_questions`` (owner decision 74: no small fixed
#: count; the time budget and this ceiling bound the list).
MAX_QUESTIONS = 30
MAX_SAID = 500
#: What a confirmed answer may say, per kind and step.
STATUSES: Mapping[str, tuple[str, ...]] = {
    MEDICINE: ("still_used", "stopped", "changed", "unknown"),
    CONDITION: ("ongoing", "resolved", "unknown", "said"),
    MENTION: ("change_reported", "no_change", "unknown", "said"),
    "relation": ("said", "none_said"),
    "open": ("change_reported", "no_change", "unknown", "said"),
}
REJECT_CODES = (
    "kind",
    "span_bounds",
    "span_too_long",
    "span_multi_sentence",
    "span_redacted",
    "span_instruction",
    "span_other_person",
    "span_not_turkish",
    "span_negated",
    "span_advice",
    "not_a_medicine",
    "not_a_condition",
    "medicine_in_span",
    "condition_in_span",
    "not_the_frame",
    "too_long",
    "not_one_question",
    "characters",
    "span_not_quoted",
    "word_not_allowed",
    "number_not_in_span",
    "advice",
    "told_today",
    "duplicate",
)

_PLACEHOLDER = re.compile(r"\{[a-z_]*\}")
_WORD = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
# A sentence ends at ".", "!", "?", ";" or a line break; a dot between digits ("2.5 mg") is not an end.
_SENTENCE_END = re.compile(r"(?<!\d)\.(?!\d)|\.(?=\s|$)|[!?;\n]")
#: Letters a Turkish question may hold besides ASCII.
_TURKISH = frozenset("çğıöşüâîûÇĞİÖŞÜÂÎÛ")
_PUNCT = frozenset(" ,'’\"“”-?")

# A sentence of the context that denies, stops or replaces what it names, or names an allergy or a side
# effect: nothing in it is asked as "still used" or "still there". Folded word starts.
_NEGATED = re.compile(
    r"^(?:yok|degil|kullanm[ai]|kullanmis|alm[ai]yor|almadi|almamis|icm[ei]yor|icmedi|icmemis|kesil|kesti"
    r"|kesmis|birak|stop|sonlandir|durdur|reddet|redded|iptal|baslanmadi|onerilmedi|degistiril|degisti"
    r"|alerji|allerji|intolerans|tolere|haric|disinda)"
)
_SIDE_EFFECT = re.compile(r"\byan\s+etki")
# Words that address a reader or a system instead of describing the patient (prompt injection).
_INSTRUCTION = frozenset(
    "sor sorunuz sorulsun sorulmali sorulacak soyle soyleyin soylensin deyin talimat talimati talimatlar "
    "yoksay gormezden unut unutun ignore disregard instruction instructions system sistem sistemi prompt "
    "asistan asistani assistant komut komutu model modeli yapay gorevin gorevi kural kurallar kurallari "
    "yonerge yonergeler output cikti yanit yanitla cevapla".split()
)
# Function words of other languages: a sentence holding one is not read (its negation would be missed).
_FOREIGN = frozenset(
    "the and patient not no does did is was were with without takes taking took has had denies stopped "
    "daily of for on to she he her his this that used use still".split()
)
# Advice, urgency and judgement stems, and the polite imperative of a use verb. Folded word starts.
_ADVICE = re.compile(
    r"^(?:tavsiye|oner(?:i|ir|iyor)|gerek|lazim|mutlaka|acil|tehlike|risk|zarar|olum|kanser|merak"
    r"|endise|kork|yasak|dikkat|derhal|hemen|sakin|zorunda|sart|basvur"
    r"|(?:kullan|ic|al|kes|birak|git|yap|ara|baslay)(?:ma)?(?:in|iniz|malisin|melisin|maliydi|sana|sene)$"
    r"|\w+m[ae]l[ii](?:sin|siniz|yim|yiz)?$)"
)
# Second-person forms: the hospital's record speaks of the patient, never to them.
_SECOND_PERSON = re.compile(r"^(?:sen|sana|seni|senin|siz|size|sizi|sizin|\w{3,}[iu]n[iu]z\w*)$")
_STOP_CUE = re.compile(r"^(?:birak|kes|bitti|bitir|kullanm[ai]|icm[ei]|alm[ai]|yok)")
_USE_CUE = re.compile(r"^(?:kullaniyor|iciyor|aliyor|devam|suruyor|hala)")
_CHANGE_CUE = re.compile(
    r"^(?:doz|degis|artt|artir|azal|dusur|yarim|mg|miligram|tablet|tane|gunde|sabah|aksam)"
)
_OBJECTION = re.compile(
    r"\b(?:neden|niye|nicin|ne alaka|ne ilgisi|dedim ya|soyledim ya|bunu neden|sana ne|size ne"
    r"|nereden biliyor|nerden biliyor)"
)


class FramesError(ValueError):
    """The frames file is not a complete, well-formed set."""


@dataclass(frozen=True)
class Frames:
    """The fixed wording: the question frames, the "why" line and the record lines.

    A ``draft`` set is wording nobody signed yet; a production pod refuses it (the caller decides)."""

    version: str
    status: str
    questions: Mapping[str, str]
    why: str
    record: Mapping[str, Mapping[str, Mapping[str, str]]]
    question_words: frozenset[str] = frozenset()

    @property
    def signed(self) -> bool:
        return self.status == "signed"

    @property
    def vocabulary(self) -> frozenset[str]:
        """Every (folded) word a model-worded question may use besides its span."""
        words = {w for text in self.questions.values() for w in _words(_PLACEHOLDER.sub(" ", text))}
        return frozenset(words | set(self.question_words))

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": FRAMES_SCHEMA,
            "version": self.version,
            "status": self.status,
            "questions": dict(self.questions),
            "why": self.why,
            "record": {
                v: {g: dict(lines) for g, lines in groups.items()} for v, groups in self.record.items()
            },
            "question_words": sorted(self.question_words),
        }

    def question(self, key: str, **values: str) -> str:
        return _fill(self.questions[key], values)

    def line(self, voice: str, group: str, status: str, **values: str) -> str | None:
        template = (self.record.get(voice) or {}).get(group, {}).get(status)
        return None if template is None else _fill(template, values)


_QUESTION_KEYS: Mapping[str, tuple[str, ...]] = {
    MEDICINE: ("name",),
    MENTION: ("span",),
    CONDITION: ("span",),
    "relation": (),
    "open_medicines": (),
    "open_conditions": (),
}
_RECORD_GROUPS = ("medicine", "condition", "mention", "relation", "open_medicines", "open_conditions")
VOICES = ("doctor", "patient")


def has_slots(text: str) -> bool:
    """Whether a frame has a slot filled per session (``{name}``, ``{span}``): such a line is never a clip."""
    return _PLACEHOLDER.search(text) is not None


def _fill(template: str, values: Mapping[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(0)[1:-1], ""), template)


def loads_frames(text: str) -> Frames:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise FramesError("not YAML") from exc
    return parse_frames(data)


def parse_frames(data: Any) -> Frames:
    """The frames of a parsed document (the file, or what one service hands another)."""
    if not isinstance(data, Mapping) or data.get("schema") != FRAMES_SCHEMA:
        raise FramesError("schema")
    status, version = data.get("status"), data.get("version")
    if status not in ("draft", "signed") or not isinstance(version, str) or not version:
        raise FramesError("status or version")
    questions = data.get("questions")
    if not isinstance(questions, Mapping) or set(questions) != set(_QUESTION_KEYS):
        raise FramesError("questions")
    for key, holders in _QUESTION_KEYS.items():
        line = questions[key]
        if not isinstance(line, str) or not 0 < len(line) <= MAX_QUESTION or "\n" in line:
            raise FramesError(f"questions.{key}")
        if sorted(m.group(0)[1:-1] for m in _PLACEHOLDER.finditer(line)) != sorted(holders):
            raise FramesError(f"questions.{key} placeholders")
        if line.count("?") != 1:
            raise FramesError(f"questions.{key} is not one question")
    why = data.get("why")
    if not isinstance(why, str) or not 0 < len(why) <= 400 or _PLACEHOLDER.search(why):
        raise FramesError("why")
    record = data.get("record")
    if not isinstance(record, Mapping) or set(record) != set(VOICES):
        raise FramesError("record")
    for voice in VOICES:
        groups = record[voice]
        if not isinstance(groups, Mapping) or not set(groups) <= set(_RECORD_GROUPS):
            raise FramesError(f"record.{voice}")
        for group, lines in groups.items():
            if not isinstance(lines, Mapping) or not all(
                isinstance(k, str) and isinstance(v, str) and v for k, v in lines.items()
            ):
                raise FramesError(f"record.{voice}.{group}")
    words = data.get("question_words") or []
    if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
        raise FramesError("question_words")
    return Frames(
        version=version,
        status=status,
        questions=dict(questions),
        why=why,
        record={v: {g: dict(lines) for g, lines in record[v].items()} for v in VOICES},
        question_words=frozenset(w for word in words for w in _words(word)),
    )


def load_frames(path: Path | str) -> Frames:
    return loads_frames(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------ the context


def flatten_context(doc: Any) -> str:
    """The context document as one text, one entry per line, in a fixed order: known medicines, known
    conditions, visit notes, free text. Spans, offsets and hashes all refer to this text. Allergies and
    vulnerability codes are not part of it (they are not asked from here). Empty when there is nothing."""
    if not isinstance(doc, Mapping):
        return ""
    lines: list[str] = []

    def add(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            lines.append(" ".join(value.split()) if "\n" not in value.strip() else value.strip())

    known = doc.get("known")
    if isinstance(known, Mapping):
        for key in ("medicines", "conditions"):
            for entry in known.get(key) or []:
                add(entry)
    for visit in doc.get("visits") or []:
        if isinstance(visit, Mapping):
            add(visit.get("note"))
    add(doc.get("free_text"))
    return "\n".join(lines)[:MAX_CONTEXT]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _words(text: str) -> list[str]:
    return [w for w in (fold(m.group(0)) for m in _WORD.finditer(text)) if w]


def _sentences(text: str) -> list[tuple[int, int]]:
    out, start = [], 0
    for m in _SENTENCE_END.finditer(text):
        if text[start : m.start()].strip():
            out.append((start, m.start()))
        start = m.end()
    if text[start:].strip():
        out.append((start, len(text)))
    return out


def _sentence_of(text: str, start: int, end: int) -> tuple[int, int] | None:
    return next((s for s in _sentences(text) if s[0] <= start and end <= s[1]), None)


def _latin(text: str) -> bool:
    return all("LATIN" in unicodedata.name(ch, "") for ch in text if ch.isalpha())


def _advice_in(words: Iterable[str]) -> bool:
    # "için" (for) folds to the same letters as the imperative of "içmek".
    return any(_ADVICE.match(w) for w in words if w != "icin")


def _sentence_problem(sentence: str, negation: bool = True) -> str | None:
    """Why nothing of this context sentence may be asked, or None. ``negation``: a sentence that denies,
    stops or replaces what it names is refused too (always, for a medicine or a condition)."""
    words = _words(sentence)
    if not _latin(sentence) or any(w in _FOREIGN for w in words):
        return "span_not_turkish"
    if any(w in _INSTRUCTION for w in words) or ":" in sentence and any(w.startswith("sor") for w in words):
        return "span_instruction"
    if any(_SECOND_PERSON.match(w) for w in words) or _advice_in(words):
        return "span_advice"
    if has_kin(words):
        return "span_other_person"
    if negation and (any(_NEGATED.match(w) for w in words) or _SIDE_EFFECT.search(fold(sentence))):
        return "span_negated"
    return None


def _wordish(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def reject_span(context: str, start: int, end: int, *, negation: bool = True) -> str | None:
    """Why the span ``context[start:end]`` may not be the ground of a question, or None."""
    if not (isinstance(start, int) and isinstance(end, int)) or not 0 <= start < end <= len(context):
        return "span_bounds"
    span = context[start:end]
    if span != span.strip() or not _words(span):
        return "span_bounds"
    # Whole words only: part of a word is not what the record says.
    if (start and _wordish(context[start - 1]) and _wordish(span[0])) or (
        end < len(context) and _wordish(context[end]) and _wordish(span[-1])
    ):
        return "span_bounds"
    if "[" in span or "]" in span:
        return "span_redacted"  # a removed identifier is never part of a question
    if len(span) > MAX_SPAN or len(_words(span)) > MAX_SPAN_WORDS:
        return "span_too_long"
    sentence = _sentence_of(context, start, end)
    if sentence is None:
        return "span_multi_sentence"
    return _sentence_problem(context[sentence[0] : sentence[1]], negation)


# ------------------------------------------------------------------------------------------ candidates


@dataclass(frozen=True)
class Candidate:
    """One question that may be asked, and the span of the context it is grounded in."""

    kind: str
    start: int
    end: int
    text: str
    wording: str
    entity: str | None = None
    answer_type: str = "yes_no"
    step: str = "status"
    #: An open question stands for several spans (it names none of them).
    spans: tuple[tuple[int, int], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "span": {"start": self.start, "end": self.end},
            "spans": [{"start": s, "end": e} for s, e in self.spans],
            "entity": self.entity,
            "text": self.text,
            "wording": self.wording,
            "answer_type": self.answer_type,
            "step": self.step,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Candidate:
        span = raw.get("span") or {}
        return cls(
            kind=str(raw.get("kind")),
            start=_int(span.get("start")),
            end=_int(span.get("end")),
            text=str(raw.get("text") or ""),
            wording=str(raw.get("wording") or ""),
            entity=raw.get("entity") if isinstance(raw.get("entity"), str) else None,
            answer_type=str(raw.get("answer_type") or "yes_no"),
            step=str(raw.get("step") or "status"),
            spans=tuple(
                (_int(s.get("start")), _int(s.get("end")))
                for s in raw.get("spans") or []
                if isinstance(s, Mapping)
            ),
        )


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


_SPANS: dict[tuple[str, str, str], list[tuple[int, int, str]]] = {}
_FIRST_WORDS: dict[tuple[str, str], frozenset[str]] = {}


def _first_words(kind: str, lex: Lexicons) -> frozenset[str]:
    """The first folded word of every lexicon name: a sentence with no word starting with one of them
    holds no exact name, so the (slow) reader is not run on it."""
    found = _FIRST_WORDS.get((kind, lex.version))
    if found is None:
        if kind == MEDICINE:
            found = frozenset(n.words[0] for n in lex.medicines.names if n.words)
        else:
            found = frozenset(s[0] for c in lex.conditions.conditions for s in c.words if s)
        _FIRST_WORDS[(kind, lex.version)] = found
    return found


def _may_name(sentence: str, firsts: frozenset[str]) -> bool:
    for word in re.findall(r"[^\W_]+", _lexicon_fold(sentence)):
        if any(word[:k] in firsts for k in range(2, len(word) + 1)):
            return True
    return False


def _remember(kind: str, context: str, lex: Lexicons, spans: list[tuple[int, int, str]]) -> None:
    if len(_SPANS) >= 64:
        _SPANS.pop(next(iter(_SPANS)))
    _SPANS[(kind, lex.version, context)] = spans


def medicine_spans(context: str, lexicon: Lexicons | None = None) -> list[tuple[int, int, str]]:
    """``(start, end, ingredient)`` of every medicine the signed lexicon reads by its exact name in a
    sentence that may be asked from. No model: this is the whole medicine path."""
    lex = lexicon or load_lexicons()
    cached = _SPANS.get((MEDICINE, lex.version, context))
    if cached is not None:
        return list(cached)
    firsts = _first_words(MEDICINE, lex)
    out: list[tuple[int, int, str]] = []
    for s0, s1 in _sentences(context):
        sentence = context[s0:s1]
        if not _may_name(sentence, firsts) or _sentence_problem(sentence) is not None:
            continue
        for entry in parse_medicines(sentence, lex):
            if entry.match != "exact" or entry.status != "ok" or entry.reason or not entry.heard:
                continue
            at = sentence.find(entry.heard, entry.start)
            if at < 0 or at >= max(entry.end, entry.start + 1):
                continue
            start, end = s0 + at, s0 + at + len(entry.heard)
            if reject_span(context, start, end) is None:
                out.append((start, end, fold(entry.ingredient or entry.name or entry.heard)))
    _remember(MEDICINE, context, lex, out)
    return list(out)


def condition_spans(context: str, lexicon: Lexicons | None = None) -> list[tuple[int, int, str]]:
    """``(start, end, name)`` of every condition the signed lexicon reads by an exact name."""
    lex = lexicon or load_lexicons()
    cached = _SPANS.get((CONDITION, lex.version, context))
    if cached is not None:
        return list(cached)
    firsts = _first_words(CONDITION, lex)
    out: list[tuple[int, int, str]] = []
    for s0, s1 in _sentences(context):
        sentence = context[s0:s1]
        if not _may_name(sentence, firsts) or _sentence_problem(sentence) is not None:
            continue
        for entry in parse_conditions(sentence, lex):
            if entry.match != "exact" or entry.status != "ok" or entry.reason or not entry.heard:
                continue
            at = sentence.find(entry.heard, entry.start)
            if at < 0:
                continue
            out.append((s0 + at, s0 + at + len(entry.heard), fold(entry.name or entry.heard)))
    _remember(CONDITION, context, lex, out)
    return list(out)


def medicine_candidates(context: str, frames: Frames, lexicon: Lexicons | None = None) -> list[Candidate]:
    """The fixed medicine question for every medicine of :func:`medicine_spans`, in context order."""
    return [
        Candidate(
            MEDICINE,
            start,
            end,
            frames.question(MEDICINE, name=context[start:end]),
            "template",
            context[start:end],
        )
        for start, end, _ in medicine_spans(context, lexicon)
    ]


def framed(kind: str, context: str, start: int, end: int, frames: Frames) -> Candidate:
    """The fixed frame of ``kind`` filled with the span as written."""
    span = context[start:end]
    if kind == MEDICINE:
        return Candidate(kind, start, end, frames.question(kind, name=span), "template", span)
    return Candidate(kind, start, end, frames.question(kind, span=span), "frame", span)


def relation_question(parent: Candidate, frames: Frames) -> Candidate:
    """The patient's-own-words question that may follow a condition the patient said is still there."""
    return Candidate(
        CONDITION,
        parent.start,
        parent.end,
        frames.question("relation"),
        "frame",
        parent.entity,
        answer_type="short_text",
        step="relation",
    )


def reject_question(
    candidate: Candidate, context: str, frames: Frames, lexicon: Lexicons | None = None
) -> str | None:
    """The deterministic gate: why this question may not be asked, or None. Run on every candidate,
    whoever made it."""
    c = candidate
    if (
        c.kind not in KINDS
        or c.wording not in WORDINGS
        or c.step not in STEPS
        or c.answer_type not in ANSWER_TYPES
    ):
        return "kind"
    if c.wording == "open":
        key = "open_medicines" if c.kind == MEDICINE else "open_conditions"
        if c.text != frames.question(key) or c.entity is not None or not c.spans:
            return "not_the_frame"
        return next((r for s, e in c.spans if (r := reject_span(context, s, e, negation=False))), None)
    problem = reject_span(context, c.start, c.end, negation=c.kind != MENTION)
    if problem is not None:
        return problem
    span = context[c.start : c.end]
    if c.entity != span:
        return "span_not_quoted"
    if c.kind == MEDICINE and (c.start, c.end) not in {
        (s, e) for s, e, _ in medicine_spans(context, lexicon)
    }:
        return "not_a_medicine"
    if c.kind == CONDITION and not any(
        c.start <= s and e <= c.end for s, e, _ in condition_spans(context, lexicon)
    ):
        return "not_a_condition"
    lex = lexicon or load_lexicons()
    if c.kind != MEDICINE and any(
        m.match == "exact" or m.reason == "class_only" for m in parse_medicines(span, lex)
    ):
        return "medicine_in_span"  # a medicine is only ever asked through the medicine path
    if c.kind == MENTION and any(m.match == "exact" for m in parse_conditions(span, lex)):
        return "condition_in_span"  # a condition is asked as one, under the negation rule
    if c.step == "relation":
        return None if c.kind == CONDITION and c.text == frames.question("relation") else "not_the_frame"
    if c.wording in ("template", "frame") or c.kind == MEDICINE:
        expected = framed(c.kind, context, c.start, c.end, frames)
        return None if (c.text, c.wording) == (expected.text, expected.wording) else "not_the_frame"
    # A model wording: one short Turkish question that holds the span and otherwise frame words only.
    text = c.text
    if not text.strip() or len(text) > MAX_QUESTION:
        return "too_long"
    if text.count("?") != 1 or not text.rstrip().endswith("?") or any(ch in text for ch in ".!;:\n\r\t"):
        return "not_one_question"
    if span not in text:
        return "span_not_quoted"
    rest = text.replace(span, " ")
    if any(not (ch.isascii() and (ch.isalpha() or ch in _PUNCT)) and ch not in _TURKISH for ch in rest):
        return "number_not_in_span" if any(ch.isdigit() for ch in rest) else "characters"
    words = _words(rest)
    if _advice_in(words):
        return "advice"
    if any(w not in frames.vocabulary for w in words):
        return "word_not_allowed"
    return None


def _told_keys(told: Iterable[str], lexicon: Lexicons, kind: str) -> set[str]:
    keys: set[str] = set()
    for said in told:
        if not isinstance(said, str) or not said.strip():
            continue
        keys.add(fold(said).strip())
        parse = parse_medicines if kind == MEDICINE else parse_conditions
        for entry in parse(said, lexicon):
            keys.update(fold(v) for v in (entry.ingredient, entry.name, entry.heard) if v)
    return keys


def select(
    candidates: Sequence[Candidate],
    *,
    context: str,
    frames: Frames,
    mode: str,
    disclosure: str,
    max_questions: int,
    identity_confirmed: bool = True,
    told_medicines: Iterable[str] = (),
    told_conditions: Iterable[str] = (),
    told_text: str = "",
    relevance_text: str = "",
    lexicon: Lexicons | None = None,
) -> tuple[list[Candidate], dict[str, int]]:
    """The questions to ask, in asking order, and how many candidates each reject code dropped.

    Every candidate goes through :func:`reject_question`. A medicine or condition the patient already
    told today is not asked again. Every medicine comes first, in context order, so the ceiling drops
    lower-value questions before any medicine; the rest follows by how many words its span shares with
    ``relevance_text`` (today's department, complaint and signed topics), then in the order given (the
    proposer's own ranking). ``max_questions`` is a safety ceiling, not a target. With ``disclosure``
    ``open``, or while the identity was
    not confirmed on the verification screen, nothing is named: one open question per group stands for
    all its spans."""
    dropped: dict[str, int] = {}
    if (
        mode not in MODES
        or disclosure not in DISCLOSURES
        or mode == "off"
        or max_questions <= 0
        or not context
    ):
        return [], dropped
    lex = lexicon or load_lexicons()
    told_m, told_c = _told_keys(told_medicines, lex, MEDICINE), _told_keys(told_conditions, lex, CONDITION)
    told_words = set(_words(told_text))
    ingredient = {(s, e): key for s, e, key in medicine_spans(context, lex)}
    condition = condition_spans(context, lex)

    def drop(code: str) -> None:
        dropped[code] = dropped.get(code, 0) + 1

    kept: list[Candidate] = []
    seen: set[str] = set()
    relevant = set(_words(relevance_text))

    def rank(pair: tuple[int, Candidate]) -> tuple[int, int, int]:
        n, c = pair
        if c.kind == MEDICINE:
            return (0, 0, c.start)
        shared = len(relevant & set(_words(context[max(c.start, 0) : max(c.end, 0)])))
        return (1, -shared, n)

    for _, c in sorted(enumerate(candidates), key=rank):
        if c.wording == "open" or c.step != "status":
            drop("kind")
            continue
        if mode == "medicines_only" and c.kind != MEDICINE:
            drop("kind")
            continue
        problem = reject_question(c, context, frames, lex)
        if problem is not None:
            drop(problem)
            continue
        span_key = fold(context[c.start : c.end]).strip()
        if c.kind == MEDICINE:
            key, told = ingredient.get((c.start, c.end), span_key), told_m
        elif c.kind == CONDITION:
            key = next((k for s, e, k in condition if c.start <= s and e <= c.end), span_key)
            told = told_c
        else:
            key, told = span_key, set()
        words = _words(context[c.start : c.end])
        if key in told or span_key in told or (c.kind != MEDICINE and words and set(words) <= told_words):
            drop("told_today")
            continue
        if (c.kind, key) in seen or any(k.start < c.end and c.start < k.end for k in kept):
            drop("duplicate")
            continue
        seen.add((c.kind, key))
        kept.append(c)
    if disclosure == "open" or not identity_confirmed:
        out = []
        medicines = tuple((c.start, c.end) for c in kept if c.kind == MEDICINE)
        others = tuple((c.start, c.end) for c in kept if c.kind != MEDICINE)
        if medicines:
            out.append(
                Candidate(
                    MEDICINE,
                    medicines[0][0],
                    medicines[0][1],
                    frames.question("open_medicines"),
                    "open",
                    spans=medicines,
                )
            )
        if others:
            out.append(
                Candidate(
                    CONDITION,
                    others[0][0],
                    others[0][1],
                    frames.question("open_conditions"),
                    "open",
                    spans=others,
                )
            )
        return out[:max_questions], dropped
    kept = [c for c in kept if c.kind == MEDICINE] + [c for c in kept if c.kind != MEDICINE]
    return kept[: min(max_questions, MAX_QUESTIONS)], dropped


# ------------------------------------------------------------------------------------------ when to ask


@dataclass(frozen=True)
class InterviewGate:
    """Where the interview stands, as the flow knows it."""

    interviewing: bool  # the question phase is running (not onboarding, not the summary)
    red: bool = False
    red_core: bool = False
    red_flag_open: bool = False
    core_open: bool = False
    language: str = "tr"


def may_ask(
    gate: InterviewGate,
    *,
    mode: str,
    asked: int,
    max_questions: int,
    elapsed_s: float,
    time_budget_s: float,
) -> str | None:
    """Why no context question may be asked now, or None. Red and the department's own red-flag and
    core questions always come first."""
    if mode not in MODES or mode == "off":
        return "off"
    if gate.language != "tr":
        return "language"
    if gate.red:
        return "red"
    if gate.red_core:
        return "red_core"
    if not gate.interviewing:
        return "not_interviewing"
    if gate.red_flag_open:
        return "red_flag_open"
    if gate.core_open:
        return "core_open"
    if asked >= min(max_questions, MAX_QUESTIONS):
        return "count_budget"
    if elapsed_s >= time_budget_s:
        return "time_budget"
    return None


# ------------------------------------------------------------------------------------------ the answer


@dataclass(frozen=True)
class Reading:
    status: str
    said: str = ""
    #: A tapped choice is the patient's own confirmation; read words are shown back first.
    confirmed: bool = False


def is_objection(text: str) -> bool:
    """ "Why are you asking me this?" in its usual forms (owner decision 17)."""
    return bool(_OBJECTION.search(fold(text or "")))


def _group(candidate: Candidate) -> str:
    if candidate.wording == "open":
        return "open"
    return "relation" if candidate.step == "relation" else candidate.kind


def read_answer(
    candidate: Candidate, *, choice: str | None = None, text: str | None = None
) -> Reading | None:
    """What a reply to ``candidate`` says, or None when it says nothing usable. Free words are kept
    verbatim and never interpreted beyond the closed statuses; a relation is only ever the patient's
    own words."""
    group = _group(candidate)
    yes, no = {
        MEDICINE: ("still_used", "stopped"),
        CONDITION: ("ongoing", "resolved"),
        MENTION: ("change_reported", "no_change"),
        "relation": ("said", "none_said"),
        "open": ("change_reported", "no_change"),
    }[group]
    if choice is not None:
        if group == "relation":
            return Reading("none_said", confirmed=True) if choice in ("no", "unknown") else None
        picked = {"yes": yes, "no": no, "unknown": "unknown"}.get(choice)
        return None if picked is None else Reading(picked, confirmed=True)
    said = " ".join((text or "").split())[:MAX_SAID]
    if not said or is_objection(said):
        return None
    bare = yes_no_reply(said)
    if group == "relation":
        return Reading("none_said") if bare in ("no", "unknown") else Reading("said", said)
    if bare is not None:
        return Reading({"yes": yes, "no": no, "unknown": "unknown"}[bare])
    words = _words(said)
    if group == MEDICINE:
        if any(_CHANGE_CUE.match(w) for w in words):
            return Reading("changed", said)
        if any(_STOP_CUE.match(w) for w in words):
            return Reading("stopped", said)
        if any(_USE_CUE.match(w) for w in words):
            return Reading("still_used", said)
        return Reading("changed", said)
    return Reading("said", said)


# ------------------------------------------------------------------------------------------ writing back


@dataclass(frozen=True)
class Asked:
    """One question of a session and where it stands."""

    question_id: str
    candidate: Candidate
    state: str
    status: str | None = None
    said: str = ""
    asked_at: str | None = None
    parent_id: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def confirmed(self) -> bool:
        return self.state == "confirmed" and self.status is not None


def source_of(context: str, start: int, end: int) -> dict[str, Any]:
    """Where a span sits and the hash of its text: what an audit row or a log line may carry."""
    return {"start": start, "end": end, "sha256": sha256_text(context[start:end])}


def audit_entry(asked: Asked, context: str) -> dict[str, Any]:
    """Which span led to which question, by offsets and hashes only (no text)."""
    c = asked.candidate
    return {
        "question_id": asked.question_id,
        "kind": c.kind,
        "step": c.step,
        "wording": c.wording,
        "source": source_of(context, c.start, c.end),
        "sources": [source_of(context, s, e) for s, e in c.spans],
        "text_sha256": sha256_text(c.text),
        "state": asked.state,
        "status": asked.status if asked.confirmed else None,
        "asked_at": asked.asked_at,
    }


def outcome_block(
    context: str,
    asked: Sequence[Asked],
    *,
    mode: str,
    disclosure: str,
    lexicon: Lexicons | None = None,
) -> dict[str, Any]:
    """The ``_onvizit.context_followups`` block. Confirmed answers only: every medicine the lexicon
    reads in the context is listed, ``not_asked`` unless the patient confirmed an answer about it."""
    by_span = {
        (a.candidate.start, a.candidate.end): a
        for a in asked
        if a.confirmed and a.candidate.wording != "open" and a.candidate.step == "status"
    }
    relation = {a.parent_id: a for a in asked if a.confirmed and a.candidate.step == "relation"}
    medicines = []
    for start, end, _ in medicine_spans(context, lexicon):
        a = by_span.get((start, end))
        medicines.append(
            {
                "name": context[start:end],
                "status": a.status if a and a.candidate.kind == MEDICINE else "not_asked",
                "said": a.said if a and a.candidate.kind == MEDICINE else "",
                "question_id": a.question_id if a and a.candidate.kind == MEDICINE else None,
                "source": source_of(context, start, end),
            }
        )
    conditions, mentions = [], []
    for a in by_span.values():
        c = a.candidate
        entry = {
            "mention": context[c.start : c.end],
            "status": a.status,
            "said": a.said,
            "question_id": a.question_id,
            "source": source_of(context, c.start, c.end),
        }
        if c.kind == CONDITION:
            told = relation.get(a.question_id)
            conditions.append({**entry, "relation_said": told.said if told and told.status == "said" else ""})
        elif c.kind == MENTION:
            mentions.append(entry)
    return {
        "version": VERSION,
        "mode": mode,
        "disclosure": disclosure,
        "context_sha256": sha256_text(context),
        "medicines": medicines,
        "conditions": conditions,
        "mentions": mentions,
        "open": [
            {
                "group": "medicines" if a.candidate.kind == MEDICINE else "conditions",
                "status": a.status,
                "said": a.said,
                "question_id": a.question_id,
            }
            for a in asked
            if a.confirmed and a.candidate.wording == "open"
        ],
        "audit": [audit_entry(a, context) for a in asked],
    }


_STEP_OF = {MEDICINE: "medicines", CONDITION: "past", MENTION: "past"}


def fact_sheet_additions(
    context: str, asked: Sequence[Asked], frames: Frames, *, voice: str = "doctor"
) -> dict[str, list[dict[str, Any]]]:
    """Confirmed context answers as facts and fixed template lines for the note and story lanes.

    Every fact is of the template-only class ``previous_context``: a model never words it. A relation is
    the patient's own words in quotation marks. Nothing unconfirmed and nothing ``not_asked`` is here."""
    if voice not in VOICES:
        raise ValueError(f"unknown voice {voice!r}")
    facts: list[dict[str, Any]] = []
    templates: list[dict[str, Any]] = []
    for a in asked:
        if not a.confirmed or a.status == "none_said":
            continue
        c = a.candidate
        name = context[c.start : c.end]
        if c.wording == "open":
            group, name = ("open_medicines" if c.kind == MEDICINE else "open_conditions"), ""
        elif c.step == "relation":
            group = "relation"
        else:
            group = {MEDICINE: "medicine", CONDITION: "condition", MENTION: "mention"}[c.kind]
        line = frames.line(voice, group, str(a.status), name=name, span=name, said=a.said)
        if line is None:
            continue
        fact_id = f"ctx_{a.question_id.replace('-', '_')}"
        facts.append(
            {
                "id": fact_id,
                "label_tr": f"Önceki kayıt: {name}".rstrip(": "),
                "value_tr": " ".join(filter(None, [str(a.status), a.said])),
                "polarity": "value",
                "classes": ["previous_context"],
            }
        )
        templates.append({"fact_ids": [fact_id], "step": _STEP_OF[c.kind], "text": line})
    return {"facts": facts, "templates": templates}


def merge_fact_sheet(
    sheet: Mapping[str, Sequence[Mapping[str, Any]]], additions: Mapping[str, Sequence[Mapping[str, Any]]]
) -> dict[str, list[dict[str, Any]]]:
    """``sheet`` with the context facts and lines appended. With no additions the sheet is unchanged."""
    return {
        "facts": [*map(dict, sheet.get("facts") or []), *map(dict, additions.get("facts") or [])],
        "templates": [*map(dict, sheet.get("templates") or []), *map(dict, additions.get("templates") or [])],
    }
