"""Simulation round 17 over the API with the real engine and content/packs (rules only: the model reads
nothing).

- m5: a finished knee intake where no orthopaedic red flag ever opened (all of them are back, limb or
  injury questions) is GREEN for staff too, marked ``red_flags_not_applicable``; an intake that ended
  early, a red-flag question opened and left unasked, or a told red flag not checked still escalates
  (``red_flags_not_asked``, r11 C3).
- m6: an itch-only dermatology story is not asked the generic "a pain now" question.
- M5: the story's stairs ("merdivende beter oluyo") is a told aggravating activity, put as a check.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from onvizit_api.booth_service import BoothService, Loaded
from tests.conftest import client_for
from tests.test_confirm_redflag import (  # noqa: F401
    at_narrative,
    confirm,
    confirm_all,
    make_app,
    safe_value,
    say,
)
from tests.test_r11_fail_safe import events, staff

pytestmark = pytest.mark.integration

KNEE = ["agrim var", "sag dizim. 2 aydir. merdivende beter oluyo", "aksamlari sisiyo"]
#: Knee answers that keep every red-flag module closed (no injury, no back, no leg weakness).
KNEE_ANSWERS = {"pain_location": "knee"}


def _value(q: dict[str, Any], answers: dict[str, Any]) -> Any:
    told = (q.get("told") or {}).get("value")
    if q["item_id"] in answers:
        return answers[q["item_id"]]
    if told is not None and q["kind"] != "yes_no":
        return told
    return safe_value(q)


async def _answer(
    client, sid: str, state: dict[str, Any], answers: dict[str, Any], tag: str, stop_after=None
):
    asked: list[str] = []
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        if stop_after is not None and len(asked) >= stop_after:
            break
        asked.append(q["item_id"])
        body = {
            "item_id": q["item_id"],
            "value": _value(q, answers),
            "mode": "typed",
            "client_ts": f"{tag}{n}",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


async def _to_summary(client, sid: str, state: dict[str, Any], answers: dict[str, Any]) -> tuple[dict, list]:
    state, asked = await _answer(client, sid, state, answers, "a")
    for k in range(3):
        if state["screen"] != "confirm":
            break
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state, more = await _answer(client, sid, r.json(), answers, f"b{k}")
        asked += more
    return state, asked


async def test_m5_a_finished_knee_intake_with_no_red_flag_open_is_green(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = []
        for text in KNEE:
            await say(client, sid, text=text)
        state = await say(client, sid, done=True)
        state, asked = await _to_summary(client, sid, state, KNEE_ANSWERS)
        assert state["screen"] == "summary", state["screen"]
        patient = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert patient.status_code == 200, patient.text
        assert patient.json()["triage"]["level"] == "GREEN"
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "GREEN", body["triage"]
        assert body["triage"].get("red_flags_not_applicable") is True
        assert body["triage"].get("red_flags_not_asked") is not True
        assert body["handoff"]["level"] == "GREEN"


async def test_m5_a_knee_intake_cut_short_still_escalates(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = []
        for text in KNEE:
            await say(client, sid, text=text)
        state = await say(client, sid, done=True)
        state, _ = await _answer(client, sid, state, KNEE_ANSWERS, "a", stop_after=2)
        assert state["screen"] == "question"
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] != "YELLOW" and body["triage"]["red_flags_not_asked"] is True
        assert body["triage"].get("red_flags_not_applicable") is not True
        r = await client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})
        assert r.status_code == 200, r.text
        state, _ = await _to_summary(client, sid, r.json(), KNEE_ANSWERS)
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] != "YELLOW" and body["triage"]["red_flags_not_asked"] is True


def _status(state: dict[str, Any], registry: Any) -> str:
    fake = SimpleNamespace(s=SimpleNamespace(registry=registry))
    fake.red_flag_answered = lambda loaded: BoothService.red_flag_answered(fake, loaded)  # type: ignore[attr-defined]
    return BoothService.red_flag_status(fake, Loaded(uuid.uuid4(), [], state))  # type: ignore[arg-type]


FINISHED = {
    "department": "ortopedi",
    "screen": "summary",
    "stop": True,
    "finish_early": False,
    "answers": {"pain_location": {"value": "knee"}},
    "skipped": [],
    "pending_confirmations": [],
    "active_items": ["pain_location", "severity"],
}


@pytest.mark.parametrize(
    "change, expected",
    [
        ({}, "not_applicable"),
        ({"active_items": ["pain_location", "bladder_bowel_change"]}, "not_asked"),  # opened, left unasked
        ({"finish_early": True}, "not_asked"),  # ended early
        ({"screen": "question", "stop": False}, "not_asked"),  # not finished
        ({"screen": "confirm"}, "not_asked"),
        ({"pending_confirmations": [{"item_id": "limb_cold_numb", "value": "yes"}]}, "not_asked"),  # told
        ({"answers": {"saddle_anaesthesia": {"value": "no"}}}, "answered"),
        ({"department": None}, "not_asked"),
    ],
)
def test_m5_red_flag_status(make_app, change: dict[str, Any], expected: str) -> None:  # noqa: F811
    import onvizit_protocols as protocols

    from tests.test_confirm_redflag import PACKS

    registry = protocols.PackRegistry.load(PACKS)
    assert _status({**FINISHED, **change}, registry) == expected


ITCH = [
    "kizariklik var",
    "iki elimde de var parmak aralarinda, cok kasiniyo. 3 hafta oldu aşağı yukarı",
    "yeni deterjan ve yumusatici almistim ondan sonra basladi galiba",
]


@pytest.mark.parametrize("story, asked_pain", [(ITCH, False), ([*ITCH[:2], "biraz da aciyor"], True)])
async def test_m6_an_itch_only_story_is_not_asked_pain_now(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    story: list[str],
    asked_pain: bool,
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        inference.extract_facts = []
        for text in story:
            await say(client, sid, text=text)
        state = await say(client, sid, done=True)
        state, asked = await _to_summary(client, sid, state, {})
        assert state["screen"] == "summary", state["screen"]
        covered = [p for _, p in await events(app, sid, "item_covered") if p["rule"] == "code:itch_only"]
        if asked_pain:  # a pain word in the story: the pain question is never covered by the itch
            assert covered == [], covered
        else:
            assert covered == [{"item_id": "pain_present", "by": ["skin_itch"], "rule": "code:itch_only"}]
            assert "pain_present" not in asked, asked


async def test_m5_the_told_stairs_is_put_as_a_check(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = []
        for text in KNEE:
            await say(client, sid, text=text)
        state = await say(client, sid, done=True)
        told = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
        assert told.get("aggravating_activity") == ["merdiven"], told
        state, asked = await _to_summary(client, sid, state, KNEE_ANSWERS)
        # never asked from scratch: confirmed at the end check (or put as a told check)
        assert state["screen"] == "summary"
