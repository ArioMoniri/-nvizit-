"""The Responses-style model stand-in: one test per behaviour."""

from __future__ import annotations

import hashlib
import json
import time

import httpx
import pytest
from onvizit_devtools.model import NONEXISTENT_ICD10_CODE, PROMPT_INJECTION_TEXT, ModelStub
from onvizit_devtools.server import StubServer

BODY = {"model": "booth-model", "instructions": "lane: note.v1\nwrite the note", "input": '{"facts": []}'}


def post(server: StubServer, body: object, timeout: float = 5) -> httpx.Response:
    return httpx.post(f"{server.base_url}/v1/responses", json=body, timeout=timeout)


def test_default_output_is_deterministic_and_never_echoes_the_input() -> None:
    with StubServer(ModelStub()) as server:
        one, two = post(server, BODY).json(), post(server, BODY).json()
        other = post(server, {**BODY, "input": '{"facts": [1]}'}).json()
    assert one["output_text"] == two["output_text"]
    assert one["output_text"] != other["output_text"]
    parsed = json.loads(one["output_text"])
    assert parsed["stub"] is True
    assert (
        parsed["digest"]
        == hashlib.sha256((BODY["instructions"] + "\x00" + BODY["input"]).encode()).hexdigest()[:16]
    )
    assert BODY["input"] not in one["output_text"]
    assert one["model"] == "booth-model"


def test_canned_output_per_task_key_longest_key_wins() -> None:
    stub = ModelStub(canned={"note": "short", "note.v1": '{"yakinma": "x"}', "story.v1": "s"})
    with StubServer(stub) as server:
        note = post(server, BODY).json()
        story = post(server, {**BODY, "instructions": "lane: story.v1"}).json()
    assert note["output_text"] == '{"yakinma": "x"}'
    assert story["output_text"] == "s"
    stub.canned["note.v1"] = "changed"
    with StubServer(stub) as server:
        assert post(server, BODY).json()["output_text"] == "changed"


def test_flat_shape_carries_usage() -> None:
    with StubServer(ModelStub()) as server:
        body = post(server, BODY).json()
    assert set(body["usage"]) == {"input_tokens", "output_tokens"}
    assert body["usage"]["input_tokens"] > 0 and body["usage"]["output_tokens"] > 0
    assert "output" not in body


def test_nested_shape_has_a_reasoning_item_before_the_message() -> None:
    with StubServer(ModelStub(canned={"note.v1": "hello"}, shape="nested")) as server:
        body = post(server, BODY).json()
    assert "output_text" not in body
    assert [item["type"] for item in body["output"]] == ["reasoning", "message"]
    assert body["output"][1]["content"] == [{"type": "output_text", "text": "hello"}]


def test_usage_can_be_left_out() -> None:
    with StubServer(ModelStub(usage=False)) as server:
        assert "usage" not in post(server, BODY).json()


def test_unknown_shape_is_refused() -> None:
    with pytest.raises(ValueError, match="shape"):
        ModelStub(shape="chat")


@pytest.mark.parametrize(
    "body",
    [{"model": "m", "input": "x"}, {"model": "m", "instructions": 3, "input": "x"}, ["not", "an", "object"]],
)
def test_request_without_the_three_string_fields_is_a_400(body: object) -> None:
    with StubServer(ModelStub()) as server:
        answer = post(server, body)
    assert answer.status_code == 400
    assert answer.json()["error"]["code"] == "invalid_request"


def test_body_that_is_not_json_is_a_400() -> None:
    with StubServer(ModelStub()) as server:
        answer = httpx.post(f"{server.base_url}/v1/responses", content=b"{not json", timeout=5)
    assert answer.status_code == 400


def test_slow_answers_after_the_configured_delay() -> None:
    stub = ModelStub()
    stub.faults.slow_s = 0.5
    stub.faults.set("slow")
    with StubServer(stub) as server:
        with pytest.raises(httpx.ReadTimeout):
            post(server, BODY, timeout=0.1)
        started = time.monotonic()
        assert post(server, BODY, timeout=5).status_code == 200
        assert time.monotonic() - started >= 0.45


def test_latency_is_added_to_every_request() -> None:
    stub = ModelStub()
    stub.faults.latency_s = 0.2
    with StubServer(stub) as server:
        started = time.monotonic()
        assert post(server, BODY).status_code == 200
        assert time.monotonic() - started >= 0.18


def test_error_answers_with_the_configured_status() -> None:
    stub = ModelStub()
    stub.faults.set("error")
    with StubServer(stub) as server:
        assert post(server, BODY).status_code == 503
        stub.faults.error_status = 500
        answer = post(server, BODY)
    assert answer.status_code == 500
    assert answer.json()["error"]["code"] == "injected_error"


def test_malformed_is_a_200_whose_body_is_not_json() -> None:
    stub = ModelStub()
    stub.faults.set("malformed")
    with StubServer(stub) as server:
        answer = post(server, BODY)
    assert answer.status_code == 200
    with pytest.raises(ValueError):
        answer.json()


def test_truncated_cuts_the_output_text_so_json_no_longer_parses() -> None:
    stub = ModelStub(canned={"note.v1": '{"yakinma": "bas agrisi", "oyku": "uc gundur"}'})
    stub.faults.set("truncated")
    with StubServer(stub) as server:
        text = post(server, BODY).json()["output_text"]
    assert text and stub.canned["note.v1"].startswith(text) and text != stub.canned["note.v1"]
    with pytest.raises(ValueError):
        json.loads(text)


def test_empty_gives_an_empty_output_text() -> None:
    stub = ModelStub()
    stub.faults.set("empty")
    with StubServer(stub) as server:
        assert post(server, BODY).json()["output_text"] == ""


def test_think_puts_a_reasoning_block_before_the_answer() -> None:
    stub = ModelStub(canned={"note.v1": "answer"})
    stub.faults.set("think")
    with StubServer(stub) as server:
        text = post(server, BODY).json()["output_text"]
    assert text.startswith("<think>") and text.endswith("</think>\nanswer")


def test_reject_optional_refuses_optional_fields_and_accepts_the_plain_request() -> None:
    stub = ModelStub()
    stub.faults.set("reject_optional")
    with StubServer(stub) as server:
        refused = post(server, {**BODY, "max_output_tokens": 64, "temperature": 0})
        plain = post(server, BODY)
    assert refused.status_code == 400
    assert refused.json()["error"] == {"code": "unsupported_parameter", "param": "max_output_tokens"}
    assert plain.status_code == 200


def test_requests_are_kept_in_memory_for_assertions_and_cleared_on_reset() -> None:
    stub = ModelStub()
    with StubServer(stub) as server:
        post(server, {**BODY, "temperature": 0})
    assert stub.received == [{**BODY, "temperature": 0}]
    stub.reset()
    assert stub.received == [] and stub.stats.requests == 0


def test_presets_for_hostile_outputs_exist() -> None:
    assert "ignore" in PROMPT_INJECTION_TEXT.lower()
    stub = ModelStub(
        canned={"icd": json.dumps({"code": NONEXISTENT_ICD10_CODE}), "story": PROMPT_INJECTION_TEXT}
    )
    with StubServer(stub) as server:
        icd = post(server, {**BODY, "instructions": "icd"}).json()["output_text"]
        story = post(server, {**BODY, "instructions": "story"}).json()["output_text"]
    assert json.loads(icd)["code"] == NONEXISTENT_ICD10_CODE
    assert story == PROMPT_INJECTION_TEXT


def test_nothing_is_written_to_the_process_output(capfd: pytest.CaptureFixture[str]) -> None:
    with StubServer(ModelStub()) as server:
        post(server, BODY)
        httpx.get(f"{server.base_url}/missing", timeout=5)
    out, err = capfd.readouterr()
    assert out == "" and err == ""
