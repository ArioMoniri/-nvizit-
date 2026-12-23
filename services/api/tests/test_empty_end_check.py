"""#446: a story that told nothing to check reaches the end check (``screen: confirm``) with no pending
facts; the booth then posts ``{"decisions": []}`` (nothing to decide). That is a valid call, never a 422
("Gönderilen bilgiler geçersiz" on the booth's banner): the session goes on to its first question."""

from __future__ import annotations

import pytest

from tests.conftest import client_for
from tests.test_staff_handoff import at_narrative, make_app  # noqa: F401

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


async def test_an_empty_end_check_goes_on(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        body = {"source": "typed", "text": "merhaba", "done": True}
        r = await client.post(f"/api/v1/sessions/{sid}/narrative", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
        if state["screen"] == "confirm":
            assert state["pending_confirmations"] == []
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": []})
        assert r.status_code != 422, r.text
        if state["screen"] == "confirm":
            assert r.status_code == 200, r.text
            assert r.json()["screen"] != "confirm"


async def test_decisions_stay_bounded(make_app, staff_headers):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        many = [{"fact_id": f"f{i}", "decision": "confirm"} for i in range(101)]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": many})
        assert r.status_code == 422
