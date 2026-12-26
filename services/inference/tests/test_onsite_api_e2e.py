"""The api and the speech service together against a vLLM-style server, as on the pod (site retest of the
fixes kit): a ~4 s extraction, a ~6 s note and story, a server that works on two answers at a time, and the
on-site live settings (extraction 25000, summary 45000, interactive 8000 set in the panel).

What the site saw, and why:

* Extraction "requested" at ~7002 ms and never "responded", although each model call came back in about 4 s:
  the speech service cut the extraction fan-out at a fixed 7 s on the pod (``extract_fanout_deadline_ms``).
  The pack's catalogue is read in three chunks; the server takes two at a time, so the third answered after
  ~8 s and was dropped, and the lane's ``partial`` answer was not counted as a response in MEDLOG.
* The note and the story "responded" with ``schema_valid=false`` while the speech service logged no schema
  failure: the answers fitted the schema, and ``schema_valid=false`` was the lane's verdict that the guards
  had replaced every model sentence (with more than 30 % of sentences failing, all are dropped, and a
  sentence that was only too long counted as a failure).

The api's client (``onvizit_api.inference``) talks to the speech service over HTTP, as in production.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings
from onvizit_inference.runtime_settings import apply_settings

from tests.conftest import TOKEN
from tests.fakes.chat_server import VllmLikeServer
from tests.test_grounding import FACTS, IDENTIFIERS, TEMPLATES
from tests.test_note import GOOD as NOTE_ANSWER

api_inference = pytest.importorskip("onvizit_api.inference")
api_model_text = pytest.importorskip("onvizit_api.model_text")
api_routes = pytest.importorskip("onvizit_api.routes_internal")
engine_adapter = pytest.importorskip("onvizit_api.engine_adapter")

REPO = Path(__file__).resolve().parents[3]
#: The on-site live settings: the keys set in the panel (interactive 8000 among them).
ONSITE = {
    "model.timeout_ms.interactive": 8000,
    "model.timeout_ms.extraction": 25000,
    "model.timeout_ms.summary": 45000,
    "model.timeout_ms.planner": 20000,
    "model.json_mode": "json_schema",
}
# Spoken to the patient, as the signed templates are (12-24 demo review, C-FORM v1.0.1: a first-person
# story beside the templates is the template text, in one voice).
LONG = "Başınız zonkluyor " * 20  # over the 240 characters of a sentence
STORY_ANSWER = {
    "sentences": [
        {"text": "Başınız zonkluyor.", "fact_ids": ["chief_complaint"]},
        {"text": "Başınız dönüyor ve bulantınız var.", "fact_ids": ["dizziness", "nausea"]},
        {"text": LONG.strip() + ".", "fact_ids": ["chief_complaint"]},
    ]
}


def _user(body: dict[str, Any]) -> dict[str, Any]:
    return json.loads(next(m["content"] for m in body["messages"] if m["role"] == "user"))


def answer(body: dict[str, Any]) -> Any:
    user = _user(body)
    if "metin" in user:
        return {"facts": [], "yellow_review_candidates": []}
    if "cumle" in user:
        return "evet"
    system = next(m["content"] for m in body["messages"] if m["role"] == "system")
    return NOTE_ANSWER if "anamnez" in system else STORY_ANSWER


def latency(body: dict[str, Any]) -> float:
    user = _user(body)
    if "metin" in user:
        return 4.0
    if "cumle" in user:
        return 0.2
    return 6.0


class _Api(ThreadingHTTPServer):
    """The api's internal routes the speech service calls: MEDLOG rows are kept, the rest refused."""

    medlog: list[dict[str, Any]]


def _api() -> _Api:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            return

        def _send(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            if self.path.endswith("/internal/medlog"):
                server.medlog.append(json.loads(raw))
                self._send(201, {"ok": True})
            else:
                self._send(503, {})

        def do_GET(self) -> None:
            self._send(503, {})

    server = _Api(("127.0.0.1", 0), Handler)
    server.medlog = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _catalogue() -> list[dict[str, Any]]:
    from onvizit_protocols import PackRegistry

    registry = PackRegistry.load(REPO / "content" / "packs")
    specs = engine_adapter.catalogue(registry, "dahiliye", [])
    return [c for c in specs if not c.get("derived_from")]


@pytest.fixture
def stack(settings: Settings, tmp_path):
    # Two answers at a time; its guided decoding does not hold maxLength (one story line runs long).
    model = VllmLikeServer(
        answer, latency_s=latency, max_concurrent=2, unenforced=frozenset({"maxLength"})
    ).start()
    api = _api()
    started: list[Any] = []

    def build(**overrides: Any):
        s = replace(
            settings,
            deployment="onprem",
            api_base_url=f"http://127.0.0.1:{api.server_address[1]}",
            llm_base_url=model.base_url,
            llm_model=model.model,
            llm_provider="openai_compatible",
            extract_fanout_items=60,
            **overrides,
        )
        app = create_app(s, run_gpu_loop=False)
        svc = app.state.services
        apply_settings(ONSITE, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://inference")
        client = api_inference.InferenceClient("http://inference", TOKEN, http)

        async def live() -> dict[str, Any]:
            return ONSITE

        client.settings = live
        started.append(http)
        return client

    yield build, model, api
    model.stop()
    api.shutdown()


async def _medlog(api: _Api, run_id: str, wait_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        for row in api.medlog:
            if row.get("run_id") == run_id:
                return row
        await asyncio.sleep(0.05)
    raise AssertionError("no MEDLOG row")


async def test_extraction_answers_after_seven_seconds_and_is_recorded_as_responded(stack, caplog):
    build, model, api = stack
    client = build()
    catalogue = _catalogue()
    assert len(catalogue) > 120, "three chunks of 60: the server takes two at a time"
    caplog.set_level(logging.INFO)
    started = time.perf_counter()
    res = await client.extract(uuid.uuid4(), "İki gündür karnım ağrıyor.", "dahiliye", catalogue, [])
    took = time.perf_counter() - started
    assert res.ok and res.outcome == "ok" and took > 7.5, "the third chunk answers after ~8 s"
    row = await _medlog(api, str(res.run_id))
    assert row["outcome"] == "ok" and api_routes._medlog_stages(api_routes.MedlogBody(**row)) == [
        "requested",
        "responded",
        "validated",
    ]
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("inference_call"))
    assert "lane=extraction" in line and "deadline_ms=28000" in line and "outcome=responded" in line


async def test_the_old_seven_second_fan_out_cut_is_what_the_site_saw(stack):
    """With the old on-prem fan-out deadline the third chunk is dropped at 7 s: a ``partial`` answer,
    which MEDLOG now counts as responded (its facts are used)."""
    build, model, api = stack
    client = build(extract_fanout_deadline_ms=7000)
    res = await client.extract(uuid.uuid4(), "İki gündür karnım ağrıyor.", "dahiliye", _catalogue(), [])
    row = await _medlog(api, str(res.run_id))
    assert 6900 <= row["latency_ms"] <= 7600, "the site's ~7002 ms"
    assert row["outcome"] == "partial" and "responded" in api_routes._medlog_stages(
        api_routes.MedlogBody(**row)
    )


async def test_note_and_story_are_schema_valid_and_keep_the_rest_of_a_long_answer(stack, caplog):
    build, model, api = stack
    client = build()
    sheet = {"facts": FACTS, "templates": TEMPLATES}
    caplog.set_level(logging.INFO)
    sid = uuid.uuid4()
    note, story = await asyncio.gather(
        client.note(sid, sheet, IDENTIFIERS, judge_votes=1),
        client.story(sid, sheet, IDENTIFIERS, judge_votes=1),
    )
    for res in (note, story):
        assert res.ok and res.outcome == "ok"
        row = await _medlog(api, str(res.run_id))
        assert row["outcome"] == "ok" and row["schema_valid"] is True
    assert story.body["mode"] == "mixed" and story.body["rejected"] == {"too_long": 1}
    assert [s["origin"] for s in story.body["sentences"]].count("model") == 2, "the long one alone dropped"
    # Not degraded, several model sentences kept; the facts of the fixed classes (a negative, a "do not
    # know", the medicine dose, the allergy, the red flag) are always the signed templates, so "mixed" is
    # the most a visit with such facts can be.
    for res in (note, story):
        assert res.body["degraded"] is False and res.body["mode"] == "mixed"
        assert [s["origin"] for s in res.body["sentences"]].count("model") >= 2
    assert note.body["yakinma"]["origin"] == "model"
    for kind, res in (("note", note), ("story", story)):
        assert api_model_text.unusable(kind, res.body, sheet) is None, kind
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("inference_call")]
    assert any("lane=note" in m and "deadline_ms=93000" in m and "outcome=responded" in m for m in lines)
    logged = json.dumps([r.getMessage() for r in caplog.records])
    assert "zonkluyor" not in logged
