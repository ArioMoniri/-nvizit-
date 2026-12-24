"""Owner report (pod test visit, bundle 4): what the appointment gives is never asked.

An adult booked through the appointment service (flow 2) has the appointment's age and sex recorded as
answered right after consent (``previsit_flow.enter_interview`` → ``identity_verified``, source
"appointment"), so neither ``age_years`` nor ``sex`` is ever put as a question, and the rules that read
them (pregnancy and child gates, red-flag rules) see those values. An appointment without them is asked as
before. Identities are generated at run time.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import Pod, case, drive

pytestmark = pytest.mark.integration


async def _asked(pod: Pod, tc: str) -> tuple[list[str], dict[str, Any]]:
    """The questions put in a whole interview, and what the appointment's values were recorded as."""
    sid, state = await pod.begin(tc)
    assert state["screen"] == "narrative", state["screen"]
    state = await pod.narrate(sid, "Birkaç gündür midem ağrıyor.")
    asked: list[str] = []
    await drive(pod.client, sid, state, asked=asked)
    rows = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1::uuid AND type = 'identity_verified'", sid
    )
    assert len(rows) == 1, rows
    payload = rows[0]["payload"]
    return asked, json.loads(payload) if isinstance(payload, str) else dict(payload)


@pytest.mark.parametrize("sex,code", [("F", "kadin"), ("M", "erkek")])
async def test_an_adult_with_the_appointments_age_and_sex_is_asked_neither(pod_factory, sex, code):
    one = case(IdentityGenerator(seed=7101 if sex == "F" else 7102), "dahiliye", age=34, sex=sex)
    pod = pod_factory(one)
    asked, given = await _asked(pod, one.person.tc)
    assert "age_years" not in asked and "sex" not in asked, asked
    # Recorded once, as the engine's answers (source "appointment"): the values every rule reads.
    assert given == {"age_years": 34, "sex": code}, given


async def test_an_appointment_without_age_and_sex_still_asks_them(pod_factory):
    one = case(IdentityGenerator(seed=7103), "dahiliye", age=34, sex="F")
    # The service gave neither: no sex, no age, and a birth date it cannot count an age from.
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    person = dataclasses.replace(one.person, sex=None, age_years=None, birth_date=tomorrow)
    one = dataclasses.replace(one, person=person)
    pod = pod_factory(one)
    asked, given = await _asked(pod, one.person.tc)
    assert given == {"age_years": None, "sex": None}, given
    assert "age_years" in asked and "sex" in asked, asked
