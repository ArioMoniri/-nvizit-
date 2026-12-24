"""POD-EVAL on kit 3f (#271): ``engine_rejected_event type=item_covered`` then ``optional_step_failed
step=dedupe``. A cover the engine refuses (since decision 203 a told fact can be settled as an answer in
the same replay, so a cover computed beside it may name an item already answered) is a no-op of the
dedupe step, never an error that stops its other covers and implied facts."""

from __future__ import annotations

import uuid

import pytest

from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, make_app, safe_value, say  # noqa: F401

pytestmark = pytest.mark.integration


async def test_a_cover_of_an_item_already_answered_is_a_no_op(make_app, staff_headers, inference):  # noqa: F811
    from onvizit_api.booth_service import BoothService

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        state = await say(client, sid, text="halsizim, bir haftadir", done=True)
        answered: list[str] = []
        for n in range(3):
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"a{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
            answered.append(q["item_id"])
        svc = app.state.services
        booth = BoothService(svc)
        async with svc.sessionmaker() as db, db.begin():
            loaded = await booth.load(db, uuid.UUID(sid))
            before = len(loaded.events)
            # The engine refuses this cover (the item is answered): a no-op, no error, nothing written.
            await booth._cover_item(
                db, loaded, {"item_id": answered[-1], "by": [answered[0]], "rule": "test#covers"}
            )
            assert len(loaded.events) == before
            assert not [
                e
                for e in loaded.events
                if e.type == "item_covered" and e.payload.get("rule") == "test#covers"
            ]
        # The visit carries on as before.
        q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": "b1"},
        )
        assert r.status_code == 200, r.text
