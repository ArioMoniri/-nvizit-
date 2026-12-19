"""ICD council lane: confirmed facts of the visit → ICD-10 and ICD-11 suggestions for the doctor.

The block this lane returns is ``_onvizit.icd_suggestions`` of docs/contracts/onprem-v1.md, section 11.
Every item is a suggestion: never a diagnosis, never shown to the patient, never in a log line, a
metric label, a trace or MEDLOG (MEDLOG keeps hashes and counts, as for every lane).

Stages:

1. *Gates.* Off unless switched on; ``unavailable`` without usable tables; nothing at all when fewer
   than three confirmed complaint facts exist. Only confirmed facts of this visit are read: a fact
   from the previous-visit context or one the patient has not confirmed is neither sent nor citable.
2. *Shortlist* (deterministic): table titles that share words with the facts, offered to the seats.
3. *Seats*: ``icd.seats`` parallel background calls through the model pool, each with its own
   instruction file. A seat returns codes only: system, code, title, fact ids. No reasoning text.
4. *Table check* (deterministic): a code that is not in the table, or whose title names something
   else, is dropped and never repaired. The stored title is always the table's.
5. *Scope* (fixed, not a setting): a sign or symptom code must rest on a complaint fact; any other
   code only on a condition the patient said they have, and it is labelled ``stated_condition``.
   A diagnosis drawn from the complaint is out of scope. A denied symptom supports nothing.
6. *Vote*: kept at ``icd.quorum`` seats. Leaves that miss the quorum lend their seats to their
   category, which is kept instead when it reaches the quorum that way. A category is not kept
   beside one of its own leaves.
7. *Verify*: one call per kept code; a ``no``, a failure or an answer that cites none of the facts
   the seats rested the code on drops it.
8. *Pair and limit*: an ICD-10 and an ICD-11 code the shipped map links become one item; at most
   ``icd.max_suggestions`` per system. Votes go to the audit block only; no score is stored.

The tables may hold ICD-11 alone (the list WHO publishes with Turkish titles, before a hospital has
imported its ICD-10 list): every item then carries one ICD-11 code and ``mapped: false``. An ICD-11
code is stored with its title and its WHO URI, as the WHO licence asks; one without a URI is dropped.

Fewer than half the seats answering gives ``unavailable``. There is no template fallback: no
suggestion is the safe default.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from onvizit_protocols import icd_tables
from onvizit_protocols.icd_tables import Entry, IcdTableError, IcdTables
from pydantic import BaseModel, Field, model_validator

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt
from onvizit_inference.registry import ResolvedLane

SYSTEMS = icd_tables.SYSTEMS
# One instruction file per seat, so that the votes are not copies of one answer. With more seats
# than files the files are used again in turn.
SEAT_PROMPTS = ("icd_seat_symptom", "icd_seat_stated", "icd_seat_conservative")
VERIFY_PROMPT = "icd_verify"
# The lane of the model registry (endpoint, model, timeout) and of MEDLOG: report writing.
REGISTRY_LANE = "summary"
METRIC_LANE = "icd"
MIN_COMPLAINT_FACTS = 3
SHORTLIST_PER_SYSTEM = 40
SHORTLIST_PER_FACT = 6
SEAT_CODES_PER_SYSTEM = 5
MAX_FACTS = 200
MAX_TALLY = 60
COUNCIL_DEADLINE_S = 45.0
#: Label values of ``onvizit_inference_icd_codes_total{stage}``: stage words, never a code or a title.
STAGES = (
    "proposed",
    "kept",
    "unknown_code",
    "title_mismatch",
    "no_fact",
    "out_of_scope",
    "below_quorum",
    "covered",
    "side_unknown",
    "verify_failed",
    "over_limit",
)
Side = Literal["", "Sağ", "Sol", "Bilateral"]
_ROLE_TR = {"complaint": "yakinma", "stated_condition": "bilinen_hastalik"}
_GROUP_TR = {"symptom": "belirti", "stated_condition": "bilinen_hastalik"}
_GROUP_ROLE = {"symptom": "complaint", "stated_condition": "stated_condition"}

SEAT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "codes": {
            "type": "array",
            "maxItems": 2 * SEAT_CODES_PER_SYSTEM,
            "items": {
                "type": "object",
                "properties": {
                    "system": {"enum": list(SYSTEMS)},
                    "code": {"type": "string", "minLength": 1, "maxLength": 16},
                    "title": {"type": "string", "maxLength": 300},
                    "fact_ids": {
                        "type": "array",
                        "maxItems": 20,
                        "items": {"type": "string", "maxLength": 80},
                    },
                },
                "required": ["system", "code", "title", "fact_ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["codes"],
    "additionalProperties": False,
}
VERIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "supported": {"type": "boolean"},
        "fact_ids": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 80}},
    },
    "required": ["supported", "fact_ids"],
    "additionalProperties": False,
}


class IcdFact(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    # complaint: about today's complaint (the main complaint, its features, accompanying symptoms);
    # stated_condition: a condition the patient said they have; other: anything else (not read).
    role: Literal["complaint", "stated_condition", "other"]
    label: str = Field(default="", max_length=200)
    value: str = Field(default="", max_length=600)
    # absent: the patient denied it ("Ateş: Hayır"). A denied fact is shown to the seats and counts
    # as a confirmed complaint fact, but no code can rest on it.
    polarity: Literal["present", "absent"] = "present"
    status: Literal["confirmed", "told"] = "confirmed"
    origin: Literal["visit", "context"] = "visit"
    side: Side = ""


class IcdRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    facts: list[IcdFact] = Field(default_factory=list, max_length=MAX_FACTS)
    age_years: int | None = Field(default=None, ge=0, le=130)
    sex: Literal["F", "M"] | None = None
    # The live settings (docs/contracts/onprem-v1.md, section 9), sent by the caller with each
    # request; None takes this service's own default (``ONVIZIT_ICD_*``).
    enabled: bool | None = None
    seats: int | None = Field(default=None, ge=3, le=9)
    quorum: int | None = Field(default=None, ge=2, le=9)
    max_suggestions: int | None = Field(default=None, ge=1, le=3)
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False

    @model_validator(mode="after")
    def _quorum_within_seats(self) -> IcdRequest:
        if self.seats is not None and self.quorum is not None and self.quorum > self.seats:
            self.quorum = self.seats
        return self


# ---- the tables at run time


class IcdRuntime:
    """The table directory as this process sees it, and the result of the last self-check.

    The tables are read on first use and again whenever a file of the directory changes, so tables
    put in place after the start are picked up without a restart. A failed load is remembered until
    the directory changes. The self-check result belongs to one manifest: other tables, check again.

    :meth:`use` points this process at another directory (the version activated in the admin panel,
    fetched by :mod:`onvizit_inference.icd_sync`); ``live`` holds the ``icd.*`` settings set from the
    panel, which win over the values this process was started with.
    """

    def __init__(
        self,
        directory: str,
        *,
        allow_synthetic: bool = False,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.directory = directory.strip()
        self.allow_synthetic = allow_synthetic
        self._clock = clock
        self._signature: tuple[Any, ...] | None = None
        self._loaded: IcdTables | None = None
        self._error: str | None = "missing"
        self._check: tuple[str, bool, str | None, float] | None = None  # digest, passed, code, at
        self._lock = threading.Lock()  # the tables are read off the event loop
        self.version: str | None = None  # the admin panel's name of the tables in use
        self.live: dict[str, Any] = {}

    def use(self, directory: str, version: str | None) -> None:
        with self._lock:
            self.directory, self.version = directory.strip(), version
            self._signature = None

    def _stat(self) -> tuple[Any, ...] | None:
        if not self.directory:
            return None
        try:
            files = sorted(p for p in Path(self.directory).iterdir() if p.is_file())[:16]
            return tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in files)
        except OSError:
            return None

    def _refresh(self) -> None:
        with self._lock:
            self._refresh_locked()

    def _refresh_locked(self) -> None:
        signature = self._stat()
        if signature is None:
            self._signature, self._loaded, self._error = None, None, "missing"
            return
        if signature == self._signature:
            return
        self._signature = signature
        try:
            self._loaded, self._error = icd_tables.load(self.directory), None
        except IcdTableError as exc:
            self._loaded, self._error = None, exc.code

    def tables(self) -> tuple[IcdTables | None, str]:
        """(tables, state): ``ready``, ``synthetic`` (test tables), ``missing`` or ``invalid``."""
        self._refresh()
        if self._loaded is None:
            return None, "missing" if self._error == "missing" else "invalid"
        return self._loaded, "synthetic" if self._loaded.synthetic else "ready"

    def usable(self) -> IcdTables | None:
        """The tables a suggestion may be made from: licensed ones, or test tables where allowed."""
        tables, state = self.tables()
        return tables if state == "ready" or (state == "synthetic" and self.allow_synthetic) else None

    def record_self_check(self, passed: bool, code: str | None) -> dict[str, Any]:
        tables, _ = self.tables()
        self._check = (tables.digest if tables else "", passed, code, self._clock())
        return self.self_check_state()

    def self_check_state(self) -> dict[str, Any]:
        tables, _ = self.tables()
        if self._check is None or self._check[0] != (tables.digest if tables else ""):
            return {"state": "not_run", "code": None}
        return {"state": "passed" if self._check[1] else "failed", "code": self._check[2]}

    def status(self) -> dict[str, Any]:
        """For the admin panel: may ``icd.enabled`` be switched on? Counts and editions; no codes."""
        tables, state = self.tables()
        check = self.self_check_state()
        return {
            "tables": state,
            "error": self._error,
            "synthetic": tables.synthetic if tables else None,
            "version": self.version,
            "systems": list(tables.systems) if tables else None,
            "editions": tables.editions if tables else None,
            "rows": {s: tables.rows(s) for s in tables.systems} if tables else None,
            "map_links": sum(len(t) for _, t in tables.map_items()) if tables else None,
            "manifest_sha256": tables.digest if tables else None,
            "self_check": check,
            "can_enable": state == "ready" and check["state"] == "passed",
        }


# ---- the council


@dataclass
class _Vote:
    """One code that passed the table check and the scope: who proposed it, resting on what."""

    entry: Entry
    group: str
    seats: set[int] = field(default_factory=set)
    fact_ids: set[str] = field(default_factory=set)
    verified: bool = False
    rolled_up: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return (self.entry.system, self.entry.code)


@dataclass
class _Run:
    """What one council did, without any text: for the block, the metrics and the self-check."""

    answered: int = 0
    stages: dict[str, int] = field(default_factory=dict)
    tally: list[dict[str, Any]] = field(default_factory=list)
    items: list[dict[str, Any]] = field(default_factory=list)

    def count(self, stage: str, n: int = 1) -> None:
        if n:
            self.stages[stage] = self.stages.get(stage, 0) + n


def _eligible(facts: list[IcdFact]) -> list[IcdFact]:
    """Confirmed facts of this visit about the complaint or a stated condition, without repeats."""
    seen: set[str] = set()
    out = []
    for fact in facts:
        ok = fact.status == "confirmed" and fact.origin == "visit" and fact.role in _ROLE_TR
        if ok and fact.id not in seen:
            seen.add(fact.id)
            out.append(fact)
    return out


def _shortlist(tables: IcdTables, facts: list[IcdFact]) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {system: [] for system in SYSTEMS}
    for system in tables.systems:
        found: dict[str, Entry] = {}
        for fact in facts:
            if fact.polarity != "present":
                continue
            chapters = tables.symptom_chapters(system) if fact.role == "complaint" else None
            text = f"{fact.label} {fact.value}"
            for entry in tables.search(system, text, SHORTLIST_PER_FACT, chapters=chapters):
                if fact.role == "stated_condition" and tables.is_symptom(entry):
                    continue
                found.setdefault(entry.code, entry)
        out[system] = [
            {"kod": e.code, "baslik": e.title} for e in list(found.values())[:SHORTLIST_PER_SYSTEM]
        ]
    return out


def _fact_view(facts: list[IcdFact], texts: dict[str, tuple[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "id": f.id,
            "tur": _ROLE_TR[f.role],
            "baslik": texts[f.id][0],
            "deger": texts[f.id][1],
            "durum": "var" if f.polarity == "present" else "yok",
        }
        for f in facts
    ]


async def _ask(deps: LaneDeps, resolved: ResolvedLane, req: ModelRequest) -> dict[str, Any] | None:
    """The validated answer of one call, or None: an error, or an answer outside the schema."""
    try:
        result = await deps.llm.complete(resolved, req)
    except LlmError:
        return None
    return result.data if result.schema_valid and isinstance(result.data, dict) else None


async def _gather(calls: list[Any], deadline_s: float) -> list[dict[str, Any] | None]:
    """All calls in parallel; a call still running at the deadline counts as not answered."""
    tasks = [asyncio.ensure_future(call) for call in calls]
    if not tasks:
        return []
    try:
        _, pending = await asyncio.wait(tasks, timeout=deadline_s)
    except BaseException:
        for task in tasks:
            task.cancel()
        raise
    for task in pending:
        task.cancel()
    return [None if t in pending or t.cancelled() or t.exception() else t.result() for t in tasks]


def _table_check(
    tables: IcdTables,
    answers: list[dict[str, Any] | None],
    by_id: dict[str, IcdFact],
    run: _Run,
) -> dict[tuple[str, str], _Vote]:
    """Stages 4 and 5: the proposals that exist in the table, are named rightly and are in scope."""
    votes: dict[tuple[str, str], _Vote] = {}
    for seat, answer in enumerate(answers):
        if answer is None:
            continue
        per_system = dict.fromkeys(SYSTEMS, 0)
        for proposal in answer.get("codes", []):
            system = proposal.get("system")
            if system not in per_system or per_system[system] >= SEAT_CODES_PER_SYSTEM:
                continue
            per_system[system] += 1
            run.count("proposed")
            entry = tables.lookup(system, proposal.get("code"))
            # An ICD-11 code is never stored without its URI (test tables may hold none).
            if entry is None or (system == "icd11" and not entry.uri):
                run.count("unknown_code")
                continue
            if not icd_tables.title_matches(entry, proposal.get("title")):
                run.count("title_mismatch")
                continue
            cited = [
                by_id[i]
                for i in dict.fromkeys(proposal.get("fact_ids") or [])
                if isinstance(i, str) and i in by_id and by_id[i].polarity == "present"
            ]
            if not cited:
                run.count("no_fact")
                continue
            group = "symptom" if tables.is_symptom(entry) else "stated_condition"
            resting = {f.id for f in cited if f.role == _GROUP_ROLE[group]}
            if not resting:
                run.count("out_of_scope")
                continue
            vote = votes.setdefault((system, entry.code), _Vote(entry, group))
            vote.seats.add(seat)
            vote.fact_ids |= resting
    return votes


def _vote(tables: IcdTables, votes: dict[tuple[str, str], _Vote], quorum: int, run: _Run) -> list[_Vote]:
    """Stage 6: codes at the quorum; a category in place of leaves that reach it only together."""
    kept = {key: v for key, v in votes.items() if len(v.seats) >= quorum}
    parents_of_kept = {(v.entry.system, v.entry.parent) for v in kept.values() if v.entry.parent}
    rolled: dict[tuple[str, str], _Vote] = {}
    for vote in votes.values():
        parent = tables.lookup(vote.entry.system, vote.entry.parent) if vote.entry.parent else None
        if vote.key in kept or parent is None:
            continue
        key = (parent.system, parent.code)
        if key in kept or key in parents_of_kept:
            continue
        up = rolled.get(key)
        if up is None:
            own = votes.get(key)
            up = rolled[key] = _Vote(parent, vote.group, rolled_up=True)
            if own is not None and own.group == vote.group:
                up.seats |= own.seats
                up.fact_ids |= own.fact_ids
        if up.group == vote.group:
            up.seats |= vote.seats
            up.fact_ids |= vote.fact_ids
    for key, up in rolled.items():
        if len(up.seats) >= quorum:
            kept[key] = up
            votes[key] = up
    run.count("below_quorum", sum(1 for key in votes if key not in kept))
    # A category and one of its own leaves both at the quorum: the leaf says it all.
    covered = {(v.entry.system, v.entry.parent) for v in kept.values() if v.entry.parent} & set(kept)
    run.count("covered", len(covered))
    return [v for key, v in kept.items() if key not in covered]


def _side(vote: _Vote, by_id: dict[str, IcdFact]) -> str | None:
    """The side of a code that needs one ("" when it needs none); None: needed and not known."""
    if not vote.entry.needs_side:
        return ""
    sides = {by_id[i].side for i in vote.fact_ids if by_id[i].side}
    return sides.pop() if len(sides) == 1 else None


def _items(
    tables: IcdTables,
    kept: list[_Vote],
    by_id: dict[str, IcdFact],
    order: dict[str, int],
    limit: int,
    run: _Run,
) -> list[dict[str, Any]]:
    """Stage 8: pair what the map links, order, and keep at most ``limit`` per system."""
    by_key = {v.key: v for v in kept}
    used: set[tuple[str, str]] = set()
    groups: list[tuple[_Vote | None, _Vote | None]] = []
    for vote in kept:
        if vote.entry.system != "icd10":
            continue
        partner = next(
            (
                by_key[("icd11", code)]
                for code in tables.mapped(vote.entry.code)
                if ("icd11", code) in by_key
                and ("icd11", code) not in used
                and by_key[("icd11", code)].group == vote.group
            ),
            None,
        )
        if partner is not None:
            used.add(partner.key)
        groups.append((vote, partner))
    groups += [(None, v) for v in kept if v.entry.system == "icd11" and v.key not in used]

    def rank(pair: tuple[_Vote | None, _Vote | None]) -> tuple[Any, ...]:
        members = [v for v in pair if v is not None]
        facts = set().union(*(v.fact_ids for v in members))
        return (
            members[0].group != "symptom",
            -max(len(v.seats) for v in members),
            -len(facts),
            members[0].entry.code,
        )

    taken = dict.fromkeys(SYSTEMS, 0)
    out: list[dict[str, Any]] = []
    for pair in sorted(groups, key=rank):
        members = [v for v in pair if v is not None]
        if any(taken[v.entry.system] >= limit for v in members):
            run.count("over_limit", len(members))
            continue
        for v in members:
            taken[v.entry.system] += 1
        facts = set().union(*(v.fact_ids for v in members))
        sides = {s for s in (_side(v, by_id) for v in members) if s}
        ten, eleven = pair
        out.append(
            {
                "icd10": {"code": ten.entry.code, "title": ten.entry.title} if ten else None,
                "icd11": {"code": eleven.entry.code, "title": eleven.entry.title, "uri": eleven.entry.uri}
                if eleven
                else None,
                "mapped": ten is not None and eleven is not None,
                "group": members[0].group,
                "level": "leaf" if all(v.entry.is_leaf for v in members) else "category",
                "side": sides.pop() if len(sides) == 1 else "",
                "fact_ids": sorted(facts, key=order.__getitem__),
            }
        )
        run.count("kept", len(members))
    return out


async def council(
    deps: LaneDeps,
    resolved: ResolvedLane,
    tables: IcdTables,
    facts: list[IcdFact],
    texts: dict[str, tuple[str, str]],
    *,
    seats: int,
    quorum: int,
    limit: int,
    age_years: int | None = None,
    sex: str | None = None,
) -> _Run | None:
    """Stages 2 to 8 over the eligible ``facts``. None: fewer than half the seats answered."""
    run = _Run()
    by_id = {f.id: f for f in facts}
    order = {f.id: n for n, f in enumerate(facts)}
    view = _fact_view(facts, texts)
    user: dict[str, Any] = {
        "bilgiler": view,
        # Title search over tens of thousands of rows: off the event loop.
        "aday_kodlar": await asyncio.to_thread(_shortlist, tables, facts),
        "en_fazla": SEAT_CODES_PER_SYSTEM,
    }
    if age_years is not None:
        user["yas"] = age_years
    if sex is not None:
        user["cinsiyet"] = sex
    seat_input = json.dumps(user, ensure_ascii=False)
    prompts = [load_prompt(SEAT_PROMPTS[n % len(SEAT_PROMPTS)]) for n in range(seats)]
    answers = await _gather(
        [
            _ask(
                deps,
                resolved,
                ModelRequest(
                    job="icd",
                    instructions=prompt.text,
                    input=seat_input,
                    schema=SEAT_SCHEMA,
                    max_output_tokens=700,
                ),
            )
            for prompt in prompts
        ],
        COUNCIL_DEADLINE_S,
    )
    run.answered = sum(1 for a in answers if a is not None)
    if run.answered * 2 < seats:
        return None

    votes = _table_check(tables, answers, by_id, run)
    kept = _vote(tables, votes, quorum, run)

    sided = []
    for vote in kept:
        if _side(vote, by_id) is None:
            run.count("side_unknown")
        else:
            sided.append(vote)

    verify_prompt = load_prompt(VERIFY_PROMPT)
    verdicts = await _gather(
        [
            _ask(
                deps,
                resolved,
                ModelRequest(
                    job="icd_verify",
                    instructions=verify_prompt.text,
                    input=json.dumps(
                        {
                            "kod": {
                                "sistem": vote.entry.system,
                                "kod": vote.entry.code,
                                "baslik": vote.entry.title,
                            },
                            "grup": _GROUP_TR[vote.group],
                            "bilgiler": view,
                        },
                        ensure_ascii=False,
                    ),
                    schema=VERIFY_SCHEMA,
                    max_output_tokens=200,
                ),
            )
            for vote in sided
        ],
        COUNCIL_DEADLINE_S,
    )
    verified = []
    for vote, verdict in zip(sided, verdicts, strict=True):
        agreed = (
            vote.fact_ids & {i for i in verdict.get("fact_ids", []) if isinstance(i, str)}
            if verdict is not None and verdict.get("supported") is True
            else set()
        )
        if not agreed:
            run.count("verify_failed")
            continue
        vote.fact_ids = agreed
        vote.verified = True
        verified.append(vote)

    run.items = _items(tables, verified, by_id, order, limit, run)
    ranked = sorted(votes.values(), key=lambda v: (-len(v.seats), v.entry.system, v.entry.code))
    run.tally = [
        {"system": v.entry.system, "code": v.entry.code, "votes": len(v.seats), "verified": v.verified}
        for v in ranked[:MAX_TALLY]
    ]
    return run


def _closed(status: str) -> dict[str, Any]:
    return {"status": status, "kind": "suggestion", "items": []}


def _defaults(deps: LaneDeps, runtime: IcdRuntime) -> tuple[bool, int, int, int]:
    """The ``icd.*`` settings in use: set from the admin panel, else what the process started with."""
    s, live = deps.settings, runtime.live
    seats = live.get("icd.seats", s.icd_seats)
    return (
        live.get("icd.enabled", s.icd_enabled),
        seats,
        min(live.get("icd.quorum", s.icd_quorum), seats),
        live.get("icd.max_suggestions", s.icd_max_suggestions),
    )


def _settings(deps: LaneDeps, req: IcdRequest, runtime: IcdRuntime) -> tuple[bool, int, int, int]:
    enabled, seats, quorum, limit = _defaults(deps, runtime)
    seats = req.seats if req.seats is not None else seats
    quorum = min(req.quorum if req.quorum is not None else quorum, seats)
    limit = req.max_suggestions if req.max_suggestions is not None else limit
    return (enabled if req.enabled is None else req.enabled), seats, quorum, limit


async def icd(
    deps: LaneDeps, req: IcdRequest, runtime: IcdRuntime, prompt: Prompt | None = None
) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(SEAT_PROMPTS[0])
    enabled, seats, quorum, limit = _settings(deps, req, runtime)
    facts = _eligible(req.facts)
    texts: dict[str, tuple[str, str]] = {}
    for fact in facts:
        label, value = scrub(fact.label, req.identifiers), scrub(fact.value, req.identifiers)
        deps.metrics.pii_redactions.inc(label.redaction_count + value.redaction_count)
        texts[fact.id] = (label.text, value.text)
    input_obj = {"facts": _fact_view(facts, texts), "seats": seats, "quorum": quorum, "max": limit}

    def done(block: dict[str, Any], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=METRIC_LANE,
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj=block,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={"icd_suggestions": block, "run_id": run_id},
        )

    if not enabled:
        return done(_closed("disabled"), "disabled", True)
    tables = await asyncio.to_thread(runtime.usable)  # the first call reads and hashes the files
    if tables is None:
        return done(_closed("unavailable"), "degraded", True)

    def ok(run: _Run) -> dict[str, Any]:
        return {
            "status": "ok",
            "kind": "suggestion",
            "tables": dict(tables.editions),
            "council": {
                "seats": seats,
                "answered": run.answered,
                "quorum": quorum,
                "run_id": run_id,
                "tally": run.tally,
            },
            "items": run.items,
        }

    if sum(1 for f in facts if f.role == "complaint") < MIN_COMPLAINT_FACTS:
        return done(ok(_Run()), "short_circuit", True)
    if not req.ai_processing_cross_border:
        return done(_closed("unavailable"), "no_consent", True)
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return done(_closed("unavailable"), "disabled", True)
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return done(_closed("unavailable"), "degraded", True)
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    run = await council(
        deps,
        resolved,
        tables,
        facts,
        texts,
        seats=seats,
        quorum=quorum,
        limit=limit,
        age_years=req.age_years,
        sex=req.sex,
    )
    if run is None:
        return done(_closed("unavailable"), "error", False, resolved)
    for stage, n in run.stages.items():
        deps.metrics.icd_codes.labels(stage=stage).inc(n)
    return done(ok(run), "ok", True, resolved)


# ---- self-check

# A made-up case, so that the check needs no patient: three complaint facts and a denied one.
_SELF_CHECK_FACTS = [
    IcdFact(id="c1", role="complaint", label="Ana şikâyet", value="baş ağrısı"),
    IcdFact(id="c2", role="complaint", label="Süre", value="üç gündür"),
    IcdFact(id="c3", role="complaint", label="Bulantı", value="Evet"),
    IcdFact(id="c4", role="complaint", label="Ateş", value="Hayır", polarity="absent"),
]


async def self_check(deps: LaneDeps, runtime: IcdRuntime) -> dict[str, Any]:
    """One council on a made-up case against the tables in place and the live model.

    Passed: at least half the seats answered inside the schema and at least one proposed code is in
    the table under the title the seat gave. The result is kept in ``runtime`` for the status view.
    Nothing is stored or logged; the tables may be the test tables (they still cannot be enabled).
    """
    tables, _ = await asyncio.to_thread(runtime.tables)
    if tables is None:
        return runtime.record_self_check(False, "tables_missing")
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return runtime.record_self_check(False, "model_unavailable")
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return runtime.record_self_check(False, "model_unavailable")
    _, seats, quorum, limit = _defaults(deps, runtime)
    texts = {f.id: (f.label, f.value) for f in _SELF_CHECK_FACTS}
    run = await council(
        deps,
        resolved,
        tables,
        _SELF_CHECK_FACTS,
        texts,
        seats=seats,
        quorum=quorum,
        limit=limit,
    )
    if run is None:
        return runtime.record_self_check(False, "seats_unanswered")
    if not run.tally:
        return runtime.record_self_check(False, "no_valid_code")
    return runtime.record_self_check(True, None)
