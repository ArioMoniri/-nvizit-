"""Owner decision 106 on the pod: before the story read-back the booth asks the closing question; the
answers and the side questions asked during the interview open the pre-visit record and its page as
"Hastanın doktora soruları". Never a clinical answer, never red; "yok" asks nothing."""

from __future__ import annotations

import json
from typing import Any

from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case
from tests.test_side_replies import SideInference, _ask

CLOSING = "Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım."


async def _to_closing(pod: Any, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    state = await pod.drive(sid, state, until="dq-1")
    assert state["screen"] == "question" and state["question"]["item_id"] == "dq-1", state["screen"]
    q = state["question"]
    assert q["text_tr"] == CLOSING and q["kind"] == "free_text" and q["allow_skip"] is True
    # Viva asks it with its clip (as any signed question); without one Vela does; never Vida.
    # The speaker comes from the single rule (voice_identity), as for any question.
    assert q["speaker"] in ("viva", "vela")
    if q["speaker"] == "viva":
        assert q["clip_url"] and state["utterance"] is None
    else:
        assert state["utterance"]["speaker"] == "vela" and state["utterance"]["source"] == "side"
    return state


async def _reply(pod: Any, sid: str, words: str | None, skipped: bool = False) -> dict[str, Any]:
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": "dq-1",
            "value": words,
            "text": words,
            "mode": "typed",
            "client_ts": "dq",
            "skipped": skipped,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _content(pod: Any, tc: str) -> dict[str, Any]:
    await pod.settle()
    row = await pod.row(tc)
    content = (
        row["content_json"] if isinstance(row["content_json"], dict) else json.loads(row["content_json"])
    )
    return {"content": content, "html": row["html"], "red": row["red"]}


async def test_the_questions_open_the_record_and_the_page(pod_factory) -> None:
    one = case(IdentityGenerator(seed=81), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid, "Birkaç gündür halsizim."), until="allergies")
    assert (await _ask(pod, sid, "allergies", "bu ciddi mi"))["intent"] == "side_question"
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    await _to_closing(pod, sid, r.json())
    after = await _reply(pod, sid, "Ameliyat gerekir mi? İlacımı bırakmalı mıyım?")
    assert after["screen"] == "story"
    got = await _content(pod, one.person.tc)
    block = got["content"]["_onvizit"]
    # First in the block as written (previsit.content); the database's jsonb keeps no key order.
    assert [(q["source"], q["text"]) for q in block["patient_questions"]] == [
        ("side", "bu ciddi mi"),
        ("closing", "Ameliyat gerekir mi? İlacımı bırakmalı mıyım?"),
    ]
    html = got["html"]
    assert "Hastanın doktora soruları" in html
    # On the hover card (owner decision 115): after the important items, the last block before the footer.
    block = html.index('data-block="patient_questions"')
    assert html.index("<main>") < block < html.index("</main>") < html.index("<footer>")
    assert 'data-block="important"' not in html or html.index('data-block="important"') < block
    assert '<li data-source="closing" dir="auto">Ameliyat gerekir mi? İlacımı bırakmalı mıyım?</li>' in html
    assert got["red"] is False
    # Never an answer: no answer_recorded for it, the words only in the vault.
    events = await pod.fetch("SELECT type, payload FROM events WHERE session_id = $1", sid)
    assert not any("Ameliyat" in str(e["payload"]) for e in events)
    assert sum(e["type"] == "closing_question_answered" for e in events) == 1


async def test_yok_asks_nothing_and_the_section_is_left_out(pod_factory) -> None:
    one = case(IdentityGenerator(seed=82), "dahiliye", age=45, sex="F")
    two = case(IdentityGenerator(seed=83), "dahiliye", age=50, sex="M")
    pod = pod_factory(one, two, inference=SideInference(replies=[None]))
    for who, (words, skipped) in ((one, ("yok, teşekkürler", False)), (two, (None, True))):
        sid, state = await pod.begin(who.person.tc)
        await _to_closing(pod, sid, await pod.narrate(sid, "Birkaç gündür halsizim."))
        assert (await _reply(pod, sid, words, skipped))["screen"] == "story"
        got = await _content(pod, who.person.tc)
        assert "patient_questions" not in got["content"]["_onvizit"]
        assert 'data-block="patient_questions"' not in got["html"]


async def test_never_in_a_red_session(pod_factory) -> None:
    one = case(IdentityGenerator(seed=84), "dahiliye", age=61, sex="M")
    pod = pod_factory(one, inference=SideInference(replies=[None]))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(
        sid, await pod.narrate(sid, "Birkaç gündür halsizim."), {"blood_vomit_stool": "yes"}
    )
    assert (await pod.row(one.person.tc))["red"] is True
    assert state["screen"] == "story" and "dq-1" not in pod.asked
