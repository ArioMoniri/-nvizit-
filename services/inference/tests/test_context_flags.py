"""Context flags lane (RB-23): previous-visit text mapped onto the signed topic list, each flag with
a quote that is found in the context. It supplies no wording and decides nothing."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
from onvizit_devtools.identities import IdentityGenerator

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

CONTEXT = "Son ziyarette tansiyon ilacı değiştirildi. Kan sulandırıcı kullanıyor. Geçen yıl düşme öyküsü var."
TOPICS = [
    {"topic_id": "kan_sulandirici", "label_tr": "Kan sulandırıcı kullanımı"},
    {"topic_id": "dusme", "label_tr": "Düşme öyküsü"},
    {"topic_id": "ameliyat", "label_tr": "Geçirilmiş ameliyat"},
]


def body(**kw):
    out = {
        "session_id": "s-ctx",
        "context_text": CONTEXT,
        "topics": TOPICS,
        "identifiers": [],
        "ai_processing_cross_border": True,
    }
    out.update(kw)
    return out


def answer(*flags: dict) -> httpx.Response:
    return chat_response(json.dumps({"flags": list(flags)}, ensure_ascii=False))


def test_flags_are_signed_topics_with_a_locatable_quote(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"topic_id": "kan_sulandirici", "quote": "Kan sulandırıcı kullanıyor"},
            {"topic_id": "dusme", "quote": "düşme öyküsü var"},
            {"topic_id": "dusme", "quote": "Geçen yıl"},  # the same topic twice
            {"topic_id": "ameliyat", "quote": "apandisit ameliyatı oldu"},  # not in the context
            {"topic_id": "diyabet", "quote": "tansiyon ilacı"},  # outside the signed list
            {"topic_id": "ameliyat"},  # no quote
            {"topic_id": "ameliyat", "quote": "   "},
        )
    )
    resp = client.post("/internal/context-flags", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert set(out) == {"flags", "degraded", "run_id"} and out["degraded"] is False
    assert [f["topic_id"] for f in out["flags"]] == ["kan_sulandirici", "dusme"]
    for flag in out["flags"]:
        assert set(flag) == {"topic_id", "spans"}
    span = out["flags"][0]["spans"][0]
    assert CONTEXT[span["start"] : span["end"]] == "Kan sulandırıcı kullanıyor"
    sent = llm_bodies(router)[0]
    shown = json.loads(sent["messages"][1]["content"])
    assert shown["metin"] == CONTEXT and [t["topic_id"] for t in shown["konular"]] == [
        "kan_sulandirici",
        "dusme",
        "ameliyat",
    ]
    schema = sent["structured_outputs"]["json"]
    assert schema["properties"]["flags"]["items"]["properties"]["topic_id"]["enum"] == [
        "kan_sulandirici",
        "dusme",
        "ameliyat",
    ]
    record = medlog_bodies(router)[0]
    assert record["lane"] == "extraction" and record["outcome"] == "invalid"
    assert "sulandırıcı" not in json.dumps(record, ensure_ascii=False)


def test_empty_context_or_no_topics_makes_no_model_call(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=answer())
    for kw in ({"context_text": ""}, {"context_text": "  \n "}, {"topics": []}):
        resp = client.post("/internal/context-flags", json=body(**kw), headers=AUTH)
        assert resp.status_code == 200
        assert resp.json()["flags"] == [] and resp.json()["degraded"] is False
    assert route.call_count == 0
    assert {r["outcome"] for r in medlog_bodies(router)} == {"skipped"}


def test_model_down_gives_an_empty_set(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(503))
    resp = client.post("/internal/context-flags", json=body(), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["flags"] == [] and resp.json()["degraded"] is True


def test_no_consent_makes_no_model_call(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=answer())
    resp = client.post("/internal/context-flags", json=body(ai_processing_cross_border=False), headers=AUTH)
    assert resp.json()["flags"] == [] and resp.json()["degraded"] is True and route.call_count == 0


def test_a_slow_sweep_arrives_late_and_never_blocks(client, router):
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return answer({"topic_id": "dusme", "quote": "düşme öyküsü var"})

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    started = time.perf_counter()
    resp = client.post("/internal/context-flags", json=body(deadline_ms=200), headers=AUTH)
    assert time.perf_counter() - started < 2.0
    assert resp.json()["flags"] == [] and resp.json()["degraded"] is True


def test_identifiers_in_the_context_never_reach_the_model(client, router):
    person = IdentityGenerator(2313).person()
    tc = person.tc
    context = (
        f"Hasta {person.first_name} {person.last_name} (TC {tc}, {tc[:3]} {tc[3:6]} {tc[6:9]} {tc[9:]}). "
        "Kan sulandırıcı kullanıyor."
    )
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"topic_id": "dusme", "quote": "Hasta [KİŞİSEL BİLGİ]"},
            {"topic_id": "kan_sulandirici", "quote": "Kan sulandırıcı kullanıyor"},
        )
    )
    resp = client.post(
        "/internal/context-flags",
        json=body(context_text=context, identifiers=[person.first_name, person.last_name, tc]),
        headers=AUTH,
    )
    assert [f["topic_id"] for f in resp.json()["flags"]] == ["kan_sulandirici"]
    span = resp.json()["flags"][0]["spans"][0]
    assert context[span["start"] : span["end"]] == "Kan sulandırıcı kullanıyor"
    raw = json.dumps(llm_bodies(router)[0], ensure_ascii=False)
    assert tc not in "".join(ch for ch in raw if ch.isdigit())
    assert person.first_name not in raw and person.last_name not in raw


def test_only_the_api_may_call(client):
    assert client.post("/internal/context-flags", json=body()).status_code == 401
