"""Simulation round 25 over the API (pod flow, rules only): D4. An answer said together with a side question
or a "why" is recorded as a checked reading **and** the side line or the reason is given; the answer is
never dropped. A side question alone stays no answer."""

from __future__ import annotations

from typing import Any

from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case
from tests.test_side_replies import SideInference


async def _ask(pod: Any, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def _at(pod_factory, until: str) -> tuple[Any, str]:
    one = case(IdentityGenerator(seed=125), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until=until)
    assert state["question"]["item_id"] == until
    return pod, sid


async def test_d4_an_answer_with_a_side_question_keeps_the_answer_and_the_side_line(pod_factory) -> None:
    pod, sid = await _at(pod_factory, "allergies")
    got = await _ask(pod, sid, "allergies", "yok, bu ciddi mi yoksa?")
    assert got["intent"] == "side_question"
    assert got["side"] is not None and got["side"]["speaker"] == "vela"
    assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("no", "needs_check")]


async def test_d4_a_side_question_alone_is_still_no_answer(pod_factory) -> None:
    pod, sid = await _at(pod_factory, "allergies")
    got = await _ask(pod, sid, "allergies", "bu ciddi mi?")
    assert got["intent"] == "side_question" and got["candidates"] == []


async def test_d4_an_answer_with_why_keeps_the_answer(pod_factory) -> None:
    pod, sid = await _at(pod_factory, "current_medicines")
    got = await _ask(pod, sid, "current_medicines", "icmem, neden soruyorsunuz ki")
    assert got["intent"] == "why_asked"
    assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("no", "needs_check")]
