"""C-SIM verify-5 finding 13 (#271 comment 8034890471), C-MED ruling (a), pack revision 44 (owner sign-off
pending), on the pod.

The C-SIM story «yarım saattir göğsümde ezici bir ağrı var, sol koluma vuruyor, terliyorum.» told how long the
chest pain lasted and no word of rest. The rest flag is still checked at once, but the check states only the
duration and asks the rest; "Evet" sets the flag (red recorded), "Hayır" records a "no" and the pack's other
chest red flags are still asked. A story that said rest keeps the signed check. Identities are generated at
run time.
"""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import Pod, case, drive

pytestmark = pytest.mark.integration

STORY = "Yarım saattir göğsümde ezici bir ağrı var, sol koluma vuruyor, terliyorum."
REST_STORY = "Otururken başladı, yarım saattir göğsümde ezici bir ağrı var, terliyorum."
DUTY = "Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?"
WHOLE = "Göğüs ağrınızın dinlenirken başladığını ve 20 dakikadan uzun sürdüğünü söylediniz. Doğru anladım mı?"


async def _rest_check(pod: Pod, tc: str, story: str) -> tuple[str, dict[str, Any]]:
    """The session at its ``cp_rest_20min`` question (the told checks before it answered as told)."""
    sid, state = await pod.begin(tc)
    assert state["screen"] == "narrative", state["screen"]
    state = await pod.narrate(sid, story)
    # The told chest pain is confirmed as told (a "no" to it would close the chest-pain questions).
    state = await drive(pod.client, sid, state, answers={"chest_pain_present": "yes"}, until="cp_rest_20min")
    q = state.get("question") or {}
    assert q.get("item_id") == "cp_rest_20min", (state["screen"], q.get("item_id"))
    return sid, state


@pytest.mark.parametrize("seed,story,check", [(7201, STORY, DUTY), (7202, REST_STORY, WHOLE)])
async def test_the_told_rest_check_says_only_what_was_told(pod_factory, seed, story, check):
    one = case(IdentityGenerator(seed=seed), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one)
    _, state = await _rest_check(pod, one.person.tc, story)
    q = state["question"]
    assert q["confirm_tr"] == check, q["confirm_tr"]
    assert q["told"]["value"] == "yes"


@pytest.mark.parametrize("seed,value", [(7203, "yes"), (7204, "no")])
async def test_evet_records_red_and_hayir_asks_the_chest_red_flags(pod_factory, seed, value):
    one = case(IdentityGenerator(seed=seed), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one)
    sid, state = await _rest_check(pod, one.person.tc, STORY)
    state = await pod.answer(sid, "cp_rest_20min", value, 900)
    asked: list[str] = []
    await drive(pod.client, sid, state, asked=asked)
    rows = await pod.fetch(
        "SELECT payload->>'value' AS v FROM events WHERE session_id = $1::uuid AND type = 'answer_recorded'"
        " AND payload->>'item_id' = 'cp_rest_20min'",
        sid,
    )
    assert [r["v"] for r in rows] == [value], rows
    if value == "no":
        assert {"cp_breathless", "cp_crescendo", "syncope"} <= set(asked), asked


def test_a_model_fact_gets_the_told_part_too() -> None:
    # Verifier defect 3: the model's cp_rest_20min "yes" from a duration-only story is marked like the
    # rules fill's; with a rest word, or with a part already set, it is left as it is.
    from onvizit_api.booth_service import _mark_told_parts

    story = "Yarım saattir göğsümde ezici bir ağrı var."
    model = {"item_id": "cp_rest_20min", "value": "yes", "spans": [{"start": 0, "end": 21}], "run_id": "r"}
    bare = {"item_id": "cp_rest_20min", "value": "yes", "run_id": "r"}
    other = {"item_id": "cp_cold_sweat", "value": "yes", "spans": [{"start": 0, "end": 5}]}
    out = _mark_told_parts(story, [model, bare, other])
    assert [f.get("told_part") for f in out] == ["duration", "duration", None]
    # The told duration it states, recorded when the check is answered (C-MED ruling).
    assert out[0]["related"] == [{"item_id": "cp_told_20min", "value": "yes"}]
    assert "related" not in out[2]
    rest = {"item_id": "cp_rest_20min", "value": "yes", "spans": [{"start": 0, "end": 10}]}
    assert _mark_told_parts("Otururken başladı, yarım saattir ağrıyor.", [rest])[0].get("told_part") is None
