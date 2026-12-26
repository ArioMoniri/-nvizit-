"""Site retest 2026-12-22 (kit gd8e1c458d8), findings 4 and 5, over the pod (made-up patients and words).

- Finding 5 (latency: 36 extraction calls of up to 13.7 s in one visit): a typed "hayır" sent each answer to
  the model. Now a bare yes, no, "bilmiyorum" or number is read by the rules only, the same words are never
  sent twice, the replies the model reads are capped per visit (``extract_max_reply_reads``), and a story turn
  is read by the model at most twice (at the time, and once more late), then logged as read with nothing.
- Finding 4 (repeats): the red flag "Öksürürken ağzınızdan kan geldi mi?" answered "no" covers the chest-pain
  set's "Son günlerde …" variant (``item_covered``, rule ``code:same_concept``): not asked again. The
  free-text complaint question after the complaint was told is the rejected-facts loop
  (``test_site_late_facts.py``). The sibling and children questions in a cardiology visit are the signed
  general history block (pack revision 23, ``frontier.HISTORY_BLOCK``), asked last and outside the budget,
  never the planner's: checked here, nothing removed.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.frontier import HISTORY_BLOCK
from sqlalchemy import select

from tests.pod import PodInference, case, safe_value
from tests.test_site_late_facts import FlakyLane

pytestmark = pytest.mark.integration


async def _events(pod, sid: str, type_: str) -> list[dict[str, Any]]:
    from onvizit_api.models import Event

    async with pod.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == type_)
            .order_by(Event.seq)
        )
        return list(rows.scalars())


async def _typed_visit(
    pod,
    sid: str,
    state: dict[str, Any],
    words: dict[str, str] | None = None,
    answers: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Answer every question with typed words: "hayır" to yes/no, "yok" to free text (``words`` per item)."""
    words, answers = words or {}, answers or {}
    asked: list[str] = []
    for n in range(90):
        if state["screen"] != "question":
            break
        q = state["question"]
        asked.append(q["item_id"])
        body: dict[str, Any] = {
            "item_id": q["item_id"],
            "value": answers.get(q["item_id"], safe_value(q)),
            "mode": "typed",
            "client_ts": f"t{n}",
        }
        text = words.get(q["item_id"]) or {"yes_no": "hayır", "free_text": "yok"}.get(q["kind"])
        if text:
            body["text"] = text
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


async def test_a_typed_no_visit_calls_the_model_for_the_story_only(pod_factory) -> None:
    inference = PodInference()
    one = case(IdentityGenerator(seed=2231), "ortopedi", age=40, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "üç gündür sağ dizim ağrıyor")
    state, asked = await _typed_visit(pod, sid, state)
    assert len(asked) > 15 and state["screen"] == "confirm"
    assert inference.paths().count("/internal/extract") == 1, "the story turn only"


async def test_words_beyond_the_answer_are_read_once_and_capped_per_visit(pod_factory) -> None:
    inference = PodInference()
    one = case(IdentityGenerator(seed=2232), "ortopedi", age=44, sex="F")
    pod = pod_factory(one, inference=inference, extract_max_reply_reads=2)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "üç gündür sağ dizim ağrıyor")
    said = "hayır ama geceleri de uykumdan uyandırıyor"
    inference.extract_facts = []
    calls = inference.paths().count("/internal/extract")
    seen = 0
    for n in range(90):
        if state["screen"] != "question":
            break
        q = state["question"]
        text = said if q["kind"] == "yes_no" else None
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"w{n}"}
        if text:
            body["text"] = text if seen < 1 else f"{said} {seen}"  # the same words once, then new ones
            seen += 1
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    assert seen > 4
    # The reply events the model read carry its run; the cap holds (2), whatever the replies said.
    assert inference.paths().count("/internal/extract") - calls <= 2


async def test_the_same_reply_words_are_never_sent_twice(pod_factory) -> None:
    inference = PodInference()
    one = case(IdentityGenerator(seed=2233), "ortopedi", age=52, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "üç gündür sağ dizim ağrıyor")
    calls = inference.paths().count("/internal/extract")
    state, asked = await _typed_visit(
        pod,
        sid,
        state,
        words=dict.fromkeys(
            ["fall_risk", "recent_injury", "night_pain", "swelling"], "hayır, ama merdivende zorlanıyorum"
        ),
    )
    sent = inference.paths().count("/internal/extract") - calls
    wordy = [i for i in asked if i in {"fall_risk", "recent_injury", "night_pain", "swelling"}]
    assert len(wordy) >= 2, asked
    assert sent == 1, (sent, wordy)


async def test_a_story_turn_is_read_by_the_model_at_most_twice(pod_factory) -> None:
    from onvizit_api import booth_service

    inference = FlakyLane()
    inference.down = 99  # the lane never answers
    one = case(IdentityGenerator(seed=2234), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "iki haftadır merdivende göğsüm sıkışıyor")
    assert inference.paths().count("/internal/extract") == 1, (
        "the turn's reading; the late read waits its pause"
    )
    booth_service._LATE_FAILED.clear()
    state, _ = await _typed_visit(pod, sid, state, answers={"chest_pain_present": "yes"})
    assert inference.paths().count("/internal/extract") == 2, "one late read, then given up"
    late = [p for p in await _events(pod, sid, "facts_extracted") if p.get("origin") == "late"]
    assert [(p["facts"], p["skipped"]) for p in late] == [([], "lane_unavailable")], late


async def test_the_answered_coughing_blood_red_flag_is_not_asked_again_as_its_t2_variant(pod_factory) -> None:
    inference = PodInference()
    one = case(IdentityGenerator(seed=2235), "gogus_hastaliklari", age=55, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "iki haftadır öksürüyorum, öksürürken kan geliyor, göğsüm de ağrıyor")
    state, asked = await _typed_visit(
        pod, sid, state, answers={"chest_pain_present": "yes", "coughing_blood": "no"}
    )
    assert "coughing_blood" in asked, asked
    assert "chest_pain_present" in asked or "cp_pleuritic" in asked, asked  # the chest-pain set was open
    assert "cp_haemoptysis" not in asked, asked
    covered = [p for p in await _events(pod, sid, "item_covered") if p["item_id"] == "cp_haemoptysis"]
    assert [(p["by"], p["rule"]) for p in covered] == [(["coughing_blood"], "code:same_concept")], covered


async def test_a_denied_coughing_blood_asks_the_told_chest_pain_before_the_story_opens_again(
    pod_factory,
) -> None:
    """Site retest P0 (v1.0.0 gate): «Hayır» to the told coughing blood went straight back to the story
    screen, the told chest pain and its red flags unasked. Now they are asked first
    (``narrative.story_reopen``), the story opens again once, and the visit goes on to the end check without
    asking them twice."""
    inference = PodInference()
    one = case(IdentityGenerator(seed=2237), "gogus_hastaliklari", age=55, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "iki haftadır öksürüyorum, öksürürken kan geliyor, göğsüm de ağrıyor")
    answers = {"chest_pain_present": "yes", "coughing_blood": "no"}
    state, asked = await _typed_visit(pod, sid, state, answers=answers)
    assert state["screen"] == "narrative", (state["screen"], asked)
    assert "coughing_blood" in asked and "chest_pain_present" in asked, asked
    assert asked.index("coughing_blood") < asked.index("chest_pain_present"), asked
    assert {"breathless_at_rest", "cp_abrupt_tearing", "sudden_breathless_onset"} <= set(asked), asked
    reopened = await _events(pod, sid, "narrative_reopened")
    assert [p.get("item_id") for p in reopened] == ["coughing_blood"], reopened
    r = await pod.client.post(f"/api/v1/sessions/{sid}/narrative", json={"done": True, "source": "typed"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["screen"] == "question", state["screen"]
    state, rest = await _typed_visit(pod, sid, state, answers=answers)
    assert state["screen"] == "confirm", (state["screen"], rest)
    assert not {"coughing_blood", "chest_pain_present", "cp_haemoptysis"} & set(rest), rest
    assert len(await _events(pod, sid, "narrative_reopened")) == 1


async def test_the_history_block_in_cardiology_is_the_signed_block_asked_last(pod_factory) -> None:
    inference = PodInference()
    one = case(IdentityGenerator(seed=2236), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "iki haftadır merdivende göğsüm sıkışıyor")
    state, asked = await _typed_visit(pod, sid, state, answers={"chest_pain_present": "yes"})
    block = [i for i in asked if i in HISTORY_BLOCK]
    # Pack revision 32 (decisions 140, 141): smoking and alcohol are asked of every adult, in this block;
    # revision 31 (decision 134, D6) made the sibling and children counts optional (T2): asked only while
    # the question budget leaves room, and then here, last, too.
    assert {"smoking", "alcohol_use"} <= set(block), asked
    first = asked.index(block[0])
    assert set(asked[first:]) <= HISTORY_BLOCK, asked  # last, after every other question
    assert "chief_complaint" not in asked, asked  # the complaint the story told is never asked
    chosen = {p["item_id"]: p.get("chosen_by") for p in await _events(pod, sid, "question_presented")}
    assert all(chosen[i] not in ("plan", "planner", "rank_plan") for i in block), chosen
