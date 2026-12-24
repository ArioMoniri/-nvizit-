"""The pod under test: the API in the on-prem profile with the real engine, the signed packs and form
maps, the stand-in appointment server and an inference double that speaks the note, story and ICD
lanes. Every identity is generated at run time; no identity number is written here."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import asyncpg
import httpx
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.identities import (
    IdentityGenerator,
    SyntheticAppointment,
    SyntheticCase,
    SyntheticPerson,
)
from onvizit_protocols import PackRegistry, SessionEngine, icd_tables

from onvizit_api.app import create_app
from onvizit_api.appointments import STUB_FIELD_MAP, HttpAppointmentLookup
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from onvizit_api.model_text import local_template
from tests.conftest import client_for, make_settings
from tests.stubs import InferenceDouble, network

ROOT = Path(__file__).resolve().parents[3]
PACKS = ROOT / "content" / "packs"
CODES = ROOT / "knowledge" / "codes"  # the small synthetic table set
SCHEMAS = ROOT / "docs" / "contracts" / "schemas"
TZ = dt.timezone(dt.timedelta(hours=3))
TEXT_HASH = "a" * 64
DEPARTMENTS = {
    "dahiliye": "Dahiliye",
    "kadin_dogum": "Kadın Hastalıkları ve Doğum",
    "pediatri": "Çocuk Sağlığı ve Hastalıkları",
}


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


@dataclass
class PodInference(InferenceDouble):
    """The inference double plus the three lanes of the write path.

    ``texts`` ``lane``: the note and story lanes answer with a text the API accepts (the signed
    sentences, marked with a prompt tag so a test can tell it from the API's own fallback); ``off``:
    they do not answer; ``slow``: they answer after ``text_delay_s``. ``icd``: ``paired`` builds the
    block from the synthetic tables (an ICD-10 and an ICD-11 code the map links), ``icd11`` an ICD-11
    code alone, ``bad`` a block the contract refuses, ``off`` no answer."""

    texts: str = "off"
    text_delay_s: float = 0.0
    icd: str = "paired"
    icd_requests: list[dict[str, Any]] = field(default_factory=list)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in ("/internal/note", "/internal/story"):
            body = json.loads(request.content)
            self.calls.append((path, body))
            if self.texts == "off":
                return httpx.Response(503, json={"error": {"code": "unavailable"}})
            if self.texts == "slow":
                import asyncio

                # ``text_delay_s`` seconds, or until a test sets it back to 0 (the model done thinking).
                started = asyncio.get_running_loop().time()
                while self.text_delay_s and asyncio.get_running_loop().time() - started < self.text_delay_s:
                    await asyncio.sleep(0.05)
            kind = path.rsplit("/", 1)[1]
            sheet = {"facts": body["facts"], "templates": body["templates"]}
            out = local_template(kind, sheet, body["identifiers"])
            out["prompt"] = f"{kind}.v1"
            if kind == "note":
                out["note"] = {**out["note"], "prompt": "note.v1"}
            return httpx.Response(200, json=out)
        if path == "/internal/icd":
            body = json.loads(request.content)
            self.calls.append((path, body))
            self.icd_requests.append(body)
            if self.icd == "off":
                return httpx.Response(503, json={"error": {"code": "unavailable"}})
            return httpx.Response(200, json={"icd_suggestions": self.block(body), "run_id": body["run_id"]})
        return await super().handle(request)

    def block(self, body: dict[str, Any]) -> dict[str, Any]:
        tables = icd_tables.load(CODES)
        complaint = [
            f["id"] for f in body["facts"] if f["role"] == "complaint" and f["polarity"] == "present"
        ]
        ten = tables.lookup("icd10", "R07.4")
        assert ten is not None
        eleven = tables.lookup("icd11", tables.mapped("R07.4")[0])
        assert eleven is not None and eleven.uri
        item: dict[str, Any] = {
            "icd10": {"code": ten.code, "title": ten.title},
            "icd11": {"code": eleven.code, "title": eleven.title, "uri": eleven.uri},
            "mapped": True,
            "group": "symptom",
            "level": "leaf",
            "side": "",
            "fact_ids": complaint[:2] or ["chief_complaint"],
        }
        editions = dict(tables.editions)
        if self.icd == "icd11":
            item |= {"icd10": None, "mapped": False}
            editions.pop("icd10", None)
        if self.icd == "bad":
            item["icd11"].pop("uri")
        return {
            "status": "ok",
            "kind": "suggestion",
            "tables": editions,
            "council": {
                "seats": body["seats"],
                "answered": body["seats"],
                "quorum": body["quorum"],
                "run_id": body["run_id"],
                "tally": [],
            },
            "items": [item],
        }


def person(gen: IdentityGenerator, *, age: int, sex: str, **names: str) -> SyntheticPerson:
    day = today()
    made = gen.person(on=day)
    birth = day.replace(year=day.year - age, day=min(day.day, 28))
    return dataclasses.replace(made, age_years=age, sex=sex, birth_date=birth, **names)


def appointment(gen: IdentityGenerator, department: str, name: str | None = None) -> SyntheticAppointment:
    made = gen.appointment(on=today())
    return dataclasses.replace(
        made, department_code=department, department_name=name or DEPARTMENTS.get(department, department)
    )


def case(
    gen: IdentityGenerator, *departments: str, age: int = 47, sex: str = "F", **names: str
) -> SyntheticCase:
    return SyntheticCase(
        scenario="single" if len(departments) == 1 else "multiple",
        person=person(gen, age=age, sex=sex, **names),
        appointments=tuple(appointment(gen, d) for d in departments),
    )


def safe_value(question: dict[str, Any]) -> Any:
    kind = question["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return question["options"][0]["code"]
    if kind == "multi_choice":
        return [question["options"][0]["code"]]
    if kind in ("number", "scale"):
        return question.get("min") if question.get("min") is not None else 1
    return "Ek bilgim yok."


async def drive(
    client: httpx.AsyncClient,
    sid: str,
    state: dict[str, Any],
    answers: dict[str, Any] | None = None,
    until: str | None = None,
    asked: list[str] | None = None,
) -> dict[str, Any]:
    answers = answers or {}
    n = len(asked or [])
    for _ in range(200):
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        place = state.get("localise")
        if place:
            # RB-58/59/60 (signed, on): the place question, answered as a patient taps the first offered
            # region (or confirms a told one); a question the place opened is answered "no".
            body: dict[str, Any] = {"area": place["area"], "question_id": place["question_id"]}
            if place["kind"] == "question":
                body["value"] = "no"
            else:
                body["codes"] = place["preset"] or [place["regions"][0]["code"]]
            r = await client.post(f"/api/v1/sessions/{sid}/localise", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        question = state["question"]
        if question["item_id"] == until:
            break
        n += 1
        if asked is not None:
            asked.append(question["item_id"])
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": question["item_id"],
                "value": answers.get(question["item_id"], safe_value(question)),
                "mode": "typed",
                "client_ts": f"t{n}",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
    return state


class Pod:
    def __init__(self, app: Any, client: httpx.AsyncClient, stub: AppointmentStub, dsn: str) -> None:
        self.app, self.client, self.stub, self.dsn = app, client, stub, dsn
        self.services = app.state.services
        self.inference: PodInference = app.state.test_inference
        self.asked: list[str] = []

    def wire(self, wire: httpx.AsyncClient) -> None:
        self.services.lookup.adapter = HttpAppointmentLookup(
            "http://stub.invalid" + LOOKUP_PATH, client=wire, field_map=STUB_FIELD_MAP
        )

    # ── the booth's calls, in order ────────────────────────────────────────────────────────────────

    async def lookup(self, tc: str) -> dict[str, Any]:
        r = await self.client.post("/api/v1/booth/lookup", json={"tc": tc})
        assert r.status_code == 200, r.status_code
        return r.json()

    async def session(self, lookup_id: str, choice_id: str = "c1", **body: Any) -> httpx.Response:
        return await self.client.post(
            "/api/v1/booth/sessions",
            json={"lookup_id": lookup_id, "choice_id": choice_id, "confirmed": True, **body},
        )

    async def consent(self, sid: str, scopes: list[str] | None = None) -> dict[str, Any]:
        scopes = scopes or [HEALTH_DATA, AI_CROSS_BORDER]
        r = await self.client.post(
            f"/api/v1/sessions/{sid}/consent",
            json={
                "terms_version": "kvkk-2026-01",
                "scopes": scopes,
                "text_sha256": dict.fromkeys(scopes, TEXT_HASH),
            },
        )
        assert r.status_code == 200, r.text
        return r.json()

    async def begin(
        self, tc: str, choice_id: str = "c1", scopes: list[str] | None = None, **body: Any
    ) -> tuple[str, dict[str, Any]]:
        """Lookup, the confirmed appointment and the consent: the session at its first question step."""
        found = await self.lookup(tc)
        r = await self.session(found["lookup_id"], choice_id, **body)
        assert r.status_code == 201, r.text
        sid = r.json()["session_id"]
        return sid, await self.consent(sid, scopes)

    async def narrate(self, sid: str, text: str = "Birkaç gündür göğsümde ağrı var.") -> dict[str, Any]:
        r = await self.client.post(
            f"/api/v1/sessions/{sid}/narrative", json={"text": text, "source": "typed", "done": True}
        )
        assert r.status_code == 200, r.text
        return r.json()

    async def answer(self, sid: str, item_id: str, value: Any, n: int) -> dict[str, Any]:
        r = await self.client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": item_id, "value": value, "mode": "typed", "client_ts": f"t{n}"},
        )
        assert r.status_code == 200, r.text
        return r.json()

    async def drive(
        self, sid: str, state: dict[str, Any], answers: dict[str, Any] | None = None, until: str | None = None
    ) -> dict[str, Any]:
        """Answer every question (``answers`` first, a safe value otherwise) and pass the end check.
        With ``until``, stop when that item is the question on screen."""
        return await drive(self.client, sid, state, answers, until, self.asked)

    async def interview(
        self, tc: str, answers: dict[str, Any] | None = None, **begin: Any
    ) -> tuple[str, dict[str, Any]]:
        sid, state = await self.begin(tc, **begin)
        assert state["screen"] == "narrative", state["screen"]
        state = await self.narrate(sid)
        return sid, await self.drive(sid, state, answers)

    async def story(self, sid: str) -> httpx.Response:
        """The read-back, as the booth gets it: while the note and the story are being made in the background
        (``story_not_ready``) it asks again once they are in."""
        r = await self.client.get(f"/api/v1/sessions/{sid}/story")
        for _ in range(3):
            if r.status_code != 409 or (r.json().get("error") or {}).get("code") != "story_not_ready":
                break
            # The writer task, not ``_writing``: that is cleared before the texts are stored (a 409 in between).
            if not self.services.previsit._writers:  # noqa: SLF001 - nothing being made: the answer stands
                break
            # The texts being written, not the other background work (decision 207's late model note).
            await self.services.previsit.drain_writes()
            r = await self.client.get(f"/api/v1/sessions/{sid}/story")
        return r

    async def decide(self, sid: str, story_sha256: str, decision: str = "approved") -> httpx.Response:
        return await self.client.post(
            f"/api/v1/sessions/{sid}/story/decision",
            json={"decision": decision, "story_sha256": story_sha256},
        )

    async def settle(self) -> None:
        """Let the background work finish (the ICD suggestions and the write that follows them)."""
        await self.services.previsit.drain()

    # ── the database, as the owner's service reads it ──────────────────────────────────────────────

    async def fetch(self, sql: str, *args: Any) -> list[asyncpg.Record]:
        conn = await asyncpg.connect(self.dsn)
        try:
            return await conn.fetch(sql, *args)
        finally:
            await conn.close()

    async def execute(self, sql: str, *args: Any) -> None:
        conn = await asyncpg.connect(self.dsn)
        try:
            await conn.execute(sql, *args)
        finally:
            await conn.close()

    async def row(self, tc: str, appointment_id: str | None = None) -> asyncpg.Record:
        await self.services.previsit.drain_writes()  # booth latency: the end texts, made in the background
        rows = await self.fetch(
            "SELECT * FROM previsit_record WHERE tc = $1 AND ($2::text IS NULL OR appointment_id = $2)",
            tc,
            appointment_id,
        )
        assert len(rows) == 1, len(rows)
        return rows[0]

    async def revisions(self, tc: str) -> list[asyncpg.Record]:
        await self.services.previsit.drain_writes()
        return await self.fetch(
            "SELECT r.* FROM previsit_revision r JOIN previsit_record p ON p.id = r.previsit_id"
            " WHERE p.tc = $1 ORDER BY r.revision",
            tc,
        )

    async def set_setting(self, key: str, value: Any) -> None:
        """A runtime setting as the admin panel stores it, read by the api at once (no 15 s cache)."""
        await self.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ($1, $2::jsonb, 1, now(), 'test')"
            " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, version = runtime_settings.version + 1",
            key,
            json.dumps(value),
        )
        if self.services.live is not None:
            self.services.live._values = None  # noqa: SLF001 - the next read sees the new value

    async def enable_icd(self) -> None:
        await self.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ('icd.enabled', 'true'::jsonb, 1, now(), 'test')"
        )


async def pods(db_url: str, raw_dsn: str, tmp_path: Any, issuer: Any) -> AsyncIterator[Any]:
    """The body of the ``pod_factory`` fixture (tests/conftest.py): ``make(*cases, **settings)``."""
    opened: list[Any] = []
    registry = PackRegistry.load(PACKS)

    # The shipped, signed localisation (tests/conftest.py loads it off for every other suite).
    from onvizit_protocols.localisation import LOCALISATION_FILE, load_localisation

    signed_place = load_localisation(PACKS.parent / "overlays" / LOCALISATION_FILE)

    def make(
        *cases: Any, inference: PodInference | None = None, localise: bool = False, **overrides: Any
    ) -> Pod:
        """``localise``: keep the signed localisation (RB-58/59/60, on by default on the pod); the other
        suites test their own steps without the place question in between."""
        registry.localisation = signed_place if localise else None
        double = inference or PodInference()
        net = network(issuer, double)
        overrides.setdefault("deployment", "onprem")
        overrides.setdefault("keycloak_admin_client_id", "")
        overrides.setdefault("appointments_adapter", "http")
        overrides.setdefault("appointments_url", "http://127.0.0.1:8090/lookup")
        overrides.setdefault("previsit_retry_interval_s", 0.0)
        overrides.setdefault("decision_model", False)  # the pod's own default
        app = create_app(
            make_settings(db_url, tmp_path, packs_dir=str(PACKS), **overrides),
            engine=SessionEngine(registry),
            registry=registry,
            http_client=net,
            telemetry=False,
        )
        app.state.test_inference = double
        stub = AppointmentStub(cases=list(cases))
        wire = httpx.AsyncClient(transport=httpx.ASGITransport(app=stub.asgi))
        client = client_for(app)
        pod = Pod(app, client, stub, raw_dsn)
        pod.wire(wire)
        opened.append((app, net, wire, client))
        return pod

    yield make
    from onvizit_api.booth_service import drain_late

    await drain_late()  # a cut story reading merged in the background (site round 6)
    for app, net, wire, client in opened:
        await app.state.services.reply_extractions.close()
        await app.state.services.streamed_turns.close()
        await app.state.services.prefetch.close()
        await app.state.services.previsit.drain()
        await client.aclose()
        await wire.aclose()
        await app.state.services.db_engine.dispose()
        await net.aclose()
