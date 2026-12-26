# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Gap (b), owner 2026-12-26: the booth (flow 1) takes the age and the sex from its bound appointment (the
lookup ticket, read on the server) and never asks them; when the appointment gives none, they are asked."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import pytest

from onvizit_api.booth_lookup import Ticket
from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_decision_gate import events, gate_app  # noqa: F401 (fixture)
from tests.test_rb47_answerer import at_narrative, tell, walk


async def bind(app: Any, client, sid: str, patient: dict[str, Any]) -> dict[str, Any]:
    lookup_id = uuid.uuid4()

    async def open_ticket(db: Any, wanted: uuid.UUID, kiosk: str) -> Ticket | None:
        if wanted != lookup_id:
            return None
        choices = ({"choice_id": "c1", "appointment_id": "a", "identifiers": {"patient": patient}},)
        expires = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
        return Ticket(wanted, kiosk, "0" * 11, dt.date(2026, 12, 19), choices, expires)

    app.state.services.lookup.open_ticket = open_ticket
    r = await client.post(
        f"/api/v1/sessions/{sid}/answerer/appointment", json={"lookup_id": str(lookup_id), "choice_id": "c1"}
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(("code", "sex"), [("F", "kadin"), ("M", "erkek")])
async def test_an_appointment_bound_after_the_department_gives_age_and_sex(
    gate_app, staff_headers, code, sex
):
    app = gate_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="dahiliye")
        await bind(app, client, sid, {"age_years": 47, "sex": code})
        assert [p for _, p in await events(app, sid, "identity_verified")] == [{"age_years": 47, "sex": sex}]
        state = await tell(client, sid, "Üç gündür midem ağrıyor.")
        _, asked = await walk(client, sid, state)
        ids = [q["item_id"] for q in asked]
        assert "age_years" not in ids and "sex" not in ids


async def test_an_appointment_bound_before_the_department_gives_them_once_it_is_set(gate_app, staff_headers):
    app = gate_app()
    async with client_for(app) as client:
        sid = await start(client, staff_headers, booked_department="dahiliye")
        await give_consent(client, sid)
        await bind(app, client, sid, {"age_years": 52, "sex": "M"})
        assert await events(app, sid, "identity_verified") == []
        r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
        assert r.status_code == 200, r.text
        assert [p for _, p in await events(app, sid, "identity_verified")] == [
            {"age_years": 52, "sex": "erkek"}
        ]
        state = await tell(client, sid, "Üç gündür midem ağrıyor.")
        _, asked = await walk(client, sid, state)
        ids = [q["item_id"] for q in asked]
        assert "age_years" not in ids and "sex" not in ids


async def test_no_appointment_data_still_asks_them(gate_app, staff_headers):
    app = gate_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="dahiliye")
        await bind(app, client, sid, {})
        assert await events(app, sid, "identity_verified") == []
        state = await tell(client, sid, "Üç gündür midem ağrıyor.")
        _, asked = await walk(client, sid, state)
        ids = [q["item_id"] for q in asked]
        assert "age_years" in ids and "sex" in ids
