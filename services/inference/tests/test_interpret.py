"""Interpret lane: a free-text answer to one question → candidates the patient confirms."""

from __future__ import annotations

import json

import httpx

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

ONSET = {
    "item_id": "onset",
    "label_tr": "Başlangıç zamanı",
    "kind": "single_choice",
    "options": [
        {"code": "today", "text_tr": "Bugün", "texts": ["Today", "Сегодня"]},
        {"code": "few_days", "text_tr": "Birkaç gün önce", "texts": ["A few days ago"]},
    ],
}
SYNCOPE = {
    "item_id": "syncope",
    "label_tr": "Bayılma",
    "label_texts": ["Fainting"],
    "kind": "yes_no",
    "red_flag": True,
}


def body(item, text, **kw):
    return {"session_id": "s-1", "item": item, "text": text, "ai_processing_cross_border": True, **kw}


def answer(*cands):
    return chat_response(json.dumps({"candidates": list(cands)}, ensure_ascii=False))


def test_supported_candidate_is_returned_with_its_quote(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"value": "today", "quote": "bu sabah başladı"}, {"value": "few_days", "quote": "bu sabah"}
        )
    )
    resp = client.post("/internal/interpret", json=body(ONSET, "Bugün, bu sabah başladı"), headers=AUTH)
    assert resp.status_code == 200
    data = resp.json()
    assert data["degraded"] is False and data["run_id"]
    assert data["candidates"] == [
        {"value": "today", "value_tr": "Bugün", "quote": "bu sabah başladı", "confirm_explicitly": False}
    ]
    sent = json.loads(llm_bodies(router)[0]["messages"][1]["content"])
    assert sent["dil"] == "tr" and sent["madde"]["item_id"] == "onset"
    record = medlog_bodies(router)[0]
    assert record["lane"] == "extraction" and "sabah" not in json.dumps(record, ensure_ascii=False)


def test_unsupported_or_unquoted_values_are_dropped(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            {"value": "today", "quote": "basim agriyo"}, {"value": "few_days", "quote": "dün"}
        )
    )
    resp = client.post("/internal/interpret", json=body(ONSET, "basim agriyo"), headers=AUTH)
    assert resp.json()["candidates"] == []


def test_red_flag_candidates_need_explicit_confirmation(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer({"value": "yes", "quote": "I fainted yesterday"})
    )
    resp = client.post(
        "/internal/interpret", json=body(SYNCOPE, "I fainted yesterday", language="en"), headers=AUTH
    )
    (cand,) = resp.json()["candidates"]
    assert cand["value"] == "yes" and cand["confirm_explicitly"] is True


def test_no_consent_or_model_failure_degrades_without_candidates(client, router):
    resp = client.post(
        "/internal/interpret", json=body(ONSET, "bugün", ai_processing_cross_border=False), headers=AUTH
    )
    assert resp.json()["degraded"] is True and resp.json()["candidates"] == []
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("not json"))
    resp = client.post("/internal/interpret", json=body(ONSET, "bugün"), headers=AUTH)
    assert resp.json()["candidates"] == [] and resp.json()["degraded"] is False
    router.post(f"{LLM}/chat/completions").mock(side_effect=httpx.ReadTimeout("slow"))
    resp = client.post("/internal/interpret", json=body(ONSET, "bugün"), headers=AUTH)
    assert resp.json()["degraded"] is True


def test_interpret_schema_constrains_values_by_kind():
    from onvizit_inference.lanes.catalogue import CatalogueItem
    from onvizit_inference.lanes.interpret import interpret_schema

    def value_schema(spec):
        return interpret_schema(CatalogueItem(**spec))["properties"]["candidates"]["items"]["properties"][
            "value"
        ]

    assert value_schema(ONSET)["enum"] == ["today", "few_days"]
    assert value_schema(SYNCOPE)["enum"] == ["yes", "no", "unknown"]
    assert value_schema({"item_id": "s", "kind": "scale"}) == {"type": "number"}
    assert value_schema({"item_id": "c", "kind": "free_text"})["type"] == "string"


def test_interpret_requires_an_internal_caller(client):
    assert client.post("/internal/interpret", json=body(ONSET, "bugün")).status_code == 401


# ---------------------------------------------------------------- sim-review r2 (R2-C1): item-term guard

CHEST = {
    "item_id": "chest_pain_present",
    "label_tr": "Göğüs ağrısı",
    "label_texts": ["Chest pain"],
    "kind": "yes_no",
}
DYSPNEA = {"item_id": "exertional_dyspnea", "label_tr": "Eforla nefes darlığı", "kind": "yes_no"}
ANGINA = "dedim ya merdiven cikinca sikisiyi. su an yok"


def lane(client, route, item, text, value, quote):
    route.mock(return_value=answer({"value": value, "quote": quote}))
    resp = client.post("/internal/interpret", json=body(item, text), headers=AUTH)
    return [c["value"] for c in resp.json()["candidates"]]


def test_a_no_needs_an_item_term_in_its_negated_clause(client, router):
    """ "şu an yok" names no item: the lane's "no" is dropped (the API asks again)."""
    route = router.post(f"{LLM}/chat/completions")
    assert lane(client, route, CHEST, ANGINA, "no", "su an yok") == []
    assert lane(client, route, CHEST, ANGINA, "no", ANGINA) == []


def test_a_no_with_the_item_term_in_its_clause_is_kept(client, router):
    route = router.post(f"{LLM}/chat/completions")
    text = "yok, göğsümde ağrı yok"
    assert lane(client, route, CHEST, text, "no", text) == ["no"]
    text = "merdivende nefesim daralmıyor, sadece yoruluyorum"
    assert lane(client, route, DYSPNEA, text, "no", "nefesim daralmıyor") == ["no"]


def test_a_yes_is_not_held_to_the_negated_clause_rule(client, router):
    route = router.post(f"{LLM}/chat/completions")
    assert lane(client, route, CHEST, ANGINA, "yes", "merdiven cikinca sikisiyi") == ["yes"]


def test_the_guards_and_the_reply_reader_share_one_item_term_table():
    from onvizit_inference.lanes import guards
    from onvizit_protocols import item_vocab

    assert guards.SYNONYMS is item_vocab.ITEM_SYNONYMS
    assert ("uyus",) in item_vocab.ITEM_SYNONYMS["leg_weakness"]
