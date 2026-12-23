"""Appointment services of another shape (docs/contracts/onprem-v1.md section 5.1, "Services of another
shape"): the key header, the request body template, the method, patient fields inside each appointment,
date formats, an optional doctor and a synthesised appointment id, each a setting whose default is the
canonical shape. Every service here is a stand-in on loopback with made-up field names; every identity
number is generated at run time.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import admin_runtime
from onvizit_api import settings_registry as reg
from onvizit_api.appointments import (
    CANONICAL,
    HttpAppointmentLookup,
    LookupUnavailable,
    Wire,
    identifiers_document,
    lookup_for,
    map_response,
    render_request,
    synthesized_id,
    validate_date_formats,
    validate_request_template,
)

DAY = dt.date(2031, 3, 4)
KEY = "k-deneme"
SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "schemas"


def _tc(seed: int = 41) -> str:
    return IdentityGenerator(seed=seed).tc()


# ---------------------------------------------------------------------------------------------------------
# a stand-in service on loopback
# ---------------------------------------------------------------------------------------------------------


class Seen:
    def __init__(self, method: str, path: str, headers: dict[str, str], body: Any) -> None:
        self.method, self.path, self.headers, self.body = method, path, headers, body


class StandIn:
    """A loopback HTTP server: ``answer(seen)`` gives ``(status, body)`` for each request it records."""

    def __init__(self, answer: Callable[[Seen], tuple[int, Any]]) -> None:
        self.answer = answer
        self.seen: list[Seen] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(size) if size else b""
                seen = Seen(
                    self.command,
                    self.path,
                    {k.lower(): v for k, v in self.headers.items()},
                    json.loads(raw) if raw else None,
                )
                outer.seen.append(seen)
                status, body = outer.answer(seen)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_POST = do_GET = _serve  # noqa: N815 - the handler's method names

            def log_message(self, *args: Any) -> None:  # nothing on the test output
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/randevu/sorgu"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> StandIn:
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.server.server_close()


def _element(**over: Any) -> dict[str, Any]:
    """One appointment as a service of another shape sends it: the person inside, a day in the form's
    notation, no appointment id and no doctor. Every field name is made up."""
    item = {
        "kisi": {"adi": "Deneme", "soyadi": "Hasta-007", "cins": "K", "dogum": "04.03.1980"},
        "gun": DAY.strftime("%d.%m.%Y"),
        "saat": "10:30",
        "birim": {"baslik": "Kardiyoloji", "ref": "0731"},
    }
    item.update(over)
    return item


SITE_MAP = {
    "appointments": "liste",
    "patient.first_name": "kisi.adi",
    "patient.last_name": "kisi.soyadi",
    "patient.sex": "kisi.cins",
    "patient.birth_date": "kisi.dogum",
    "appointments[].date": "gun",
    "appointments[].time": "saat",
    "appointments[].department.name": "birim.baslik",
    "appointments[].department.code": "birim.ref",
}
SITE_TEMPLATE = {"sorgu": {"kimlikNo": "{tc}", "tarih": "{date_fmt:%d.%m.%Y}"}, "kanal": "kiosk"}
SITE = {
    "appointments.method": "POST",
    "appointments.auth_header": "X-Gecit-Anahtar",
    "appointments.auth_prefix": "",
    "appointments.request_template": SITE_TEMPLATE,
    "appointments.patient_scope": "appointment",
    "appointments.date_formats": ["%d.%m.%Y", "iso"],
    "appointments.doctor_optional": True,
    "appointments.synthesize_id": True,
}


def _site_answer(seen: Seen) -> tuple[int, Any]:
    """The gateway drops Authorization and wants its own header; the service wants its own body."""
    if "authorization" in seen.headers or seen.headers.get("x-gecit-anahtar") != KEY:
        return 401, {"hata": "anahtar"}
    body = seen.body or {}
    if set(body) != {"sorgu", "kanal"} or not body["sorgu"].get("kimlikNo"):
        return 422, {"hata": "govde"}
    return 200, {
        "durum": "tamam",
        "liste": [_element(), _element(saat="14:00", birim={"baslik": "Dahiliye"})],
    }


def _values(**over: Any) -> dict[str, Any]:
    return {**reg.defaults(), "appointments.adapter": "http", **over}


# ---------------------------------------------------------------------------------------------------------
# the defaults are the canonical shape
# ---------------------------------------------------------------------------------------------------------


def test_the_default_settings_are_the_canonical_wire():
    assert Wire.from_values(reg.defaults()) == CANONICAL == Wire()
    assert render_request({}, "N", DAY) == {"tc": "N", "date": DAY.isoformat()}
    assert CANONICAL.headers(KEY) == {"Authorization": f"Bearer {KEY}"}
    assert CANONICAL.headers("") == {}


async def test_the_whole_site_shape_end_to_end_through_the_settings():
    tc = _tc()
    with StandIn(_site_answer) as svc:
        adapter = lookup_for(
            _values(**{"appointments.url": svc.url}, **SITE, **{"appointments.field_map": SITE_MAP}),
            None,
            KEY,
        )
        assert isinstance(adapter, HttpAppointmentLookup)
        result = await adapter.find(tc, DAY)
        (seen,) = svc.seen
    assert seen.method == "POST" and seen.path == "/randevu/sorgu"  # no number in the address
    assert seen.body == {"sorgu": {"kimlikNo": tc, "tarih": DAY.strftime("%d.%m.%Y")}, "kanal": "kiosk"}
    assert seen.headers["x-gecit-anahtar"] == KEY and "authorization" not in seen.headers
    assert (result.patient.first_name, result.patient.sex, result.patient.age_years) == ("Deneme", "F", 51)
    first, second = result.appointments
    assert (first.date, first.time, first.department_code, first.doctor_name) == (
        DAY,
        dt.time(10, 30),
        "0731",
        None,
    )
    assert first.appointment_id.startswith("OV1-") and tc not in first.appointment_id
    assert first.appointment_id != second.appointment_id
    assert result.extra == {"durum": "tamam"}
    doc = identifiers_document(result, first)
    jsonschema.validate(doc, json.loads((SCHEMAS / "previsit-identifiers.schema.json").read_text()))
    assert doc["extra"]["onvizit_synthesized_id"] is True and doc["doctor"]["name"] is None


# ---------------------------------------------------------------------------------------------------------
# each variation on its own
# ---------------------------------------------------------------------------------------------------------


def _canonical_answer(seen: Seen) -> tuple[int, Any]:
    return 200, {
        "patient": {"first_name": "Deneme", "last_name": "Hasta-008", "sex": "M", "age_years": 30},
        "appointments": [
            {
                "appointment_id": "RV-1",
                "date": DAY.isoformat(),
                "time": "09:00",
                "department": {"name": "Nöroloji", "code": "noroloji"},
                "doctor": {"name": "Hekim D"},
            }
        ],
    }


async def test_the_key_goes_in_the_header_the_gateway_keeps():
    def answer(seen: Seen) -> tuple[int, Any]:
        return (
            (200, _canonical_answer(seen)[1])
            if seen.headers.get("x-api-key") == f"Token {KEY}"
            else (401, {})
        )

    with StandIn(answer) as svc:
        wire = Wire(auth_header="X-Api-Key", auth_prefix="Token")
        assert (
            len((await HttpAppointmentLookup(svc.url, api_key=KEY, wire=wire).find(_tc(), DAY)).appointments)
            == 1
        )
        assert "authorization" not in svc.seen[0].headers
        bare = Wire(auth_header="X-Api-Key", auth_prefix="")
        with pytest.raises(LookupUnavailable) as caught:  # "k-deneme" alone is not "Token k-deneme"
            await HttpAppointmentLookup(svc.url, api_key=KEY, wire=bare).find(_tc(), DAY)
        assert caught.value.reason == "unauthorized"
        assert svc.seen[1].headers["x-api-key"] == KEY


async def test_the_body_follows_the_template_and_a_refused_body_is_a_configuration_fault():
    tc = _tc()

    def answer(seen: Seen) -> tuple[int, Any]:
        return (200, _canonical_answer(seen)[1]) if seen.body.get("hasta", {}).get("no") == tc else (422, {})

    template = {
        "hasta": {"no": "{tc}"},
        "gun": "{date}",
        "kisa": "{date_fmt:%Y%m%d}",
        "etiket": "TC:{tc}",
        "n": 2,
    }
    with StandIn(answer) as svc:
        await HttpAppointmentLookup(
            svc.url, wire=Wire(request_template=validate_request_template(template))
        ).find(tc, DAY)
        assert svc.seen[0].body == {
            "hasta": {"no": tc},
            "gun": DAY.isoformat(),
            "kisa": DAY.strftime("%Y%m%d"),
            "etiket": f"TC:{tc}",
            "n": 2,
        }
        with pytest.raises(LookupUnavailable) as caught:  # the canonical body is not what it takes
            await HttpAppointmentLookup(svc.url).find(tc, DAY)
    assert caught.value.reason == "request_rejected"


async def test_get_sends_the_body_and_never_the_number_in_the_address():
    tc = _tc()
    with StandIn(lambda seen: _canonical_answer(seen) if seen.method == "GET" else (405, {})) as svc:
        await HttpAppointmentLookup(svc.url, wire=Wire(method="GET")).find(tc, DAY)
        with pytest.raises(LookupUnavailable) as caught:
            await HttpAppointmentLookup(svc.url).find(tc, DAY)
    assert svc.seen[0].method == "GET" and svc.seen[0].body == {"tc": tc, "date": DAY.isoformat()}
    assert tc not in svc.seen[0].path and "?" not in svc.seen[0].path
    assert caught.value.reason == "request_rejected"


def test_patient_fields_inside_each_appointment_with_the_root_as_fallback():
    wire = Wire(
        patient_scope="appointment", date_formats=("%d.%m.%Y",), doctor_optional=True, synthesize_id=True
    )
    field_map = {**SITE_MAP, "patient.patient_id": "hasta_no"}
    payload = {"liste": [_element(), _element(saat="11:00")], "hasta_no": "P-77"}
    del payload["liste"][0]["kisi"]["cins"], payload["liste"][1]["kisi"]["cins"]
    payload["kisi"] = {"cins": "E"}  # sex only at the root
    result = map_response(payload, DAY, field_map, wire, _tc())
    assert (result.patient.first_name, result.patient.sex, result.patient.patient_id) == (
        "Deneme",
        "M",
        "P-77",
    )
    assert all("kisi" not in a.extra for a in result.appointments)  # read, so not kept as unnamed
    # Without the scope the same answer has no patient at the root.
    with pytest.raises(LookupUnavailable):
        map_response(
            payload,
            DAY,
            field_map,
            Wire(date_formats=("%d.%m.%Y",), doctor_optional=True, synthesize_id=True),
            _tc(),
        )
    # Two people in one answer is not one lookup's answer.
    other = {"liste": [_element(), _element(kisi={"adi": "Baska", "soyadi": "Hasta-009"})]}
    with pytest.raises(LookupUnavailable) as caught:
        map_response(other, DAY, SITE_MAP, wire, _tc())
    assert caught.value.reason == "bad_response"
    # The same person in other letter case is one person.
    same = {"liste": [_element(), _element(saat="12:00", kisi={"adi": "DENEME", "soyadi": "hasta-007"})]}
    assert len(map_response(same, DAY, SITE_MAP, wire, _tc()).appointments) == 2


@pytest.mark.parametrize(
    ("formats", "day", "time", "want_time"),
    [
        (("%d.%m.%Y",), DAY.strftime("%d.%m.%Y"), "08:15", dt.time(8, 15)),
        (("%Y%m%d",), int(DAY.strftime("%Y%m%d")), None, None),  # a number of digits
        (("%Y%m%d",), DAY.strftime("%Y%m%d"), None, None),
        (("iso_datetime",), f"{DAY.isoformat()}T13:45:00+03:00", None, dt.time(13, 45)),
        (("%d.%m.%Y %H:%M",), DAY.strftime("%d.%m.%Y") + " 16:05", None, dt.time(16, 5)),
        (("iso", "%d/%m/%Y"), DAY.strftime("%d/%m/%Y"), "09:00", dt.time(9, 0)),
    ],
)
def test_dates_in_the_formats_the_settings_name(formats, day, time, want_time):
    item: dict[str, Any] = {
        "appointment_id": "RV-2",
        "date": day,
        "department": {"name": "Dahiliye"},
        "doctor": {"name": "Hekim E"},
    }
    if time:
        item["time"] = time
    payload = {
        "patient": {"first_name": "A", "last_name": "B", "age_years": 40},
        "appointments": [item],
    }
    (appt,) = map_response(
        payload, DAY, {}, Wire(date_formats=validate_date_formats(list(formats)))
    ).appointments
    assert (appt.date, appt.time) == (DAY, want_time)


def test_a_date_no_format_reads_is_a_bad_response_and_the_defaults_stay():
    payload = _canonical_answer(Seen("POST", "/", {}, None))[1]
    payload["appointments"][0]["date"] = DAY.strftime("%Y%m%d")
    with pytest.raises(LookupUnavailable):  # 20310304 is a basic ISO date only when the formats say so
        map_response(payload, DAY, {}, Wire(date_formats=("%d.%m.%Y",)))
    payload["appointments"][0]["date"] = DAY.strftime("%d.%m.%Y")
    assert map_response(payload, DAY, {}).appointments[0].date == DAY  # default: iso and %d.%m.%Y
    payload["patient"]["birth_date"] = "19800304"
    payload["patient"].pop("age_years")
    result = map_response(payload, DAY, {}, Wire(date_formats=("%Y%m%d", "%d.%m.%Y")))
    assert result.patient.age_years == 51


def test_a_missing_doctor_is_taken_only_when_the_setting_allows_it():
    payload = _canonical_answer(Seen("POST", "/", {}, None))[1]
    del payload["appointments"][0]["doctor"]
    with pytest.raises(LookupUnavailable):
        map_response(payload, DAY, {})
    result = map_response(payload, DAY, {}, Wire(doctor_optional=True))
    assert result.appointments[0].doctor_name is None
    schema = json.loads((SCHEMAS / "previsit-identifiers.schema.json").read_text())
    jsonschema.validate(identifiers_document(result, result.appointments[0]), schema)


def test_a_synthesised_id_is_stable_namespaced_and_hides_the_number():
    tc = _tc()
    payload = {"liste": [_element(), _element(), _element(saat="15:30")]}
    wire = Wire(
        patient_scope="appointment", date_formats=("%d.%m.%Y",), doctor_optional=True, synthesize_id=True
    )
    first = map_response(payload, DAY, SITE_MAP, wire, tc)
    again = map_response(payload, DAY, SITE_MAP, wire, tc)
    # The same day, time and department twice: one appointment.
    assert [a.appointment_id for a in first.appointments] == [a.appointment_id for a in again.appointments]
    assert len(first.appointments) == 2
    one = first.appointments[0].appointment_id
    material = f"onvizit.appointment-id/1|{tc}|{DAY.isoformat()}|10:30|0731"
    assert one == "OV1-" + hashlib.sha256(material.encode()).hexdigest()[:32]  # the formula of the contract
    assert one == synthesized_id(tc, DAY, dt.time(10, 30), "0731")
    assert tc not in one and len(one) == 36
    assert synthesized_id(_tc(99), DAY, dt.time(10, 30), "0731") != one
    assert synthesized_id(tc, DAY, dt.time(10, 31), "0731") != one
    assert synthesized_id(tc, DAY, dt.time(10, 30), "0732") != one
    # No code: the department's name stands for it.
    nameless = {"liste": [_element(birim={"baslik": "Kardiyoloji"})]}
    (appt,) = map_response(nameless, DAY, SITE_MAP, wire, tc).appointments
    assert appt.appointment_id == synthesized_id(tc, DAY, dt.time(10, 30), "Kardiyoloji")
    # Off (the default): no id is still a bad response.
    with pytest.raises(LookupUnavailable):
        map_response(
            payload,
            DAY,
            SITE_MAP,
            Wire(patient_scope="appointment", date_formats=("%d.%m.%Y",), doctor_optional=True),
            tc,
        )


# ---------------------------------------------------------------------------------------------------------
# settings are checked before they are used
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "template",
    [
        {"no": "{date}"},  # no number
        {"no": "{tc}", "x": "{hasta}"},  # an unknown placeholder
        {"no": "{tc}", "x": "{ {tc} }"},  # a loose brace
        {"no": "{tc}", "g": "{date_fmt:%H:%M}"},  # a day format with no day
        {"no": "{tc}", "{k}": 1},
        {"a": {"b": {"c": {"d": {"e": "{tc}"}}}}},  # too deep
        {"no": "{tc}", "x": "y" * 257},
        {"no": "{tc}", "x": [{"n": 1}] * 70},
        ["{tc}"],
    ],
)
def test_a_template_the_lookup_cannot_use_is_refused(template):
    with pytest.raises(ValueError):
        validate_request_template(template)
    with pytest.raises(reg.SettingRefused):
        reg.validate("appointments.request_template", template)


def test_settings_of_the_wire_are_checked_by_the_registry():
    assert reg.validate("appointments.request_template", SITE_TEMPLATE) == SITE_TEMPLATE
    assert reg.validate("appointments.date_formats", ["%d.%m.%Y", "%Y%m%d", "iso_datetime"])
    for bad in (["%H:%M"], ["%d.%m"], ["dd.mm.yyyy"], ["%d.%m.%Y %Q"], ["iso"] * 9, "iso"):
        with pytest.raises(reg.SettingRefused):
            reg.validate("appointments.date_formats", bad)
    assert reg.validate("appointments.auth_header", "X-Gecit-Anahtar") == "X-Gecit-Anahtar"
    for key, bad in (
        ("appointments.auth_header", "X Gecit"),
        ("appointments.auth_prefix", "Bearer x"),
        ("appointments.method", "PUT"),
        ("appointments.patient_scope", "each"),
        ("appointments.field_map", {"patient.shoe_size": "x"}),  # read as the adapter reads it
    ):
        with pytest.raises(reg.SettingRefused):
            reg.validate(key, bad)
    assert reg.validate("appointments.auth_prefix", "") == ""


# ---------------------------------------------------------------------------------------------------------
# the connection test of the panel
# ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "ok", "code"),
    [(200, True, None), (404, True, None), (422, True, None), (401, False, "unauthorized"),
     (403, False, "unauthorized"), (405, False, "http_4xx"), (503, False, "http_5xx")],
)  # fmt: skip
async def test_the_probe_speaks_as_the_lookup_does(status, ok, code):
    """The lookup without a number goes out as a real lookup does (method, key header, body template); a
    service with no ``GET /health`` route (404 there) is judged by that lookup's answer (site N1 asks the
    health route first, with the same key header and no body)."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/health":
            return httpx.Response(404)
        return httpx.Response(status, json={})

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    values = _values(
        **{**SITE, "appointments.url": "http://127.0.0.1:9/randevu", "appointments.method": "GET"}
    )
    result = await admin_runtime.probe_appointments(client, values, KEY)
    assert (result["ok"], result["code"], result["via"]) == (ok, code, "lookup")
    health, request = seen
    assert (health.method, health.url.path, health.content) == ("GET", "/health", b"")
    assert health.headers["x-gecit-anahtar"] == KEY
    assert request.method == "GET" and request.headers["x-gecit-anahtar"] == KEY
    assert "authorization" not in request.headers
    # The body has the template's shape with no number in it.
    assert json.loads(request.content)["sorgu"]["kimlikNo"] == ""


@pytest.mark.parametrize("refused", [401, 403])
@pytest.mark.parametrize(
    ("status", "ok", "code"), [(404, True, None), (422, True, None), (401, False, "unauthorized")]
)
async def test_a_health_route_that_refuses_the_key_leaves_the_verdict_to_the_lookup(
    refused, status, ok, code
):
    """Site: the hospital's /health did not take the key while its lookups did. A refused /health is "the
    health path is not authorised", not "the key is refused": the lookup without a number decides, and
    ``health_status`` says what /health answered (the panel's note)."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(refused if request.url.path == "/health" else status, json={})

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    values = _values(
        **{**SITE, "appointments.url": "http://127.0.0.1:9/randevu", "appointments.method": "GET"}
    )
    result = await admin_runtime.probe_appointments(client, values, KEY)
    assert (result["ok"], result["code"], result["via"], result["health_status"]) == (
        ok,
        code,
        "lookup",
        refused,
    )
    assert [r.url.path for r in seen] == ["/health", "/randevu"]
    assert json.loads(seen[1].content)["sorgu"]["kimlikNo"] == ""
