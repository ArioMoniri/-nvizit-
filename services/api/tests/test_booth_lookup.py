"""RB-19: ``POST /booth/lookup`` (TC only), the lookup ticket, the per-kiosk limits and the reject
endpoint (docs/contracts/onprem-v1.md section 5.3), against the wave-1 stand-in appointment server.

Every identity number is generated at run time; none is written here, and none is paired with a name.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
import pytest_asyncio
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.identities import SCENARIOS, IdentityGenerator, SyntheticCase

from onvizit_api.appointments import STUB_FIELD_MAP, HttpAppointmentLookup
from onvizit_api.booth_lookup import RateLimiter, lookup_limits
from onvizit_api.config import Settings
from tests import flows
from tests.conftest import client_for, make_settings

pytestmark = pytest.mark.integration

TZ = dt.timezone(dt.timedelta(hours=3))
DAY = dt.date(2031, 3, 4)
NOON = dt.datetime.combine(DAY, dt.time(9, 0), tzinfo=TZ)
URL = "/api/v1/booth/lookup"
ELEVEN = re.compile(r"\d{11}")
#: A random UUID can hold 11 digits in a row (its last group is 12 hex digits): taken out before the search.
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def has_eleven(text: str) -> bool:
    """An 11-digit number (the TC number's shape) anywhere in ``text`` outside a UUID."""
    return ELEVEN.search(UUID.sub("", text)) is not None


SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "schemas"
NO_RESULT = {
    "error": {
        "code": "lookup_no_result",
        "message_tr": "Randevunuzu bulamadık. Lütfen danışmaya başvurun.",
        "retryable": False,
    }
}


class Clock:
    def __init__(self) -> None:
        self.at = NOON

    def __call__(self) -> dt.datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += dt.timedelta(seconds=seconds)


class Booth:
    def __init__(self, app: Any, client: httpx.AsyncClient, stub: AppointmentStub, clock: Clock) -> None:
        self.app, self.client, self.stub, self.clock = app, client, stub, clock
        self.service = app.state.services.lookup

    def case(self, scenario: str) -> SyntheticCase:
        return next(c for c in self.stub.cases if c.scenario == scenario)

    async def lookup(self, tc: str, **kw: Any) -> httpx.Response:
        return await self.client.post(URL, json={"tc": tc}, **kw)


@pytest_asyncio.fixture
async def booth_factory(app_factory):
    clients: list[httpx.AsyncClient] = []

    def make(**overrides: Any) -> Booth:
        # A loopback example address; the adapter built from it is replaced below by one wired to the
        # stand-in server in process, so nothing is dialled.
        overrides.setdefault("appointments_adapter", "http")
        overrides.setdefault("appointments_url", "http://127.0.0.1:8090" + LOOKUP_PATH)
        app = app_factory(**overrides)
        gen = IdentityGenerator(seed=1903)
        stub = AppointmentStub(cases=[gen.case(scenario, on=DAY) for scenario in SCENARIOS])
        wire = httpx.AsyncClient(transport=httpx.ASGITransport(app=stub.asgi))
        clock = Clock()
        service = app.state.services.lookup
        service.adapter = HttpAppointmentLookup(
            "http://stub.invalid" + LOOKUP_PATH, client=wire, field_map=STUB_FIELD_MAP
        )
        service.now = clock
        client = client_for(app)
        clients.extend([wire, client])
        return Booth(app, client, stub, clock)

    yield make
    for c in clients:
        await c.aclose()


@pytest_asyncio.fixture
async def booth(booth_factory) -> Booth:
    return booth_factory()


async def _fetch(dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def _audit(dsn: str) -> list[dict[str, Any]]:
    rows = await _fetch(
        dsn,
        "SELECT actor_sub, actor_realm, action, target_type, target_id, details FROM audit_log"
        " WHERE stream = 'data_access.v1' ORDER BY id",
    )
    return [{**dict(r), "details": json.loads(r["details"])} for r in rows]


# ---------------------------------------------------------------------------------------------------------
# found
# ---------------------------------------------------------------------------------------------------------


async def test_one_appointment_comes_back_for_the_verification_screen(booth, raw_dsn):
    case = booth.case("single")
    appt = case.appointments[0]
    r = await booth.lookup(case.person.tc)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"lookup_id", "expires_at", "appointments"}
    uuid.UUID(body["lookup_id"])
    assert dt.datetime.fromisoformat(body["expires_at"]) == NOON + dt.timedelta(seconds=600)
    assert body["appointments"] == [
        {
            "choice_id": "c1",
            "display_name": f"{case.person.first_name} {case.person.last_name}",
            "sex": case.person.sex,
            "age_years": case.person.age_years,
            "department": appt.department_name,
            "doctor": appt.doctor_name,
            "date": DAY.isoformat(),
            "time": appt.starts_at.strftime("%H:%M"),
            "existing": None,
        }
    ]
    # the answer never repeats the number and never carries a row id
    assert case.person.tc not in r.text and not has_eleven(r.text)
    assert "id" not in body["appointments"][0] and "appointment_id" not in r.text


async def test_the_answer_matches_the_contract_schema(booth):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((SCHEMAS / "booth-lookup-response.schema.json").read_text(encoding="utf-8"))
    for scenario in ("single", "multiple", "no_time", "bare"):
        r = await booth.lookup(booth.case(scenario).person.tc)
        jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(r.json())


async def test_all_appointments_of_the_day_come_back_in_order(booth):
    case = booth.case("multiple")
    body = (await booth.lookup(case.person.tc)).json()
    got = body["appointments"]
    assert [a["choice_id"] for a in got] == ["c1", "c2", "c3"]
    assert [a["doctor"] for a in got] == [a.doctor_name for a in case.appointments]
    assert [a["department"] for a in got] == [a.department_name for a in case.appointments]
    assert [a["time"] for a in got] == [a.starts_at.strftime("%H:%M") for a in case.appointments]
    assert {a["display_name"] for a in got} == {f"{case.person.first_name} {case.person.last_name}"}


async def test_the_ticket_holds_every_identifier_for_ten_minutes(booth, raw_dsn):
    case = booth.case("multiple")
    body = (await booth.lookup(case.person.tc)).json()
    (row,) = await _fetch(raw_dsn, "SELECT id, kiosk_id, tc, result, expires_at FROM lookup_ticket")
    assert str(row["id"]) == body["lookup_id"]
    assert row["tc"] == case.person.tc
    assert row["kiosk_id"].startswith("addr:")
    assert row["expires_at"] == NOON + dt.timedelta(seconds=600)
    choices = json.loads(row["result"])["choices"]
    assert [c["choice_id"] for c in choices] == ["c1", "c2", "c3"]
    for choice, appt in zip(choices, case.appointments, strict=True):
        doc = choice["identifiers"]
        assert doc["schema"] == "onvizit.identifiers/1"
        assert doc["appointment_id"] == appt.appointment_id
        assert doc["patient"]["patient_id"] == case.person.patient_id
        assert doc["patient"]["birth_date"] == case.person.birth_date.isoformat()
        assert doc["department"] == {"name": appt.department_name, "code": appt.department_code}
        assert doc["doctor"] == {"name": appt.doctor_name, "id": appt.doctor_id}
        assert doc["extra"] == appt.identifiers  # unknown keys of the service are kept
    # the open ticket is what a session is later created from, bound to the kiosk that asked
    ticket = await _open(booth, body["lookup_id"], row["kiosk_id"])
    assert ticket is not None and ticket.tc == case.person.tc
    assert ticket.choice("c2")["identifiers"]["appointment_id"] == case.appointments[1].appointment_id
    assert ticket.choice("c9") is None
    assert await _open(booth, body["lookup_id"], "addr:192.0.2.77") is None


async def _open(booth: Booth, lookup_id: str, kiosk: str) -> Any:
    async with booth.app.state.services.sessionmaker() as db, db.begin():
        return await booth.service.open_ticket(db, uuid.UUID(lookup_id), kiosk)


async def test_a_ticket_expires_and_is_swept(booth, raw_dsn):
    first = (await booth.lookup(booth.case("single").person.tc)).json()
    (row,) = await _fetch(raw_dsn, "SELECT kiosk_id FROM lookup_ticket")
    booth.clock.advance(599)
    assert await _open(booth, first["lookup_id"], row["kiosk_id"]) is not None
    booth.clock.advance(2)
    assert await _open(booth, first["lookup_id"], row["kiosk_id"]) is None
    # the next lookup sweeps it; only the new ticket is left
    second = (await booth.lookup(booth.case("bare").person.tc)).json()
    rows = await _fetch(raw_dsn, "SELECT id FROM lookup_ticket")
    assert [str(r["id"]) for r in rows] == [second["lookup_id"]]


async def test_the_ticket_lifetime_is_a_setting(booth_factory):
    booth = booth_factory(lookup_ticket_ttl_s=90)
    body = (await booth.lookup(booth.case("single").person.tc)).json()
    assert dt.datetime.fromisoformat(body["expires_at"]) == NOON + dt.timedelta(seconds=90)


# ---------------------------------------------------------------------------------------------------------
# no result: one answer for every reason
# ---------------------------------------------------------------------------------------------------------


async def test_no_match_and_unavailable_give_the_same_answer_and_the_audit_says_which(booth, raw_dsn):
    answers = []
    answers.append(await booth.lookup(IdentityGenerator(seed=5).tc()))  # unknown number
    answers.append(await booth.lookup(booth.case("none").person.tc))  # known, no appointment today
    known = booth.case("single").person.tc
    booth.stub.faults.set("error", times=1)
    answers.append(await booth.lookup(known))
    booth.stub.faults.set("malformed", times=1)
    answers.append(await booth.lookup(known))
    booth.stub.faults.error_status = 401
    booth.stub.faults.set("error", times=1)
    answers.append(await booth.lookup(known))
    for r in answers:
        assert r.status_code == 404
        assert r.json() == NO_RESULT
    assert {r.headers.get("content-length") for r in answers} == {answers[0].headers["content-length"]}
    audit = await _audit(raw_dsn)
    assert [a["details"]["outcome"] for a in audit] == [
        "no_match",
        "no_match",
        "unavailable",
        "bad_response",
        "unauthorized",
    ]
    assert await _fetch(raw_dsn, "SELECT 1 FROM lookup_ticket") == []


async def test_a_number_that_fails_the_checksum_never_reaches_a_query(booth_factory, raw_dsn):
    booth = booth_factory(lookup_rate_per_kiosk_per_min=60)  # refused attempts count towards the limit
    good = booth.case("single").person.tc
    wrong = good[:-1] + str((int(good[-1]) + 1) % 10)
    for value in (wrong, good[:10], good + "1", "0" + good[1:], " " + good[1:], "abcdefghijk"):
        r = await booth.lookup(value)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "tc_invalid"
        assert value not in r.text
    for value in (None, int(good), ["x"]):  # not text: refused by the schema, nothing echoed
        r = await booth.client.post(URL, json={"tc": value})
        assert r.status_code == 422 and not has_eleven(r.text)
    assert booth.stub.stats.requests == 0
    assert await _audit(raw_dsn) == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM lookup_ticket") == []


async def test_the_number_is_only_accepted_in_the_body(booth):
    tc = booth.case("single").person.tc
    assert (await booth.client.get(URL, params={"tc": tc})).status_code == 405
    assert (await booth.client.post(URL, params={"tc": tc})).status_code == 422
    assert booth.stub.stats.requests == 0


# ---------------------------------------------------------------------------------------------------------
# existing rows
# ---------------------------------------------------------------------------------------------------------


async def _row(dsn: str, case: SyntheticCase, index: int, status: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        row_id = await conn.fetchval(
            "INSERT INTO previsit_record (tc, appointment_id, visit_date) VALUES ($1, $2, $3) RETURNING id",
            case.person.tc,
            case.appointments[index].appointment_id,
            DAY,
        )
        if status == "empty":
            return
        session = uuid.uuid4()
        if status == "in_progress":
            await conn.execute(
                "UPDATE previsit_record SET status = 'in_progress', session_id = $2 WHERE id = $1",
                row_id,
                session,
            )
            return
        content = {
            "schema": "onvizit.previsit/1",
            "form_map_version": "t",
            "complaint": {"f1": "x"},
            "story": {"f2": "y"},
            "pain": {"f3": ""},
            "_onvizit": {"sources": {}},
        }
        written = NOON - dt.timedelta(minutes=20)
        await conn.execute(
            "INSERT INTO previsit_revision (previsit_id, revision, session_id, change_kind, content_json,"
            " html, red, content_sha256, written_on, written_at)"
            " VALUES ($1, 1, $2, 'initial', $3::jsonb, '<html></html>', false, repeat('0', 64), $4, $5)",
            row_id,
            session,
            json.dumps(content),
            DAY,
            written,
        )
        await conn.execute(
            "UPDATE previsit_record SET status = 'filled', revision = 1, session_id = $2,"
            " content_json = $3::jsonb, html = '<html></html>', written_on = $4, written_at = $5"
            " WHERE id = $1",
            row_id,
            session,
            json.dumps(content),
            DAY,
            written,
        )
    finally:
        await conn.close()


async def test_an_existing_filled_row_is_reported_and_the_service_is_called_once(booth, raw_dsn):
    case = booth.case("multiple")
    await _row(raw_dsn, case, 0, "filled")
    await _row(raw_dsn, case, 1, "empty")
    await _row(raw_dsn, case, 2, "in_progress")
    r = await booth.lookup(case.person.tc)
    assert r.status_code == 200, r.text
    first, second, third = r.json()["appointments"]
    assert first["existing"] == {
        "status": "filled",
        "written_at": (NOON - dt.timedelta(minutes=20)).isoformat(),
        "revision": 1,
        "parts": ["complaint", "story"],  # parts that hold something; never their content
        "state": "complete",  # owner rules of 24 Dec 2026: the booth says done, finish or redo
    }
    assert second["existing"] is None  # a row with identifiers or context only is not "existing"
    assert third["existing"] == {
        "status": "in_progress",
        "written_at": None,
        "revision": 0,
        "parts": [],
        "state": "open",  # owner rules of 24 Dec 2026: the booth goes on with it
    }
    assert booth.stub.lookups_for(case.person.tc) == 1
    (audit,) = await _audit(raw_dsn)
    assert audit["details"] == {"outcome": "found", "appointments": 3, "existing": 2}
    # the row id stays in the database
    ids = [str(r["id"]) for r in await _fetch(raw_dsn, "SELECT id FROM previsit_record")]
    assert not any(i in r.text for i in ids)


async def test_a_row_of_another_day_is_not_reported(booth, raw_dsn):
    case = booth.case("single")
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(
            "INSERT INTO previsit_record (tc, appointment_id, visit_date, status, session_id)"
            " VALUES ($1, $2, $3, 'in_progress', $4)",
            case.person.tc,
            case.appointments[0].appointment_id,
            DAY - dt.timedelta(days=1),
            uuid.uuid4(),
        )
    finally:
        await conn.close()
    assert (await booth.lookup(case.person.tc)).json()["appointments"][0]["existing"] is None


# ---------------------------------------------------------------------------------------------------------
# limits
# ---------------------------------------------------------------------------------------------------------


async def test_the_per_kiosk_limit_is_reached_and_released(booth_factory, raw_dsn):
    booth = booth_factory(lookup_rate_per_kiosk_per_min=2)
    tc = booth.case("single").person.tc
    assert (await booth.lookup(tc)).status_code == 200
    booth.clock.advance(10)
    assert (await booth.lookup(IdentityGenerator(seed=6).tc())).status_code == 404  # counts as well
    limited = await booth.lookup(tc)
    assert limited.status_code == 429
    # The admin panel's reference code (tests/test_kiosk_errors.py); the rest of the answer is unchanged.
    answer = limited.json()
    assert re.fullmatch(r"B-[0-9A-HJKMNP-TV-Z]{4}", answer["error"].pop("reference"))
    assert answer == {
        "error": {
            "code": "lookup_rate_limited",
            "message_tr": "Çok fazla deneme yapıldı. Lütfen biraz bekleyip yeniden deneyin.",
            "retryable": True,
        }
    }
    assert limited.headers["retry-after"] == "50"
    assert booth.stub.stats.requests == 2  # a limited lookup reaches neither the service nor the audit
    assert len(await _audit(raw_dsn)) == 2
    booth.clock.advance(49)
    assert (await booth.lookup(tc)).status_code == 429
    booth.clock.advance(2)
    assert (await booth.lookup(tc)).status_code == 200


async def test_another_kiosk_is_not_held_back(booth_factory):
    booth = booth_factory(lookup_rate_per_kiosk_per_min=1)
    tc = booth.case("single").person.tc
    # behind the pod's gateway the kiosk is the address the gateway wrote
    one, two = {"x-forwarded-for": "192.0.2.10"}, {"x-forwarded-for": "192.0.2.11"}
    wire = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=booth.app, client=("127.0.0.1", 5000)),
        base_url="https://testserver",
    )
    async with wire:
        assert (await wire.post(URL, json={"tc": tc}, headers=one)).status_code == 200
        assert (await wire.post(URL, json={"tc": tc}, headers=one)).status_code == 429
        assert (await wire.post(URL, json={"tc": tc}, headers=two)).status_code == 200


async def _set(app: Any, key: str, value: Any) -> None:
    from onvizit_api import settings_store
    from onvizit_api.auth import Principal

    who = Principal(sub="op", realm="ops", roles=frozenset({"platform_operator"}))
    async with app.state.services.sessionmaker() as db, db.begin():
        version = (await settings_store.snapshot(db)).version
        await settings_store.put(db, key, value, expected_version=version, actor=who)


async def test_a_busy_kiosk_gets_its_own_limit_from_the_panel_and_the_others_keep_theirs(booth_factory):
    """Owner ask (round 1): 60 an hour per kiosk may be too low for a busy polyclinic kiosk at 08:30. The
    panel sets a kiosk's own limits (``lookup.kiosk_limits``); the limit stays on, the defaults stand."""
    booth = booth_factory()
    tc = booth.case("single").person.tc
    busy, quiet = {"x-forwarded-for": "192.0.2.10"}, {"x-forwarded-for": "192.0.2.11"}
    wire = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=booth.app, client=("127.0.0.1", 5000)),
        base_url="https://testserver",
    )
    await _set(booth.app, "lookup.kiosk_limits", {"addr:192.0.2.10": {"per_min": 7, "per_hour": 8}})
    async with wire:
        for n in range(7):
            assert (await wire.post(URL, json={"tc": tc}, headers=busy)).status_code == 200, n
        assert (await wire.post(URL, json={"tc": tc}, headers=busy)).status_code == 429  # its own 7/min
        for _ in range(5):  # the default 5 a minute for every other kiosk
            assert (await wire.post(URL, json={"tc": tc}, headers=quiet)).status_code == 200
        assert (await wire.post(URL, json={"tc": tc}, headers=quiet)).status_code == 429
        booth.clock.advance(61)
        assert (await wire.post(URL, json={"tc": tc}, headers=busy)).status_code == 200  # 8 in the hour
        assert (await wire.post(URL, json={"tc": tc}, headers=busy)).status_code == 429
        # The limit for every kiosk, changed in the panel, applies at once (it was never read before).
        await _set(booth.app, "lookup.rate_per_kiosk_per_min", 6)
        assert (await wire.post(URL, json={"tc": tc}, headers=quiet)).status_code == 200


def test_a_kiosk_s_own_limits_are_bounded_and_never_switch_the_limit_off():
    from onvizit_api import settings_registry as reg

    good = {"addr:10.0.0.21": {"per_min": 10, "per_hour": 200}, "device:0193d2c4-7a10": {"per_hour": 1000}}
    assert reg.validate("lookup.kiosk_limits", good) == good
    for bad in (
        {"addr:10.0.0.21": {"per_min": 0}},
        {"addr:10.0.0.21": {"per_min": 61}},
        {"addr:10.0.0.21": {"per_hour": 1001}},
        {"addr:10.0.0.21": {}},
        {"addr:10.0.0.21": {"per_day": 5}},
        {"addr:10.0.0.21": {"per_min": True}},
        {"10.0.0.21": {"per_min": 5}},
        {"addr:10.0.0.21": {"per_min": None}},
    ):
        with pytest.raises(reg.SettingRefused):
            reg.validate("lookup.kiosk_limits", bad)
    assert reg.defaults()["lookup.kiosk_limits"] == {}


async def test_kiosks_on_the_ssh_tunnel_are_told_apart_by_their_label(booth_factory):
    """Through the tunnel every kiosk is the pod's own loopback address: the gateway's per-browser label
    keeps them apart. No label, or the label off the tunnel, counts by the address."""
    booth = booth_factory(lookup_rate_per_kiosk_per_min=1)
    tc = booth.case("single").person.tc
    tunnel = {"x-onvizit-listener": "loopback-http", "x-forwarded-for": "127.0.0.1"}
    one = {**tunnel, "cookie": "onvizit_kiosk=kiosk-one-0123456789"}
    two = {**tunnel, "cookie": "onvizit_kiosk=kiosk-two-0123456789"}
    wire = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=booth.app, client=("127.0.0.1", 5000)),
        base_url="http://localhost:8080",
    )
    async with wire:
        assert (await wire.post(URL, json={"tc": tc}, headers=one)).status_code == 200
        assert (await wire.post(URL, json={"tc": tc}, headers=one)).status_code == 429
        assert (await wire.post(URL, json={"tc": tc}, headers=two)).status_code == 200
        # A malformed label, or none, counts by the one shared address.
        bad = {**tunnel, "cookie": "onvizit_kiosk=x"}
        assert (await wire.post(URL, json={"tc": tc}, headers=bad)).status_code == 200
        assert (await wire.post(URL, json={"tc": tc}, headers=tunnel)).status_code == 429
    outside = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=booth.app, client=("192.0.2.60", 5000)),
        base_url="https://testserver",
    )
    async with outside:
        # Off the tunnel the label is ignored: the address counts, whatever the cookie says.
        spoofed = {**tunnel, "cookie": "onvizit_kiosk=kiosk-three-0123456789"}
        assert (await outside.post(URL, json={"tc": tc}, headers=spoofed)).status_code == 200
        spoofed = {**tunnel, "cookie": "onvizit_kiosk=kiosk-four-0123456789"}
        assert (await outside.post(URL, json={"tc": tc}, headers=spoofed)).status_code == 429


def test_rate_limiter_windows_with_an_injected_clock():
    limits = lookup_limits(
        Settings(
            env="test",
            lookup_rate_per_kiosk_per_min=2,
            lookup_rate_per_kiosk_per_hour=3,
            lookup_rate_global_per_min=4,
        )
    )
    limiter = RateLimiter()
    assert limiter.acquire("a", 0.0, limits) is None
    assert limiter.acquire("a", 1.0, limits) is None
    assert limiter.acquire("a", 2.0, limits) == pytest.approx(58.0)  # minute window
    assert limiter.acquire("a", 60.0, limits) is None  # the first one left the minute
    # the hour window: three in the hour, however spread
    assert limiter.acquire("a", 200.0, limits) == pytest.approx(3400.0)
    assert limiter.acquire("a", 3599.9, limits) is not None
    assert limiter.acquire("a", 3600.0, limits) is None
    # the global ceiling counts every kiosk together and is not charged for refused attempts
    other = RateLimiter()
    for n, kiosk in enumerate(("a", "b", "c", "d")):
        assert other.acquire(kiosk, float(n), limits) is None
    assert other.acquire("e", 10.0, limits) == pytest.approx(50.0)
    assert other.acquire("e", 59.0, limits) == pytest.approx(1.0)
    assert other.acquire("e", 60.0, limits) is None
    # kiosks that went quiet are forgotten
    other.acquire("z", 10_000.0, limits)
    assert other.tracked() == 1


def test_limit_settings_have_the_contract_defaults_and_ranges():
    s = Settings(env="test")
    assert (s.lookup_ticket_ttl_s, s.lookup_rate_per_kiosk_per_min) == (600, 5)
    assert (s.lookup_rate_per_kiosk_per_hour, s.lookup_rate_global_per_min) == (60, 120)
    assert (s.appointments_adapter, s.appointments_url, s.appointments_timeout_ms) == ("fake", "", 5000)
    assert s.appointments_field_map == {}
    for bad in (
        {"lookup_ticket_ttl_s": 59},
        {"lookup_rate_per_kiosk_per_min": 0},
        {"lookup_rate_per_kiosk_per_hour": 1001},
        {"lookup_rate_global_per_min": 10001},
        {"appointments_timeout_ms": 499},
        {"appointments_field_map": {"patient.shoe_size": "x"}},
        {"appointments_adapter": "http"},  # no address
        {"appointments_adapter": "http", "appointments_url": "ftp://127.0.0.1/x"},
        {"appointments_adapter": "http", "appointments_url": "http://8.8.8.8/x"},  # not on the pod network
    ):
        with pytest.raises(ValueError):
            Settings(env="test", **bad)
    ok = Settings(
        env="test",
        appointments_adapter="http",
        appointments_url="http://127.0.0.1:8090/v1/appointments/lookup",
        appointments_field_map=STUB_FIELD_MAP,
    )
    assert ok.appointments_field_map == STUB_FIELD_MAP


def test_the_field_map_setting_is_read_from_the_environment_as_json(monkeypatch):
    monkeypatch.setenv("ONVIZIT_APPOINTMENTS_FIELD_MAP", '{"patient.first_name": "hasta.ad"}')
    assert Settings(env="test").appointments_field_map == {"patient.first_name": "hasta.ad"}


# ---------------------------------------------------------------------------------------------------------
# reject, fallback, configuration
# ---------------------------------------------------------------------------------------------------------


async def test_this_is_not_me_deletes_the_ticket_and_creates_nothing(booth, raw_dsn):
    body = (await booth.lookup(booth.case("single").person.tc)).json()
    r = await booth.client.post(f"{URL}/{body['lookup_id']}/reject")
    assert r.status_code == 204 and r.content == b""
    assert await _fetch(raw_dsn, "SELECT 1 FROM lookup_ticket") == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM previsit_record") == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM session_projection") == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM events") == []
    audit = await _audit(raw_dsn)
    assert [a["action"] for a in audit] == ["appointment.lookup", "appointment.lookup_rejected"]
    assert audit[1]["target_type"] == "kiosk" and audit[1]["details"] == {}
    # again, or for a ticket that never existed: the same answer and no new audit row
    assert (await booth.client.post(f"{URL}/{body['lookup_id']}/reject")).status_code == 204
    assert (await booth.client.post(f"{URL}/{uuid.uuid4()}/reject")).status_code == 204
    assert len(await _audit(raw_dsn)) == 2


async def test_another_kiosk_cannot_reject_a_ticket(booth, raw_dsn):
    body = (await booth.lookup(booth.case("single").person.tc)).json()
    wire = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=booth.app, client=("127.0.0.1", 5000)),
        base_url="https://testserver",
    )
    async with wire:
        r = await wire.post(f"{URL}/{body['lookup_id']}/reject", headers={"x-forwarded-for": "192.0.2.10"})
    assert r.status_code == 204
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM lookup_ticket")) == 1


async def test_a_staff_started_session_still_works_while_the_service_is_down(booth, staff_headers):
    booth.stub.faults.set("error")
    assert (await booth.lookup(booth.case("single").person.tc)).status_code == 404
    assert await flows.start(booth.client, staff_headers)


async def test_todays_cloud_deployment_answers_no_result_and_touches_nothing(client, raw_dsn):
    r = await client.post(URL, json={"tc": IdentityGenerator(seed=8).tc()})
    assert r.status_code == 404 and r.json() == NO_RESULT
    assert (await client.post(f"{URL}/{uuid.uuid4()}/reject")).status_code == 204
    assert await _audit(raw_dsn) == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM lookup_ticket") == []


async def test_on_the_pod_an_unset_service_is_audited_as_not_configured(app_factory, raw_dsn):
    app = app_factory(deployment="onprem", keycloak_admin_client_id="")
    async with client_for(app) as c:
        r = await c.post(URL, json={"tc": IdentityGenerator(seed=8).tc()})
    assert r.status_code == 404 and r.json() == NO_RESULT
    assert [a["details"]["outcome"] for a in await _audit(raw_dsn)] == ["not_configured"]


async def test_the_in_process_double_serves_the_endpoint(app, client, raw_dsn):
    from tests.appointment_double import FakeAppointmentLookup

    tc = IdentityGenerator(seed=9).tc()
    today = dt.datetime.now(TZ).date().isoformat()
    answer = {
        "patient": {"first_name": "Deneme", "last_name": "Hasta-009", "sex": None, "birth_date": None},
        "appointments": [
            {
                "appointment_id": "RV-9",
                "date": today,
                "department": {"name": "Dahiliye"},
                "doctor": {"name": "Hekim A"},
            }
        ],
    }
    double = FakeAppointmentLookup({tc: answer})
    app.state.services.lookup.adapter = double
    app.state.services.lookup.enabled = True
    r = await client.post(URL, json={"tc": tc})
    assert r.status_code == 200, r.status_code
    (only,) = r.json()["appointments"]
    assert (only["sex"], only["age_years"], only["time"], only["date"]) == (None, None, None, today)
    assert double.calls == 1


def test_the_fake_adapter_is_refused_on_the_pod_in_production(db_url, tmp_path):
    from onvizit_api.appointments import NotConfiguredLookup, build_lookup

    onprem = dict(
        deployment="onprem",
        env="production",
        local_kek_b64="",
        local_signing_key_b64="",
        keycloak_admin_client_id="",
    )
    with pytest.raises(ValueError, match="fake"):
        make_settings(db_url, tmp_path, **onprem, appointments_adapter="fake")
    # left unset the pod still starts (staff-started sessions work); lookups answer "no result"
    unset = Settings.model_construct(env="production", deployment="onprem", appointments_adapter="fake")
    assert isinstance(build_lookup(unset, None), NotConfiguredLookup)
    assert isinstance(build_lookup(Settings(env="test"), None), NotConfiguredLookup)


async def test_an_unconfigured_lookup_is_audited_as_such(booth, raw_dsn):
    from onvizit_api.appointments import NotConfiguredLookup

    booth.service.adapter = NotConfiguredLookup()
    r = await booth.lookup(booth.case("single").person.tc)
    assert r.status_code == 404 and r.json() == NO_RESULT
    assert [a["details"]["outcome"] for a in await _audit(raw_dsn)] == ["not_configured"]


async def test_the_health_profile_names_the_adapter_and_its_last_outcome(booth, client):
    async def profile(c: httpx.AsyncClient) -> dict[str, str]:
        got = (await c.get("/healthz/profile")).json()
        return {k: v for k, v in got.items() if k.startswith("appointments")}

    none = {"appointments_last": "none", "appointments_fault": "none", "appointments_warning": "none"}
    assert await profile(client) == {"appointments": "not_configured", **none}
    assert await profile(booth.client) == {"appointments": "http", **none}
    await booth.lookup(booth.case("single").person.tc)
    # the stand-in server marks its answers: the pod is not on the real service yet
    assert await profile(booth.client) == {
        "appointments": "fake",
        "appointments_last": "found",
        "appointments_fault": "none",
        "appointments_warning": "none",
    }
    # A refused key, a refused request (body template, method) and an unreadable answer are each a
    # configuration fault of their own; the next good answer clears it.
    from onvizit_api.booth_lookup import RateLimiter

    async def after(behaviour: str, status: int = 503) -> dict[str, str]:
        booth.service.limiter = RateLimiter()  # more lookups than one kiosk may make in a minute
        booth.stub.faults.error_status = status
        booth.stub.faults.set(behaviour, times=1)
        await booth.lookup(booth.case("single").person.tc)
        return await profile(booth.client)

    for status, last, fault in (
        (403, "unauthorized", "auth"),
        (401, "unauthorized", "auth"),
        (422, "request_rejected", "request"),
        (400, "request_rejected", "request"),
    ):
        got = await after("error", status)
        assert (got["appointments_last"], got["appointments_fault"]) == (last, fault), status
    got = await after("malformed")
    assert (got["appointments_last"], got["appointments_fault"]) == ("bad_response", "response")
    assert (await after("ok"))["appointments_fault"] == "none"
    assert "stub.invalid" not in (await booth.client.get("/healthz/profile")).text


# ---------------------------------------------------------------------------------------------------------
# the number stays in two tables and nowhere else
# ---------------------------------------------------------------------------------------------------------


async def test_no_identity_number_in_logs_metrics_events_audit_or_paths(booth, raw_dsn, caplog):
    caplog.set_level(logging.DEBUG)
    seen: list[str] = []
    for scenario in ("single", "multiple", "none"):
        r = await booth.lookup(booth.case(scenario).person.tc)
        seen += [r.text, str(r.request.url), str(dict(r.headers))]
        if r.status_code == 200:
            reject = await booth.client.post(f"{URL}/{r.json()['lookup_id']}/reject")
            seen.append(str(reject.request.url))
    booth.stub.faults.set("error", times=1)
    seen.append((await booth.lookup(booth.case("single").person.tc)).text)
    bad = booth.case("single").person.tc[:-1] + "x"
    seen.append((await booth.lookup(bad)).text)
    seen.append((await booth.client.get("/metrics")).text)
    seen += booth.stub.urls
    seen.append(caplog.text)
    for table in ("audit_log", "events", "session_projection", "pii_vault"):
        rows = await _fetch(raw_dsn, f"SELECT row_to_json(t)::text AS j FROM {table} t")  # noqa: S608
        seen += [r["j"] for r in rows]
    tcs = {c.person.tc for c in booth.stub.cases}
    for text in seen:
        # No message on purpose: pytest would print the number.
        assert not any(tc in text for tc in tcs)
    assert not has_eleven(caplog.text)


def _count(metrics: str, outcome: str) -> float:
    found = re.search(rf'onvizit_api_appointment_lookups_total{{outcome="{outcome}"}} (\S+)', metrics)
    return float(found.group(1)) if found else 0.0


async def test_lookups_are_counted_by_outcome_only(booth):
    outcomes = ("found", "no_match", "unavailable", "tc_invalid", "rejected")
    before = (await booth.client.get("/metrics")).text
    found = await booth.lookup(booth.case("single").person.tc)
    await booth.client.post(f"{URL}/{found.json()['lookup_id']}/reject")
    await booth.lookup(booth.case("none").person.tc)
    booth.stub.faults.set("error", times=1)
    await booth.lookup(booth.case("single").person.tc)
    await booth.lookup("1")
    after = (await booth.client.get("/metrics")).text
    assert [_count(after, o) - _count(before, o) for o in outcomes] == [1, 1, 1, 1, 1]
    labels = set(re.findall(r"onvizit_api_appointment_lookups_total{([^}]*)}", after))
    assert all(re.fullmatch(r'outcome="[a-z_]+"', label) for label in labels)


# ---------------------------------------------------------------------------------------------------------
# a clock minutes off (the on-site pod was 634 s behind)
# ---------------------------------------------------------------------------------------------------------


async def test_the_day_follows_the_corrected_clock_near_midnight(booth):
    """This machine says 23:55 of the day before; the offset in use (634 s) says 00:05 of the visit day."""
    from types import SimpleNamespace

    from onvizit_api.clock_sync import corrected_now

    booth.clock.at = dt.datetime.combine(DAY - dt.timedelta(days=1), dt.time(23, 55), tzinfo=TZ)
    case = booth.case("single")
    assert (await booth.lookup(case.person.tc)).status_code == 404  # this clock alone: the wrong day
    booth.service.limiter = RateLimiter()
    booth.service.now = lambda: corrected_now(SimpleNamespace(clock_offset_s=634), booth.clock)
    r = await booth.lookup(case.person.tc)
    assert r.status_code == 200, r.text
    assert r.json()["appointments"][0]["date"] == DAY.isoformat()
