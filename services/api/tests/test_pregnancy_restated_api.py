"""C-SIM verify-5 finding 12 (#271 comment 8034890471), C-MED ruling (c), pack revision 46 (sign-off pending).

Through the API: a woman answers «Hayır» to the pregnancy question, then types «Hamileyim, 26 haftalığım»
as the reply to the last-period question. The next question is the pregnancy question again, as a check of
what was said; the week is read for its own check; the staff line keeps the words. A reply that does not
state a pregnancy («Hamile değilim, 10 gün önce») changes nothing.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_answer_integrity import reply
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration

SAID = "Hamileyim, 26 haftalığım"
RESTATED = "Hamile olduğunuzu söylediniz. Şu anda hamile misiniz?"
WOMAN = {"sex": "kadin", "age_years": 29, "pregnancy": "no", "current_medicines": "yes", "allergies": "yes"}


async def _at_lmp(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
    inference.extract_facts = []
    state = await say(client, sid, text="adet gecikmesi", done=True)
    seen: list[str] = []
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != "lmp_days_ago":
        n += 1
        assert n < 80, seen
        q = state["question"]
        seen.append(q["item_id"])
        body = {"item_id": q["item_id"], "value": WOMAN.get(q["item_id"], safe_value(q)), "mode": "typed"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json={**body, "client_ts": f"p{n}"})
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "question", (state["screen"], seen)
    assert "pregnancy" in seen, seen
    return sid, state


async def test_a_stated_pregnancy_is_put_again_at_once(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 30, SAID, "lmp")
        q = state["question"]
        assert q["item_id"] == "pregnancy", q["item_id"]
        assert q["confirm_tr"] == RESTATED
        assert q["told"]["value"] == "yes" and q["told"]["part"] == "restated"
        weeks = [f for f in state["pending_confirmations"] if f["item_id"] == "gestation_weeks"]
        assert [f["value"] for f in weeks] == [26], weeks
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "pregnancy", "value": "no", "mode": "typed", "client_ts": "re"},
        )
        assert r.status_code == 200, r.text
        log = await events(app, sid)
        restated = [
            f
            for e in log
            if e.type == "facts_extracted"
            for f in e.payload.get("facts", [])
            if f.get("told_part") == "restated"
        ]
        assert [f["item_id"] for f in restated] == ["pregnancy"], restated
        # The staff line: the patient's words, vaulted (no PHI in the log).
        [line] = restated[0]["related"]
        assert line["item_id"] == "pregnancy_stated_later" and line["value"] != SAID
        answers = [
            e.payload for e in log if e.type == "answer_recorded" and e.payload["item_id"] == "pregnancy"
        ]
        assert [a["value"] for a in answers] == ["no", "no"], answers


async def test_a_denial_is_no_statement(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _at_lmp(client, staff_headers, inference)
        state = await reply(client, sid, "lmp_days_ago", 10, "Hamile değilim, 10 gün önce", "lmp")
        assert (state.get("question") or {}).get("item_id") != "pregnancy"
