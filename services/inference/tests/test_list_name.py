"""List-name lane: an unmatched word → one of the lexicon names sent, or none (never free text)."""

from __future__ import annotations

import json

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

NAMES = ["metoklopramid", "metformin", "metoprolol"]


def body(words="metoklioprit", **kw):
    return {
        "session_id": "s-1",
        "words": words,
        "kind": "medicines",
        "names": NAMES,
        "ai_processing_cross_border": True,
        **kw,
    }


def answer(obj):
    return chat_response(json.dumps(obj, ensure_ascii=False))


def test_a_lexicon_name_is_returned_and_the_schema_limits_the_choice(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer({"name": "metoklopramid", "looks_like_name": True})
    )
    resp = client.post("/internal/list-name", json=body(), headers=AUTH)
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "metoklopramid" and data["degraded"] is False and data["run_id"]
    sent = llm_bodies(router)[0]
    user = json.loads(sent["messages"][1]["content"])
    assert user["adlar"] == NAMES and user["kelime"] == "metoklioprit"
    record = medlog_bodies(router)[0]
    assert record["lane"] == "extraction" and "metoklioprit" not in json.dumps(record)


def test_a_name_outside_the_list_is_dropped(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer({"name": "Metoklozin forte", "looks_like_name": True})
    )
    data = client.post("/internal/list-name", json=body(), headers=AUTH).json()
    assert data["name"] is None and data["looks_like_name"] is True


def test_not_a_name(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=answer({"name": None, "looks_like_name": False}))
    data = client.post("/internal/list-name", json=body("eczane"), headers=AUTH).json()
    assert data["name"] is None and data["looks_like_name"] is False


def test_without_consent_it_is_degraded_and_no_model_is_called(client, router):
    data = client.post(
        "/internal/list-name", json=body(ai_processing_cross_border=False), headers=AUTH
    ).json()
    assert data["degraded"] is True and data["name"] is None
    assert llm_bodies(router) == []
