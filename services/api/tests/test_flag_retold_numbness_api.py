"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed), C-MED ruling R1 on the lexicon proposal:
noroloji, flow 2 (the pod) through the API. The one-sided weakness and the speech flag are both answered
«Hayır» (T0), then the reply «Hayır. kolum uyuştu, konuşamıyorum» to the allergy question tells both: the
proposed numbness row reads «kolum uyuştu», the signed row «konuşamıyorum». Each is asked again once with its
own signed told text; «Evet» to either latches the row red; both keep their words for staff (retold entries
and their owner-approved lines). Without the proposed row (51fdefec0^) only the speech flag is told."""

from __future__ import annotations

import json
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests import test_confirm_redflag as redflag
from tests.pod import PodInference, case
from tests.test_flag_retold_pod_lines import expected, in_dikkat

pytestmark = pytest.mark.integration

WEAK = "sudden_one_side_weakness"
SPEECH = "sudden_speech_difficulty"
WORDS = "Hayır. kolum uyuştu, konuşamıyorum"
LABEL = {"yes": "Evet", "no": "Hayır"}
make_app = redflag.make_app  # the real engine and content/packs (flow 1)


async def _visit(pod_factory: Any, seed: int, again: dict[str, str]) -> tuple[Any, list[dict[str, Any]], Any]:
    one = case(IdentityGenerator(seed=seed), "noroloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Başım dönüyor.")
    state = await pod.drive(sid, state, until="allergies")
    assert {WEAK, SPEECH} <= set(pod.asked), pod.asked  # both T0 flags answered «Hayır» before the words
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": "allergies", "value": "no", "text": WORDS, "mode": "typed", "client_ts": "w1"},
    )
    assert r.status_code == 200, r.text
    state = r.json()
    reasked = []
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] in (WEAK, SPEECH):
        q = state["question"]
        reasked.append(q)
        n += 1
        state = await pod.answer(sid, q["item_id"], again[q["item_id"]], 900 + n)
    state = await pod.drive(sid, state)
    assert state["screen"] == "story", state["screen"]
    return pod, reasked, await pod.row(one.person.tc)


def _entries(row: Any) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    found = json.loads(row["content_json"])["_onvizit"]
    entries = {e["item_id"]: e for e in found["retold"]}
    lines = {
        x["item_ids"][0]: x["text_tr"]
        for x in found.get("staff_lines") or []
        if str(x.get("rule_id")).startswith("retold_")
    }
    return entries, lines


@pytest.mark.parametrize(
    ("seed", "again"),
    [
        (27290, {WEAK: "no", SPEECH: "no"}),
        (27291, {WEAK: "yes", SPEECH: "no"}),
        (27292, {WEAK: "no", SPEECH: "yes"}),
    ],
    ids=["both_no", "weakness_yes", "speech_yes"],
)
async def test_a_reply_telling_two_denied_flags_re_asks_each_once(
    pod_factory, seed: int, again: dict[str, str]
) -> None:
    pod, reasked, row = await _visit(pod_factory, seed, again)
    pack = pod.services.registry.pack("noroloji")
    asked = [q["item_id"] for q in reasked]
    assert sorted(asked) == sorted({WEAK, SPEECH}), asked  # each asked again, once
    for q in reasked:
        # Each with its own signed told text, word for word.
        assert q["told"]["value"] == "yes", q
        assert q["confirm_tr"] == pack.clips[f"item:{q['item_id']}:told"].text_tr, q
    assert pod.asked.count(WEAK) == 1 and pod.asked.count(SPEECH) == 1, pod.asked  # never a third time
    assert row["red"] is ("yes" in again.values())
    entries, lines = _entries(row)
    assert set(entries) == {WEAK, SPEECH}, entries
    assert "kolum uyuştu" in entries[WEAK]["words"] and "konuşamıyorum" in entries[SPEECH]["words"]
    for item_id, entry in entries.items():
        assert (entry["status"], entry["denied"], entry["answer"]) == (
            "answered",
            "Hayır",
            LABEL[again[item_id]],
        ), entry
        assert lines[item_id] == expected(entry["words"], "answered", None, LABEL[again[item_id]])
        assert in_dikkat(row, lines[item_id])


async def test_the_engine_does_not_take_case_with_two_told_flags(
    make_app, staff_headers, inference, monkeypatch
):
    """Flow 1, the verifier's case of test_flag_retold_api with the two-flag reply: the booth's and the
    engine's check disagree (``retold_candidate`` forced true); the same words to the weakness flag's re-ask
    give 3 retold facts in all (two from the first reply, the speech flag again; the item the reply answers
    is never read), the turn succeeds, nothing is rejected, and each flag keeps one retold entry."""
    from onvizit_api import booth_service
    from tests.conftest import client_for
    from tests.test_answer_integrity import reply
    from tests.test_flag_retold_api import engine_state, noroloji_at_allergies, retold_facts
    from tests.test_medicine_capture import events

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await noroloji_at_allergies(client, staff_headers, inference)
        state = await reply(client, sid, "allergies", "no", WORDS, "w1")
        state = await reply(client, sid, SPEECH, "no", "hayır", "w2")
        q = state["question"]
        assert q["item_id"] == WEAK and q["told"]["value"] == "yes", q
        monkeypatch.setattr(booth_service, "retold_candidate", lambda *a, **k: True)
        state = await reply(client, sid, WEAK, "no", WORDS, "w3")  # 200, or reply() fails
        evs = await events(app, sid)
        assert sorted(f["item_id"] for f in retold_facts(evs)) == sorted([SPEECH, SPEECH, WEAK])
        now = await engine_state(app, sid)
        late = [e.seq for e in evs if e.type == "facts_extracted" and e.payload.get("origin") == "reply"][-1]
        assert not [r for r in now.rejected_events if r["seq"] == late]
        assert sorted(e["item_id"] for e in now.retold_flags) == sorted([SPEECH, WEAK])
        assert [e["status"] for e in now.retold_flags] == ["answered", "answered"]
