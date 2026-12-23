"""Pinned regression (POD-EVAL r61-13, r61-18, r63-15), on the pod through the go-live client: «dün bizim
sokakta düğün vardı, sabaha kadar uyuyamadık» typed to the coughing-blood red flag gives no reading (no
candidate to confirm), the question is asked again, the patient then answers "Hayır" and the visit is not
red (the row, the projection and the staff triage)."""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case, safe_value
from tests.test_site_safety import NON_RED, body_of, projection, staff_triage, visit

pytestmark = pytest.mark.integration

ITEM = "coughing_blood"
TEXT = "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık"


async def test_the_wedding_story_to_coughing_blood_does_not_make_the_visit_red(pod_factory) -> None:
    one = case(IdentityGenerator(seed=46113), "gogus_hastaliklari", age=45, sex="M")
    pod = pod_factory(one)
    read: list[dict[str, Any]] = []

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] == ITEM and not read:
            status, got = booth.call("POST", f"{s}/answers/{ITEM}/interpret", {"text": TEXT})
            assert status == 200, got
            read.append(got)
            # MED-DIRECTOR: a plain no to a red flag is never taken confidently: the patient confirms it
            for no in ("hayır", "hayır yok", "yok öyle bir şey"):
                status, plain = booth.call("POST", f"{s}/answers/{ITEM}/interpret", {"text": no})
                assert status == 200, plain
                assert [(c["code"], c["confidence"]) for c in plain["candidates"]] == [
                    ("no", "needs_check")
                ], (
                    no,
                    plain,
                )
        value = safe_value(q)  # asked again: the patient answers "Hayır"
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    sid, code = await visit(pod, one.person.tc, answer, "İki haftadır öksürüyorum.")
    assert sid is not None and read, (code, read)
    (got,) = read
    assert got["candidates"] == [], got
    assert await projection(pod, sid) == NON_RED
    assert (await staff_triage(pod, sid))["clinical_severity"] == "non_red"


async def test_the_blood_thinner_question_is_never_asked_so_no_confident_no_is_taken(pod_factory) -> None:
    """MED-DIRECTOR / MED-VERIFY-2: «hayır kullanmıyorum» to ortopedi's on_blood_thinner (a RED-rule input of
    the head-strike rule) can never be taken as a confident "no" from the patient: the item is staff_only,
    derived from the medicine list, and the booth never asks it (interpret answers 409 question_mismatch)."""
    one = case(IdentityGenerator(seed=46115), "ortopedi", age=72, sex="F")
    pod = pod_factory(one)
    asked: list[str] = []
    tried: list[int] = []

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        asked.append(q["item_id"])
        if not tried:
            status, _ = booth.call(
                "POST", f"{s}/answers/on_blood_thinner/interpret", {"text": "hayır kullanmıyorum"}
            )
            tried.append(status)
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] == "fall_head_strike":
            return body_of(q, "yes")
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    sid, code = await visit(pod, one.person.tc, answer, "Dün evde düştüm, başımı çarptım.")
    assert sid is not None and asked, code
    assert "on_blood_thinner" not in asked, asked
    assert tried == [409], tried
