"""Sign-off revision 10 (content/packs/SIGNOFF.md, 2026-12-12; round-8 review F1, F7, F18, F19 at the API).
F19 the staff prompt of a fired sudden-neuro RED (`red_note`), F1 the YELLOW staff note of exertional
breathlessness, F7 the told-confirm question (`question.confirm_tr`, `told.value`, `told.fact_id`), F18 the
bleeding screen after the department's own red flags unless the story told bleeding. None of the staff text
is shown or spoken to the patient and none changes triage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_staff_handoff import answer, at_narrative, make_app  # noqa: F401

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
ONSET_PROMPT = "Belirtilerin başlama saati / son normal görülme: hastaya sorun"
# Pack revision 16 (sign-off item 7): "acil" dropped from the note (the rule is YELLOW).
EXERTIONAL = "Efor dispnesi, istirahatle geçiyor: kardiyoloji değerlendirmesi önerilir"


@pytest.fixture(scope="module")
def repo():
    from onvizit_protocols import PackRegistry

    return PackRegistry.load(ROOT / "content" / "packs")


async def say(client, sid: str, text: str) -> dict[str, Any]:
    body = {"source": "typed", "text": text, "done": True}
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json=body)
    assert r.status_code == 200, r.text
    state = r.json()
    if state["screen"] == "confirm":  # the batched check of what the story told: nothing decided here
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": []})
        state = r.json()
    return state


def _notes(repo, dept: str, fired=(), level=None) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), {}, fired, level, None)


@pytest.mark.parametrize(
    ("dept", "rule"),
    [
        ("noroloji", "r_sudden_weakness"),
        ("noroloji", "r_speech_difficulty"),
        ("beyin_cerrahisi", "r_sudden_one_side_weakness"),
    ],
)
def test_f19_red_note_on_a_fired_sudden_neuro_red(repo, dept: str, rule: str) -> None:
    assert _notes(repo, dept, [rule], "RED") == [{"code": "red_note", "text_tr": ONSET_PROMPT}]


def test_f19_no_red_note_without_red_or_for_another_rule(repo) -> None:
    assert _notes(repo, "noroloji", ["r_sudden_weakness"], "YELLOW") == []
    assert _notes(repo, "noroloji", [], "RED") == []
    assert _notes(repo, "kardiyoloji", ["r_cp_breathless"], "RED") == []


def test_f1_exertional_breathlessness_yellow_note(repo) -> None:
    got = _notes(repo, "kardiyoloji", ["y_cp_exertional_breathless"], "YELLOW")
    assert got == [{"code": "yellow_note", "text_tr": EXERTIONAL}]


def test_red_note_is_a_schema_prompt_code() -> None:
    from onvizit_api.schemas import StaffPrompt

    assert StaffPrompt(code="red_note", text_tr=ONSET_PROMPT).code == "red_note"


def test_f7_render_told_keeps_value_and_fact() -> None:
    from onvizit_api.booth_service import render_told

    raw = {
        "label_tr": "Göğüs ağrısı",
        "value_tr": "Evet",
        "origin": "narrative",
        "value": "yes",
        "fact_id": "f1",
    }
    assert render_told(raw) == raw
    old = {"label_tr": "Göğüs ağrısı", "value_tr": "Evet"}
    assert render_told(old) == {**old, "origin": "narrative"}
    assert render_told({"label_tr": "", "value_tr": "Evet"}) is None


async def test_f19_neuro_red_handoff_carries_the_onset_prompt(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await say(client, sid, "başım ağrıyor")
        state = await answer(client, sid, state["question"]["item_id"], "no", "r0")
        while state["screen"] == "question" and state["question"]["item_id"] != "sudden_one_side_weakness":
            q = state["question"]
            value: Any = "no" if q["kind"] == "yes_no" else "unknown"
            state = await answer(client, sid, q["item_id"], value, f"r{q['item_id']}")
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        state = await answer(client, sid, "sudden_one_side_weakness", "yes", "rw")
        assert state["screen"] == "red_core"
        prompts = state["red"]["staff_handoff"]["prompts"]
        assert {"code": "red_note", "text_tr": ONSET_PROMPT} in prompts
        assert ONSET_PROMPT not in state["red"]["text_tr"]


async def test_f7_told_red_flag_is_asked_as_the_signed_check(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await say(client, sid, "bu sabah birden sağ kolum ve bacağım güçsüzleşti")
        q = state["question"]
        assert q["item_id"] == "sudden_one_side_weakness"
        told = q["told"]
        assert told["value"] == "yes" and told["fact_id"]
        # Pack revision 33 (decision 152, signed in decision 160): the item's own confirmation of the told
        # "yes".
        assert q["confirm_tr"] == (
            "Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma olduğunu "
            "söylediniz. Doğru anladım mı?"
        )
        # "Evet" answers with the told value: RED, with the onset prompt for staff.
        state = await answer(client, sid, q["item_id"], told["value"], "c1")
        assert state["screen"] == "red_core"


async def test_f18_bleeding_told_in_the_story_is_asked_first(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        inference.extract_facts = []
        state = await say(client, sid, "karnım ağrıyor, dün kesilen parmağımda kanama durmuyor")
        assert state["question"]["item_id"] == "severe_bleeding"
        assert state["question"]["told"]["value"] == "yes"


async def test_f18_no_bleeding_cue_asks_own_red_flags_first(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        inference.extract_facts = []
        state = await say(client, sid, "karnım ağrıyor")
        assert state["question"]["item_id"] != "severe_bleeding"
        asked = []
        while state["screen"] == "question" and "severe_bleeding" not in asked and len(asked) < 60:
            q = state["question"]
            asked.append(q["item_id"])
            value: Any = "no" if q["kind"] == "yes_no" else "unknown"
            state = await answer(client, sid, q["item_id"], value, f"b{len(asked)}")
        # Pack revision 15 (item 4): with no bleeding, injury or blood-thinner context it is not asked.
        assert "severe_bleeding" not in asked
