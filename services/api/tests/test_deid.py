"""The optional de-identification service of research transcripts (owner decision 102): off by default, a
generic JSON or plain-text endpoint when set, and a failure never keeps a text as it was."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from onvizit_api import deid, research, research_story

URL = "http://127.0.0.1:9100/deidentify"
ON_JSON = {"research.deid_mode": "json", "research.deid_url": URL}
ON_TEXT = {"research.deid_mode": "text", "research.deid_url": URL}


def _client(answer) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), seen


def _masked(request: httpx.Request) -> str:
    text = (
        json.loads(request.content)["text"] if request.content.startswith(b"{") else request.content.decode()
    )
    return text.replace("Ayşe", "[AD]")


async def test_off_by_default_sends_nothing():
    client, seen = _client(lambda r: httpx.Response(500))
    off = {"research.deid_mode": "off", "research.deid_url": URL}
    assert await deid.deidentify(client, off, "Ayşe") == "Ayşe" and not seen
    assert not deid.enabled({"research.deid_mode": "json", "research.deid_url": ""})


@pytest.mark.parametrize("key", ["text", "deidentified_text", "anonymized_text", "redacted", "result.text"])
async def test_json_mode_reads_the_common_keys(key):
    def answer(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = {"entities": 1}
        node = body
        *parents, last = key.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = _masked(request)
        return httpx.Response(200, json=body)

    client, seen = _client(answer)
    assert await deid.deidentify(client, ON_JSON, "Ayşe geldi") == "[AD] geldi"
    assert json.loads(seen[0].content) == {"text": "Ayşe geldi"}
    assert seen[0].extensions["onvizit_endpoint"] == "deid"


async def test_text_mode_posts_plain_text():
    client, seen = _client(lambda r: httpx.Response(200, text=_masked(r)))
    assert await deid.deidentify(client, ON_TEXT, "Ayşe geldi") == "[AD] geldi"
    assert seen[0].headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (lambda r: httpx.Response(503), "http_5xx"),
        (lambda r: httpx.Response(422), "http_4xx"),
        (lambda r: httpx.Response(200, json={"entities": []}), "bad_response"),
        (lambda r: httpx.Response(200, text="not json"), "bad_response"),
    ],
)
async def test_failures_carry_a_closed_code(answer, code):
    client, _ = _client(answer)
    with pytest.raises(deid.DeidError) as raised:
        await deid.deidentify(client, ON_JSON, "Ayşe")
    assert raised.value.code == code and "Ayşe" not in str(raised.value)


async def test_the_probe_names_the_mode_and_where_the_text_was():
    client, seen = _client(lambda r: httpx.Response(200, json={"result": {"text": "Merhaba"}}))
    ok = await deid.probe(client, ON_JSON)
    assert (ok["target"], ok["ok"], ok["code"]) == ("deid", True, None)
    assert ok["detail"] == {
        "request": {"mode": "json"},
        "response": {"status": 200, "content_type": "application/json", "text_path": "result.text"},
    }
    assert json.loads(seen[0].content) == {"text": deid.PROBE_TEXT}
    off = await deid.probe(client, {"research.deid_mode": "off", "research.deid_url": ""})
    assert (off["ok"], off["code"]) == (False, "not_configured")


async def test_a_failed_service_leaves_the_record_texts_out():
    record = {
        "transcript": {"narrative": ["Ayşe üç gündür"], "free_text_answers": {"q1": "Ayşe"}},
        "summary_text_tr": "Ayşe",
        "anonymisation": {"version": 1},
    }
    good, _ = _client(lambda r: httpx.Response(200, json={"text": _masked(r)}))
    applied = json.loads(json.dumps(record))
    await research._deidentify_record(good, ON_JSON, applied)
    assert applied["transcript"] == {"narrative": ["[AD] üç gündür"], "free_text_answers": {"q1": "[AD]"}}
    assert (applied["summary_text_tr"], applied["anonymisation"]["service"]) == ("[AD]", "applied")
    down, _ = _client(lambda r: httpx.Response(503))
    await research._deidentify_record(down, ON_JSON, record)
    assert (
        record["transcript"] == {"narrative": [], "free_text_answers": {}} and record["summary_text_tr"] == ""
    )
    assert record["anonymisation"]["service"] == "failed"


async def test_a_research_sentence_is_dropped_when_the_service_fails():
    class Live:
        def __init__(self, values: dict[str, Any]) -> None:
            self.values = values

        async def get(self) -> dict[str, Any]:
            return self.values

    down, _ = _client(lambda r: httpx.Response(503))
    assert await research_story._deidentified(SimpleNamespace(live=Live(ON_JSON), http=down), "Ayşe") is None
    good, _ = _client(lambda r: httpx.Response(200, json={"text": _masked(r)}))
    assert (
        await research_story._deidentified(SimpleNamespace(live=Live(ON_JSON), http=good), "Ayşe") == "[AD]"
    )
    assert await research_story._deidentified(SimpleNamespace(live=None, http=down), "Ayşe") == "Ayşe"
