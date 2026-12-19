"""Local stack for scripted and agent runs: the wave-1 stand-ins plus the fixture booth, on loopback.

Identities are generated at run time from a seed by ``onvizit_devtools.identities``: role-word names and
numbers with the project's test prefix. Nothing generated here is written to the repository.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import TracebackType
from typing import Self

from onvizit_devtools.appointment import AppointmentStub
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import StubServer

from sim import packs
from sim.driver import IdentityPlan, PersonaRunner, PlannedVisitTarget, RunEnv, RunResult
from sim.fixtures.booth_api import FOLLOWUP_TASK, TZ, FixtureBooth
from sim.persona import Persona
from sim.rows import FixtureRows

# The model stand-in returns this for the follow-up task. A neutral open question; fixture text only.
FOLLOWUP_CANNED = "Bu şikâyetle ilgili eklemek istediğiniz başka bir şey var mı?"


def context_phrases(text: str | None) -> tuple[str, ...]:
    """Pieces of a previous-visit note long enough to recognise if the booth ever showed them."""
    if not text:
        return ()
    parts = [part.strip() for part in re.split(r"[,;:.]", text)]
    return tuple(part for part in parts if len(part) >= 12)


def build_plans(
    personas: list[Persona], *, seed: int, on: dt.date
) -> tuple[dict[str, IdentityPlan], list[SyntheticCase], str]:
    """Identity plans, the cases to register in the appointment stand-in, and one unregistered number."""
    generator = IdentityGenerator(seed=seed)
    plans: dict[str, IdentityPlan] = {}
    cases: list[SyntheticCase] = []
    for persona in personas:
        person = generator.person(on=on)
        changes: dict[str, object] = {}
        if persona.age_years is not None:
            changes["age_years"] = persona.age_years
            changes["birth_date"] = dt.date(on.year - persona.age_years, 1, 1)
        if persona.sex is not None:
            changes["sex"] = persona.sex
        person = dataclasses.replace(person, **changes)
        appointments = []
        for n, planned in enumerate(persona.appointments):
            name = packs.registry().pack(planned.department).name_tr
            made = generator.appointment(on=on, doctor=n, context=planned.previous_context)
            appointments.append(
                dataclasses.replace(made, department_code=planned.department, department_name=name)
            )
        case = SyntheticCase(scenario="persona", person=person, appointments=tuple(appointments))
        cases.append(case)
        other_tc = None
        if any(v.wrong_number_first for v in persona.visits):
            other = generator.case("single", on=on)
            cases.append(other)
            other_tc = other.person.tc
        plans[persona.id] = IdentityPlan(
            tc=person.tc,
            targets=tuple(PlannedVisitTarget(a.appointment_id, a.department_code) for a in appointments),
            other_tc=other_tc,
            context_phrases=tuple(
                p for a in persona.appointments for p in context_phrases(a.previous_context)
            ),
            case=case,
        )
    return plans, cases, generator.tc()


class LocalStack:
    """Appointment and model stand-ins plus the fixture booth, each on its own loopback port."""

    def __init__(
        self,
        personas: list[Persona],
        *,
        seed: int,
        defects: set[str] | frozenset[str] = frozenset(),
        followup_budget: int = 3,
        round_id: str = "local",
        mode: str = "scripted",
        with_booth: bool = True,
        end_check: bool = False,
    ) -> None:
        self.personas = personas
        self.seed = seed
        self.round_id = round_id
        self.mode = mode
        self.followup_budget = followup_budget
        self._plans, cases, self._spare = build_plans(personas, seed=seed, on=dt.datetime.now(TZ).date())
        self.appointments = StubServer(AppointmentStub(cases=cases))
        self.model = StubServer(ModelStub(canned={FOLLOWUP_TASK: FOLLOWUP_CANNED}))
        self._defects = frozenset(defects)
        self._with_booth = with_booth
        self._end_check = end_check
        self.booth: StubServer | None = None

    def __enter__(self) -> Self:
        self.appointments.start()
        self.model.start()
        if self._with_booth:
            booth = FixtureBooth(
                appointments_url=self.appointments.base_url,
                model_url=self.model.base_url,
                followup_budget=self.followup_budget,
                end_check=self._end_check,
                defects=self._defects,
            )
            self.booth = StubServer(booth).start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        servers = [server for server in (self.booth, self.model, self.appointments) if server is not None]
        with ThreadPoolExecutor(max_workers=len(servers)) as pool:
            list(pool.map(lambda server: server.stop(), servers))

    @property
    def booth_url(self) -> str:
        if self.booth is None:
            raise RuntimeError("this stack runs no fixture booth")
        return self.booth.base_url

    def plan(self, persona_id: str) -> IdentityPlan:
        return self._plans[persona_id]

    def spare_tc(self) -> str:
        """A generated number no stand-in knows."""
        return self._spare

    def env(self, persona: Persona, *, booth_url: str | None = None) -> RunEnv:
        url = booth_url or self.booth_url
        reader = FixtureRows(url) if booth_url is None else None
        env = RunEnv(
            persona=persona,
            plan=self._plans[persona.id],
            booth_url=url,
            mode=self.mode,
            round_id=self.round_id,
            followup_budget=self.followup_budget,
        )
        if reader is not None:
            env.rows = reader
            env.planter = reader
        return env

    def run_all(self, *, parallel: int = 1) -> list[RunResult]:
        def one(persona: Persona) -> RunResult:
            return PersonaRunner(self.env(persona)).run()

        with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
            return list(pool.map(one, self.personas))

    def assert_ceilings_respected(self) -> None:
        for server in (self.appointments, self.model, self.booth):
            if server is not None:
                server.stub.assert_ceiling_respected()

    def write_file(self, folder: Path) -> Path:
        """Where the stack listens, for ``simctl agent`` steps in other processes. Holds no identity."""
        path = folder / "stack.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {
            "seed": self.seed,
            "personas": [p.id for p in self.personas],
            "booth_url": self.booth.base_url if self.booth else None,
            "appointments_url": self.appointments.base_url,
            "model_url": self.model.base_url,
            "followup_budget": self.followup_budget,
            "round": self.round_id,
            "date": dt.datetime.now(TZ).date().isoformat(),
        }
        path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        return path
