"""Red check lane (RB-23): which signed red-flag questions to ask first. It returns ids from the
list it was given, each with a verbatim quote; it never sets or clears anything."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
from onvizit_devtools.identities import IdentityGenerator

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

TEXT = "Dünden beri göğsümde baskı var, bayılacak gibi oldum. Babamın nefes darlığı vardı."
CATALOGUE = [
    {"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "kind": "yes_no", "red_flag": True},
    {"item_id": "dyspnea", "label_tr": "Nefes darlığı", "kind": "yes_no", "red_flag": True},
    {"item_id": "syncope", "label_tr": "Bayılma", "kind": "yes_no", "red_flag": True},
    {"item_id": "pain_severity", "label_tr": "Ağrının şiddeti", "kind": "scale"},
]


def body(**kw):
    out = {
        "session_id": "s-red",
        "text": TEXT,
        "department": "kardiyoloji",
        "catalogue": CATALOGUE,
        "identifiers": [],
        "ai_processing_cross_border": True,
    }
    out.update(kw)
    return out


def answer(*items: dict) -> httpx.Response:
    return chat_response(json.dumps({"items": list(items)}, ensure_ascii=False))


def test_returns_only_signed_red_flag_ids_with_located_quotes(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"item_id": "chest_pain", "quote": "göğsümde baskı var"},
            {"item_id": "syncope", "quote": "bayılacak gibi oldum"},
            {"item_id": "syncope", "quote": "göğsümde baskı var"},  # a second proposal for the same id
            {"item_id": "dyspnea", "quote": "Babamın nefes darlığı vardı"},  # a relative's symptom
            {"item_id": "pain_severity", "quote": "göğsümde baskı var"},  # signed, but not a red flag
            {"item_id": "not_in_pack", "quote": "göğsümde baskı var"},  # outside the list
            {"item_id": "dyspnea", "quote": "nefesim daralıyor"},  # the patient never said it
            {"item_id": "chest_pain"},  # no quote
        )
    )
    resp = client.post("/internal/red-check", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert set(out) == {"items", "degraded", "run_id"} and out["degraded"] is False
    assert [i["item_id"] for i in out["items"]] == ["chest_pain", "syncope"]
    for item in out["items"]:
        assert set(item) == {"item_id", "spans"}
    spans = {i["item_id"]: i["spans"][0] for i in out["items"]}
    assert TEXT[spans["chest_pain"]["start"] : spans["chest_pain"]["end"]] == "göğsümde baskı var"
    assert TEXT[spans["syncope"]["start"] : spans["syncope"]["end"]] == "bayılacak gibi oldum"
    # The model was shown the red-flag items only, and may name only those.
    sent = llm_bodies(router)[0]
    shown = json.loads(sent["messages"][1]["content"])
    assert [m["item_id"] for m in shown["maddeler"]] == ["chest_pain", "dyspnea", "syncope"]
    schema = sent["structured_outputs"]["json"]
    assert schema["properties"]["items"]["items"]["properties"]["item_id"]["enum"] == [
        "chest_pain",
        "dyspnea",
        "syncope",
    ]
    record = medlog_bodies(router)[0]
    assert record["lane"] == "extraction" and record["outcome"] == "invalid"
    assert "göğsüm" not in json.dumps(record, ensure_ascii=False)


def test_the_result_carries_no_level_and_no_red_value(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(
            json.dumps(
                {
                    "items": [{"item_id": "chest_pain", "quote": "göğsümde baskı var", "level": "RED"}],
                    "red": True,
                    "triage": "RED",
                }
            )
        )
    )
    out = client.post("/internal/red-check", json=body(), headers=AUTH).json()
    raw = json.dumps(out).lower()
    assert "triage" not in raw and "level" not in raw and '"red"' not in raw
    assert out["items"] == [
        {"item_id": "chest_pain", "spans": [{"start": TEXT.index("göğsümde"), "end": TEXT.index(" var") + 4}]}
    ]


def test_a_pediatric_parent_speaking_for_the_child_is_kept(client, router):
    text = "Oğlumun nefes darlığı var, dün gece başladı."
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer({"item_id": "dyspnea", "quote": "Oğlumun nefes darlığı var"})
    )
    out = client.post(
        "/internal/red-check", json=body(text=text, department="cocuk_sagligi"), headers=AUTH
    ).json()
    assert [i["item_id"] for i in out["items"]] == ["dyspnea"]


def test_no_red_flag_item_means_no_model_call(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=answer())
    resp = client.post("/internal/red-check", json=body(catalogue=CATALOGUE[3:]), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["items"] == [] and resp.json()["degraded"] is False
    assert route.call_count == 0
    assert medlog_bodies(router)[0]["outcome"] == "skipped"


def test_model_down_or_no_consent_gives_the_rules_only_result(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(503))
    resp = client.post("/internal/red-check", json=body(), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["items"] == [] and resp.json()["degraded"] is True
    calls = route.call_count
    resp = client.post("/internal/red-check", json=body(ai_processing_cross_border=False), headers=AUTH)
    assert resp.json()["items"] == [] and resp.json()["degraded"] is True
    assert route.call_count == calls
    resp = client.post("/internal/red-check", json=body(), headers=AUTH)
    assert [r["outcome"] for r in medlog_bodies(router)][:2] == ["error", "no_consent"]


def test_unparseable_answer_is_empty_and_invalid(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("kırmızı!"))
    out = client.post("/internal/red-check", json=body(), headers=AUTH).json()
    assert out["items"] == [] and out["degraded"] is False
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_a_slow_sweep_arrives_late_and_never_blocks(client, router):
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return answer({"item_id": "chest_pain", "quote": "göğsümde baskı var"})

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    started = time.perf_counter()
    resp = client.post("/internal/red-check", json=body(deadline_ms=200), headers=AUTH)
    assert time.perf_counter() - started < 2.0
    assert resp.status_code == 200
    assert resp.json()["items"] == [] and resp.json()["degraded"] is True
    assert medlog_bodies(router)[0]["outcome"] == "timeout"


def test_tc_and_name_never_reach_the_model_and_a_quote_on_them_is_dropped(client, router):
    person = IdentityGenerator(2312).person()
    tc = person.tc
    text = f"{person.first_name} {person.last_name} {tc[:3]} {tc[3:6]} {tc[6:9]} {tc[9:]} göğsümde baskı var"
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"item_id": "syncope", "quote": "[KİMLİK NO] göğsümde"},
            {"item_id": "chest_pain", "quote": "göğsümde baskı var"},
        )
    )
    resp = client.post(
        "/internal/red-check",
        json=body(text=text, identifiers=[person.first_name, person.last_name, tc]),
        headers=AUTH,
    )
    assert [i["item_id"] for i in resp.json()["items"]] == ["chest_pain"]
    span = resp.json()["items"][0]["spans"][0]
    assert text[span["start"] : span["end"]] == "göğsümde baskı var"
    raw = json.dumps(llm_bodies(router)[0], ensure_ascii=False)
    assert tc not in "".join(ch for ch in raw if ch.isdigit())
    assert person.first_name not in raw and person.last_name not in raw


def test_only_the_api_may_call(client):
    assert client.post("/internal/red-check", json=body()).status_code == 401
