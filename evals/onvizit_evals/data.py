"""Loaders for the authored evaluation fixtures in evals/datasets (not patient data, not shipped)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from onvizit_inference.lanes.catalogue import CatalogueItem

DATASETS = Path(__file__).resolve().parents[1] / "datasets"


@dataclass(frozen=True)
class GoldFact:
    item_id: str
    value: Any
    quote: str
    start: int
    end: int


@dataclass(frozen=True)
class ExtractionCase:
    id: str
    department: str
    text: str
    expected: tuple[GoldFact, ...]
    identifiers: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    language: str = "tr"
    # Values the patient did not state (a careless model proposes them); none may survive.
    traps: tuple[GoldFact, ...] = ()


@dataclass(frozen=True)
class RankerCase:
    id: str
    department: str
    context: dict[str, Any]
    eligible: tuple[str, ...]
    # Top-1: the clinically best next questions (any member counts as correct).
    acceptable: tuple[str, ...]
    # Informative set: every question that would usefully split the working hypotheses here
    # (a superset of ``acceptable``; defaults to it).
    informative: tuple[str, ...] = ()


@dataclass(frozen=True)
class SummaryCase:
    id: str
    facts: tuple[dict[str, str], ...] = field(default_factory=tuple)


class FixtureError(ValueError):
    """An eval dataset file is malformed."""


def load_catalogues(path: Path = DATASETS / "catalogues.yaml") -> dict[str, list[CatalogueItem]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {dept: [CatalogueItem(**item) for item in items] for dept, items in raw.items()}


def _facts(raw: dict[str, Any], key: str) -> tuple[GoldFact, ...]:
    text, facts = raw["text"], []
    for f in raw.get(key) or []:
        start = text.find(f["quote"])
        if start < 0:
            raise FixtureError(f"{raw['id']}: quote not in text: {f['quote']!r}")
        facts.append(GoldFact(f["item_id"], f["value"], f["quote"], start, start + len(f["quote"])))
    return tuple(facts)


def load_extraction(
    path: Path = DATASETS / "extraction_tr.yaml", *more: Path, multilingual: bool = True
) -> list[ExtractionCase]:
    """Turkish set plus, by default, the non-Turkish/regression set (extraction_multilingual.yaml) and
    the hard precision set (extraction_hard.yaml: hypotheticals, third person, questions, denial
    lists, uncertainty, Turkish typed without Turkish letters)."""
    paths = [path, *more]
    if multilingual and path == DATASETS / "extraction_tr.yaml":
        paths += [DATASETS / "extraction_multilingual.yaml", DATASETS / "extraction_hard.yaml"]
    cases = []
    for p in paths:
        for raw in yaml.safe_load(p.read_text(encoding="utf-8"))["cases"]:
            cases.append(
                ExtractionCase(
                    raw["id"],
                    raw["department"],
                    raw["text"],
                    _facts(raw, "expected"),
                    tuple(raw.get("identifiers") or ()),
                    tuple(raw.get("tags") or ()),
                    raw.get("language", "tr"),
                    _facts(raw, "traps"),
                )
            )
    return cases


def load_ranker(path: Path = DATASETS / "ranker_tr.yaml") -> list[RankerCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        acceptable = tuple(r["acceptable"])
        informative = tuple(dict.fromkeys([*acceptable, *(r.get("informative") or [])]))
        cases.append(
            RankerCase(r["id"], r["department"], r["context"], tuple(r["eligible"]), acceptable, informative)
        )
    return cases


def load_summary(path: Path = DATASETS / "summary_tr.yaml") -> list[SummaryCase]:
    return [
        SummaryCase(r["id"], tuple(r["facts"]))
        for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
    ]


# ``premise_denied`` (live booth 2026-12-12): the patient corrects the question's premise ("basim agriyo
# dedim belim degil" to "Bel ağrınızla birlikte …"); read by the rules only.
ANSWER_INTENTS = frozenset({"why_asked", "not_understood", "repeat", "stop", "off_topic", "premise_denied"})
# Why the deterministic reader deliberately gives no answer (``onvizit_protocols.understand.Abstain``):
# the booth asks again; neither the model lane nor the keyword reader may answer instead.
ANSWER_ABSTAINS = frozenset(
    {
        "symptom_negation",
        "episodic",
        "said_before",
        "past_event",
        "other_person",
        "negated_option",
        "question",
        "partial_option",
        # Sim review r14 (M1, M7, M2).
        "conflicting_options",
        "mixed_parts",
        "premise_correction",
    }
)


@dataclass(frozen=True)
class AnswerCase:
    """One short reply to one scripted question: an answer (``values``), a meta ``intent``, or both
    (a clear yes/no said together with "why are you asking?": "yok. ne alakası var")."""

    id: str
    item_id: str
    text: str
    layer: str  # rules: the deterministic reader must get it; model: left to the interpret lane
    values: tuple[Any, ...] = ()
    confidence: str | None = None
    intent: str | None = None
    language: str = "tr"
    tags: tuple[str, ...] = ()
    department: str = "dahiliye"  # the pack whose item is asked
    abstain: str | None = None  # the rules abstain on purpose (no candidates, no intent, no model)
    #: C-MED ruling on #271 (8015390773): a checked "no" that may also be no reading at all (the item is asked
    #: again), never a yes. Only with ``values: [no]``, ``needs_check`` and layer rules.
    or_no_reading: bool = False


def load_answers(path: Path = DATASETS / "answers_tr.yaml") -> list[AnswerCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        exp = r["expected"]
        intent = exp.get("intent")
        abstain = exp.get("abstain")
        if abstain is not None:
            if abstain not in ANSWER_ABSTAINS or intent or exp.get("values") or r["layer"] != "rules":
                raise FixtureError(f"{r['id']}: an abstention is a known reason alone, layer rules")
        elif (intent is None and not exp.get("values")) or (intent and intent not in ANSWER_INTENTS):
            raise FixtureError(f"{r['id']}: expected needs values, a known intent, or both")
        if r["layer"] not in {"rules", "model"}:
            raise FixtureError(f"{r['id']}: layer must be rules or model")
        or_no_reading = bool(exp.get("or_no_reading", False))
        if or_no_reading and (
            exp.get("values") != ["no"] or exp.get("confidence") != "needs_check" or r["layer"] != "rules"
        ):
            raise FixtureError(f"{r['id']}: or_no_reading goes with a checked no alone, layer rules")
        cases.append(
            AnswerCase(
                r["id"],
                r["item_id"],
                r["text"],
                r["layer"],
                tuple(exp.get("values") or ()),
                exp.get("confidence"),
                intent,
                r.get("language", "tr"),
                tuple(r.get("tags") or ()),
                r.get("department", "dahiliye"),
                abstain,
                or_no_reading,
            )
        )
    return cases


@dataclass(frozen=True)
class NormaliseCase:
    """Turkish patient text as typed (no Turkish letters, spoken forms) and its standard written form;
    ``expected == text`` means the text must stay unchanged."""

    id: str
    text: str
    expected: str
    tags: tuple[str, ...] = ()


def load_normalise(path: Path = DATASETS / "normalise_tr.yaml") -> list[NormaliseCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        if not isinstance(r.get("text"), str) or not isinstance(r.get("expected"), str):
            raise FixtureError(f"{r.get('id')}: text and expected must be strings")
        cases.append(NormaliseCase(r["id"], r["text"], r["expected"], tuple(r.get("tags") or ())))
    return cases


def run_normalise(cases: list[NormaliseCase] | None = None) -> list[tuple[str, str, str, str]]:
    """Deterministic (no model): (case id, text, expected, produced) for ``score_normalise``."""
    from onvizit_protocols.normalise_tr import normalise_tr

    return [(c.id, c.text, c.expected, normalise_tr(c.text)) for c in cases or load_normalise()]


@dataclass(frozen=True)
class MedicineCase:
    """A list answer and the entries ``onvizit_protocols.medicines`` must read from it."""

    id: str
    list: str  # medicines | allergies | conditions
    text: str
    expected: tuple[dict[str, Any], ...]
    stt_low: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    #: The yes/no item the text answers ("current_medicines", "chronic_illness", "diabetes"): the reply
    #: is read by ``medicines.list_reply`` (yes plus these entries; ``expected: []`` = not that path).
    reply_to: str | None = None
    #: The parts of the text no entry names, kept for staff exactly as typed
    #: (``medicines.unmatched_parts``); None: not checked.
    as_told: tuple[str, ...] | None = None


_MED_FIELDS = frozenset(
    (
        "ingredient code status match dose unit times per when food as_needed class icd reason"
        " category display"
    ).split()
)


def load_medicines(path: Path = DATASETS / "medicines_tr.yaml") -> list[MedicineCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        if r.get("list") not in ("medicines", "allergies", "conditions") or not isinstance(
            r.get("text"), str
        ):
            raise FixtureError(f"{r.get('id')}: list and text are required")
        expected = r.get("expected")
        if not isinstance(expected, list) or any(
            not isinstance(e, dict) or set(e) - _MED_FIELDS for e in expected
        ):
            raise FixtureError(f"{r.get('id')}: expected must be a list of entries with known fields")
        as_told = r.get("as_told")
        if as_told is not None and (
            not isinstance(as_told, list) or not all(isinstance(x, str) for x in as_told)
        ):
            raise FixtureError(f"{r.get('id')}: as_told must be a list of texts")
        cases.append(
            MedicineCase(
                r["id"],
                r["list"],
                r["text"],
                tuple(expected),
                tuple(r.get("stt_low") or ()),
                tuple(r.get("tags") or ()),
                r.get("reply_to"),
                tuple(as_told) if as_told is not None else None,
            )
        )
    return cases


def run_medicines(cases: list[MedicineCase] | None = None) -> list[tuple[MedicineCase, list[dict[str, Any]]]]:
    """Deterministic (no model): each case with the entries the reader produced."""
    from onvizit_protocols.medicines import apply_stt, list_reply, parse_list

    out = []
    for c in cases or load_medicines():
        if c.reply_to:
            reply = list_reply(c.reply_to, c.text)
            read = list(reply.entries) if reply is not None else []
        else:
            read = parse_list(c.list, c.text)  # type: ignore[arg-type]
        entries = apply_stt(read, {w.lower() for w in c.stt_low})
        out.append((c, [e.as_dict() for e in entries]))
    return out


@dataclass(frozen=True)
class ClarifyCase:
    """A medicine the booth clarifies (``onvizit_protocols.medicine_clarify``): the list answer, the patient's
    taps in order and what must come of them; or (``kind: staff_check``) told or confirmed medicines,
    allergies and conditions and the staff-only lines they must give."""

    id: str
    kind: str  # clarify | staff_check
    text: str
    taps: tuple[dict[str, Any], ...]
    expect: dict[str, Any]
    mode: str | None = None
    checks: dict[str, Any] | None = None
    tags: tuple[str, ...] = ()


_CLARIFY_EXPECT = frozenset(
    "first_options first_kind outcome name never_asked asked max_turns conflicts line note lines".split()
)
_TAP_KEYS = frozenset("pick none unknown indication prescriber times timing dose appearance duration".split())


def load_medicine_clarify(path: Path = DATASETS / "medicine_clarify_tr.yaml") -> list[ClarifyCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        kind = r.get("kind", "clarify")
        expect = r.get("expect")
        known = isinstance(expect, dict) and not set(expect) - _CLARIFY_EXPECT
        if kind not in ("clarify", "staff_check") or not known:
            raise FixtureError(f"{r.get('id')}: kind and expect (known fields) are required")
        taps = r.get("taps") or []
        if any(not isinstance(t, dict) or len(t) != 1 or set(t) - _TAP_KEYS for t in taps):
            raise FixtureError(f"{r.get('id')}: each tap is one of {sorted(_TAP_KEYS)}")
        if kind == "clarify" and not isinstance(r.get("text"), str):
            raise FixtureError(f"{r.get('id')}: text is required")
        cases.append(
            ClarifyCase(
                r["id"],
                kind,
                str(r.get("text") or ""),
                tuple(taps),
                dict(expect),
                r.get("mode"),
                r.get("checks"),
                tuple(r.get("tags") or ()),
            )
        )
    return cases


def run_medicine_clarify(cases: list[ClarifyCase] | None = None) -> list[tuple[ClarifyCase, list[str]]]:
    """Deterministic (no model): each case with what went wrong (empty when it holds)."""
    from onvizit_protocols import medicine_clarify as mc
    from onvizit_protocols.medicines import load_lexicons, parse_medicines

    lex = load_lexicons()
    checks = mc.load_checks(lex)
    out = []
    for c in cases or load_medicine_clarify():
        wrong: list[str] = []
        if c.kind == "staff_check":
            spec = c.checks or {}

            def named(rows: list[Any]) -> list[Any]:
                return [mc.Named(str(r[0]), str(r[1]), bool(r[2]) if len(r) > 2 else True) for r in rows]

            lines = mc.staff_checks(
                named(spec.get("medicines", [])),
                named(spec.get("allergies", [])),
                named(spec.get("conditions", [])),
                lex,
                checks,
            )
            if lines != list(c.expect.get("lines", [])):
                wrong.append(f"lines {lines!r}")
            out.append((c, wrong))
            continue
        found = [e.as_dict() for e in parse_medicines(c.text, lex)]
        entry = found[0] if found else mc.described_entry(c.text)
        if entry is None:
            out.append((c, ["no entry to clarify"]))
            continue
        mode = c.mode or mc.eligible(entry) or "dig"
        history: list[dict[str, Any]] = []
        asked: list[str] = []
        taps = list(c.taps)
        step = mc.next_step(entry, history, lex, checks, mode)
        first = step
        while step.kind != "done" and taps:
            tap = taps.pop(0)
            ((key, value),) = tap.items()
            if step.kind == "options":
                offered = [o.ingredient for o in step.options]
                answer = {"pick": value, "none": "none", "unknown": "unknown"}.get(key)
                if answer is None or (key == "pick" and value not in offered):
                    wrong.append(f"tap {tap!r} met options {offered!r}")
                    break
                history.append({"step": "options", "offered": offered, "answer": answer})
            else:
                asked.append(str(step.question))
                if key == "unknown":
                    value = "unknown"
                elif key != step.question:
                    wrong.append(f"tap {tap!r} met question {step.question}")
                    break
                history.append({"step": "question", "id": step.question, "answer": value})
            step = mc.next_step(entry, history, lex, checks, mode)
        if step.kind == "question":
            asked.append(str(step.question))
        res = mc.result(entry, history, lex, checks, mode)
        e = c.expect
        if "first_kind" in e and first.kind != e["first_kind"]:
            wrong.append(f"first step {first.kind}")
        first_names = [o.name for o in first.options]
        if "first_options" in e and first_names[: len(e["first_options"])] != e["first_options"]:
            wrong.append(f"first options {first_names!r}")
        if "outcome" in e and (step.outcome if step.kind == "done" else None) != e["outcome"]:
            wrong.append(f"outcome {step.kind}/{step.outcome}")
        if "name" in e and res["name"] != e["name"]:
            wrong.append(f"name {res['name']!r}")
        if any(q in asked for q in e.get("never_asked", [])):
            wrong.append(f"asked {asked!r}")
        if "asked" in e and asked[: len(e["asked"])] != e["asked"]:
            wrong.append(f"asked {asked!r}")
        if "max_turns" in e and len(history) > e["max_turns"]:
            wrong.append(f"{len(history)} turns")
        if "conflicts" in e and [k for x in res["conflicts"] for k in x["kinds"]] != e["conflicts"]:
            wrong.append(f"conflicts {res['conflicts']!r}")
        if "line" in e and mc.unidentified_line_tr(entry["said"], res["details"]) != e["line"]:
            wrong.append(f"line {mc.unidentified_line_tr(entry['said'], res['details'])!r}")
        if "note" in e and [mc.mismatch_note_tr(x, res["details"]) for x in res["conflicts"]] != [e["note"]]:
            wrong.append("note")
        out.append((c, wrong))
    return out


@dataclass(frozen=True)
class LocaliseCase:
    id: str
    department: str
    turns: tuple[str, ...]
    reply: dict[str, str] | None
    expect: dict[str, Any]
    tags: tuple[str, ...] = ()


_LOCALISE_EXPECT = frozenset("told not_told pending where intent candidates premise_said_none".split())


def load_localise(path: Path = DATASETS / "localise_tr.yaml") -> list[LocaliseCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        expect = r.get("expect")
        turns = r.get("turns") or []
        reply = r.get("reply")
        if not isinstance(expect, dict) or set(expect) - _LOCALISE_EXPECT:
            raise FixtureError(f"{r.get('id')}: expect (known fields) is required")
        if not (turns or reply) or not all(isinstance(t, str) for t in turns):
            raise FixtureError(f"{r.get('id')}: turns or a reply is required")
        if reply is not None and not (isinstance(reply, dict) and {"item", "text"} <= set(reply)):
            raise FixtureError(f"{r.get('id')}: reply needs item and text")
        cases.append(
            LocaliseCase(
                r["id"], str(r["department"]), tuple(turns), reply, dict(expect), tuple(r.get("tags") or ())
            )
        )
    return cases


def run_localise(cases: list[LocaliseCase] | None = None) -> list[tuple[LocaliseCase, list[str]]]:
    """Deterministic (no model): the story turns read by the story cue rules and the body-site reader in
    order (the pending note carried from turn to turn, as the API does), a reply read by the reply
    reader; each case with what went wrong (empty when it holds)."""
    from onvizit_protocols import PackRegistry
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.body_sites import load_body_sites
    from onvizit_protocols.decision_model import load_tables, table_terms
    from onvizit_protocols.narrative_fill import (
        cue_facts_for_table,
        proxy_story,
        site_facts_from_text,
        story_symptom_fact,
    )
    from onvizit_protocols.understand import understand

    content = Path(__file__).resolve().parents[2] / "content"
    reg = PackRegistry.load(content / "packs")
    tables = load_tables(content / "decision")
    table = load_body_sites()
    out = []
    for c in cases or load_localise():
        wrong: list[str] = []
        pack = reg.pack(c.department)
        specs = [
            {
                "item_id": i,
                "kind": it.kind,
                "red_flag": it.red_flag,
                "derived_from": it.derived_from,
                "options": [{"code": o.code} for o in it.options],
            }
            for i, it in pack.items.items()
        ]
        told: dict[str, Any] = {}
        pending: tuple[str, ...] = ()
        localised: tuple[str, ...] = ()
        before = ""
        for turn in c.turns:
            free = [s for s in specs if s["item_id"] not in told]
            # Sim review r21: a story written for a relative ("babam için yazıyorum") is read as the API
            # reads it (``proxy_story``: the relative's clauses are the patient's).
            proxy = proxy_story(f"{before}\n{turn}")
            # Pack revision 21 (N2): with the department table's deny words, as the API reads it.
            dept_table = tables.get(c.department)
            for item_id, value, _a, _b in cue_facts_for_table(dept_table, turn, free, proxy, before=before):
                told.setdefault(item_id, value)
            # Pack revision 20 (review of the build): a red flag told in the reader's own forms, as the
            # API's cue fill reads it ("bebek hiç kıpırdamadı", ``story_symptom_fact``).
            for spec in free:
                if spec["red_flag"] and spec["kind"] == "yes_no" and spec["item_id"] not in told:
                    fact = story_symptom_fact(turn, spec["item_id"], before, proxy)
                    if fact is not None:
                        told[fact[0]] = fact[1]
            reading = site_facts_from_text(turn, specs, pending, localised, told)
            for item_id, value, _a, _b, _r in reading.facts:
                told.setdefault(item_id, value)
            pending = reading.pending
            localised = tuple(dict.fromkeys([*localised, *(s for s, _ in reading.localised)]))
            before = f"{before} {turn}".strip()
        e = c.expect
        for item_id, value in (e.get("told") or {}).items():
            if told.get(item_id) != value:
                wrong.append(f"told {item_id}={told.get(item_id)!r}")
        wrong += [f"told {i}" for i in e.get("not_told", []) if i in told]
        if "pending" in e and list(pending) != list(e["pending"]):
            wrong.append(f"pending {list(pending)!r}")
        if "where" in e:
            where = sorted(i for i in table.location_items_for(pending) if i in pack.items and i not in told)
            if where != sorted(e["where"]):
                wrong.append(f"where {where!r}")
        if c.reply is not None:
            locs = [reg.localized(c.department, lang) for lang in ("tr", "en", "ar", "ru")]
            terms = item_terms(pack, c.reply["item"], locs)
            if terms.red_flag and c.department in tables:
                terms = table_terms(tables[c.department], terms)
            got = understand(terms, c.reply["text"])
            if "intent" in e and got.intent != e["intent"]:
                wrong.append(f"intent {got.intent!r}")
            if "candidates" in e and [u.value for u in got.candidates] != e["candidates"]:
                wrong.append(f"candidates {[u.value for u in got.candidates]!r}")
            if e.get("premise_said_none") and (got.premise is None or got.premise.denied is not None):
                wrong.append(f"premise {got.premise!r}")
        out.append((c, wrong))
    return out


@dataclass(frozen=True)
class StoryCase:
    id: str
    department: str
    answers: dict[str, Any]
    #: The list read-back the story brief replaced (record only, never compared).
    before_tr: str
    #: Language → the patient's story brief.
    expected: dict[str, str]
    expected_staff_tr: str
    #: ``{item_id: entries}`` recorded with a list answer (the structured medicine entries), if any.
    lists: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def load_story(path: Path = DATASETS / "story_brief.yaml") -> list[StoryCase]:
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        expected = r.get("expected")
        if not isinstance(r.get("answers"), dict) or not isinstance(expected, dict) or "tr" not in expected:
            raise FixtureError(f"{r.get('id')}: answers and expected (with tr) are required")
        cases.append(
            StoryCase(
                r["id"],
                r["department"],
                dict(r["answers"]),
                str(r.get("before_tr") or ""),
                {str(k): str(v) for k, v in expected.items()},
                str(r.get("expected_staff_tr") or ""),
                {str(k): list(v) for k, v in (r.get("lists") or {}).items()},
            )
        )
    return cases


def _story_brief(registry: Any, case: StoryCase, lang: str, voice: str = "patient") -> str:
    from onvizit_protocols.summary import build_patient_summary

    pack = registry.pack(case.department)
    answers = {
        k: {"value": v, "evidence": [{"kind": "answer", "ref": "event:1"}]} for k, v in case.answers.items()
    }
    localized = registry.localized(case.department, lang) if lang != "tr" else None
    summary = build_patient_summary(
        pack, list(answers), answers, [], set(), "GREEN", localized, voice=voice, lists=case.lists or None
    )
    if voice == "staff":
        return str(summary["readback_text_tr"])
    # Owner report 2026-12: the patient's signed read-back is the short brief history (story.brief_text);
    # the pinned briefs check the story templates of the patient voice, read from the same rows.
    from onvizit_protocols.story import story_text

    rows = [i for sec in summary["sections"] for i in sec["items"]]
    return story_text(pack, rows, answers, lang, localized=localized, lists=case.lists or None)


def run_story(cases: list[StoryCase] | None = None) -> list[tuple[StoryCase, list[str]]]:
    """Deterministic (no model): each case with the briefs that differ from the pinned text."""
    from onvizit_protocols import PackRegistry

    registry = PackRegistry.load(Path(__file__).resolve().parents[2] / "content" / "packs")
    out = []
    for c in cases or load_story():
        pack = registry.pack(c.department)
        wrong = [f"not an item of {c.department}: {k}" for k in c.answers if k not in pack.items]
        for lang, text in c.expected.items():
            got = _story_brief(registry, c, lang)
            if got != text:
                wrong.append(f"{lang}: {got!r}")
        staff = _story_brief(registry, c, "tr", "staff")
        if c.expected_staff_tr and staff != c.expected_staff_tr:
            wrong.append(f"staff: {staff!r}")
        out.append((c, wrong))
    return out


def split(ids: list[str], val_fraction: float = 0.4) -> tuple[set[str], set[str]]:
    """Deterministic train/validation split by hashed id."""
    train, val = set(), set()
    for case_id in ids:
        bucket = int(hashlib.sha256(case_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        (val if bucket < val_fraction else train).add(case_id)
    return train, val
