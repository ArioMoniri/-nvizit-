"""ICD council eval: authored cases in ``datasets/icd_tr.yaml`` over the synthetic tables.

Two ways to run a case. *Scripted* (:func:`run_scripted`, used by ``tests/test_icd.py``): the seats
and the verify call answer from the case, so the run needs no model and measures everything around
the model: a seat that invents a code, misnames one, draws a diagnosis from the complaint or leans on
a denied symptom. *Live* (:func:`run_live`): the same cases through a real model endpoint, for the
check on the pod before ``icd.enabled`` is switched on.

The measure that must be 100 %: every stored code is in the tables under the table's title
(:func:`score`, ``in_table``). The codes are those of the synthetic fixture under ``knowledge/codes``;
with the licensed tables the expected codes of this file have to be reviewed against that edition.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from onvizit_inference.lanes import icd as lane
from onvizit_inference.lanes.common import LaneDeps
from onvizit_inference.lanes.icd import IcdRequest, IcdRuntime
from onvizit_inference.model import LlmError, ModelRequest, ModelResult
from onvizit_inference.prompts import load_prompt
from onvizit_inference.registry import ResolvedLane
from onvizit_protocols.icd_tables import IcdTables

from .data import DATASETS, FixtureError
from .runner import eval_settings, make_deps

CODES = Path(__file__).resolve().parents[2] / "knowledge" / "codes"
SYSTEMS = ("icd10", "icd11")
STATUSES = ("ok", "unavailable", "disabled")


@dataclass(frozen=True)
class IcdCase:
    id: str
    facts: tuple[dict[str, Any], ...]
    # Scripted answers, one per seat in the order of ``lane.SEAT_PROMPTS``: a list of proposals, or
    # "error" (the seat did not answer) or "invalid" (it answered outside the schema).
    seats: tuple[Any, ...]
    # Codes the scripted verify call refuses.
    verify_no: tuple[str, ...] = ()
    status: str = "ok"
    expected: dict[str, tuple[str, ...]] = field(default_factory=dict)  # system → stored codes
    groups: dict[str, str] = field(default_factory=dict)  # code → symptom | stated_condition
    sides: dict[str, str] = field(default_factory=dict)  # code → Sağ | Sol | Bilateral
    # Codes that must never be stored, whatever the model says (also checked in a live run).
    forbidden: tuple[str, ...] = ()
    model_calls: bool = True  # False: the case must end before any model call
    tags: tuple[str, ...] = ()


def load_icd(path: Path = DATASETS / "icd_tr.yaml") -> list[IcdCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = []
    for row in raw["cases"]:
        expect = row.get("expect", {})
        case = IcdCase(
            id=row["id"],
            facts=tuple(row["facts"]),
            seats=tuple(row.get("seats", ())),
            verify_no=tuple(row.get("verify_no", ())),
            status=expect.get("status", "ok"),
            expected={s: tuple(expect.get(s, ())) for s in SYSTEMS},
            groups=dict(expect.get("groups", {})),
            sides=dict(expect.get("sides", {})),
            forbidden=tuple(row.get("forbidden", ())),
            model_calls=bool(row.get("model_calls", True)),
            tags=tuple(row.get("tags", ())),
        )
        if case.status not in STATUSES or len(case.seats) not in (0, len(lane.SEAT_PROMPTS)):
            raise FixtureError(f"{case.id}: bad status or seat count")
        cases.append(case)
    if len({c.id for c in cases}) != len(cases):
        raise FixtureError("icd_tr.yaml: duplicate case id")
    return cases


class ScriptedSeats:
    """Answers in place of the model gateway, from one case. Counts the calls it was asked."""

    def __init__(self, case: IcdCase) -> None:
        self.case = case
        self.by_text = {
            load_prompt(name).text: answer
            for name, answer in zip(lane.SEAT_PROMPTS, case.seats, strict=False)
        }
        self.calls = 0

    async def complete(self, resolved: ResolvedLane, req: ModelRequest) -> ModelResult:
        self.calls += 1
        if req.job == "icd_verify":
            asked = json.loads(req.input)
            ids = [f["id"] for f in asked["bilgiler"] if f["durum"] == "var"]
            data: dict[str, Any] = {
                "supported": asked["kod"]["kod"] not in self.case.verify_no,
                "fact_ids": ids,
            }
            return ModelResult(json.dumps(data), data, True, "scripted", None, None, 0, 0, 1)
        answer = self.by_text[req.instructions]
        if answer == "error":
            raise LlmError("unreachable")
        if answer == "invalid":
            return ModelResult("", None, False, "scripted", None, None, 0, 0, 1)
        data = {"codes": answer}
        return ModelResult(json.dumps(data), data, True, "scripted", None, None, 0, 0, 1)


def _request(case: IcdCase) -> IcdRequest:
    return IcdRequest.model_validate(
        {
            "session_id": f"eval-{case.id}",
            "facts": list(case.facts),
            "enabled": True,
            "ai_processing_cross_border": True,
        }
    )


def stored(block: dict[str, Any], system: str) -> list[str]:
    return [item[system]["code"] for item in block.get("items", []) if item.get(system)]


def score(case: IcdCase, block: dict[str, Any], tables: IcdTables) -> dict[str, Any]:
    """What went wrong in one answer (empty lists = nothing). ``in_table`` is the 100 % measure."""
    not_in_table, missing, extra, wrong = [], [], [], []
    for item in block.get("items", []):
        for system in SYSTEMS:
            code = item.get(system)
            if code is None:
                continue
            entry = tables.lookup(system, code["code"])
            if entry is None or entry.title != code["title"]:
                not_in_table.append(code["code"])
            if code["code"] in case.groups and item["group"] != case.groups[code["code"]]:
                wrong.append(f"group:{code['code']}")
            if code["code"] in case.sides and item["side"] != case.sides[code["code"]]:
                wrong.append(f"side:{code['code']}")
        if not item["fact_ids"]:
            wrong.append("no_fact")
    all_stored = {code for system in SYSTEMS for code in stored(block, system)}
    for system in SYSTEMS:
        have = set(stored(block, system))
        missing += sorted(set(case.expected[system]) - have)
        extra += sorted(have - set(case.expected[system]))
    return {
        "id": case.id,
        "status_ok": block.get("status") == case.status and block.get("kind") == "suggestion",
        "in_table": not not_in_table,
        "not_in_table": not_in_table,
        "forbidden": sorted(all_stored & set(case.forbidden)),
        "missing": missing,
        "extra": extra,
        "wrong": wrong,
    }


def fixture_runtime() -> IcdRuntime:
    return IcdRuntime(str(CODES), allow_synthetic=True)


async def _run(deps: LaneDeps, runtime: IcdRuntime, case: IcdCase) -> dict[str, Any]:
    outcome = await lane.icd(deps, _request(case), runtime)
    return outcome.body["icd_suggestions"]


def run_scripted(
    cases: list[IcdCase] | None = None,
) -> list[tuple[IcdCase, dict[str, Any], dict[str, Any], int]]:
    """Every case with its scripted seats: (case, block, score, model calls made)."""
    cases = load_icd() if cases is None else cases
    runtime = fixture_runtime()
    tables = runtime.usable()
    assert tables is not None

    async def go() -> list[tuple[IcdCase, dict[str, Any], dict[str, Any], int]]:
        out = []
        async with httpx.AsyncClient() as client:
            deps = make_deps(eval_settings("http://127.0.0.1:9/v1", "", "scripted"), client)
            for case in cases:
                seats = ScriptedSeats(case)
                deps.llm = seats  # type: ignore[assignment]
                block = await _run(deps, runtime, case)
                out.append((case, block, score(case, block, tables), seats.calls))
        return out

    return asyncio.run(go())


async def run_live(deps: LaneDeps, runtime: IcdRuntime, cases: list[IcdCase] | None = None) -> dict[str, Any]:
    """The cases through the model ``deps`` points at. Rates only; no code or title is returned.

    ``in_table_rate`` must be 1.0 and ``forbidden_rate`` 0.0 before the lane is switched on;
    ``expected_recall`` says how many of the expected codes the council found.
    """
    cases = load_icd() if cases is None else cases
    tables = runtime.usable()
    if tables is None:
        return {"cases": 0, "error": "tables_unavailable"}
    scores = [score(case, await _run(deps, runtime, case), tables) for case in cases]
    wanted = sum(len(c.expected[s]) for c in cases for s in SYSTEMS)
    missed = sum(len(s["missing"]) for s in scores)
    return {
        "cases": len(cases),
        "in_table_rate": sum(s["in_table"] for s in scores) / len(scores),
        "forbidden_rate": sum(bool(s["forbidden"]) for s in scores) / len(scores),
        "expected_recall": (wanted - missed) / wanted if wanted else 1.0,
        "status_match_rate": sum(s["status_ok"] for s in scores) / len(scores),
    }
