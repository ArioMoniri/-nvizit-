"""Owner decisions 98 and 99 on the pod: a side question ("bu ciddi mi?") gets one line that guides the
patient to the doctor; the model may vary the signed line, guarded, within budget; a refused or missing
variation falls back to the signed line; never on a red-flag question; recorded in
``_onvizit.side_replies``; never an answer and never red."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.dialogue import LINES_TR

from tests.pod import PodInference, case, safe_value
from tests.test_followups import _settings

VARIATION = "Sorunuzu not ettim; doktorunuz bunu sizinle konuşacak."


@dataclass
class SideInference(PodInference):
    replies: list[str | None] = field(default_factory=lambda: [VARIATION])
    side_requests: list[dict[str, Any]] = field(default_factory=list)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/side-reply":
            body = json.loads(request.content)
            self.side_requests.append(body)
            text = self.replies[min(len(self.side_requests), len(self.replies)) - 1]
            return httpx.Response(
                200,
                json={
                    "reply": text,
                    "validator": "side-reply-guard.v1",
                    "rejected": [],
                    "run_id": body["run_id"],
                },
            )
        return await super().handle(request)


async def _ask(pod: Any, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _red_flag(pod: Any, item_id: str) -> bool:
    return bool(pod.services.registry.pack("dahiliye").items[item_id].red_flag)


async def test_the_model_varies_the_line_and_falls_back_to_the_signed_one(pod_factory) -> None:
    one = case(IdentityGenerator(seed=71), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[VARIATION, "Ciddi değil, doktorunuz anlatacak."]))
    await _settings(pod, **{"dialogue.side_reply.max_per_session": 2})
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert state["question"]["item_id"] == "allergies" and not _red_flag(pod, "allergies")

    first = await _ask(pod, sid, "allergies", "bu ciddi mi")
    assert first["intent"] == "side_question" and first["candidates"] == []
    assert first["side"] == {
        "topic": "doctor",
        "phrase_id": "side_reply_1",
        "text": VARIATION,
        "source": "model",
        "speaker": "vela",  # owner decisions 103, 104: never Vida
    }
    sent = pod.inference.side_requests[0]
    assert sent["topic"] == "doctor" and sent["said"] == "bu ciddi mi"
    assert sent["lines"] == [LINES_TR["side_reply_1"], LINES_TR["side_reply_2"], LINES_TR["side_reply_3"]]

    # The model tries to answer: refused by the api's guard, the signed line is said.
    second = await _ask(pod, sid, "allergies", "ilacımı içebilir miyim")
    assert second["side"]["source"] == "signed" and second["side"]["text"] is None
    assert second["side"]["topic"] == "medicine"

    # Over the cap of model replies: no model call, the signed line.
    third = await _ask(pod, sid, "allergies", "doktor ne zaman bakacak")
    assert len(pod.inference.side_requests) == 2
    assert third["side"] == {
        "topic": "wait",
        "phrase_id": "side_reply_wait",
        "text": None,
        "source": "signed",
        "speaker": "vela",
    }

    events = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'side_reply_given' ORDER BY seq", sid
    )
    payloads = [json.loads(e["payload"]) if isinstance(e["payload"], str) else e["payload"] for e in events]
    assert [p["source"] for p in payloads] == ["model", "signed", "signed"]
    assert all(VARIATION not in str(p) and "ciddi" not in str(p) for p in payloads)  # vault refs only

    # The interview goes on: the same question is still the one on screen, nothing was answered.
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    assert r.json()["question"]["item_id"] == "allergies"
    final = await pod.drive(sid, r.json())
    assert final["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    content = (
        row["content_json"] if isinstance(row["content_json"], dict) else json.loads(row["content_json"])
    )
    records = content["_onvizit"]["side_replies"]
    assert [(r["topic"], r["source"]) for r in records] == [
        ("doctor", "model"),
        ("medicine", "signed"),
        ("wait", "signed"),
    ]
    assert records[0]["reply"] == VARIATION and records[0]["question"] == "bu ciddi mi"
    assert records[1]["reply"] == LINES_TR[payloads[1]["phrase_id"]]
    assert row["red"] is False


async def test_never_on_a_red_flag_question_and_off_means_signed(pod_factory) -> None:
    one = case(IdentityGenerator(seed=72), "dahiliye", age=45, sex="F")
    two = case(IdentityGenerator(seed=73), "dahiliye", age=50, sex="M")
    pod = pod_factory(one, two, inference=SideInference())
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Birkaç gündür halsizim.")
    for n in range(40):
        if state["screen"] == "question" and _red_flag(pod, state["question"]["item_id"]):
            break
        assert state["screen"] == "question", state["screen"]
        state = await pod.answer(sid, state["question"]["item_id"], safe_value(state["question"]), n)
    item = state["question"]["item_id"]
    assert _red_flag(pod, item)
    out = await _ask(pod, sid, item, "bu ciddi mi")
    assert out["intent"] == "side_question" and out["side"]["source"] == "signed"
    assert pod.inference.side_requests == []

    await _settings(pod, **{"dialogue.side_reply.enabled": False})
    sid2, state2 = await pod.begin(two.person.tc)
    await pod.drive(sid2, await pod.narrate(sid2, "Birkaç gündür halsizim."), until="allergies")
    out = await _ask(pod, sid2, "allergies", "bu ciddi mi")
    assert out["side"]["source"] == "signed" and pod.inference.side_requests == []


async def test_a_clarification_request_is_asked_again_never_sent_to_the_doctor(pod_factory) -> None:
    """Owner test 3f.2e: «ne soruyorsun?» at the allergies question was answered as a note for the doctor.
    Topic ``clarify``: the same question again in plain words (``not_understood``), no side line, no model
    call, no ``side_reply_given`` event and nothing in ``_onvizit.side_replies``."""
    one = case(IdentityGenerator(seed=72), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference())
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert state["question"]["item_id"] == "allergies"
    for said in ("ne soruyorsun?", "ne soruyorsun", "anlamadım", "hangi?", "what are you asking?"):
        r = await _ask(pod, sid, "allergies", said)
        assert r["intent"] == "not_understood", (said, r)
        assert r["side"] is None and r["candidates"] == [], (said, r)
    assert pod.inference.side_requests == []
    events = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'side_reply_given' ORDER BY seq", sid
    )
    assert events == []
    # A real side question is still a side line.
    side = await _ask(pod, sid, "allergies", "bu ciddi mi")
    assert side["intent"] == "side_question" and side["side"]["topic"] == "doctor"
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    assert r.json()["question"]["item_id"] == "allergies"
