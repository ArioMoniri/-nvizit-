"""Hotfix, owner decision 155 (2026-12-22, clinician role; pack revision 34): in kadın doğum the signed
pre-eclampsia warning signs make the visit red from 20 weeks of pregnancy, on the pod, through the very client
the go-live check drives (``onvizitctl acceptance``), with the real engine and the signed packs.

- 24 weeks, a severe headache with a visual disturbance (the signed ``obs_severe_headache_vision``): red in
  the row, its page and the projection, the red source named by the signed item label and the answers.
- 12 weeks, the same answer: the existing signed YELLOW rule ``y_obs_preeclampsia_symptom`` holds, which is
  non-red on the pod (owner decision 145); no pre-eclampsia RED rule holds.
- A woman who is not pregnant: unchanged, non-red; no pregnancy question asks the warning signs.

Owner decision 158 (2026-12-23, clinician role; pack revision 35): a "Bilmiyorum" to the week question with
a warning sign is red the same as from 20 weeks, the red source labelled the same way; a "Bilmiyorum" with no
sign is not red, and 12 weeks with sudden swelling stays non-red.

The pack side is in ``packages/protocols/tests/test_signoff_r34.py`` and ``test_signoff_r35.py``."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry
from onvizit_protocols.triage import evaluate

from onvizit_api import eventstore
from tests.pod import PACKS, Pod, case, safe_value
from tests.test_site_safety import staff_triage, visit

pytestmark = pytest.mark.integration

REGISTRY = PackRegistry.load(PACKS)

DEPT = "kadin_dogum"
COMPLAINT = "Kontrol için geldim."
LABEL = "Gebelikte şiddetli baş ağrısı ya da görme bozukluğu"
SWELLING = "Gebelikte yüzde, elde ya da ayakta ani şişlik"
RED = {"clinical_severity": "red", "red": True, "triage_level": None}
NON_RED = {"clinical_severity": "non_red", "red": False, "triage_level": None}
WARNING_SIGNS = ("obs_severe_headache_vision", "obs_upper_abdominal_pain", "obs_sudden_swelling")


def _body(q: dict[str, Any], value: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "skipped": False, "value": value}
    body["client_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    if q["kind"] == "free_text":
        body["text"] = value
    return body


def _answers(values: dict[str, Any], seen: list[str]) -> acceptance.Answer:
    """``values`` where the question is asked, else the safe answer ("no", the first option, the lowest
    number); every question asked is kept in ``seen``."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        seen.append(q["item_id"])
        if skip:
            return {**_body(q, None), "skipped": True}
        return _body(q, values[q["item_id"]] if q["item_id"] in values else safe_value(q))

    return answer


async def _visit(pod: Pod, tc: str, values: dict[str, Any], seen: list[str]) -> tuple[str, dict[str, Any]]:
    # The client of the go-live check, speaking to the pod under test (as in test_site_safety).
    sid, code = await visit(pod, tc, _answers(values, seen), COMPLAINT)
    assert code == "done" and sid is not None, code
    return sid, await pod.row(tc)


async def _projection(pod: Pod, sid: str) -> dict[str, Any]:
    (row,) = await pod.fetch(
        "SELECT clinical_severity, red, triage_level FROM session_projection WHERE session_id = $1::uuid",
        sid,
    )
    return dict(row)


async def _answers_of(pod: Pod, sid: str) -> dict[str, Any]:
    """The session's confirmed answers, replayed from its log as the API replays it."""
    async with pod.services.sessionmaker() as db:
        events = await eventstore.load(db, uuid.UUID(sid))
    state = pod.services.engine.replay(
        [e.as_engine_dict() for e in events if e.type not in eventstore.API_ONLY_EVENTS]
    )
    return {k: v["value"] for k, v in state.answers.items()}


def _extras(row: Any) -> dict[str, Any]:
    return json.loads(row["content_json"])["_onvizit"]


async def test_24_weeks_with_a_severe_headache_and_visual_disturbance_is_red_with_labelled_sources(
    pod_factory,
) -> None:
    one = case(IdentityGenerator(seed=15501), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    values = {"pregnancy": "yes", "gestation_weeks": 24, "obs_severe_headache_vision": "yes"}
    sid, row = await _visit(pod, one.person.tc, values, seen)
    assert {"pregnancy", "gestation_weeks", "obs_severe_headache_vision"} <= set(seen), seen
    red = _extras(row)["red"]
    assert row["red"] is True and red["value"] is True, red
    assert row["clinical_severity"] == "red" and _extras(row)["clinicalSeverity"] == "red"
    assert 'data-red="true"' in row["html"]
    assert await _projection(pod, sid) == RED
    (source,) = [s for s in red["sources"] if s["rule_id"] == "r_obs_preeclampsia_headache_vision"]
    # The reason is the signed item: its id, its signed label first, the answers in the pack's words.
    assert source["item_id"] == "obs_severe_headache_vision", source
    assert source["label"] == source["label_tr"] == f"{LABEL}, Gebelik haftası", source
    assert source["answer"].startswith("Evet"), source
    # No other rule made it red: every other answer was "no".
    assert {s["rule_id"] for s in red["sources"]} == {"r_obs_preeclampsia_headache_vision"}, red


async def test_the_same_at_12_weeks_follows_the_existing_yellow_rule_non_red(pod_factory) -> None:
    one = case(IdentityGenerator(seed=15502), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    values = {"pregnancy": "yes", "gestation_weeks": 12, "obs_severe_headache_vision": "yes"}
    sid, row = await _visit(pod, one.person.tc, values, seen)
    assert {"gestation_weeks", "obs_severe_headache_vision"} <= set(seen), seen
    red = _extras(row)["red"]
    assert row["red"] is False and red["value"] is False and red["sources"] == [], red
    assert row["clinical_severity"] == "non_red" and _extras(row)["clinicalSeverity"] == "non_red"
    assert await _projection(pod, sid) == NON_RED
    # The existing signed rule y_obs_preeclampsia_symptom holds on the answers (a YELLOW rule, which makes
    # nothing yellow on the pod: owner decision 145) and no pre-eclampsia RED rule does.
    answers = await _answers_of(pod, sid)
    assert answers["gestation_weeks"] == 12 and answers["obs_severe_headache_vision"] == "yes", answers
    result = evaluate(REGISTRY.pack(DEPT), answers)
    assert "y_obs_preeclampsia_symptom" in result.rules_fired and result.level == "YELLOW", result
    assert not [r for r in result.rules_fired if r.startswith("r_obs_preeclampsia")], result
    assert (await staff_triage(pod, sid))["rules_fired"] == []


async def test_a_woman_who_is_not_pregnant_is_unchanged(pod_factory) -> None:
    one = case(IdentityGenerator(seed=15503), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    sid, row = await _visit(pod, one.person.tc, {"pregnancy": "no"}, seen)
    assert "pregnancy" in seen and not set(WARNING_SIGNS) & set(seen), seen
    assert row["red"] is False and row["clinical_severity"] == "non_red"
    assert await _projection(pod, sid) == NON_RED
    answers = await _answers_of(pod, sid)
    assert answers["pregnancy"] == "no" and not set(WARNING_SIGNS) & set(answers), answers
    assert evaluate(REGISTRY.pack(DEPT), answers).level == "GREEN"


# --------------------------------------------------------------------------- owner decision 158 (revision 35)


async def test_the_week_unknown_with_sudden_swelling_is_red_with_labelled_sources(pod_factory) -> None:
    """A real "Bilmiyorum" to "Kaç haftalık gebesiniz?" and sudden swelling: red, as from 20 weeks."""
    one = case(IdentityGenerator(seed=15801), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    values = {"pregnancy": "yes", "gestation_weeks": "unknown", "obs_sudden_swelling": "yes"}
    sid, row = await _visit(pod, one.person.tc, values, seen)
    assert {"pregnancy", "gestation_weeks", "obs_sudden_swelling"} <= set(seen), seen
    answers = await _answers_of(pod, sid)
    assert answers["gestation_weeks"] == "unknown" and answers["obs_sudden_swelling"] == "yes", answers
    red = _extras(row)["red"]
    assert row["red"] is True and red["value"] is True, red
    assert row["clinical_severity"] == "red" and _extras(row)["clinicalSeverity"] == "red"
    assert 'data-red="true"' in row["html"]
    assert await _projection(pod, sid) == RED
    (source,) = [s for s in red["sources"] if s["rule_id"] == "r_obs_preeclampsia_sudden_swelling"]
    # Labelled like the 20-week case: the sign's id and signed label first, then the week question.
    assert source["item_id"] == "obs_sudden_swelling", source
    assert source["label"] == source["label_tr"] == f"{SWELLING}, Gebelik haftası", source
    assert source["answer"].startswith("Evet"), source
    assert {s["rule_id"] for s in red["sources"]} == {"r_obs_preeclampsia_sudden_swelling"}, red


async def test_the_week_unknown_with_no_warning_sign_is_not_red(pod_factory) -> None:
    one = case(IdentityGenerator(seed=15802), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    sid, row = await _visit(pod, one.person.tc, {"pregnancy": "yes", "gestation_weeks": "unknown"}, seen)
    assert {"gestation_weeks", *WARNING_SIGNS} <= set(seen), seen
    answers = await _answers_of(pod, sid)
    assert answers["gestation_weeks"] == "unknown", answers
    assert not [i for i in WARNING_SIGNS if answers.get(i) == "yes"], answers
    red = _extras(row)["red"]
    assert row["red"] is False and red["value"] is False and red["sources"] == [], red
    assert row["clinical_severity"] == "non_red" and await _projection(pod, sid) == NON_RED
    result = evaluate(REGISTRY.pack(DEPT), answers)
    assert not [r for r in result.rules_fired if r.startswith("r_obs_preeclampsia")], result


async def test_12_weeks_with_sudden_swelling_stays_non_red(pod_factory) -> None:
    one = case(IdentityGenerator(seed=15803), DEPT, age=31, sex="F")
    pod = pod_factory(one)
    seen: list[str] = []
    values = {"pregnancy": "yes", "gestation_weeks": 12, "obs_sudden_swelling": "yes"}
    sid, row = await _visit(pod, one.person.tc, values, seen)
    assert {"gestation_weeks", "obs_sudden_swelling"} <= set(seen), seen
    red = _extras(row)["red"]
    assert row["red"] is False and red["value"] is False and red["sources"] == [], red
    assert row["clinical_severity"] == "non_red" and await _projection(pod, sid) == NON_RED
    answers = await _answers_of(pod, sid)
    assert answers["gestation_weeks"] == 12 and answers["obs_sudden_swelling"] == "yes", answers
    result = evaluate(REGISTRY.pack(DEPT), answers)
    assert "y_obs_preeclampsia_symptom" in result.rules_fired and result.level == "YELLOW", result
    assert not [r for r in result.rules_fired if r.startswith("r_obs_preeclampsia")], result
