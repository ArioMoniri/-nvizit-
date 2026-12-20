"""Side-reply lane (owner decisions 98, 99): the model only varies the signed line within its intent;
anything that answers the substance is refused here, nothing waits past the deadline, nothing without
consent, and the patient's identifiers never reach the model. The model is scripted; words are made up."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
from onvizit_protocols.dialogue import LINES_TR

from tests.conftest import AUTH, LLM, chat_response, llm_bodies

URL = "/internal/side-reply"


def body(**kw):
    out = {
        "session_id": "s-side",
        "topic": "doctor",
        "question": "Şikâyetiniz ne zamandır var?",
        "said": "bu ciddi mi",
        "lines": [LINES_TR["side_reply_1"], LINES_TR["side_reply_2"]],
        "identifiers": ["Deneme"],
        "ai_processing_cross_border": True,
        "deadline_ms": 1500,
    }
    out.update(kw)
    return out


def reply(text) -> httpx.Response:
    return chat_response(json.dumps({"reply": text}, ensure_ascii=False))


def test_a_variation_within_the_intent_passes(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=reply("Sorunuzu not ettim; doktorunuz bunu sizinle konuşacak.")
    )
    out = client.post(URL, json=body(), headers=AUTH).json()
    assert out["reply"] == "Sorunuzu not ettim; doktorunuz bunu sizinle konuşacak."
    assert out["validator"] == "side-reply-guard.v1" and out["rejected"] == []


def test_a_reply_that_answers_is_refused_with_its_reasons(client, router):
    for text, reason in (
        ("Ciddi değil, doktorunuz size anlatacak.", "medical_content"),
        ("İlacınızı içebilirsiniz, doktorunuz da bakacak.", "medicine"),
        ("Bekleme on dakika, doktorunuz sizi çağıracak.", "waiting_time"),
        ("Merak etmeyin, doktorunuz anlatacak.", "reassurance"),
        ("Deneme Hanım, doktorunuz size anlatacak.", "identifier"),
    ):
        router.post(f"{LLM}/chat/completions").mock(return_value=reply(text))
        out = client.post(URL, json=body(), headers=AUTH).json()
        assert out["reply"] is None and reason in out["rejected"], (text, out)


def test_no_consent_makes_no_call_and_a_slow_model_is_not_waited_for(client, router):
    route = router.post(f"{LLM}/chat/completions").mock(return_value=reply("x"))
    assert client.post(URL, json=body(ai_processing_cross_border=False), headers=AUTH).json()["reply"] is None
    assert route.call_count == 0

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return reply("Sorunuzu not ettim; doktorunuz bunu sizinle konuşacak.")

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    started = time.perf_counter()
    out = client.post(URL, json=body(deadline_ms=300), headers=AUTH).json()
    assert time.perf_counter() - started < 2.0 and out["reply"] is None


def test_the_identifier_never_reaches_the_model(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=reply(None))
    client.post(URL, json=body(said="Deneme benim adım, bu ciddi mi"), headers=AUTH)
    assert all("Deneme" not in json.dumps(b, ensure_ascii=False) for b in llm_bodies(router))
