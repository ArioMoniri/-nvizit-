"""Last-line guard at the model seam (RB-23): whatever a lane hands over, a TC number is not in the
request body. The numbers come from the seeded synthetic-identity generator."""

from __future__ import annotations

import json

import httpx
import respx
from onvizit_devtools.identities import IdentityGenerator
from onvizit_inference.config import Settings
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway, ModelRequest
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane

from tests.conftest import LLM, chat_response

CHAT = ResolvedLane(LaneConfig("summary", "openai_compatible", LLM, "m-1", 1000), LLM, "key", managed=False)
RESPONSES = ResolvedLane(LaneConfig("summary", OPENAI_RESPONSES, LLM, "m-1", 1000), LLM, "key", managed=False)


def _payload(tc: str) -> str:
    facts = [{"item_id": "note", "value": f"numaram {tc}, yani {tc[:3]} {tc[3:6]} {tc[6:9]} {tc[9:]}"}]
    return json.dumps({"facts": facts, "tansiyon": "140 90"}, ensure_ascii=False)


def _clean(raw: bytes, tc: str) -> bool:
    text = raw.decode("utf-8")
    sent = json.dumps(json.loads(text), ensure_ascii=False)
    return tc not in "".join(ch for ch in text if ch.isdigit()) and "[KİMLİK NO]" in sent


async def test_chat_and_complete_never_send_a_tc():
    tc = IdentityGenerator(2314).tc()
    metrics = Metrics()
    async with httpx.AsyncClient() as client:
        gateway = ModelGateway(client, Settings(), metrics)
        with respx.mock() as router:
            chat = router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("tamam", "m-1"))
            responses = router.post(f"{LLM}/responses").mock(
                return_value=httpx.Response(200, json={"model": "m-1", "output_text": "tamam"})
            )
            messages = [{"role": "system", "content": "S"}, {"role": "user", "content": _payload(tc)}]
            await gateway.chat(CHAT, messages)
            await gateway.complete(CHAT, ModelRequest(job="summary", instructions="S", input=_payload(tc)))
            await gateway.chat(RESPONSES, messages)
            await gateway.complete(
                RESPONSES, ModelRequest(job="summary", instructions="S", input=_payload(tc))
            )
    bodies = [c.request.content for c in (*chat.calls, *responses.calls)]
    assert len(bodies) == 4
    assert all(_clean(body, tc) for body in bodies)
    assert all("140 90" in body.decode("utf-8") for body in bodies)
    # The caller's own list is not changed in place.
    assert tc in messages[1]["content"]
    assert metrics.registry.get_sample_value("onvizit_inference_pii_redactions_total") == 8
