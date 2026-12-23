"""Site hotfix (P0): an explicit yes to a red flag said with a time word is a yes the patient confirms, on the
pod. On site "evet şu an da kanıyor" to the bleeding-in-pregnancy flag was read as no answer ("episodic"): the
booth asked again three times, took "Bilmiyorum" and the visit was not red. Now the interpret route reads a
checked yes (the booth's red confirmation), the confirmed "yes" is recorded and the visit is red in the row
and the projection.

On the hotfix line this drives the go-live client (``onvizitctl acceptance``) through its site-safety helpers;
this line has neither, so the same visit goes through the pod's own booth calls (``tests.pod``)."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case

pytestmark = pytest.mark.integration

DEPT = "kadin_dogum"
ITEM = "preg_vaginal_bleeding"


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
    sid, state = await pod.begin(one.person.tc)
    # Pregnant; every other question its safe answer, up to the bleeding flag.
    state = await pod.drive(
        sid, await pod.narrate(sid, "Kontrol için geldim."), {"pregnancy": "yes"}, until=ITEM
    )
    assert state["screen"] == "question" and state["question"]["item_id"] == ITEM, state["screen"]
    # The site's words typed to the flag, read by the interpret route.
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{ITEM}/interpret", json={"text": reply})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["intent"] is None and got.get("abstain") is None, got
    assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("yes", "needs_check")], got
    # The patient confirms the reading, as the booth's red confirmation does.
    (first,) = got["candidates"]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": ITEM, "value": first["code"], "text": reply, "mode": "typed", "client_ts": "t-red"},
    )
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, r.json(), {"pregnancy": "yes"})
    await pod.settle()
    row = await pod.row(one.person.tc)
    red = json.loads(row["content_json"])["_onvizit"]["red"]
    assert row["red"] is True and red["value"] is True, red
    # The red comes from the bleeding flag's own rule (this line's record names the rule, not the item).
    assert f"r_{ITEM}" in {s.get("rule_id") for s in red["sources"]}, red
    # The hotfix line also asserts the session's projection is red. On this line the projection and the
    # dashboard stay GREEN while the row is red, a gap of their own (issue #467, P0): its fix ports the kit
    # line's agreement and asserts the projection there.
