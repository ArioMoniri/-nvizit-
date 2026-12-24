"""The model lanes against a vLLM-style chat-completions server, as the on-site team found it on the pod.

On the pod the planner failed in about 0.1 s, extraction timed out at about 7 s and the doctor note and
the patient story came back with ``schema_valid=false``. The server itself took plain requests,
``response_format`` json_object and json_schema (strict) and answered in about 6 s; without a JSON mode it
wraps JSON in a ```json fence. The double in ``tests/fakes/chat_server.py`` behaves the same way.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest
from onvizit_inference.config import Settings
from onvizit_inference.lanes.common import LaneDeps
from onvizit_inference.lanes.extract import ExtractRequest, extract
from onvizit_inference.lanes.note import NoteRequest, note
from onvizit_inference.lanes.plan import PlanRequest, plan, plan_schema
from onvizit_inference.llm import LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway
from onvizit_inference.registry import LaneConfig, ModelRegistry, ResolvedLane
from onvizit_inference.runtime_settings import apply_settings

from tests.conftest import load_fixture
from tests.fakes.chat_server import KNOWN_FIELDS, TEMPLATE_FIELDS, VllmLikeServer, fence
from tests.test_extract import TEXT
from tests.test_extract import model_output as extraction_answer
from tests.test_grounding import FACTS, IDENTIFIERS, TEMPLATES
from tests.test_note import GOOD as NOTE_ANSWER

PLANNED = ["chest_pain", "dyspnea"]
PLAN_ANSWER = {"add_items": ["pain_severity", "pain_character"]}


def answer(body: dict[str, Any]) -> Any:
    """The model: what each lane would get from it, picked by the user payload the lane sends."""
    user = json.loads(next(m["content"] for m in body["messages"] if m["role"] == "user"))
    if "en_fazla" in user:
        return PLAN_ANSWER
    if "metin" in user:
        return json.loads(extraction_answer())
    if "cumle" in user:
        return "evet"  # the judge
    return NOTE_ANSWER


@pytest.fixture
def make_server():
    started: list[VllmLikeServer] = []

    def _make(**kw: Any) -> VllmLikeServer:
        server = VllmLikeServer(kw.pop("answer", answer), **kw).start()
        started.append(server)
        return server

    yield _make
    for server in started:
        server.stop()


def deps_for(server: VllmLikeServer, client: httpx.AsyncClient, **settings: Any) -> LaneDeps:
    s = Settings(
        llm_base_url=server.base_url,
        llm_model=server.model,
        llm_provider="openai_compatible",
        **{"llm_breaker_failures": 5, **settings},
    )
    metrics = Metrics()
    return LaneDeps(
        s, ModelRegistry(s, client, metrics, remote=False), ModelGateway(client, s, metrics), metrics
    )


def plan_request() -> PlanRequest:
    return PlanRequest(
        session_id="s-1",
        department="kardiyoloji",
        catalogue=load_fixture("catalogue_kardiyoloji.json"),
        planned=PLANNED,
        context={"answered": {"chest_pain": "yes"}},
        ai_processing_cross_border=True,
    )


def extract_request() -> ExtractRequest:
    return ExtractRequest(
        session_id="s-1",
        text=TEXT,
        department="kardiyoloji",
        catalogue=load_fixture("catalogue_kardiyoloji.json"),
        identifiers=["Ayşe Demir"],
        ai_processing_cross_border=True,
    )


def note_request(judge_votes: int = 1) -> NoteRequest:
    return NoteRequest(
        session_id="s-1",
        facts=FACTS,
        templates=TEMPLATES,
        identifiers=IDENTIFIERS,
        judge_votes=judge_votes,
        ai_processing_cross_border=True,
    )


async def test_what_the_old_client_sent_is_what_the_server_refused(make_server):
    """The causes, reproduced: the vLLM-only ``structured_outputs`` field (400 on a server that forbids
    extra fields; ignored by one that does not, so no JSON mode), the planner's ``uniqueItems`` (400 from
    guided decoding, in well under a second) and a fenced answer that ``json.loads`` cannot read."""
    server = make_server(latency_s=0.0)
    schema = plan_schema(["pain_severity", "pain_character"], 3)
    base = {"model": server.model, "messages": [{"role": "user", "content": json.dumps({"en_fazla": 3})}]}
    async with httpx.AsyncClient(base_url=server.base_url) as http:
        old = await http.post("/chat/completions", json={**base, "structured_outputs": {"json": schema}})
        strict = {"type": "json_schema", "json_schema": {"name": "planner", "schema": schema, "strict": True}}
        unique = await http.post("/chat/completions", json={**base, "response_format": strict})
        plain = await http.post("/chat/completions", json=base)
    assert old.status_code == 400 and "structured_outputs" in old.json()["message"]
    assert unique.status_code == 400 and "uniqueItems" in json.dumps(schema)
    content = plain.json()["choices"][0]["message"]["content"]
    assert content == fence(json.dumps(PLAN_ANSWER))
    with pytest.raises(ValueError):
        json.loads(content)


async def test_planner_extraction_and_note_answer_on_a_six_second_server(make_server):
    server = make_server(latency_s=6.0)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client)
        planned, extracted, noted = await asyncio.gather(
            plan(deps, plan_request()), extract(deps, extract_request()), note(deps, note_request())
        )
    assert planned.status_code == 200 and planned.record.outcome == "ok" and planned.record.schema_valid
    assert planned.body["add_items"] == PLAN_ANSWER["add_items"]
    assert extracted.record.outcome == "ok" and extracted.record.schema_valid
    assert {f["item_id"] for f in extracted.body["facts"]} >= {"chest_pain", "pain_severity"}
    assert noted.record.outcome == "ok" and noted.record.schema_valid
    assert noted.body["yakinma"]["origin"] == "model" and noted.body["mode"] in {"model", "mixed"}
    # Every request was one the server took, with OpenAI chat fields only and the served model's name.
    assert set(server.statuses) == {200}
    assert all(
        set(body) <= KNOWN_FIELDS | TEMPLATE_FIELDS and body["model"] == server.model
        for body in server.requests
    )
    # Thinking off on every call (site P0 2026-12-23: the model thinks unless told not to).
    assert all(body["chat_template_kwargs"] == {"enable_thinking": False} for body in server.requests)
    wire = [b["response_format"]["json_schema"]["schema"] for b in server.requests if "response_format" in b]
    assert wire and all("uniqueItems" not in json.dumps(s) for s in wire)


@pytest.mark.parametrize("mode", ["json_object", "off"])
async def test_the_other_json_modes_state_the_schema_and_read_a_fenced_answer(make_server, mode):
    server = make_server(latency_s=0.0)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client, llm_json_mode=mode)
        planned = await plan(deps, plan_request())
        noted = await note(deps, note_request())
    assert planned.record.outcome == "ok" and planned.body["add_items"] == PLAN_ANSWER["add_items"]
    assert noted.record.outcome == "ok" and noted.record.schema_valid
    first = server.requests[0]
    assert ("response_format" in first) is (mode == "json_object")
    system = next(m["content"] for m in first["messages"] if m["role"] == "system")
    assert "JSON Schema" in system and '"add_items"' in system


async def test_a_400_to_json_schema_steps_that_lane_down_once(make_server):
    def refuse_schema(body: dict[str, Any]) -> Any:
        return answer(body)

    server = make_server(latency_s=0.0, answer=refuse_schema)
    original = server.respond

    def respond(path: str, body: Any) -> tuple[int, dict[str, Any]]:
        if isinstance(body, dict) and (body.get("response_format") or {}).get("type") == "json_schema":
            return 400, {"object": "error", "message": "json_schema is not supported", "code": 400}
        return original(path, body)

    server.respond = respond  # type: ignore[method-assign]
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client)
        first = await plan(deps, plan_request())
        second = await plan(deps, plan_request())
    assert first.record.outcome == second.record.outcome == "ok"
    modes = [(b.get("response_format") or {}).get("type") for b in server.requests]
    assert modes == ["json_schema", "json_object", "json_object"], "the second call starts one mode down"


async def test_a_400_no_mode_avoids_changes_nothing(make_server):
    server = make_server(latency_s=0.0)
    server.respond = lambda path, body: (400, {"message": "prompt too long", "code": 400})  # type: ignore[method-assign]
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client)
        refused = await plan(deps, plan_request())
        assert refused.status_code == 502 and refused.body["error"]["code"] == "http_400"
        assert deps.llm.json_mode == "json_schema"
        assert deps.llm._chat.mode_for(server.base_url, "planner") == "json_schema"


async def test_each_call_is_logged_with_lane_status_error_and_latency_never_text(make_server, caplog):
    def bad_note(body: dict[str, Any]) -> Any:
        user = json.loads(next(m["content"] for m in body["messages"] if m["role"] == "user"))
        if "bilgiler" in user and "cumle" not in user:  # the note cites a fact that is not there
            first = {"text": "Hasta zonklayan bir ağrı tarif ediyor.", "fact_ids": ["not_a_fact"]}
            return {**NOTE_ANSWER, "sentences": [first, *NOTE_ANSWER["sentences"][1:]]}
        return answer(body)

    server = make_server(latency_s=0.0, answer=bad_note)
    caplog.set_level(logging.INFO, logger="onvizit.inference.model")
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client, llm_json_mode="off")  # no guided decoding: the schema is ours
        noted = await note(deps, note_request(judge_votes=0))
    assert noted.record.outcome == "invalid" and noted.record.schema_valid is False
    calls = [r for r in caplog.records if r.getMessage() == "model_call"]
    assert len(calls) == 2, "the answer and the repair call"
    assert all(r.lane == "note" and r.http_status == 200 and r.error is None for r in calls)
    assert all(isinstance(r.latency_ms, int) and r.json_mode == "off" for r in calls)
    invalid = [r for r in caplog.records if r.getMessage() == "model_schema_invalid"]
    assert {(r.pointer, r.keyword) for r in invalid} == {("/sentences/0/fact_ids/0", "enum")}
    logged = json.dumps([vars(r) for r in caplog.records], default=str)
    assert "zonklayan" not in logged and "not_a_fact" not in logged


async def test_one_over_long_sentence_no_longer_voids_the_note(make_server):
    """Guided decoding does not always hold ``maxLength``; the guards check each sentence's length, so a
    long complaint line is replaced by the template and the other sentences stay."""
    long_line = {"text": "Hastanın zonklayıcı baş ağrısı şikâyeti " * 6, "fact_ids": ["chief_complaint"]}

    def long_complaint(body: dict[str, Any]) -> Any:
        value = answer(body)
        return {**value, "yakinma": long_line} if isinstance(value, dict) and "yakinma" in value else value

    server = make_server(latency_s=0.0, answer=long_complaint)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client, llm_json_mode="off")
        noted = await note(deps, note_request(judge_votes=0))
    assert noted.record.outcome == "ok" and noted.record.schema_valid is True
    assert noted.body["yakinma"]["origin"] == "template"
    assert noted.body["mode"] == "mixed" and any(s["origin"] == "model" for s in noted.body["sentences"])
    assert len(server.requests) == 1, "no repair call for a length the guards check"


async def test_a_refused_call_is_logged_with_its_status_and_error_class(make_server, caplog):
    server = make_server(latency_s=0.0)
    server.respond = lambda path, body: (404, {"message": "The model does not exist.", "code": 404})  # type: ignore[method-assign]
    caplog.set_level(logging.INFO, logger="onvizit.inference.model")
    async with httpx.AsyncClient() as client:
        planned = await plan(deps_for(server, client), plan_request())
    assert planned.status_code == 502
    (call,) = [r for r in caplog.records if r.getMessage() == "model_call"]
    assert call.lane == "planner" and call.http_status == 404 and call.error == "http_404"


async def test_the_lane_timeouts_fit_a_slow_model_and_are_settings(make_server):
    server = make_server(latency_s=1.5)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client)
        assert deps.llm.default_timeout_s("extraction", "interactive") == 25.0
        assert deps.llm.default_timeout_s("planner", "interactive") == 20.0
        assert deps.llm.default_timeout_s("judge", "background") == 45.0
        ok = await extract(deps, extract_request())
        apply_settings(
            {"model.timeout_ms.extraction": 1000},
            gateway=deps.llm,
            relay=object(),
            live=object(),
        )
        late = await extract(deps, extract_request())
    assert ok.record.outcome == "ok"
    assert late.record.outcome == "timeout"


async def test_a_callers_own_short_deadline_does_not_open_the_endpoint_breaker(make_server):
    """The ranker gives a call 0.7 s; against a 6 s model every one times out. Those timeouts are the
    ranker's deadline, not the endpoint failing, so they must not open the breaker every lane shares."""
    server = make_server(latency_s=0.5)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client, llm_breaker_failures=2)
        lane = ResolvedLane(
            LaneConfig("ranker", "openai_compatible", server.base_url, server.model, 20000),
            server.base_url,
            "",
            False,
        )
        for _ in range(3):
            with pytest.raises(LlmError) as err:
                await deps.llm.chat(lane, [{"role": "user", "content": "{}"}], timeout_s=0.05, retries=0)
            assert err.value.code == "timeout"
        assert deps.llm.live()["breaker"] == "closed"
        planned = await plan(deps, plan_request())
    assert planned.record.outcome == "ok"


async def test_an_answer_the_guards_replace_entirely_is_rejected_not_schema_invalid(make_server, caplog):
    """The site saw ``schema_valid=false`` for the note and the story with no schema failure logged: the
    answers fitted the schema and the guards replaced every sentence. That is now the outcome ``rejected``
    (schema_valid stays true), and the guards' codes are logged, never the text."""

    def ungrounded(body: dict[str, Any]) -> Any:
        value = answer(body)
        if isinstance(value, dict) and "yakinma" in value:
            invented = {
                "text": "Hasta şiddetli migren atakları tarif ediyor.",
                "fact_ids": ["chief_complaint"],
            }
            return {"yakinma": invented, "sentences": [invented, invented]}
        return value

    server = make_server(latency_s=0.0, answer=ungrounded)
    caplog.set_level(logging.INFO, logger="onvizit.inference")
    async with httpx.AsyncClient() as client:
        noted = await note(deps_for(server, client), note_request(judge_votes=0))
    assert noted.record.outcome == "rejected" and noted.record.schema_valid is True
    assert noted.body["mode"] == "template" and noted.body["degraded"] is True
    (line,) = [r for r in caplog.records if r.getMessage() == "text_sentences_rejected"]
    assert line.lane == "note" and line.outcome == "rejected" and "term_not_in_facts" in line.codes
    assert "migren" not in json.dumps([vars(r) for r in caplog.records], default=str)


async def test_a_lane_key_beats_a_shorter_interactive_timeout_set_in_the_panel(make_server):
    """On site ``model.timeout_ms.interactive`` was 8000: extraction keeps its own 25 s, which the api
    waits for (plus 3 s); 8 s would cut a chunk that waited for a slot on the server."""
    server = make_server(latency_s=0.0)
    async with httpx.AsyncClient() as client:
        deps = deps_for(server, client)
        apply_settings(
            {"model.timeout_ms.interactive": 8000}, gateway=deps.llm, relay=object(), live=object()
        )
        assert deps.llm.default_timeout_s("extraction", "interactive") == 25.0
        assert deps.llm.default_timeout_s("followup", "interactive") == 8.0
