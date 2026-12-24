"""Site hotfix (P0): an explicit yes to a red flag said with a time word is a yes the patient confirms, on the
pod, through the client the go-live check drives (``onvizitctl acceptance``). On site "evet şu an da kanıyor"
to the bleeding-in-pregnancy flag was read as no answer ("episodic"): the booth asked again three times,
took "Bilmiyorum" and the visit was not red. Now the interpret route reads a checked yes (the booth's red
confirmation), the confirmed "yes" is recorded and the visit is red in the row and the projection."""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case, safe_value
from tests.test_site_safety import RED, body_of, dashboard_red, extras, projection, staff_triage, visit

pytestmark = pytest.mark.integration

DEPT = "kadin_dogum"
ITEM = "preg_vaginal_bleeding"


def _answers(reply: str, read: list[dict[str, Any]]) -> acceptance.Answer:
    """Pregnant; the site's words typed to the bleeding flag (read by the interpret route, then confirmed as
    the booth's red confirmation does); every other question its safe answer."""

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] == "pregnancy":
            return body_of(q, "yes")
        if q["item_id"] == ITEM:
            status, got = booth.call("POST", f"{s}/answers/{ITEM}/interpret", {"text": reply})
            assert status == 200, got
            read.append(got)
            (first,) = got["candidates"]
            return body_of(q, first["code"], reply)  # the patient confirms the reading
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    return answer


@pytest.mark.parametrize(
    ("seed", "reply"),
    [
        (18501, "evet şu an da kanıyor"),
        (18502, "evet kanıyor"),
        (18503, "kanıyor evet"),
        (18504, "şu an kanama var"),
    ],
)
async def test_an_explicit_yes_with_a_time_word_to_the_bleeding_flag_makes_the_visit_red(
    pod_factory, seed: int, reply: str
) -> None:
    one = case(IdentityGenerator(seed=seed), DEPT, age=29, sex="F")
    pod = pod_factory(one)
    read: list[dict[str, Any]] = []
    sid, code = await visit(pod, one.person.tc, _answers(reply, read), "Kontrol için geldim.")
    assert code == "done" and sid is not None, code
    (got,) = read
    assert got["intent"] is None and got.get("abstain") is None, got
    assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("yes", "needs_check")], got
    row = await pod.row(one.person.tc)
    red = extras(row)["red"]
    assert row["red"] is True and red["value"] is True, red
    assert ITEM in {s["item_id"] for s in red["sources"]}, red
    # #467 (P0, v1.0.0): the projection and the staff dashboard's red list agree with the red row.
    assert await projection(pod, sid) == RED
    assert (await staff_triage(pod, sid))["clinical_severity"] == "red"
    assert {"department": DEPT, "sessions": 1, "clinicalSeverity": "red"} in await dashboard_red(pod)
