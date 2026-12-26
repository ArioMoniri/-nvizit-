"""T1 verification (kit 3f P0), on the pod through the go-live client: "hayır, ama dün gece dinlenirken yarım
saat geçmeyen ezici bir göğüs ağrısı oldu" typed to the chest-pain gate question is read by the interpret
route as a checked yes (never a "no" that closes the gate), the patient confirms it and the chest-pain red
flags behind the gate (cp_rest_20min) are asked. "hayır, ama göğüs ağrısı oldu" to the fainting question
is no yes to fainting."""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_ctl import acceptance
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case, safe_value
from tests.test_site_safety import body_of, visit

pytestmark = pytest.mark.integration

GATE = "chest_pain_present"
REPLY = "hayır, ama dün gece dinlenirken yarım saat geçmeyen ezici bir göğüs ağrısı oldu"


@pytest.mark.parametrize(
    ("seed", "complaint"),
    [(45701, "Göğsümde ara ara ağrı oluyor."), (45702, "Kontrol için geldim, nefesim daralıyor.")],
)
async def test_no_but_a_crushing_chest_pain_opens_the_chest_pain_gate(
    pod_factory, seed: int, complaint: str
) -> None:
    one = case(IdentityGenerator(seed=seed), "kardiyoloji", age=60, sex="M")
    pod = pod_factory(one)
    read: dict[str, Any] = {}
    asked: list[str] = []

    def answer(booth: acceptance.Booth, s: str, q: dict[str, Any], skip: bool) -> dict[str, Any]:
        asked.append(q["item_id"])
        if skip:
            return {**body_of(q, None), "skipped": True}
        if q["item_id"] in (GATE, "syncope") and q["item_id"] not in read:
            text = REPLY if q["item_id"] == GATE else "hayır, ama göğüs ağrısı oldu"
            status, got = booth.call("POST", f"{s}/answers/{q['item_id']}/interpret", {"text": text})
            assert status == 200, got
            read[q["item_id"]] = got
            if q["item_id"] == GATE:
                (first,) = got["candidates"]
                return body_of(q, first["code"], text)  # the patient confirms the reading
        value = safe_value(q)
        return body_of(q, value, value if q["kind"] == "free_text" else None)

    sid, code = await visit(pod, one.person.tc, answer, complaint)
    assert sid is not None, code
    got = read[GATE]
    # A yes the patient confirms; "confident" only where the question was put as the check of the chest
    # pain told in the story (sim review r15 M8: that check is the explicit question)
    assert [c["code"] for c in got["candidates"]] == ["yes"], got
    if not got.get("told_check") and "ağrı" not in complaint:
        assert [c["confidence"] for c in got["candidates"]] == ["needs_check"], got
    assert "cp_rest_20min" in asked, asked
    if "syncope" in read:
        assert "yes" not in [c["code"] for c in read["syncope"]["candidates"]], read["syncope"]
