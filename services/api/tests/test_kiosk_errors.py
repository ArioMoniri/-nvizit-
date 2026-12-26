"""Booth errors: reference codes, the admin panel's "Kiosk hataları" list and the per-kiosk limit reset.

Owner request (the booth was held by the per-kiosk lookup limit): every booth error gets a short reference
code made on the server and returned with the error; a row keeps the kiosk, the time, the class, the
endpoint and the correlation id, never the T.C. number, an answer or patient text. The operator can reset
one kiosk's lookup counter (audited); the limits themselves stay as they are.

Every identity number is generated at run time; none is written here.
"""

from __future__ import annotations

import datetime as dt
import random
import re
import uuid
from contextlib import aclosing
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.identities import SCENARIOS, IdentityGenerator

from onvizit_api import kiosk_errors
from onvizit_api.appointments import STUB_FIELD_MAP, HttpAppointmentLookup
from tests.conftest import client_for
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_booth_lookup import DAY, NO_RESULT, Clock
from tests.test_local_auth import _onprem_app, _rows, _session

REFERENCE = re.compile(r"^B-[0-9A-HJKMNP-TV-Z]{4}$")
LOOKUP = "/api/v1/booth/lookup"
ONE = {"x-forwarded-for": "192.0.2.10"}
TWO = {"x-forwarded-for": "192.0.2.11"}


# --- the code and the classes (no database) --------------------------------------------------------------


def test_a_reference_is_b_and_four_crockford_characters():
    rng = random.Random(7)  # noqa: S311 - a seeded draw for the test, not the code's own source
    seen = {kiosk_errors.new_reference(rng.choice) for _ in range(2000)}
    assert all(REFERENCE.match(r) for r in seen)
    assert not {"I", "L", "O", "U"} & set("".join(seen))
    assert len(seen) > 1900  # 32^4 codes: a day's errors of one kiosk practically never collide


@pytest.mark.parametrize(
    ("typed", "wanted"),
    [
        ("B-7K3Q", "7K3Q"),
        ("b7k3q", "7K3Q"),
        (" 7k3q ", "7K3Q"),
        ("B-7K3O", "7K30"),
        ("BI2L", "B121"),
        ("7K", "7K"),
    ],
)
def test_a_typed_code_is_read_the_crockford_way(typed, wanted):
    assert kiosk_errors.normalise_reference(typed) == wanted


def test_a_reported_path_is_stored_as_a_template_without_numbers_or_ids():
    tc = IdentityGenerator(seed=41).tc()
    sid = str(uuid.uuid4())
    assert kiosk_errors.template(f"/api/v1/sessions/{sid}/answers?x={tc}") == "/api/v1/sessions/{id}/answers"
    assert kiosk_errors.template(f"/api/v1/booth/lookup/{tc}") == "/api/v1/booth/lookup/{x}"
    assert kiosk_errors.template("/api/v1/sessions/a b/ç") == "/api/v1/sessions/{x}/{x}"
    assert kiosk_errors.template("https://elsewhere/x") == "{x}"
    assert len(kiosk_errors.template("/api/v1/" + "a/" * 200)) <= 160


@pytest.mark.parametrize(
    ("endpoint", "status", "code", "wanted"),
    [
        (LOOKUP, 429, "lookup_rate_limited", "rate_limited"),
        (LOOKUP, 404, "lookup_no_result", None),
        (LOOKUP, 422, "tc_invalid", None),
        ("/api/v1/sessions/{session_id}/staff-call", 429, "rate_limited", None),
        ("/api/v1/sessions/{session_id}/answers", 422, "value_out_of_range", None),
        ("/api/v1/sessions/{session_id}/answers", 409, "item_not_current", "client"),
        ("/api/v1/sessions/{session_id}/state", 401, "unauthorized", "client"),
        ("/api/v1/booth/sessions", 410, "lookup_expired", "start_failed"),
        ("/api/v1/booth/sessions", 500, "internal_error", "server"),
        ("/api/v1/booth/warm", 503, "x", "server"),
    ],
)
def test_classes(endpoint, status, code, wanted):
    assert kiosk_errors.classify(endpoint, status, code) == wanted


def test_the_voice_stall_codes_fit_the_booth_report_and_the_socket_path_is_their_endpoint():
    import re as _re

    from onvizit_api.routes_kiosk_errors import BoothErrorReport

    for code in kiosk_errors.VOICE_STALLS:
        assert _re.fullmatch(r"[a-z0-9_]{1,64}", code)
        BoothErrorReport(error_class="client", endpoint="/api/v1/sessions/x/stt", code=code)
    assert kiosk_errors.template(f"/api/v1/sessions/{uuid.uuid4()}/stt") == kiosk_errors.VOICE_ENDPOINT


def test_a_marked_error_keeps_its_class():
    from onvizit_obs import SafeError

    exc = kiosk_errors.mark(SafeError("lookup_no_result", "x", status_code=404), "lookup_failed")
    assert kiosk_errors.classify(LOOKUP, 404, "lookup_no_result", exc) == "lookup_failed"
    with pytest.raises(ValueError):
        kiosk_errors.mark(SafeError("x", "x"), "patient_text")


# --- the pod ---------------------------------------------------------------------------------------------


class Pod:
    def __init__(self, app: Any, clock: Any, stub: AppointmentStub, lookup_clock: Clock) -> None:
        self.app, self.clock, self.stub, self.lookup_clock = app, clock, stub, lookup_clock
        # Behind the pod's own gateway: a loopback peer, the kiosk is the address the gateway wrote.
        self.booth = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 5000), raise_app_exceptions=False),
            base_url="https://testserver",
        )

    def tc(self, scenario: str) -> str:
        return next(c for c in self.stub.cases if c.scenario == scenario).person.tc

    async def lookup(self, tc: str, kiosk: dict[str, str] = ONE) -> httpx.Response:
        return await self.booth.post(LOOKUP, json={"tc": tc}, headers=kiosk)


@pytest_asyncio.fixture
async def pod(app_factory):
    wires: list[httpx.AsyncClient] = []

    def make(**overrides: Any) -> Pod:
        overrides.setdefault("appointments_adapter", "http")
        overrides.setdefault("appointments_url", "http://127.0.0.1:8090" + LOOKUP_PATH)
        app, clock = _onprem_app(app_factory, **overrides)
        gen = IdentityGenerator(seed=2207)
        stub = AppointmentStub(cases=[gen.case(scenario, on=DAY) for scenario in SCENARIOS])
        wire = httpx.AsyncClient(transport=httpx.ASGITransport(app=stub.asgi))
        service = app.state.services.lookup
        service.adapter = HttpAppointmentLookup(
            "http://stub.invalid" + LOOKUP_PATH, client=wire, field_map=STUB_FIELD_MAP
        )
        lookup_clock = Clock()
        service.now = lookup_clock
        made = Pod(app, clock, stub, lookup_clock)
        wires.extend([wire, made.booth])
        return made

    yield make
    for w in wires:
        await w.aclose()


async def _errors(raw_dsn: str) -> list[dict[str, Any]]:
    return [dict(r) for r in await _rows(raw_dsn, "SELECT * FROM kiosk_error ORDER BY id")]


def _no_patient_data(rows: list[dict[str, Any]], *secrets: str) -> None:
    text = repr(rows)
    for secret in secrets:
        assert secret not in text


@pytest.mark.integration
async def test_a_rate_limited_lookup_gets_a_reference_and_a_row(pod, raw_dsn):
    p = pod(lookup_rate_per_kiosk_per_min=1)
    tc = p.tc("single")
    assert (await p.lookup(tc)).status_code == 200
    limited = await p.lookup(tc)
    assert limited.status_code == 429
    error = limited.json()["error"]
    reference = error.pop("reference")
    assert REFERENCE.match(reference)
    # The rest of the answer is as it was; the booth does not show the code yet (owner decision pending).
    assert error == {
        "code": "lookup_rate_limited",
        "message_tr": "Çok fazla deneme yapıldı. Lütfen biraz bekleyip yeniden deneyin.",
        "retryable": True,
    }
    (row,) = await _errors(raw_dsn)
    assert row["reference"] == reference and row["error_class"] == "rate_limited"
    assert row["kiosk"] == "addr:192.0.2.10" and row["kiosk_label"] == "192.0.2.10"
    assert row["endpoint"] == LOOKUP and row["method"] == "POST" and row["status"] == 429
    assert row["code"] == "lookup_rate_limited" and row["source"] == "server" and row["correlation_id"]
    assert row["day"] == row["at"].astimezone(kiosk_errors.ISTANBUL).date()
    _no_patient_data([row], tc)


@pytest.mark.integration
async def test_the_gateway_request_id_is_the_correlation_id(pod, raw_dsn):
    p = pod(lookup_rate_per_kiosk_per_min=1)
    await p.lookup(p.tc("single"))
    r = await p.booth.post(LOOKUP, json={"tc": p.tc("single")}, headers={**ONE, "X-Request-Id": "req-42"})
    assert r.status_code == 429
    assert [e["correlation_id"] for e in await _errors(raw_dsn)] == ["req-42"]


@pytest.mark.integration
async def test_a_failed_lookup_is_recorded_but_the_answer_still_reads_like_no_match(pod, raw_dsn):
    p = pod()
    unknown = IdentityGenerator(seed=5).tc()
    no_match = await p.lookup(unknown)
    p.stub.faults.set("error", times=1)
    failed = await p.lookup(p.tc("single"))
    invalid = await p.lookup("12345678901")
    # One answer for "no appointment" and "the service failed" (onprem-v1 section 5.3), byte for byte.
    assert no_match.json() == failed.json() == NO_RESULT
    assert no_match.headers["content-length"] == failed.headers["content-length"]
    assert invalid.status_code == 422 and "reference" not in invalid.json()["error"]
    rows = await _errors(raw_dsn)
    assert [(r["error_class"], r["code"], r["status"]) for r in rows] == [
        ("lookup_failed", "lookup_no_result", 404)
    ]
    _no_patient_data(rows, unknown, p.tc("single"))


@pytest.mark.integration
async def test_a_start_error_and_a_server_error_get_their_class(pod, raw_dsn):
    p = pod()
    router = APIRouter(prefix="/api/v1/booth", tags=["booth"])

    @router.post("/t-boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    p.app.include_router(router)
    r = await p.booth.post("/api/v1/booth/sessions", json={"lookup_id": str(uuid.uuid4()), "choice_id": "c1"})
    assert r.status_code >= 400 and REFERENCE.match(r.json()["error"]["reference"]), r.text
    r = await p.booth.post("/api/v1/booth/t-boom", headers=TWO)
    assert r.status_code == 500 and REFERENCE.match(r.json()["error"]["reference"])
    error_id = r.json()["error"]["error_id"]
    rows = await _errors(raw_dsn)
    assert [(e["error_class"], e["endpoint"]) for e in rows] == [
        ("start_failed", "/api/v1/booth/sessions"),
        ("server", "/api/v1/booth/t-boom"),
    ]
    assert rows[1]["correlation_id"] == error_id and rows[1]["kiosk"] == "addr:192.0.2.11"


@pytest.mark.integration
async def test_admin_routes_are_not_recorded(pod, raw_dsn):
    p = pod()
    async with client_for(p.app) as c:
        assert (await c.get("/admin/v1/kiosk-errors")).status_code == 401
    assert await _errors(raw_dsn) == []


@pytest.mark.integration
async def test_the_booth_reports_a_network_error_and_gets_its_code(pod, raw_dsn):
    p = pod()
    tc = IdentityGenerator(seed=77).tc()
    sid = uuid.uuid4()
    body = {"error_class": "network", "endpoint": f"/api/v1/sessions/{sid}/answers?q={tc}", "method": "POST"}
    r = await p.booth.post("/api/v1/booth/errors", json=body, headers=ONE)
    assert r.status_code == 201, r.text
    reference = r.json()["reference"]
    assert REFERENCE.match(reference)
    r = await p.booth.post(
        "/api/v1/booth/errors",
        json={
            "error_class": "client",
            "endpoint": "/api/v1/booth/lookup",
            "code": "invalid_response",
            "status": 200,
        },
    )
    assert r.status_code == 201
    for bad in (
        {"error_class": "server", "endpoint": "/api/v1/booth/lookup"},  # the server's to decide
        {"error_class": "network", "endpoint": "/x", "note": "hasta adı"},  # no free text
        {"error_class": "network", "endpoint": "/x", "code": "Bir hata"},
    ):
        bad_r = await p.booth.post("/api/v1/booth/errors", json=bad)
        assert bad_r.status_code == 422 and "reference" not in bad_r.json()["error"]
    rows = await _errors(raw_dsn)
    assert [(e["error_class"], e["endpoint"], e["source"]) for e in rows] == [
        ("network", "/api/v1/sessions/{id}/answers", "booth"),
        ("client", "/api/v1/booth/lookup", "booth"),
    ]
    assert rows[0]["reference"] == reference and rows[1]["code"] == "invalid_response"
    _no_patient_data(rows, tc, str(sid))


@pytest.mark.integration
async def test_a_voice_stall_is_listed_counted_and_carries_no_session(pod, raw_dsn):
    """12-24 review D: a voice visit whose mic or speech socket failed, or that got no narrative, left no
    trace on the pod. The booth reports it as a client error with a voice code."""
    from onvizit_api.metrics import BOOTH_VOICE_STALLS

    p = pod()
    sid = uuid.uuid4()
    before = {c: BOOTH_VOICE_STALLS.labels(reason=c)._value.get() for c in kiosk_errors.VOICE_STALLS}  # noqa: SLF001
    for code in kiosk_errors.VOICE_STALLS:
        body = {"error_class": "client", "endpoint": f"/api/v1/sessions/{sid}/stt", "code": code}
        r = await p.booth.post("/api/v1/booth/errors", json=body, headers=ONE)
        assert r.status_code == 201, r.text
    other = {"error_class": "client", "endpoint": "/api/v1/booth/lookup", "code": "invalid_response"}
    assert (await p.booth.post("/api/v1/booth/errors", json=other, headers=ONE)).status_code == 201
    rows = await _errors(raw_dsn)
    assert [(e["code"], e["endpoint"]) for e in rows[:3]] == [
        (code, kiosk_errors.VOICE_ENDPOINT) for code in kiosk_errors.VOICE_STALLS
    ]
    after = {c: BOOTH_VOICE_STALLS.labels(reason=c)._value.get() for c in kiosk_errors.VOICE_STALLS}  # noqa: SLF001
    assert {c: after[c] - before[c] for c in after} == dict.fromkeys(kiosk_errors.VOICE_STALLS, 1)
    _no_patient_data(rows, str(sid))


@pytest.mark.integration
async def test_a_reference_is_unique_per_kiosk_and_day(pod, raw_dsn):
    p = pod()
    codes = iter(["7K3Q", "7K3Q", "7K3Q", "7K3Q", "AB12"])
    picks: list[str] = []

    def choose(alphabet: str) -> str:
        if not picks:
            picks.extend(next(codes))
        return picks.pop(0)

    sm = p.app.state.services.sessionmaker
    kw = dict(endpoint="/x", method="GET", code="x", status=0, correlation="c", source="booth")
    first = await kiosk_errors.record(sm, kiosk="addr:a", error_class="network", choose=choose, **kw)
    other = await kiosk_errors.record(sm, kiosk="addr:b", error_class="network", choose=choose, **kw)
    again = await kiosk_errors.record(sm, kiosk="addr:a", error_class="network", choose=choose, **kw)
    assert (first, other, again) == ("B-7K3Q", "B-7K3Q", "B-AB12")
    tomorrow = dt.datetime.now(dt.UTC) + dt.timedelta(days=1)
    picks.extend("7K3Q")
    later = await kiosk_errors.record(
        sm, kiosk="addr:a", error_class="network", now=tomorrow, choose=choose, **kw
    )
    assert later == "B-7K3Q"


@pytest.mark.integration
async def test_an_enrolled_kiosk_is_shown_by_its_label(pod, raw_dsn):
    p = pod()
    device = uuid.uuid4()
    await _rows(
        raw_dsn,
        "INSERT INTO booth_devices (id, label, token_hash, enrolled_at, enrolled_by)"
        " VALUES ($1, $2, $3, now(), 'op')",
        device,
        "Giriş kiosku 2",
        "f" * 64,
    )
    sm = p.app.state.services.sessionmaker
    await kiosk_errors.record(
        sm,
        kiosk=f"device:{device}",
        error_class="network",
        endpoint="/x",
        method="GET",
        code="network",
        status=0,
        correlation="c",
        source="booth",
    )
    (row,) = await _errors(raw_dsn)
    assert row["kiosk_label"] == "Giriş kiosku 2"


@pytest.mark.integration
async def test_the_admin_list_summary_and_the_limit_reset(pod, raw_dsn):
    p = pod(lookup_rate_per_kiosk_per_min=1)
    tc = p.tc("single")
    assert (await p.lookup(tc)).status_code == 200
    limited = await p.lookup(tc)
    reference = limited.json()["error"]["reference"]
    assert (await p.lookup(tc, TWO)).status_code == 200
    await p.booth.post(
        "/api/v1/booth/errors", json={"error_class": "network", "endpoint": "/api/v1/booth/warm"}, headers=TWO
    )

    c, h, _ = await _operator(p.app, p.clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/kiosk-errors")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == 2 and body["counts"]["rate_limited"] == 1 and body["counts"]["network"] == 1
        assert [i["error_class"] for i in body["items"]] == ["network", "rate_limited"]
        assert {k["kiosk"] for k in body["kiosks"]} == {"addr:192.0.2.10", "addr:192.0.2.11"}
        (hit,) = body["rate_limits"]
        assert hit["kiosk"] == "addr:192.0.2.10" and hit["hits"] == 1 and hit["wait_s"] > 0
        for query, want in (
            (f"q={reference}", 1),
            (f"q={reference[2:].lower()}", 1),
            (f"q={reference[2:4]}", 1),
            ("class=network", 1),
            ("kiosk=addr:192.0.2.11", 1),
            ("window=1h", 2),
        ):
            assert (await c.get(f"/admin/v1/kiosk-errors?{query}")).json()["total"] >= want, query
        assert (await c.get(f"/admin/v1/kiosk-errors?q={reference}")).json()["items"][0][
            "reference"
        ] == reference
        for bad in ("class=patient", "window=2y", "q=---", "limit=x"):
            assert (await c.get(f"/admin/v1/kiosk-errors?{bad}")).status_code == 422, bad

        summary = (await c.get("/admin/v1/kiosk-errors/summary")).json()
        assert summary["today"] == 2 and summary["by_class"]["rate_limited"] == 1
        assert summary["last_24h"] == 2 and summary["kiosks_limited_now"] == 1 and summary["latest_at"]

        assert (
            await c.post("/admin/v1/kiosk-errors/reset-limit", json={"kiosk": "x"}, headers=h)
        ).status_code == 422
        r = await c.post("/admin/v1/kiosk-errors/reset-limit", json={"kiosk": "addr:192.0.2.10"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["cleared"] == 1 and r.json()["reset_by"] and r.json()["reset_at"]
        # The limit itself is unchanged: the kiosk has one lookup again, then is held as before.
        assert (await p.lookup(tc)).status_code == 200
        assert (await p.lookup(tc)).status_code == 429
        assert (await c.get("/admin/v1/kiosk-errors/summary")).json()["kiosks_limited_now"] == 1
        one_time = (await _add(c, h, "kayit-k", "records_viewer")).json()["one_time_password"]
    audit = await _rows(
        raw_dsn,
        "SELECT actor_sub, action, target_id, details FROM audit_log"
        " WHERE action = 'kiosk.lookup_limit_reset'",
    )
    assert len(audit) == 1 and audit[0]["target_id"] == "addr:192.0.2.10" and audit[0]["actor_sub"]

    secret = await _first_login(p.app, p.clock, "kayit-k", one_time)
    viewer, csrf = await _session(p.app, p.clock, secret, "kayit-k")
    async with aclosing(viewer):
        assert (await viewer.get("/admin/v1/kiosk-errors")).status_code == 200  # every admin reads it
        r = await viewer.post(
            "/admin/v1/kiosk-errors/reset-limit",
            json={"kiosk": "addr:192.0.2.10"},
            headers={"Origin": h["Origin"], "X-CSRF": csrf},
        )
        assert r.status_code == 403  # the reset is the operator's alone
