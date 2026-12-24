"""Owner decision 207: the end of the confirmations (the step to the story screen) waits for the model's
note and story at most ``model.summary_budget_ms`` (6 s), not the lanes' 20 s. Past it the story screen
shows the signed template text made from the structured answers; the patient approves that, and the row
keeps exactly what the patient approved. The model's note, when it comes, is added for staff, marked as
model-written, and never replaces the approved text. ``summary_budget_cut`` is logged. Made-up patients."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.previsit import MODEL_NOTE_LABEL

from tests.pod import PodInference, case, safe_value

pytestmark = pytest.mark.integration

LIMIT_S = 7.0


def content_of(row: Any) -> dict[str, Any]:
    import json

    found = row["content_json"]
    return json.loads(found) if isinstance(found, str) else found


async def _to_the_story(pod, sid: str, state: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """Answer every question and pass the end check; the time of the step that reached the story."""
    took = 0.0
    for n in range(200):
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            started = time.monotonic()
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            took = time.monotonic() - started
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        q = state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"t{n}"}
        started = time.monotonic()
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        took = time.monotonic() - started
        assert r.status_code == 200, r.text
        state = r.json()
    return state, took


async def test_a_note_lane_that_thinks_for_20_s_gives_the_story_screen_with_the_template(
    pod_factory, caplog
) -> None:
    caplog.set_level(logging.INFO)
    inference = PodInference(texts="slow", text_delay_s=20.0)
    one = case(IdentityGenerator(seed=2071), "dahiliye")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid)
    state, took = await _to_the_story(pod, sid, state)
    assert state["screen"] == "story", state["screen"]
    # The train makes the note and the story in the background (``previsit_texts`` "background"): the
    # booth shows its preparing view until the read-back is served, so the 6 s count up to that.
    started = time.monotonic()
    shown = await pod.story(sid)
    took += time.monotonic() - started
    assert shown.status_code == 200, shown.text
    assert took < LIMIT_S, took
    lines = [r.getMessage() for r in caplog.records]
    cuts = [m for m in lines if m.startswith("summary_budget_cut ")]
    assert {m.split()[1] for m in cuts} == {"lane=note", "lane=story"}, cuts
    assert all("budget_ms=6000" in m for m in cuts)

    # The patient hears and approves the template story.
    story = shown.json()
    assert story["text"]
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200, r.text
    row = await pod.row(one.person.tc)
    extras = content_of(row)["_onvizit"]
    assert extras["note"]["mode"] == "template" and "model_note" not in extras
    assert row["patient_story"] == story["text"] and row["patient_story_approved_at"] is not None
    approved = (row["patient_story"], content_of(row)["frmnewcomplaint"])

    # The model finishes thinking: its note is added for staff, marked, and nothing approved changes.
    inference.text_delay_s = 0.0
    await pod.settle()
    row = await pod.row(one.person.tc)
    extras = content_of(row)["_onvizit"]
    model = extras["model_note"]
    assert model["origin"] == "model" and model["label_tr"] == MODEL_NOTE_LABEL
    assert model["oyku"] and model["prompt"] == "note.v1"
    assert (row["patient_story"], content_of(row)["frmnewcomplaint"]) == approved
    assert extras["note"]["mode"] == "template"
    assert extras["approval"]["story_approved"] is True
    assert extras["approval"]["story_sha256"] == story["story_sha256"]
    assert any(
        m.startswith("model_note_late session_id=") and "outcome=kept" in m
        for m in lines + [r.getMessage() for r in caplog.records]
    )
    # The admin panel's record view shows it beside the approved story, marked.
    from onvizit_api import admin_previsit

    assert admin_previsit._model_note(content_of(row)) == {
        "label_tr": MODEL_NOTE_LABEL,
        "complaint": model["complaint"],
        "oyku": model["oyku"],
    }
    assert uuid.UUID(model["run_id"])


async def test_a_note_lane_within_the_budget_is_used_as_before(pod_factory, caplog) -> None:
    caplog.set_level(logging.INFO)
    inference = PodInference(texts="slow", text_delay_s=0.5)
    one = case(IdentityGenerator(seed=2072), "dahiliye")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid)
    state, _ = await _to_the_story(pod, sid, state)
    assert state["screen"] == "story"
    assert not [r for r in caplog.records if r.getMessage().startswith("summary_budget_cut ")]
    extras = content_of(await pod.row(one.person.tc))["_onvizit"]
    assert extras["note"]["prompt"] == "note.v1" and "model_note" not in extras


async def _long_deadline(lane: str, floor_ms: int) -> int:
    return 900_000


async def test_a_late_story_reading_after_the_end_check_lands_in_the_staff_lines(
    pod_factory, caplog, monkeypatch
) -> None:
    """T2-VERIFY note 3: the model's reading of a story turn comes only once the end check has begun and
    finds a red flag told "yes" that the patient answered otherwise. The patient can no longer be asked:
    the row's staff lines get a model-sourced line for it; the red column the answers set is unchanged."""
    from onvizit_protocols.previsit import MODEL_STORY_LINE

    from onvizit_api import booth_service
    from tests.test_site_late_facts import TEXT, FlakyLane, lane_facts

    caplog.set_level(logging.INFO)
    inference = FlakyLane()
    inference.down = 1  # the story turn's own reading fails: the turn is owed to the model
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=2073), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    assert state["screen"] == "question"
    booth_service._LATE_FAILED.clear()
    red_flag = "cp_rest_20min"
    inference.extract_facts = [
        {**lane_facts()[3], "item_id": red_flag, "label_tr": red_flag, "value": "yes", "value_tr": "evet"}
    ]
    inference.extract_delay_s = 600.0  # the late read is cut in the next request and comes much later
    # However long the rest of the visit takes here, the late call itself is not given up.
    monkeypatch.setattr(pod.services.inference, "lane_deadline_ms", _long_deadline)
    state, _ = await _to_the_story(pod, sid, state)
    assert state["screen"] == "story", state["screen"]
    assert any(
        m.startswith("interactive_budget_cut lane=extraction")
        for m in [r.getMessage() for r in caplog.records]
    )
    before = await pod.row(one.person.tc)
    assert not before["red"]
    assert not [
        x
        for x in content_of(before)["_onvizit"].get("staff_lines", [])
        if x.get("rule_id", "").startswith("model_story_")
    ]

    inference.extract_delay_s = 0.0  # the model's reading arrives, after the end check
    await asyncio.wait_for(asyncio.gather(*booth_service._LATE_TASKS, return_exceptions=True), 30)
    row = await pod.row(one.person.tc)
    lines = [
        x for x in content_of(row)["_onvizit"]["staff_lines"] if x.get("rule_id") == f"model_story_{red_flag}"
    ]
    assert len(lines) == 1 and lines[0]["item_ids"] == [red_flag]
    assert lines[0]["text_tr"].startswith(MODEL_STORY_LINE.split("{label}")[0])
    assert not row["red"] and content_of(row)["_onvizit"]["red"]["value"] is False  # the answers set red
    logged = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("late_story_reading_after_end ") and "items=1 red_flags=1" in m for m in logged
    ), logged
    assert not [m for m in logged if "merdiven" in m]  # no patient words in the logs


async def test_the_summary_budget_counts_from_the_patients_tap(pod_factory, caplog, monkeypatch) -> None:
    """T1/T2-VERIFY (kit 3f, ported for decision 207): with 3 s of other work in the end check, a 20 s model
    still gives the story read-back about 6 s after the tap (not 3 + 6 s, nor the 21 s it was on the train),
    with the template. On the train the note and the story are made by the background writer: it counts the
    budget from the tap and stores them before it writes the row, and the booth asks again until served."""
    caplog.set_level(logging.INFO)
    inference = PodInference(texts="slow", text_delay_s=20.0)
    one = case(IdentityGenerator(seed=2074), "dahiliye")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid)
    forms = pod.services.previsit.forms
    choose = forms.choose

    async def slow_choose(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(3.0)  # the end check's own work before the lanes (form choice, row, sheets)
        return await choose(*args, **kwargs)

    monkeypatch.setattr(forms, "choose", slow_choose)
    state, took = await _to_the_story(pod, sid, state)
    # The slow work was the end check's (its request and the background writer it started, already
    # under way): the read-back's own requests do not repeat it.
    monkeypatch.setattr(forms, "choose", choose)
    assert state["screen"] == "story", state["screen"]
    started = time.monotonic()
    shown = await pod.client.get(f"/api/v1/sessions/{sid}/story")
    while shown.status_code == 409 and time.monotonic() - started < 30:
        await asyncio.sleep(0.25)  # the booth's preparing view asks again
        shown = await pod.client.get(f"/api/v1/sessions/{sid}/story")
    took += time.monotonic() - started
    assert shown.status_code == 200, shown.text
    inference.text_delay_s = 0.0
    assert took < 6.5, took
    extras = content_of(await pod.row(one.person.tc))["_onvizit"]
    assert extras["note"]["prompt"] == "none"  # the signed template
    cuts = [r.getMessage() for r in caplog.records if r.getMessage().startswith("summary_budget_cut ")]
    assert cuts and all("budget_ms=6000" in m for m in cuts)
    await pod.settle()
