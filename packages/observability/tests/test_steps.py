"""The step tracer: context, origin, fingerprints, the response header, wire checks, overhead."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from onvizit_obs import origin, steps, verifiers
from onvizit_obs.step_http import StepMiddleware, StepTransport, contract_hook, wire_of_path


@pytest.fixture(autouse=True)
def fresh_recorder() -> steps.StepRecorder:
    rec = steps.configure("test")
    rec.clear()
    for sink in rec.sinks():
        rec.remove_sink(sink)
    return rec


def test_nested_steps_share_trace_and_parent() -> None:
    with steps.step("api.route") as root, steps.step("engine.extraction") as child:
        assert child.trace_id == root.trace_id
        assert child.parent_id == root.span_id
        assert steps.current() is child
    assert steps.current() is None
    assert [r.step for r in steps.recorder().recent()] == ["engine.extraction", "api.route"]


def test_decorator_records_async_and_sync() -> None:
    @steps.step("engine.note")
    async def note() -> int:
        return 1

    @steps.step("engine.story")
    def story() -> int:
        raise ValueError("invalid_transition")

    assert asyncio.run(note()) == 1
    with pytest.raises(ValueError):
        story()
    rec = steps.recorder().recent()[-1]
    assert rec.step == "engine.story" and rec.status == "error"
    assert rec.error_class == "ValueError" and rec.error_code == "invalid_transition"
    assert rec.origin and rec.fingerprint


def test_exception_origin_is_the_deepest_step_and_parents_link_to_it() -> None:
    with pytest.raises(RuntimeError), steps.step("api.route"), steps.step("engine.extraction"):
        with steps.step("adapter.model"):
            raise RuntimeError("boom")
    spans = steps.recorder().recent()
    deep = next(s for s in spans if s.step == "adapter.model")
    assert deep.origin and all(deep.span_id in s.links for s in spans if s is not deep)
    ex = origin.explain(deep.trace_id, spans)
    assert ex.origin_step == "adapter.model"
    assert [s.step for s in ex.chain] == ["api.route", "engine.extraction", "adapter.model"]


def test_first_failing_check_wins_over_a_later_exception() -> None:
    with pytest.raises(KeyError), steps.step("api.route"):
        with steps.step("engine.extraction"):
            verifiers.turn_current(False, reason="narrative_closed")
        with steps.step("engine.merge"):
            raise KeyError("x")
    spans = steps.recorder().recent()
    ex = origin.explain(spans[0].trace_id, spans)
    assert ex.origin_step == "engine.extraction" and ex.origin is not None
    assert ex.origin.check == "extraction.turn_current"
    merge = next(s for s in spans if s.step == "engine.merge")
    assert not merge.origin and ex.origin.span_id in merge.links
    assert "engine.merge" in [s.step for s in ex.downstream]


def test_blame_names_the_caller() -> None:
    inc = steps.Incoming("a" * 32, "b" * 16, "booth.question")
    scope = steps.enter_request(inc)
    try:
        with steps.step("api.route"):
            verifiers.route_known(False, caller=steps.caller_step())
    finally:
        steps.leave_request(scope)
    rec = steps.recorder().recent()[-1]
    assert rec.trace_id == "a" * 32 and rec.parent_id == "b" * 16
    assert rec.origin_step == "booth.question" and rec.check == "openapi.route_known"
    ex = origin.explain("a" * 32, [rec])
    assert ex.chain[0].step == "booth.question" and ex.origin_step == "booth.question"


def test_traceparent_and_tracestate_round_trip() -> None:
    tp = steps.format_traceparent("0af7651916cd43dd8448eb211c80319c", "b7ad6b7169203331")
    assert steps.parse_traceparent(tp) == ("0af7651916cd43dd8448eb211c80319c", "b7ad6b7169203331")
    for bad in (
        "",
        "00-xyz",
        "ff-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
        "00-" + "0" * 32 + "-" + "1" * 16 + "-01",
    ):
        assert steps.parse_traceparent(bad) is None
    state = steps.format_tracestate("booth.tc_entry", "vendor=1,onvizit=s:old")
    assert state == "onvizit=s:booth.tc_entry,vendor=1"
    assert steps.parse_tracestate(state) == "booth.tc_entry"
    assert steps.parse_tracestate("onvizit=s:booth.Ayşe Yılmaz") is None


def test_free_text_never_reaches_a_span() -> None:
    canary = "Ayşe Yılmaz 12345678901 göğsüm ağrıyor"
    with pytest.raises(RuntimeError), steps.step("api.route", route=canary, lane="extract", reason=canary):
        raise RuntimeError(canary)
    rec = steps.recorder().recent()[-1]
    dumped = json.dumps(rec.as_dict(), ensure_ascii=False)
    assert canary not in dumped and "Ayşe" not in dumped and "12345678901" not in dumped
    assert rec.error_code is None and "reason" not in rec.attrs
    assert steps.normalise_message(canary) == ""
    assert steps.normalise_message("http_404") == "http_N"
    bad = steps.SpanRecord.from_dict({**rec.as_dict(), "step": canary, "check": canary, "service": canary})
    assert bad is not None and bad.step == "redacted" and bad.check == "redacted"


def test_fingerprint_groups_by_step_class_check_and_code() -> None:
    a = steps.fingerprint("adapter.tts", "AdapterError", None, "http_422")
    assert a == steps.fingerprint("adapter.tts", "AdapterError", None, "http_400")  # digits folded
    assert a != steps.fingerprint("adapter.model", "AdapterError", None, "http_422")
    assert a != steps.fingerprint("adapter.tts", "AdapterError", "wire.fields_allowed", "http_422")
    spans = []
    for _ in range(3):
        with pytest.raises(RuntimeError), steps.step("adapter.tts"):
            raise RuntimeError("http_502")
        spans.append(steps.recorder().recent()[-1])
    groups = origin.group(spans)
    assert len(groups) == 1 and groups[0]["count"] == 3 and groups[0]["origin_step"] == "adapter.tts"
    assert groups[0]["first_seen"] <= groups[0]["last_seen"]


def test_header_round_trip_keeps_failed_spans_first_when_cut() -> None:
    records = []
    for i in range(steps.HEADER_MAX_SPANS + 20):
        with steps.step("lane.extract") as r:
            if i == 3:
                verifiers.output_schema(False, lane="extract")
        records.append(r)
    value = steps.encode_header(records)
    back = steps.decode_header(value)
    assert len(back) <= steps.HEADER_MAX_SPANS and len(value) <= steps.HEADER_MAX_BYTES
    assert any(r.check == "lane.output_schema" for r in back)
    assert steps.decode_header("not base64 !!") == []


def test_wire_fields() -> None:
    with steps.step("adapter.model") as r:
        assert verifiers.wire_fields("openai.chat_completions", ["model", "messages", "response_format"])
        assert not verifiers.wire_fields(
            "openai.chat_completions", ["model", "messages", "structured_outputs"]
        )
    assert r.check == "wire.fields_allowed" and r.attrs["fields"] == 1
    with steps.step("adapter.tts") as t:
        assert verifiers.wire_fields(
            "tts.contract", ["text", "language", "voice", "format", "speed"], ["speed"]
        )
        assert verifiers.wire_fields("unknown.wire", ["anything"])
    assert t.check is None and t.attrs["checks"] == 1
    assert wire_of_path("/v1/chat/completions") == "openai.chat_completions"
    assert wire_of_path("/v1/responses") == "openai.responses"


def test_other_verifiers() -> None:
    with steps.step("engine.projection") as r:
        assert verifiers.severity_binary("red") and verifiers.severity_binary("non_red")
        assert verifiers.severity_binary(None)
        assert not verifiers.severity_binary("yellow")
    assert r.check == "projection.severity_binary" and r.attrs["value"] == "other"
    with steps.step("adapter.tts") as t:
        assert verifiers.tts_audio("audio/mpeg", 10)
        assert not verifiers.tts_audio("application/json", 10)
    assert t.check == "tts.audio"
    with steps.step("engine.merge") as m:
        assert verifiers.merge_accounted(
            3, [{"reason": "fact_dropped"}], {"fact_dropped"}, event="facts_extracted"
        )
        assert not verifiers.merge_accounted(2, [{"seq": 1}], {"fact_dropped"}, event="facts_extracted")
    assert m.check == "merge.accounted" and m.attrs["accepted"] == 1
    with steps.step("engine.extraction") as e:
        assert verifiers.fact_schema([{"item_id": "a"}])
        assert not verifiers.fact_schema([{"value": 1}])
    assert e.check == "extraction.fact_schema"
    with steps.step("lane.tts") as a:
        assert not verifiers.adapter_matches("http", "elevenlabs", kind="tts")
    assert a.check == "adapter.matches_config" and a.attrs["configured"] == "http"
    assert set(verifiers.CHECKS) >= {"wire.fields_allowed", "log.reachable", "openapi.route_known"}


def test_log_reachable() -> None:
    name = "onvizit.test_steps_log"
    log = logging.getLogger(name)
    log.propagate = False
    log.handlers = []
    with steps.step("log.write") as r:
        assert not verifiers.log_reachable(name)
        log.addHandler(logging.StreamHandler())
        log.setLevel(logging.INFO)
        assert verifiers.log_reachable(name)
        log.setLevel(logging.WARNING)
        assert not verifiers.log_reachable(name)
    assert r.check == "log.reachable"
    log.handlers = []
    log.propagate = True


def test_no_trace_means_no_check_and_no_span() -> None:
    assert verifiers.route_known(False) is False
    assert steps.recorder().recent() == []
    assert steps.outgoing_headers() == {}


def test_sink_failure_is_ignored() -> None:
    def broken(_: steps.SpanRecord) -> None:
        raise OSError("disk")

    steps.recorder().add_sink(broken)
    with steps.step("db.write"):
        pass
    assert steps.recorder().recent()[-1].step == "db.write"


class Body(BaseModel):
    n: int


def _app() -> FastAPI:
    app = FastAPI()

    @app.post("/internal/extract")
    async def extract(body: Body) -> dict[str, int]:
        with steps.step("adapter.model"):
            verifiers.output_schema(body.n > 0, lane="extract")
        return {"n": body.n}

    return app


def test_middleware_and_transport_propagate_and_hand_spans_back() -> None:
    inner = StepMiddleware(
        _app(),
        root_step=lambda p: "lane." + p.rsplit("/", 1)[-1] if p.startswith("/internal/") else None,
        collect=True,
        on_response=contract_hook,
    )
    transport = StepTransport(
        httpx.ASGITransport(app=inner),
        {"svc": "inference"},
        lambda endpoint, req: "engine.extraction" if endpoint == "inference" else None,
    )

    async def go() -> list[steps.SpanRecord]:
        async with httpx.AsyncClient(transport=transport, base_url="http://svc") as client:
            with steps.step("api.route"):
                ok = await client.post("/internal/extract", json={"n": 1})
                bad = await client.post("/internal/extract", json={"n": 0})
                missing = await client.post("/internal/nothing", json={"n": 1})
                assert ok.status_code == bad.status_code == 200
                assert missing.status_code == 404 and "traceresponse" in ok.headers
            outside = await client.post("/internal/extract", json={"n": 1})  # not traced on our side
            assert outside.status_code == 200
        return steps.recorder().recent()

    spans = asyncio.run(go())
    root = next(s for s in spans if s.step == "api.route")
    mine = [s for s in spans if s.trace_id == root.trace_id]
    hops = {s.step for s in mine}
    assert {"api.route", "engine.extraction", "lane.extract", "adapter.model"} <= hops
    lane = next(s for s in mine if s.step == "lane.extract")
    call = next(s for s in mine if s.step == "engine.extraction")
    assert lane.parent_id == call.span_id and call.parent_id == root.span_id
    ex = origin.explain(root.trace_id, mine)
    assert ex.origin_step == "adapter.model" and ex.origin is not None
    assert ex.origin.check == "lane.output_schema"
    unmatched = [s for s in mine if s.attrs.get("route") == "POST:unmatched"]
    assert unmatched and unmatched[0].check == "openapi.route_known"
    assert (
        unmatched[0].origin_step == "engine.extraction"
    )  # the caller asked for an address that is not there


def test_request_shape_blames_the_caller() -> None:
    inner = StepMiddleware(_app(), root_step=lambda p: "api.route", on_response=contract_hook)

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=inner), base_url="http://x") as c:
            tp = steps.format_traceparent("c" * 32, "d" * 16)
            r = await c.post(
                "/internal/extract",
                json={"n": "x"},
                headers={"traceparent": tp, "tracestate": "onvizit=s:booth.question"},
            )
            assert r.status_code == 422

    asyncio.run(go())
    rec = steps.recorder().trace("c" * 32)[-1]
    assert rec.check == "openapi.request_shape" and rec.origin_step == "booth.question"


def test_overhead_under_two_ms_per_step() -> None:
    n = 2000
    started = time.perf_counter()
    for _ in range(n):
        with steps.step("api.route"), steps.step("engine.extraction"):
            verifiers.fact_schema([{"item_id": "a"}])
    per_step_ms = (time.perf_counter() - started) * 1000 / (2 * n)
    assert per_step_ms < 2.0, per_step_ms
