"""Sim review r31 (``docs/handoff/sim-review-r31-live.md``), the model lanes against the hospital's model:

- F2: every extraction call sends the lane's output token budget (``model.max_output.extraction``, 256 by
  default; the opening story four times it) and a schema whose lists are only as long as they can be. An
  answer cut at the budget keeps its complete facts, or is asked once more for fewer.
- F3: the note's model sees only the facts it may word (``note.v2``); ``model.note.model_text`` decides
  whether it is asked at all (``auto`` stops after three notes in a row that kept under half).
- F6: 4xx answers of the model endpoint are counted per lane, reported (``/internal/models/live``, the
  readiness answer, the panel's telemetry) and alerted on after N in a window; the endpoint's own refusals
  (401, 402, 403, 404, 429) open the breaker like a 5xx; a 400 the JSON-mode step-down handles does not.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from typing import Any

import httpx
import pytest
from onvizit_inference.config import Settings
from onvizit_inference.lanes.extract import MAX_REPLY_FACTS, SHORTER, extraction_schema, salvage_facts
from onvizit_inference.lanes.grounded_text import model_input
from onvizit_inference.lanes.grounding import GroundFact, check_sentence
from onvizit_inference.lanes.note import NoteRequest
from onvizit_inference.metrics import Metrics
from onvizit_inference.model.gateway import ClientErrors, ModelGateway
from onvizit_inference.model.textswitch import AUTO_PAUSE, AUTO_SEEN, TextSwitch
from onvizit_inference.prompts import load_prompt
from onvizit_inference.runtime_settings import apply_settings

from tests.conftest import AUTH, LLM, METRICS_AUTH, chat_response, llm_bodies
from tests.test_extract import TEXT, extract_body
from tests.test_grounding import FACTS, IDENTIFIERS, TEMPLATES
from tests.test_model_seam import CHAT_LANE
from tests.test_note import GOOD

URL = f"{LLM}/chat/completions"
TWO_FACTS = (
    '{"facts": [{"item_id": "chest_pain", "value": "yes", "quote": "göğsümde baskı şeklinde bir ağrı var"}, '
    '{"item_id": "dyspnea", "value": "no", "quote": "nefes darlığım yok"}, {"item_id": "pain_sev'
)


def cut(content: str) -> httpx.Response:
    """An answer the server stopped at ``max_tokens``."""
    return httpx.Response(
        200,
        json={
            "id": "cmpl-1",
            "model": "m",
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "length"}
            ],
            "usage": {"prompt_tokens": 5100, "completion_tokens": 256},
        },
    )


# ------------------------------------------------------------------------------------------------ F2


def test_extraction_sends_the_lane_budget_and_a_reply_gets_a_short_schema(client, router):
    router.post(URL).mock(return_value=chat_response('{"facts": [], "yellow_review_candidates": []}'))
    assert (
        client.post("/internal/extract", json=extract_body(origin="reply"), headers=AUTH).status_code == 200
    )
    assert client.post("/internal/extract", json=extract_body(), headers=AUTH).status_code == 200
    reply, story = llm_bodies(router)
    assert reply["max_tokens"] == 256, "the reply's budget: model.max_output.extraction"
    assert story["max_tokens"] == 1024, "the opening story: four times it"
    facts = reply["response_format"]["json_schema"]["schema"]["properties"]["facts"]
    assert facts["maxItems"] == MAX_REPLY_FACTS
    assert facts["items"]["properties"]["quote"]["maxLength"] == 160
    shown = len({c["item_id"] for c in extract_body()["catalogue"]})
    story_facts = story["response_format"]["json_schema"]["schema"]["properties"]["facts"]
    assert story_facts["maxItems"] == min(40, shown), "never more facts than items shown"


def test_the_panel_setting_is_the_budget_sent(client, router):
    router.post(URL).mock(return_value=chat_response('{"facts": [], "yellow_review_candidates": []}'))
    svc = client.app.state.services
    apply_settings({"model.max_output.extraction": 128}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    client.post("/internal/extract", json=extract_body(origin="reply"), headers=AUTH)
    client.post("/internal/extract", json=extract_body(), headers=AUTH)
    assert [b["max_tokens"] for b in llm_bodies(router)] == [128, 512]


def test_the_schema_never_asks_for_more_facts_than_items():
    schema = extraction_schema(["a", "b", "a"])
    assert schema["properties"]["facts"]["maxItems"] == 2
    assert extraction_schema(["a"] * 3, max_facts=6)["properties"]["facts"]["maxItems"] == 1


def test_salvage_keeps_the_facts_written_to_their_end():
    assert salvage_facts(TWO_FACTS) == {
        "facts": [
            {"item_id": "chest_pain", "value": "yes", "quote": "göğsümde baskı şeklinde bir ağrı var"},
            {"item_id": "dyspnea", "value": "no", "quote": "nefes darlığım yok"},
        ],
        "yellow_review_candidates": [],
    }
    assert salvage_facts('{"facts": [{"item_id": "chest') == {"facts": [], "yellow_review_candidates": []}
    assert salvage_facts('{"yellow') is None


def test_a_cut_answer_keeps_its_complete_facts_without_a_second_call(client, router, caplog):
    route = router.post(URL).mock(return_value=cut(TWO_FACTS))
    caplog.set_level(logging.INFO)
    resp = client.post("/internal/extract", json=extract_body(origin="reply"), headers=AUTH)
    assert resp.status_code == 200 and route.call_count == 1
    assert {f["item_id"] for f in resp.json()["facts"]} == {"chest_pain"}  # the "no" without its term goes
    metrics = client.get("/metrics", headers=METRICS_AUTH).text
    assert 'onvizit_inference_extraction_truncated_total{action="partial"} 1.0' in metrics
    line = next(r for r in caplog.records if r.getMessage() == "model_call")
    assert (line.finish_reason, line.completion_tokens) == ("length", 256)
    assert any(r.getMessage() == "model_answer_truncated" for r in caplog.records)
    assert TEXT[:20] not in caplog.text


def test_a_cut_answer_with_no_complete_fact_is_asked_once_more_for_fewer(client, router):
    answers = iter(
        [
            cut('{"facts": [{"item_id": "chest_pain", "value": "yes", "quote": "göğsümde baskı'),
            chat_response(
                '{"facts": [{"item_id": "chest_pain", "value": "yes", "quote": "göğsümde baskı şeklinde bir '
                'ağrı var"}], "yellow_review_candidates": []}'
            ),
        ]
    )
    router.post(URL).mock(side_effect=lambda request: next(answers))
    resp = client.post("/internal/extract", json=extract_body(origin="reply"), headers=AUTH)
    assert [f["item_id"] for f in resp.json()["facts"]] == ["chest_pain"]
    first, second = llm_bodies(router)
    assert second["messages"][0]["content"].endswith(SHORTER.strip())
    assert second["response_format"]["json_schema"]["schema"]["properties"]["facts"]["maxItems"] == 3
    assert second["max_tokens"] == first["max_tokens"] == 256
    metrics = client.get("/metrics", headers=METRICS_AUTH).text
    assert 'onvizit_inference_extraction_truncated_total{action="retry"} 1.0' in metrics


def test_a_second_cut_with_nothing_complete_is_an_empty_reading(client, router):
    route = router.post(URL).mock(return_value=cut('{"facts": [{"item_id": "che'))
    resp = client.post("/internal/extract", json=extract_body(origin="reply"), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["facts"] == [] and route.call_count == 2
    metrics = client.get("/metrics", headers=METRICS_AUTH).text
    assert 'onvizit_inference_extraction_truncated_total{action="empty"} 1.0' in metrics


# ------------------------------------------------------------------------------------------------ F3


def note_body(**kw: Any) -> dict[str, Any]:
    return {
        "session_id": "s-1",
        "facts": FACTS,
        "templates": TEMPLATES,
        "identifiers": IDENTIFIERS,
        "ai_processing_cross_border": True,
        "judge_votes": 0,
        **kw,
    }


def test_note_off_answers_the_template_without_a_model_call(client, router):
    route = router.post(URL).mock(return_value=chat_response(json.dumps(GOOD, ensure_ascii=False)))
    svc = client.app.state.services
    apply_settings({"model.note.model_text": "off"}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    out = client.post("/internal/note", json=note_body(), headers=AUTH).json()
    assert out["mode"] == "template" and not route.called
    assert [s["text"] for s in out["sentences"]] == [t["text"] for t in TEMPLATES]
    # The story is not switched by it.
    client.post("/internal/story", json=note_body(), headers=AUTH)
    assert route.called


def test_note_budget_is_the_summary_setting(client, router):
    router.post(URL).mock(return_value=chat_response(json.dumps(GOOD, ensure_ascii=False)))
    svc = client.app.state.services
    apply_settings({"model.max_output.summary": 700}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    client.post("/internal/note", json=note_body(), headers=AUTH)
    assert llm_bodies(router)[0]["max_tokens"] == 700


def test_auto_stops_asking_after_three_notes_that_kept_under_half():
    switch = TextSwitch("auto")
    for _ in range(AUTO_SEEN - 1):
        assert switch.use_model()
        switch.record(0, 5)
    assert switch.use_model()
    switch.record(4, 5)  # a good note: the count starts over
    for _ in range(AUTO_SEEN):
        assert switch.use_model()
        switch.record(1, 5)
    assert [switch.use_model() for _ in range(AUTO_PAUSE)] == [False] * AUTO_PAUSE
    assert switch.use_model(), "then the model is tried again"
    switch.set_mode("on")
    switch.record(0, 5)
    assert all(switch.use_model() for _ in range(5))
    assert not TextSwitch("off").use_model()


def test_auto_on_the_lane_pauses_after_rejected_notes(client, router):
    bad = {
        "yakinma": {"text": "Migren", "fact_ids": ["chief_complaint"]},
        "sentences": [{"text": "Hasta şiddetli migren tarif ediyor.", "fact_ids": ["chief_complaint"]}],
    }
    route = router.post(URL).mock(return_value=chat_response(json.dumps(bad, ensure_ascii=False)))
    svc = client.app.state.services
    apply_settings({"model.note.model_text": "auto"}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    for _ in range(AUTO_SEEN):
        assert client.post("/internal/note", json=note_body(), headers=AUTH).json()["mode"] == "template"
    called = route.call_count
    out = client.post("/internal/note", json=note_body(), headers=AUTH).json()
    assert out["mode"] == "template" and route.call_count == called, "paused: no model wait"
    assert (
        client.get("/internal/models/live", headers=METRICS_AUTH).json()["note_text"]["paused"]
        == AUTO_PAUSE - 1
    )


def _example() -> tuple[dict[str, GroundFact], list[dict[str, Any]], dict[str, Any]]:
    """The worked example of ``note.v2``: its input facts and its answer."""
    text = load_prompt("note").text
    block = text.split("Örnek. Girdi:\n", 1)[1]
    given, answer = block.split("\nÇıktı:\n", 1)
    facts = json.loads(given)["bilgiler"]
    polarity = {"evet": "yes", "hayır": "no", "bilmiyor": "unknown", "değer": "value"}
    ground = {
        f["id"]: GroundFact(
            id=f["id"], label_tr=f["baslik"], value_tr=f["deger"], polarity=polarity[f["durum"]]
        )
        for f in facts
    }
    return ground, facts, json.loads(answer.split("\n", 1)[0])


def test_the_prompt_example_passes_every_guard():
    """The sentences the prompt teaches are ones the signed guards keep (identifiers of a made-up patient
    whose surname is a reporting word, as the acceptance patients' are)."""
    facts, _, answer = _example()
    assert load_prompt("note").version == 2
    for s in [*answer["sentences"], answer["yakinma"]]:
        limit = 120 if s is answer["yakinma"] else 240
        assert (
            check_sentence(
                s["text"], s["fact_ids"], facts, "doctor", identifiers=["Test", "Hasta"], max_len=limit
            )
            == []
        ), s
        assert len(s["text"]) <= 120


def test_the_note_model_input_holds_only_wordable_facts():
    req = NoteRequest(session_id="s", facts=FACTS, templates=TEMPLATES, identifiers=IDENTIFIERS)
    sent = model_input(req, wordable_only=True)["bilgiler"]
    assert sent and all("sabit" not in f for f in sent)
    full = {f["id"]: f["sabit"] for f in model_input(req)["bilgiler"]}
    assert [f["id"] for f in sent] == [i for i, fixed in full.items() if not fixed]


# ------------------------------------------------------------------------------------------------ F6


def gateway(**settings: Any) -> ModelGateway:
    base = Settings(llm_base_url=LLM, llm_breaker_failures=5, llm_client_error_alert_after=3, **settings)
    return ModelGateway(httpx.AsyncClient(), base, Metrics())


def test_client_errors_alert_after_n_in_the_window(caplog):
    now = [0.0]
    errors = ClientErrors(alert_after=3, window_s=60, clock=lambda: now[0])
    caplog.set_level(logging.ERROR)
    errors.record("extraction", "http_402")
    errors.record("extraction", "http_402")
    assert errors.warning_lanes() == [] and not caplog.records
    errors.record("extraction", "http_402")
    assert errors.warning_lanes() == ["extraction"]
    alert = [r for r in caplog.records if r.getMessage() == "model_client_errors_repeated"]
    assert len(alert) == 1 and (alert[0].lane, alert[0].error, alert[0].count) == (
        "extraction",
        "http_402",
        3,
    )
    errors.record("extraction", "http_402")
    assert len([r for r in caplog.records if r.getMessage() == "model_client_errors_repeated"]) == 1
    now[0] = 61.0
    assert errors.report()["extraction"] == {
        "window": 0,
        "window_s": 60,
        "total": 4,
        "last": "http_402",
        "warning": False,
    }


async def test_repeated_402_opens_the_breaker_and_is_reported(router, caplog):
    router.post(URL).mock(return_value=httpx.Response(402, json={"error": {"message": "no credit"}}))
    gw = gateway()
    lane = CHAT_LANE
    caplog.set_level(logging.WARNING)
    codes = []
    for _ in range(7):
        try:
            await gw.chat(lane, [{"role": "user", "content": "x"}])
        except Exception as exc:  # noqa: BLE001 - the codes are the point
            codes.append(getattr(exc, "code", type(exc).__name__))
    assert codes == ["http_402"] * 5 + ["breaker_open"] * 2
    live = gw.live()
    assert live["breaker"] == "open"
    assert live["client_errors"]["extraction"]["total"] == 5 and live["warnings"] == [
        "client_errors:extraction"
    ]
    assert any(r.getMessage() == "model_breaker_opened" for r in caplog.records)


async def test_a_400_the_step_down_handles_counts_nothing(router):
    answers = iter([httpx.Response(400, json={}), chat_response('{"ok": true}')])
    router.post(URL).mock(side_effect=lambda request: next(answers))
    gw = gateway()
    lane = CHAT_LANE
    await gw.chat(lane, [{"role": "user", "content": "x"}], structured={"json": {"type": "object"}})
    assert gw.live()["client_errors"] == {} and gw.live()["breaker"] == "closed"


def test_readiness_and_telemetry_name_the_refused_lanes(make_client):
    client = make_client()
    gw = client.app.state.services.deps.llm
    for _ in range(gw.client_errors.alert_after):
        gw.client_errors.record("extraction", "http_401")
    ready = client.get("/readyz").json()
    assert ready["status"] == "ready" and ready["model_client_errors"] == ["extraction"]
    model = client.get("/internal/telemetry", headers=AUTH).json()["model"]
    assert model["warnings"] == ["client_errors:extraction"]
    assert model["client_errors"]["extraction"]["last"] == "http_401"


@pytest.mark.parametrize("value", [63, 4097, "256", None])
def test_out_of_bounds_budgets_are_not_applied(value):
    from onvizit_inference.runtime_settings import parse

    good, bad = parse({"model.max_output.extraction": value})
    assert good == {} and bad == ["model.max_output.extraction"]


def test_settings_default_budgets():
    s = Settings()
    assert (s.llm_max_tokens_extraction, s.llm_max_tokens_summary) == (256, 1500)
    assert replace(s, deployment="onprem").note_model_text == "on", "the env decides (auto on the pod)"
