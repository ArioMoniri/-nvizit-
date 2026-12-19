"""Follow-up lane (RB-41): one model-proposed question, guarded here, never late, never without consent.
The model is scripted; facts are made up."""

from __future__ import annotations

import asyncio
import json
import time

import httpx

from tests.conftest import AUTH, LLM, chat_response, llm_bodies

URL = "/internal/followup"


def body(**kw):
    out = {
        "session_id": "s-fu",
        "facts": [{"id": "current_medicines", "label": "Düzenli ilaç", "value": "Evet, tansiyon ilacı"}],
        "last_question": "Düzenli kullandığınız bir ilaç var mı?",
        "said": "tansiyon ilacı kullanıyorum, adını hatırlamıyorum",
        "asked": ["Düzenli kullandığınız bir ilaç var mı?"],
        "identifiers": ["Deneme"],
        "ai_processing_cross_border": True,
        "deadline_ms": 1500,
    }
    out.update(kw)
    return out


def proposal(question, cites=("current_medicines",)) -> httpx.Response:
    return chat_response(json.dumps({"question": question, "fact_ids": list(cites)}, ensure_ascii=False))


def test_a_plain_question_passes_with_its_cited_fact(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=proposal("Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?")
    )
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["question"] == "Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?"
    assert out["fact_ids"] == ["current_medicines"] and out["validator"] == "followup-guard.v1"


def test_guarded_proposals_are_dropped_with_their_reasons(client, router):
    for question, cites, reason in (
        ("Hipertansiyonunuz için hangi ilacı kullanıyorsunuz?", ("current_medicines",), "diagnosis"),
        ("Deneme Hanım, ilacınızın adı nedir?", ("current_medicines",), "identifier"),
        ("İlacınızın adını söyleyebilir misiniz?", ("invented_fact",), "no_cited_fact"),
        ("Düzenli kullandığınız bir ilaç var mı?", ("current_medicines",), "repeat"),
    ):
        router.post(f"{LLM}/chat/completions").mock(return_value=proposal(question, cites))
        out = client.post(URL, json=body(), headers=AUTH).json()
        assert out["question"] is None and reason in out["rejected"], (question, out)


def test_no_consent_makes_no_call_and_a_slow_model_is_not_waited_for(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=proposal("x?"))
    assert (
        client.post(URL, json=body(ai_processing_cross_border=False), headers=AUTH).json()["question"] is None
    )
    assert route.call_count == 0

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return proposal("Kullandığınız ilacın adını söyleyebilir misiniz?")

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    started = time.perf_counter()
    out = client.post(URL, json=body(deadline_ms=300), headers=AUTH).json()
    assert time.perf_counter() - started < 2.0 and out["question"] is None


def test_the_identifier_never_reaches_the_model(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=proposal(None, ()))
    client.post(URL, json=body(said="Deneme benim adım, tansiyon ilacı kullanıyorum"), headers=AUTH)
    assert all("Deneme" not in json.dumps(b, ensure_ascii=False) for b in llm_bodies(router))
