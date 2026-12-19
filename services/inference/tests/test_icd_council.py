"""ICD suggestion council: scripted seats against the small synthetic tables in knowledge/codes.

The seats and the verify call are scripted here (no model): what is tested is everything around the
model: the table check, the vote, the scope, the verify step, the pairing and what is never stored.

Run: cd services/inference && uv run pytest -q -o addopts="" tests/test_icd_council.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator
from onvizit_devtools.model import NONEXISTENT_ICD10_CODE
from onvizit_inference.lanes import icd as lane
from onvizit_inference.lanes.common import LaneDeps
from onvizit_inference.lanes.icd import IcdRequest, IcdRuntime
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import LlmError, ModelRequest, ModelResult
from onvizit_inference.prompts import load_prompt
from onvizit_inference.registry import ModelRegistry, ResolvedLane
from onvizit_protocols import icd_import
from prometheus_client import generate_latest

from tests.conftest import AUTH, LLM, chat_response, medlog_bodies

ROOT = Path(__file__).resolve().parents[3]
CODES = ROOT / "knowledge" / "codes"
SCHEMA = json.loads(
    (ROOT / "docs" / "contracts" / "schemas" / "icd-suggestions.schema.json").read_text(encoding="utf-8")
)
SEATS = lane.SEAT_PROMPTS
SESSION = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0f"
WHO = "http://id.who.int/icd/release/11/mms/"

FACTS: list[dict[str, Any]] = [
    {"id": "main_complaint", "role": "complaint", "label": "Ana şikâyet", "value": "göğüs ağrım var"},
    {"id": "cp_trigger", "role": "complaint", "label": "Ağrıyı başlatan", "value": "merdiven çıkınca"},
    {"id": "cp_radiation", "role": "complaint", "label": "Yayılım", "value": "sol kola"},
    {"id": "fever", "role": "complaint", "label": "Ateş", "value": "Hayır", "polarity": "absent"},
    {"id": "hypertension", "role": "stated_condition", "label": "Bilinen hastalık", "value": "hipertansiyon"},
    {
        "id": "knee",
        "role": "stated_condition",
        "label": "Bilinen hastalık",
        "value": "dizde kireçlenme",
        "side": "Sağ",
    },
    {
        "id": "ctx_diabetes",
        "role": "stated_condition",
        "label": "Önceki kayıt",
        "value": "diyabet",
        "origin": "context",
    },
    {
        "id": "told_asthma",
        "role": "stated_condition",
        "label": "Bilinen hastalık",
        "value": "astım",
        "status": "told",
    },
]
COMPLAINT = ("main_complaint", "cp_trigger")


def c(system: str, code: str, title: str, *fact_ids: str) -> dict[str, Any]:
    return {"system": system, "code": code, "title": title, "fact_ids": list(fact_ids or COMPLAINT)}


CHEST10 = c("icd10", "R07.4", "Göğüs ağrısı")
CHEST11 = c("icd11", "MD30.Z", "Chest pain")
HT10 = c("icd10", "I10", "Hipertansiyon", "hypertension")


class Scripted:
    """Stands where the model gateway stands. Each seat answers from its script; calls are recorded."""

    def __init__(self, seats: dict[str, Any] | list[Any] | None = None, verify: Any = True) -> None:
        if not isinstance(seats, dict):
            seats = dict(zip(SEATS, seats if seats is not None else [[]] * len(SEATS), strict=True))
        self.by_text = {load_prompt(name).text: (name, answer) for name, answer in seats.items()}
        self.verify = verify
        self.requests: list[ModelRequest] = []
        self.seat_calls: list[str] = []
        self.in_flight = 0
        self.max_in_flight = 0

    def _result(self, data: dict[str, Any] | None, valid: bool = True) -> ModelResult:
        return ModelResult(json.dumps(data), data, valid, "m", None, None, 0, 1, 1)

    async def complete(self, resolved: ResolvedLane, req: ModelRequest) -> ModelResult:
        self.requests.append(req)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0.01)
            if req.job == "icd_verify":
                asked = json.loads(req.input)["kod"]["kod"]
                answer = self.verify(asked) if callable(self.verify) else self.verify
                if isinstance(answer, Exception):
                    raise answer
                if isinstance(answer, dict):
                    return self._result(answer)
                ids = [f["id"] for f in json.loads(req.input)["bilgiler"] if f["durum"] == "var"]
                return self._result({"supported": bool(answer), "fact_ids": ids})
            assert req.job == "icd"
            name, answer = self.by_text[req.instructions]
            self.seat_calls.append(name)
            if isinstance(answer, Exception):
                raise answer
            if answer == "invalid":
                return self._result({"codes": [], "reasoning": "çünkü"}, valid=False)
            return self._result({"codes": answer})
        finally:
            self.in_flight -= 1


@pytest.fixture
def runtime() -> IcdRuntime:
    return IcdRuntime(str(CODES), allow_synthetic=True)


@pytest.fixture
def deps(settings) -> LaneDeps:
    metrics = Metrics()
    registry = ModelRegistry(settings, httpx.AsyncClient(), metrics, remote=False)
    return LaneDeps(settings=settings, registry=registry, llm=None, metrics=metrics)  # type: ignore[arg-type]


def request(facts: list[dict[str, Any]] | None = None, **kw: Any) -> IcdRequest:
    body = {
        "session_id": SESSION,
        "facts": FACTS if facts is None else facts,
        "enabled": True,
        "ai_processing_cross_border": True,
        **kw,
    }
    return IcdRequest.model_validate(body)


async def run(deps: LaneDeps, runtime: IcdRuntime, model: Scripted, **kw: Any) -> dict[str, Any]:
    deps.llm = model  # type: ignore[assignment]
    outcome = await lane.icd(deps, request(**kw), runtime)
    assert outcome.status_code == 200
    block = outcome.body["icd_suggestions"]
    problems = [e.message for e in Draft202012Validator(SCHEMA).iter_errors(block)]
    assert problems == []
    assert block["kind"] == "suggestion"
    return block


def codes(block: dict[str, Any], system: str) -> list[str]:
    return [item[system]["code"] for item in block["items"] if item[system]]


def tally(block: dict[str, Any]) -> dict[str, tuple[int, bool]]:
    return {t["code"]: (t["votes"], t["verified"]) for t in block["council"]["tally"]}


def assert_every_stored_code_is_in_the_tables(block: dict[str, Any], runtime: IcdRuntime) -> None:
    tables, _ = runtime.tables()
    for item in block["items"]:
        for system in ("icd10", "icd11"):
            if item[system]:
                entry = tables.lookup(system, item[system]["code"])
                assert entry is not None and item[system]["title"] == entry.title


# ---- the council


async def test_agreeing_seats_give_a_paired_suggestion_with_the_table_titles(deps, runtime):
    model = Scripted([[CHEST10, CHEST11], [CHEST10, CHEST11], [CHEST10]])
    block = await run(deps, runtime, model)
    assert block["status"] == "ok"
    assert block["tables"] == runtime.tables()[0].editions
    assert block["items"] == [
        {
            "icd10": {"code": "R07.4", "title": "Göğüs ağrısı, tanımlanmamış"},
            "icd11": {
                "code": "MD30.Z",
                "title": "Göğüs ağrısı, tanımlanmamış",
                "uri": runtime.tables()[0].lookup("icd11", "MD30.Z").uri,
            },
            "mapped": True,
            "group": "symptom",
            "level": "leaf",
            "side": "",
            "fact_ids": ["main_complaint", "cp_trigger"],
        }
    ]
    council = block["council"]
    assert (council["seats"], council["answered"], council["quorum"]) == (3, 3, 2)
    assert tally(block) == {"R07.4": (3, True), "MD30.Z": (2, True)}
    assert_every_stored_code_is_in_the_tables(block, runtime)


async def test_the_seats_are_asked_in_parallel_each_with_its_own_instructions(deps, runtime):
    model = Scripted([[CHEST10], [CHEST10], [CHEST10]])
    await run(deps, runtime, model)
    seats = [r for r in model.requests if r.job == "icd"]
    assert sorted(model.seat_calls) == sorted(SEATS)
    assert len({r.instructions for r in seats}) == 3
    assert model.max_in_flight == 3
    assert [r.job for r in model.requests[3:]] == ["icd_verify"]
    assert all(r.schema is not None and r.priority in (None, "background") for r in model.requests)


async def test_more_seats_reuse_the_instruction_files_in_turn(deps, runtime):
    model = Scripted([[CHEST10], [], []])
    block = await run(deps, runtime, model, seats=5, quorum=2)
    assert block["council"]["seats"] == 5 and block["council"]["answered"] == 5
    assert model.seat_calls.count(SEATS[0]) == 2 and tally(block)["R07.4"] == (2, True)


async def test_an_invented_code_is_dropped(deps, runtime):
    invented = c("icd10", NONEXISTENT_ICD10_CODE, "Göğüs ağrısı")
    unknown = c("icd10", "R99.8", "Göğüs ağrısı")
    block = await run(deps, runtime, Scripted([[invented, unknown, CHEST10]] * 3))
    assert codes(block, "icd10") == ["R07.4"]
    assert NONEXISTENT_ICD10_CODE not in json.dumps(block) and "R99.8" not in json.dumps(block)


async def test_a_code_whose_title_names_something_else_is_dropped_not_repaired(deps, runtime):
    wrong = c("icd10", "R51", "Göğüs ağrısı")  # R51 is headache in the table
    block = await run(deps, runtime, Scripted([[wrong]] * 3))
    assert block["status"] == "ok" and block["items"] == [] and tally(block) == {}


async def test_a_code_below_the_quorum_is_not_stored(deps, runtime):
    lone = c("icd10", "R00.2", "Çarpıntı")
    block = await run(deps, runtime, Scripted([[CHEST10, lone], [CHEST10], []]))
    assert codes(block, "icd10") == ["R07.4"]
    assert tally(block)["R00.2"] == (1, False)


async def test_one_seat_counts_once_however_often_it_repeats_a_code(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST10, CHEST10, c("icd10", "r074", "göğüs")], [], []]))
    assert block["items"] == [] and tally(block)["R07.4"] == (1, False)


async def test_a_category_is_kept_when_only_its_leaves_together_reach_the_quorum(deps, runtime):
    upper = c("icd10", "R10.1", "Üst karın ağrısı")
    other = c("icd10", "R10.4", "Karın ağrısı")
    block = await run(deps, runtime, Scripted([[upper], [other], []]))
    assert len(block["items"]) == 1
    item = block["items"][0]
    assert item["icd10"] == {"code": "R10", "title": "Karın ve pelvis ağrısı"}
    assert item["level"] == "category" and item["group"] == "symptom"
    assert tally(block)["R10"] == (2, True)


async def test_a_category_is_not_stored_beside_its_own_leaf(deps, runtime):
    category = c("icd10", "R07", "Boğaz ve göğüs ağrısı")
    block = await run(deps, runtime, Scripted([[category, CHEST10]] * 3))
    assert codes(block, "icd10") == ["R07.4"]
    assert tally(block)["R07"] == (3, False)


async def test_under_half_the_seats_gives_unavailable(deps, runtime):
    model = Scripted([[CHEST10], LlmError("timeout"), "invalid"])
    block = await run(deps, runtime, model)
    assert block["status"] == "unavailable" and block["items"] == []
    assert [r.job for r in model.requests] == ["icd"] * 3  # nothing is verified


async def test_half_the_seats_is_enough_to_vote(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST10], [CHEST10], LlmError("http_5xx")]))
    assert block["status"] == "ok" and block["council"]["answered"] == 2
    assert codes(block, "icd10") == ["R07.4"]


async def test_a_seat_that_adds_text_beyond_codes_does_not_count(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST10], "invalid", [CHEST10]]))
    assert block["council"]["answered"] == 2 and "çünkü" not in json.dumps(block, ensure_ascii=False)


async def test_a_code_the_verify_call_does_not_support_is_dropped(deps, runtime):
    model = Scripted([[CHEST10, CHEST11]] * 3, verify=lambda code: code != "R07.4")
    block = await run(deps, runtime, model)
    assert codes(block, "icd10") == [] and codes(block, "icd11") == ["MD30.Z"]
    assert block["items"][0]["mapped"] is False and block["items"][0]["icd10"] is None
    assert tally(block)["R07.4"] == (3, False)
    assert sorted(r.job for r in model.requests).count("icd_verify") == 2  # one call per kept code


@pytest.mark.parametrize(
    "verify",
    [
        LlmError("timeout"),
        {"supported": True, "fact_ids": []},
        {"supported": True, "fact_ids": ["fever"]},  # a denied symptom
        {"supported": True, "fact_ids": ["cp_radiation"]},  # not a fact any seat rested the code on
        {"supported": False, "fact_ids": ["main_complaint"]},
    ],
)
async def test_a_verify_call_that_fails_or_cites_nothing_usable_drops_the_code(deps, runtime, verify):
    block = await run(deps, runtime, Scripted([[CHEST10]] * 3, verify=verify))
    assert block["status"] == "ok" and block["items"] == []


async def test_the_stored_facts_are_the_ones_the_verify_call_cited(deps, runtime):
    model = Scripted([[CHEST10]] * 3, verify={"supported": True, "fact_ids": ["cp_trigger", "nope"]})
    block = await run(deps, runtime, model)
    assert block["items"][0]["fact_ids"] == ["cp_trigger"]


# ---- scope


async def test_a_visit_diagnosis_is_out_of_scope(deps, runtime):
    angina = c("icd10", "I20.9", "Angina pektoris")
    block = await run(deps, runtime, Scripted([[angina, CHEST10]] * 3))
    assert codes(block, "icd10") == ["R07.4"] and "I20" not in json.dumps(block)


async def test_a_stated_condition_is_offered_in_its_own_group(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST10, HT10]] * 3))
    groups = {item["icd10"]["code"]: item["group"] for item in block["items"]}
    assert groups == {"R07.4": "symptom", "I10": "stated_condition"}
    stated = next(i for i in block["items"] if i["group"] == "stated_condition")
    assert stated["fact_ids"] == ["hypertension"] and stated["icd11"] is None and stated["mapped"] is False


async def test_a_condition_code_resting_on_the_complaint_alone_is_dropped(deps, runtime):
    block = await run(deps, runtime, Scripted([[c("icd10", "I10", "Hipertansiyon", "main_complaint")]] * 3))
    assert block["items"] == []


async def test_a_symptom_code_resting_on_a_stated_condition_alone_is_dropped(deps, runtime):
    block = await run(deps, runtime, Scripted([[c("icd10", "R07.4", "Göğüs ağrısı", "hypertension")]] * 3))
    assert block["items"] == []


async def test_nothing_rests_on_the_previous_visit_context_or_on_an_unconfirmed_fact(deps, runtime):
    diabetes = c("icd10", "E11.9", "Tip 2 diyabet", "ctx_diabetes")
    asthma = c("icd10", "J45.9", "Astım", "told_asthma")
    model = Scripted([[diabetes, asthma]] * 3)
    block = await run(deps, runtime, model)
    assert block["items"] == [] and tally(block) == {}
    sent = " ".join(r.input for r in model.requests)
    assert "ctx_diabetes" not in sent and "diyabet" not in sent
    assert "told_asthma" not in sent and "astım" not in sent


async def test_a_denied_symptom_supports_no_code(deps, runtime):
    fever = c("icd10", "R50.9", "Ateş", "fever")
    block = await run(deps, runtime, Scripted([[fever]] * 3))
    assert block["items"] == []


async def test_a_code_without_a_known_fact_is_dropped(deps, runtime):
    floating = {"system": "icd10", "code": "R07.4", "title": "Göğüs ağrısı", "fact_ids": ["made_up"]}
    block = await run(deps, runtime, Scripted([[floating]] * 3))
    assert block["items"] == []


async def test_fewer_than_three_confirmed_complaint_facts_gives_no_suggestion_and_no_model_call(
    deps, runtime
):
    model = Scripted([[CHEST10, HT10]] * 3)
    facts = [f for f in FACTS if f["id"] not in {"cp_radiation", "fever"}]
    block = await run(deps, runtime, model, facts=facts)
    assert block["status"] == "ok" and block["items"] == [] and block["council"]["answered"] == 0
    assert model.requests == []


# ---- side, pairing, limits


async def test_a_code_that_needs_a_side_takes_it_from_the_cited_fact(deps, runtime):
    knee10 = c("icd10", "M17.9", "Gonartroz", "knee")
    knee11 = c("icd11", "FA01", "Diz osteoartriti", "knee")
    block = await run(deps, runtime, Scripted([[knee10, knee11]] * 3))
    assert block["items"][0]["side"] == "Sağ" and block["items"][0]["mapped"] is True
    assert block["items"][0]["group"] == "stated_condition"


async def test_a_code_that_needs_a_side_is_dropped_when_no_side_is_known(deps, runtime):
    facts = [{k: v for k, v in f.items() if k != "side"} for f in FACTS]
    block = await run(deps, runtime, Scripted([[c("icd10", "M17.9", "Gonartroz", "knee")]] * 3), facts=facts)
    assert block["items"] == []


async def test_an_icd11_code_stands_alone_when_its_icd10_partner_was_not_kept(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST11]] * 3))
    assert block["items"][0]["icd10"] is None and block["items"][0]["icd11"]["code"] == "MD30.Z"
    assert block["items"][0]["mapped"] is False


async def test_at_most_the_configured_number_per_system(deps, runtime):
    many = [
        CHEST10,
        CHEST11,
        c("icd10", "R00.2", "Çarpıntı"),
        c("icd10", "R06.0", "Nefes darlığı"),
        c("icd10", "R05", "Öksürük"),
        c("icd11", "MD12", "Öksürük"),
        c("icd11", "MC81.2", "Çarpıntı"),
        c("icd11", "MD11.5", "Dispne"),
        HT10,
    ]
    block = await run(deps, runtime, Scripted([many] * 3))
    assert len(codes(block, "icd10")) == 3 and len(codes(block, "icd11")) == 3
    block = await run(deps, runtime, Scripted([many] * 3), max_suggestions=1)
    assert len(codes(block, "icd10")) == 1 and len(codes(block, "icd11")) == 1
    assert_every_stored_code_is_in_the_tables(block, runtime)


async def test_no_confidence_score_or_band_is_stored(deps, runtime):
    block = await run(deps, runtime, Scripted([[CHEST10, CHEST11, HT10]] * 3))
    text = json.dumps(block)
    assert all(word not in text for word in ("confidence", "score", "band", "agreement"))


def test_the_quorum_cannot_exceed_the_seats_and_the_ranges_are_the_contract_ones():
    assert request(seats=3, quorum=9).quorum == 3
    for bad in ({"seats": 2}, {"seats": 10}, {"quorum": 1}, {"max_suggestions": 4}, {"max_suggestions": 0}):
        with pytest.raises(ValueError):
            request(**bad)


# ---- the switch and the tables


async def test_disabled_is_the_default_and_calls_nothing(deps, runtime):
    model = Scripted([[CHEST10]] * 3)
    block = await run(deps, runtime, model, enabled=None)
    assert block == {"status": "disabled", "kind": "suggestion", "items": []}
    assert await run(deps, runtime, model, enabled=False) == block
    assert model.requests == []


async def test_the_environment_default_can_switch_it_on(deps, runtime):
    deps.settings = replace(deps.settings, icd_enabled=True)
    block = await run(deps, runtime, Scripted([[CHEST10]] * 3), enabled=None)
    assert block["status"] == "ok"


async def test_missing_tables_give_unavailable_without_a_model_call(deps, tmp_path):
    model = Scripted([[CHEST10]] * 3)
    for directory in ("", str(tmp_path / "nowhere")):
        block = await run(deps, IcdRuntime(directory, allow_synthetic=True), model)
        assert block == {"status": "unavailable", "kind": "suggestion", "items": []}
    assert model.requests == []


async def test_tampered_tables_give_unavailable(deps, tmp_path):
    target = tmp_path / "codes"
    shutil.copytree(CODES, target)
    with (target / "icd10.tsv").open("a", encoding="utf-8") as fh:
        fh.write("R99\tEklenen\tAdded\t\t1\t18\t0\n")
    model = Scripted([[CHEST10]] * 3)
    block = await run(deps, IcdRuntime(str(target), allow_synthetic=True), model)
    assert block["status"] == "unavailable" and model.requests == []


async def test_synthetic_tables_are_refused_unless_a_test_setting_allows_them(deps):
    model = Scripted([[CHEST10]] * 3)
    block = await run(deps, IcdRuntime(str(CODES)), model)
    assert block["status"] == "unavailable" and model.requests == []


async def test_tables_put_in_place_later_are_picked_up_without_a_restart(deps, tmp_path):
    target = tmp_path / "codes"
    runtime = IcdRuntime(str(target), allow_synthetic=True)
    assert (await run(deps, runtime, Scripted([[CHEST10]] * 3)))["status"] == "unavailable"
    shutil.copytree(CODES, target)
    assert (await run(deps, runtime, Scripted([[CHEST10]] * 3)))["status"] == "ok"


async def test_without_consent_or_with_the_lane_off_nothing_is_sent(deps, runtime):
    model = Scripted([[CHEST10]] * 3)
    block = await run(deps, runtime, model, ai_processing_cross_border=False)
    assert block["status"] == "unavailable" and model.requests == []


async def test_what_the_model_is_sent(deps, runtime):
    model = Scripted([[CHEST10]] * 3)
    await run(deps, runtime, model, identifiers=["merdiven"], age_years=54, sex="F")
    seat = json.loads(model.requests[0].input)
    assert [f["id"] for f in seat["bilgiler"]] == [
        "main_complaint",
        "cp_trigger",
        "cp_radiation",
        "fever",
        "hypertension",
        "knee",
    ]
    assert seat["bilgiler"][3]["durum"] == "yok" and seat["bilgiler"][0]["tur"] == "yakinma"
    assert "R07.4" in [k["kod"] for k in seat["aday_kodlar"]["icd10"]]  # the deterministic shortlist
    assert all(SESSION not in r.input and "merdiven" not in r.input for r in model.requests)
    verify = json.loads(model.requests[-1].input)
    assert verify["kod"] == {"sistem": "icd10", "kod": "R07.4", "baslik": "Göğüs ağrısı, tanımlanmamış"}


# ---- ICD-11 alone (the WHO list, before a hospital imports its ICD-10 list)


def icd11_only(out: Path) -> Path:
    """A real (not test-only) table directory with ICD-11 alone, built by the importer from made-up rows."""
    rows = [
        ["MD30", "Uydurma göğüs ağrısı", "Made-up chest pain", "", "21", WHO + "1"],
        ["MD30.Z", "Uydurma göğüs ağrısı, tanımlanmamış", "Made-up chest pain, NOS", "MD30", "21", WHO + "2"],
        ["MB48.0", "Uydurma baş dönmesi", "Made-up vertigo", "", "21", WHO + "3"],
        ["8A80", "Uydurma baş ağrısı hastalığı", "Made-up headache disorder", "", "08", WHO + "4"],
        ["BA00", "Uydurma hipertansiyon", "Made-up hypertension", "", "11", WHO + "5"],
    ]  # fmt: skip
    statement = icd_import.Statement("made up", "for a test", "none needed: made up", "publisher")
    icd_import.compose(out, icd11=icd_import.Part("icd11", rows, statement, "Deneme 11"))
    return out


async def test_icd11_alone_gives_unpaired_suggestions_with_their_uri(deps, tmp_path):
    runtime = IcdRuntime(str(icd11_only(tmp_path / "codes")))
    tables, state = runtime.tables()
    assert state == "ready" and tables.systems == ("icd11",)
    chest11 = c("icd11", "MD30.Z", "göğüs ağrısı", *COMPLAINT)
    pressure = c("icd11", "BA00", "hipertansiyon", "hypertension")
    # The seats still propose ICD-10 codes: there is no table to check them against, so none is kept.
    model = Scripted([[CHEST10, chest11, pressure], [CHEST10, chest11, pressure], [chest11]])
    block = await run(deps, runtime, model)
    assert block["status"] == "ok" and block["tables"] == {"icd11": "Deneme 11"}
    assert [(i["icd10"], i["icd11"]["code"], i["mapped"], i["group"]) for i in block["items"]] == [
        (None, "MD30.Z", False, "symptom"),
        (None, "BA00", False, "stated_condition"),
    ]
    assert block["items"][0]["icd11"] == {
        "code": "MD30.Z",
        "title": "Uydurma göğüs ağrısı, tanımlanmamış",
        "uri": WHO + "2",
    }
    assert {t["system"] for t in block["council"]["tally"]} == {"icd11"}
    seat = json.loads(model.requests[0].input)
    assert seat["aday_kodlar"]["icd10"] == [] and "MD30.Z" in [k["kod"] for k in seat["aday_kodlar"]["icd11"]]
    status = runtime.status()
    assert status["systems"] == ["icd11"] and status["rows"] == {"icd11": 5} and status["map_links"] == 0


async def test_the_self_check_passes_on_icd11_alone_and_the_lane_can_then_be_enabled(deps, tmp_path):
    runtime = IcdRuntime(str(icd11_only(tmp_path / "codes")))
    head = {"system": "icd11", "code": "8A80", "title": "baş ağrısı hastalığı", "fact_ids": ["c1"]}
    deps.llm = Scripted([[head]] * 3)  # type: ignore[assignment]
    assert runtime.status()["can_enable"] is False
    # 8A80 is a disease code and the made-up case states none: out of scope, so nothing valid.
    assert await lane.self_check(deps, runtime) == {"state": "failed", "code": "no_valid_code"}
    sign = {"system": "icd11", "code": "MB48.0", "title": "baş dönmesi", "fact_ids": ["c1"]}
    deps.llm = Scripted([[sign]] * 3)  # type: ignore[assignment]
    assert await lane.self_check(deps, runtime) == {"state": "passed", "code": None}
    assert runtime.status()["can_enable"] is True


async def test_an_icd11_code_without_a_uri_is_never_stored(deps, tmp_path):
    target = tmp_path / "codes"
    shutil.copytree(CODES, target)
    manifest = json.loads((target / "MANIFEST.json").read_text(encoding="utf-8"))
    del manifest["attachments"]  # test tables may come without the URI list
    (target / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    runtime = IcdRuntime(str(target), allow_synthetic=True)
    block = await run(deps, runtime, Scripted([[CHEST10, CHEST11]] * 3))
    assert codes(block, "icd10") == ["R07.4"] and codes(block, "icd11") == []
    # Real tables do not load at all without it.
    manifest["synthetic"] = False
    (target / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert runtime.status()["tables"] == "invalid" and runtime.status()["error"] == "uri_invalid"


async def test_settings_from_the_panel_win_over_the_ones_the_process_started_with(deps, runtime):
    model = Scripted([[CHEST10]] * 3)  # the three instruction files answer for every seat
    runtime.live = {"icd.enabled": True, "icd.seats": 5, "icd.quorum": 4, "icd.max_suggestions": 1}
    block = await run(deps, runtime, model, enabled=None)
    assert block["status"] == "ok"
    assert (block["council"]["seats"], block["council"]["quorum"]) == (5, 4)
    runtime.live = {"icd.enabled": False}
    assert (await run(deps, runtime, model, enabled=None))["status"] == "disabled"
    # A quorum left above fewer seats is brought down to them.
    runtime.live = {"icd.enabled": True, "icd.quorum": 9}
    assert (await run(deps, runtime, model, enabled=None))["council"]["quorum"] == 3


def test_another_directory_is_used_without_a_restart(tmp_path):
    runtime = IcdRuntime("")
    assert runtime.status()["tables"] == "missing" and runtime.status()["version"] is None
    runtime.use(str(icd11_only(tmp_path / "a")), "v1")
    status = runtime.status()
    assert (status["tables"], status["version"], status["systems"]) == ("ready", "v1", ["icd11"])
    runtime.record_self_check(True, None)
    assert runtime.status()["can_enable"] is True
    runtime.use(str(CODES), "v2")  # other tables: the self-check does not carry over
    status = runtime.status()
    assert (status["tables"], status["version"], status["can_enable"]) == ("synthetic", "v2", False)
    assert status["self_check"]["state"] == "not_run"
    runtime.use("", None)
    assert runtime.status()["tables"] == "missing"


# ---- self-check and status


async def test_the_self_check_passes_when_the_seats_answer_with_table_codes(deps):
    runtime = IcdRuntime(str(CODES))
    head = {"system": "icd10", "code": "R51", "title": "Baş ağrısı", "fact_ids": ["c1"]}
    deps.llm = Scripted([[head]] * 3)  # type: ignore[assignment]
    assert runtime.status()["self_check"] == {"state": "not_run", "code": None}
    result = await lane.self_check(deps, runtime)
    assert result == {"state": "passed", "code": None}
    status = runtime.status()
    assert status["tables"] == "synthetic" and status["self_check"]["state"] == "passed"
    assert status["can_enable"] is False  # never with the synthetic fixture
    assert status["rows"] == {"icd10": 28, "icd11": 24}


@pytest.mark.parametrize(
    ("seats", "code"),
    [
        ([LlmError("unreachable")] * 3, "seats_unanswered"),
        ([[c("icd10", NONEXISTENT_ICD10_CODE, "Baş ağrısı", "c1")]] * 3, "no_valid_code"),
    ],
)
async def test_the_self_check_fails_closed(deps, seats, code):
    runtime = IcdRuntime(str(CODES))
    deps.llm = Scripted(seats)  # type: ignore[assignment]
    assert await lane.self_check(deps, runtime) == {"state": "failed", "code": code}
    assert runtime.status()["can_enable"] is False


async def test_the_self_check_without_tables_fails_without_a_model_call(deps, tmp_path):
    runtime = IcdRuntime(str(tmp_path / "nowhere"))
    deps.llm = Scripted([[CHEST10]] * 3)  # type: ignore[assignment]
    assert await lane.self_check(deps, runtime) == {"state": "failed", "code": "tables_missing"}
    assert deps.llm.requests == []
    status = runtime.status()
    assert status["tables"] == "missing" and status["error"] == "missing" and status["can_enable"] is False


def test_licensed_tables_with_a_passed_self_check_can_be_enabled(tmp_path):
    target = tmp_path / "codes"
    shutil.copytree(CODES, target)
    path = target / "MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["synthetic"] = False
    path.write_text(json.dumps(manifest), encoding="utf-8")
    runtime = IcdRuntime(str(target))
    assert runtime.status()["tables"] == "ready" and runtime.status()["can_enable"] is False
    runtime.record_self_check(True, None)
    assert runtime.status()["can_enable"] is True
    manifest["tables"]["icd10"]["edition"] = "another edition"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert runtime.status()["self_check"]["state"] == "not_run"  # other tables: check again


# ---- over HTTP: nothing ICD-related in logs, metric labels or MEDLOG


def _seat_reply(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    if '"kod":' in body["messages"][1]["content"] and '"aday_kodlar"' not in body["messages"][1]["content"]:
        return chat_response(json.dumps({"supported": True, "fact_ids": list(COMPLAINT)}))
    return chat_response(json.dumps({"codes": [CHEST10, CHEST11, HT10]}, ensure_ascii=False))


def test_the_endpoint_answers_and_leaks_nothing(make_client, router, caplog):
    client = make_client(icd_tables_dir=str(CODES), icd_allow_synthetic=True)
    router.post(f"{LLM}/chat/completions").mock(side_effect=_seat_reply)
    body = {"session_id": SESSION, "facts": FACTS, "enabled": True, "ai_processing_cross_border": True}
    with caplog.at_level(logging.DEBUG):
        resp = client.post("/internal/icd", json=body, headers=AUTH)
    assert resp.status_code == 200
    block = resp.json()["icd_suggestions"]
    assert block["status"] == "ok" and codes(block, "icd10") == ["R07.4"]
    assert resp.json()["run_id"] == block["council"]["run_id"]

    secrets = ("R07.4", "MD30.Z", "I10", "Göğüs", "ağrı", "hipertansiyon", "Hipertansiyon")
    logged = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    exposition = client.get("/metrics").text
    medlog = json.dumps(medlog_bodies(router), ensure_ascii=False)
    for secret in secrets:
        assert secret not in logged and secret not in exposition and secret not in medlog
    assert 'onvizit_inference_icd_codes_total{stage="kept"} 2.0' in exposition
    assert 'onvizit_inference_icd_codes_total{stage="out_of_scope"}' not in exposition
    assert medlog_bodies(router)[-1]["lane"] == "summary"

    status = client.get("/internal/icd/status", headers=AUTH).json()
    assert status["tables"] == "synthetic" and status["can_enable"] is False
    check = client.post("/internal/icd/self-check", headers=AUTH).json()
    assert check["state"] in {"passed", "failed"}
    assert client.post("/internal/icd", json=body).status_code == 401


def test_metric_labels_are_a_closed_set_of_stage_words(deps):
    exposition = generate_latest(deps.metrics.registry).decode()
    assert "onvizit_inference_icd_codes_total" in exposition
    assert set(lane.STAGES) == {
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
    }
