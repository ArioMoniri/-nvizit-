"""Translation lane (owner decision 118): the patient's questions for the doctor, in Turkish, from a
session in another language. A translation only, checked here (``onvizit_protocols.translation``);
nothing waits past the deadline, nothing without consent, and the patient's identifiers never reach
the model. The model is scripted; words are made up."""

from __future__ import annotations

import asyncio
import json
import time

import httpx

from tests.conftest import AUTH, LLM, chat_response, llm_bodies

URL = "/internal/translate"


def body(**kw):
    out = {
        "session_id": "s-translate",
        "language": "en",
        "texts": ["Is this serious?", "Will I need surgery?"],
        "identifiers": ["Deneme"],
        "ai_processing_cross_border": True,
        "deadline_ms": 1500,
    }
    out.update(kw)
    return out


def answer(*texts) -> httpx.Response:
    items = [{"n": n, "tr": text} for n, text in enumerate(texts, start=1)]
    return chat_response(json.dumps({"items": items}, ensure_ascii=False))


def test_each_question_gets_its_checked_translation(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=answer("Bu ciddi mi?", "Ameliyat gerekir mi?"))
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["translations"] == ["Bu ciddi mi?", "Ameliyat gerekir mi?"]
    assert out["validator"] == "question-translation-guard.v1" and out["rejected"] == [[], []]
    sent = json.dumps(llm_bodies(router)[-1], ensure_ascii=False)
    assert "Is this serious?" in sent and "Will I need surgery?" in sent


def test_a_translation_that_is_not_one_is_left_out_with_its_reasons(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=answer(
            "Hayır, ciddi değil. Doktorunuz bakacak. Dinlenin.", "<b>Ameliyat</b> gerekir mi?"
        )
    )
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["translations"] == [None, None]
    assert "added_sentences" in out["rejected"][0] and "markup" in out["rejected"][1]


def test_a_missing_or_out_of_place_item_is_no_translation(client, router):
    reply = {"items": [{"n": 2, "tr": "Ameliyat gerekir mi?"}, {"n": 2, "tr": "Tekrar?"}]}
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(json.dumps(reply)))
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["translations"] == [None, "Ameliyat gerekir mi?"]
    assert out["rejected"] == [["empty"], []]


def test_turkish_no_consent_and_a_slow_model_make_no_translation(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=answer("Bu ciddi mi?", "x"))
    off = client.post(URL, json=body(ai_processing_cross_border=False), headers=AUTH).json()
    assert off["translations"] == [None, None] and route.call_count == 0
    assert client.post(URL, json=body(language="tr"), headers=AUTH).status_code == 422

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return answer("Bu ciddi mi?", "Ameliyat gerekir mi?")

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    started = time.perf_counter()
    out = client.post(URL, json=body(deadline_ms=300), headers=AUTH).json()
    assert time.perf_counter() - started < 2.0 and out["translations"] == [None, None]


def test_a_broken_answer_is_no_translation(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("not json"))
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["translations"] == [None, None]


def test_the_identifier_never_reaches_the_model_nor_the_translation(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=answer("Deneme Hanım ciddi mi?", "Ameliyat?"))
    out = client.post(URL, json=body(texts=["Is Deneme serious?", "Surgery?"]), headers=AUTH).json()
    assert all("Deneme" not in json.dumps(b, ensure_ascii=False) for b in llm_bodies(router))
    assert out["translations"] == [None, "Ameliyat?"] and "identifier" in out["rejected"][0]
