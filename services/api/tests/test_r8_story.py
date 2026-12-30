# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Sim review round 8 (2026-12-12) over the API with the real engine and content/packs.

The GPU warmed all round, so every story ran rules-only. The rules now read more of it: exertional
chest pain eased by rest (F1), the headache details (F8), the complaint's own onset (F9), what a reply
volunteers for other items and the worst severity said with the severity (F10), items another told
item already states (F7/F13) and the complaint without the history pasted in (F14). Every fill is a
pending told fact the patient checks at the end (P2), written into the log (P15); nothing reaches
triage before the check. The quotes are the round-8 phrasing, anonymised.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_decision_gate import events, gate_app  # noqa: F401 (fixture)

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration

P1 = "merdiven çıkarken boğrum sıkışıyı, durunca geciyi birkac dakkada. simdi agri yok"
P1_HISTORY = "40 yıldur sigara içerum, tansiyonum var"
P2_TURNS = [
    "başım ağrıyor 2 yıldır, hep bir tarafta",
    "ağrıdan önce gözümde şimşekler çakıyor 20 dk kadar",
    "midem bulanıyor, ışığa bakamıyorum. haftada 2 oluyor",
    "annemde de migren var. her gün ağrı kesici içiyorum. bu tümör mü??",
]
P5 = "oğlumun 3 gündür ateşi var, 39a kadar çıktı, kulağını çekiştiriyor dün akşamdan beri"


async def at_narrative(client, staff_headers, dept: str) -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200 and r.json()["screen"] == "narrative", r.text
    return sid


async def say(client, sid: str, text: str, done: bool = False) -> dict[str, Any]:
    body = {"source": "typed", "text": text, "done": done}
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def pending(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["item_id"]: f for f in state.get("pending_confirmations") or []}


def default(q: dict[str, Any]) -> Any:
    if q["kind"] == "yes_no":
        return "no"
    if q["kind"] == "single_choice":
        return q["options"][0]["code"]
    if q["kind"] == "multi_choice":
        return [q["options"][-1]["code"]]
    if q["kind"] in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Ek bilgim yok."


async def answer_until(
    client, sid: str, state: dict[str, Any], target: str, value: Any, text: str, asked: list[str]
) -> dict[str, Any]:
    """Answer the questions with plain defaults until ``target`` is asked, then answer it with
    ``value`` and the patient's own words ``text``."""
    for n in range(80):
        if state["screen"] != "question":
            raise AssertionError(f"{target} was never asked: {asked}")
        q = state["question"]
        asked.append(q["item_id"])
        body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "client_ts": f"r8-{target}-{n}"}
        if q["item_id"] == target:
            body |= {"value": value, "text": text}
        else:
            body["value"] = default(q)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
        if q["item_id"] == target:
            return state
    raise AssertionError("the questions never ended")


@pytest.fixture
def rules_only(inference):
    inference.extract_facts = []  # the model read nothing (the GPU warming, the lane down)
    return inference


async def test_f1_p1_exertion_and_rest_relief_are_told_never_triaged(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "kardiyoloji")
        await say(client, sid, P1)
        state = await say(client, sid, P1_HISTORY, done=True)
    told = pending(state)
    assert told["cp_trigger"]["value"] == "exertion" and told["cp_relief_rest"]["value"] == "yes"
    assert told["cp_trigger"]["confidence"] == "needs_check"
    # P2: told, never answered, so no rule read it (no triage rule reads cp_trigger since pack revision 44
    # retired y_chest_pain_exertion; its triggers and protected rule read confirmed answers only).
    assert "cp_trigger" not in (state.get("answers") or {})
    assert state["question"]["item_id"] not in {"cp_trigger", "cp_relief_rest"}
    # F14: the complaint is the chest pain, not the smoking and blood pressure of the next turn.
    complaint = told["chief_complaint"]["value_tr"]
    assert "merdiven" in complaint and "sigara" not in complaint


async def test_f8_f14_p2_headache_story_rules_only(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        for turn in P2_TURNS[:-1]:
            await say(client, sid, turn)
        state = await say(client, sid, P2_TURNS[-1], done=True)
        extracted = [p for _, p in await events(app, sid, "facts_extracted")]
    told = {k: v["value"] for k, v in pending(state).items()}
    assert told["headache_present"] == "yes" and told["headache_side"] == "yes"
    assert told["aura_present"] == "yes" and told["aura_minutes"] == 20
    assert told["headache_features"] == ["nausea", "light"]
    assert told["headache_frequency"] == "weekly"
    assert told["family_history"] == ["other"]
    assert told["analgesic_days_month"] == 30
    # F7: a headache is a pain now (implied, pending), never asked again.
    assert told["pain_present"] == "yes"
    assert pending(state)["pain_present"]["origin"] == "implied"
    # F14: the complaint is the headache; the fear is not in it.
    complaint = told["chief_complaint"]
    assert "başım ağrıyor" in complaint.casefold() or "başım ağrıyor" in complaint
    assert "tümör" not in complaint and "migren" not in complaint
    # No PHI in the log: free text is vaulted.
    assert "migren" not in str(extracted).casefold()
    # A required T0 told in the story is still put as a check of what was told (P6/P9); the details
    # read by the rules are not asked.
    assert state["question"]["item_id"] not in set(told) - {"headache_present"}


async def test_f9_p5_onset_is_the_fever_s_three_days(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "pediatri")
        state = await say(client, sid, P5, done=True)
    onset = pending(state)["onset"]
    assert onset["value"] == "few_days"
    assert {"item_id": "onset_amount", "value": 3} in onset["related"]
    assert "3 gün" in onset["value_tr"]
    told = {k: v["value"] for k, v in pending(state).items()}
    assert told["child_fever"] == "yes" and told["child_fever_max"] == 39


async def test_f10_reply_volunteers_family_history(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, "çok susuyorum, sürekli tuvalete gidiyorum", done=True)
        asked: list[str] = []
        # Any yes/no question: the patient says no for themselves and tells their father's diabetes.
        while state["question"]["kind"] != "yes_no":
            state = await answer_until(
                client, sid, state, state["question"]["item_id"], default(state["question"]), "x", asked
            )
        target = state["question"]["item_id"]
        state = await answer_until(client, sid, state, target, "no", "ben yok. ama baba şeker hasta", asked)
        extracted = [p for _, p in await events(app, sid, "facts_extracted") if p.get("origin") == "reply"]
    told = pending(state)
    assert told["family_history"]["value"] == ["diabetes"]
    assert told["family_history"]["origin"] == "reply"
    assert "family_history" not in (state.get("answers") or {})  # P2
    assert extracted and extracted[-1]["facts"][0]["filled_by"] == "reply_text"


async def test_f10_severity_reply_records_the_worst_moment(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        state = await say(client, sid, "başım ağrıyor", done=True)
        asked: list[str] = []
        state = await answer_until(client, sid, state, "severity", 3, "su an 3 ama agri tutunca 8 9", asked)
        [(_, recorded)] = [
            (s, p) for s, p in await events(app, sid, "answer_recorded") if p["item_id"] == "severity"
        ]
    assert recorded["value"] == 3
    assert recorded["related"] == [{"item_id": "severity_peak", "value": 9}]


async def test_f13_no_long_term_illness_implies_no_diabetes_and_hypertension(
    gate_app, staff_headers, rules_only
):
    app = gate_app(ai_max_wait_s=0)
    rules_only.rank_item = "chronic_illness"  # the live ranker asks the long-term illness early
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "psikiyatri")
        state = await say(client, sid, "uyuyamıyorum", done=True)
        asked: list[str] = []
        state = await answer_until(client, sid, state, "chronic_illness", "no", "yok", asked)
        told = pending(state)
        assert told["diabetes"]["value"] == "no" and told["diabetes"]["origin"] == "implied"
        assert told["hypertension"]["value"] == "no"
        # Never asked once implied; the check at the end decides (P2).
        while state["screen"] == "question":
            q = state["question"]
            asked.append(q["item_id"])
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": q["item_id"],
                    "value": default(q),
                    "mode": "typed",
                    "client_ts": f"e{len(asked)}",
                },
            )
            state = r.json()
    assert "diabetes" not in asked[asked.index("chronic_illness") :]
    assert "hypertension" not in asked[asked.index("chronic_illness") :]
    assert "diabetes" not in (state.get("answers") or {})


async def test_f13_told_hypertension_fills_the_illness_list(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, "belim ağrıyor. tansiyonum var", done=True)
        extracted = [p for _, p in await events(app, sid, "facts_extracted") if p.get("origin") == "implied"]
    told = {k: v["value"] for k, v in pending(state).items()}
    assert told["hypertension"] == "yes"
    assert told["chronic_illness"] == "yes"
    assert told["chronic_illness_list"] == "Yüksek tansiyon"
    assert told["pain_location"] == "back"  # F7: "bel" told, the back-pain module still opens
    # The list's text is vaulted like any free text.
    lists = [f for p in extracted for f in p["facts"] if f["item_id"] == "chronic_illness_list"]
    assert lists and lists[0]["value"].startswith("txt_")
