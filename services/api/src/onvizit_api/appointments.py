"""Appointment lookup adapter (docs/contracts/onprem-v1.md section 5.1 and 5.2).

``AppointmentLookup.find(tc, on)`` answers with the person and every appointment of that day, or raises
:class:`LookupNoMatch` or :class:`LookupUnavailable`. The real service's field names are not known yet:
``appointments.field_map`` (a setting) maps the canonical field paths below onto the service's own, so
wiring the real service is a settings change. Whatever the service sends that this contract does not name
is kept (``extra``), never dropped.

The TC number is passed in memory and in the request body only. Nothing in this module logs, and no error
raised here carries the number, the service's answer or an exception that might repeat either.
"""

from __future__ import annotations

import copy
import datetime as dt
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from ipaddress import ip_address
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx

__all__ = [
    "CANONICAL_FIELDS",
    "STUB_FIELD_MAP",
    "Appointment",
    "AppointmentLookup",
    "HttpAppointmentLookup",
    "LookupNoMatch",
    "LookupResult",
    "LookupUnavailable",
    "NotConfiguredLookup",
    "Patient",
    "build_lookup",
    "identifiers_document",
    "map_response",
    "validate_field_map",
    "validate_url",
]

IDENTIFIERS_SCHEMA = "onvizit.identifiers/1"
MAX_FIELD_MAP_ENTRIES = 64
#: An answer larger than this is not an appointment list.
MAX_RESPONSE_BYTES = 1024 * 1024
#: Every answer of a devtools stand-in server carries this header.
STAND_IN_HEADER = "x-onvizit-stub"

_PER_APPOINTMENT = "appointments[]."
#: Canonical field paths a field map may name. ``appointments`` is the list itself; a path under
#: ``appointments[].`` is read inside each element. ``starts_at`` (one ISO date-time) is an alternative
#: to ``date`` and ``time`` for services that send the two together.
CANONICAL_FIELDS: tuple[str, ...] = (
    "patient.first_name",
    "patient.last_name",
    "patient.sex",
    "patient.age_years",
    "patient.birth_date",
    "patient.patient_id",
    "appointments",
    "appointments[].appointment_id",
    "appointments[].date",
    "appointments[].time",
    "appointments[].starts_at",
    "appointments[].department.name",
    "appointments[].department.code",
    "appointments[].department.id",
    "appointments[].doctor.name",
    "appointments[].doctor.id",
    "appointments[].identifiers",
    "appointments[].previous_context",
)

#: The field map for the wave-1 stand-in server (``onvizit_devtools.appointment``), which answers with
#: flat names. Until the real service is handed over, this is the value of ``appointments.field_map``.
STUB_FIELD_MAP: dict[str, str] = {
    "patient.first_name": "first_name",
    "patient.last_name": "last_name",
    "patient.sex": "sex",
    "patient.age_years": "age_years",
    "patient.birth_date": "birth_date",
    "patient.patient_id": "patient_id",
    "appointments[].department.name": "department_name",
    "appointments[].department.code": "department_code",
    "appointments[].doctor.name": "doctor_name",
    "appointments[].doctor.id": "doctor_id",
}

_PATH = re.compile(r"[^.\s]+(?:\.[^.\s]+)*")
_SEX = {"F": "F", "K": "F", "M": "M", "E": "M"}
UnavailableReason = Literal["unavailable", "unauthorized", "bad_response", "not_configured"]


class LookupNoMatch(Exception):
    """Unknown number, or no appointment on that day. Carries nothing."""

    def __init__(self) -> None:
        super().__init__("no_match")


class LookupUnavailable(Exception):
    """The service could not answer. ``reason`` is a closed code; the message is the code and no more."""

    def __init__(self, reason: UnavailableReason = "unavailable") -> None:
        super().__init__(reason)
        self.reason: UnavailableReason = reason


def _bad() -> LookupUnavailable:
    return LookupUnavailable("bad_response")


@dataclass(frozen=True)
class Patient:
    first_name: str
    last_name: str
    sex: str | None
    age_years: int | None
    birth_date: dt.date | None = None
    patient_id: str | None = None

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass(frozen=True)
class Appointment:
    appointment_id: str
    date: dt.date
    time: dt.time | None
    department_name: str
    doctor_name: str
    department_code: str | None = None
    doctor_id: str | None = None
    #: The service's numeric department id, when it sends one beside (or in place of) the code.
    department_id: str | None = None
    #: The moment as the service gave it, when it sent one value for date and time.
    starts_at: dt.datetime | None = None
    #: The service's own identifier block, whole.
    identifiers: dict[str, Any] = field(default_factory=dict)
    #: Fields of this appointment that the contract does not name.
    extra: dict[str, Any] = field(default_factory=dict)
    #: Only when a service sends one. The contract's source for the context is the owner's SQL write
    #: (section 3.5); this value is never stored in the lookup ticket.
    previous_context: Any = None


@dataclass(frozen=True)
class LookupResult:
    patient: Patient
    appointments: tuple[Appointment, ...]
    #: Top-level fields of the answer that the contract does not name.
    extra: dict[str, Any] = field(default_factory=dict)


class AppointmentLookup(Protocol):
    #: ``http`` or ``not_configured`` (``fake`` for the test double); shown by the health profile.
    name: str

    async def find(self, tc: str, on: dt.date) -> LookupResult:
        """Every appointment of ``on`` for ``tc``. Raises LookupNoMatch or LookupUnavailable."""
        ...


# ---------------------------------------------------------------------------------------------------------
# field map
# ---------------------------------------------------------------------------------------------------------


def validate_field_map(value: Any) -> dict[str, str]:
    """``value`` as a field map: canonical path → the service's dotted path. Raises ValueError."""
    if not isinstance(value, Mapping):
        raise ValueError("appointments.field_map must be an object")
    if len(value) > MAX_FIELD_MAP_ENTRIES:
        raise ValueError(f"appointments.field_map holds at most {MAX_FIELD_MAP_ENTRIES} entries")
    out: dict[str, str] = {}
    for key, path in value.items():
        if key not in CANONICAL_FIELDS:
            raise ValueError("appointments.field_map names a field the contract does not have")
        if not isinstance(path, str) or not _PATH.fullmatch(path):
            raise ValueError("appointments.field_map values are dotted paths such as 'hasta.ad'")
        out[str(key)] = path
    return out


def validate_url(url: str) -> str:
    """The service address: http(s); an address literal must be loopback or private (the pod has no
    internet, and a public address here is a mistake). A host name is taken as given."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("appointments.url must be an http(s) URL")
    if parts.query or parts.fragment:
        raise ValueError("appointments.url takes no query string")
    try:
        address = ip_address(parts.hostname)
    except ValueError:
        return url
    if not (address.is_loopback or address.is_private):
        raise ValueError("appointments.url must be a loopback or private address")
    return url


def _path(field_map: Mapping[str, str], canonical: str) -> str:
    return field_map.get(canonical) or canonical.removeprefix(_PER_APPOINTMENT)


def _take(source: dict[str, Any], path: str) -> Any:
    """Remove and return the value at dotted ``path``; containers emptied by that are removed too, so
    what is left in ``source`` afterwards is exactly what nobody asked for."""
    keys = path.split(".")
    trail: list[dict[str, Any]] = []
    node: Any = source
    for key in keys[:-1]:
        if not isinstance(node, dict) or key not in node:
            return None
        trail.append(node)
        node = node[key]
    if not isinstance(node, dict) or keys[-1] not in node:
        return None
    value = node.pop(keys[-1])
    for parent, key in zip(reversed(trail), reversed(keys[:-1]), strict=True):
        if parent[key] == {}:
            del parent[key]
    return value


def _text(value: Any) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _required(value: Any) -> str:
    text = _text(value)
    if text is None:
        raise _bad()
    return text


def _date(value: Any) -> dt.date | None:
    """ISO ``YYYY-MM-DD`` or the form's ``DD.MM.YYYY``; None when absent; a bad value raises."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise _bad()
    for parse in (dt.date.fromisoformat, lambda v: dt.datetime.strptime(v, "%d.%m.%Y").date()):  # noqa: DTZ007
        try:
            return parse(value.strip())
        except ValueError:
            continue
    raise _bad()


def _time(value: Any) -> dt.time | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", value.strip()):
        raise _bad()
    try:
        return dt.time.fromisoformat(value.strip()).replace(second=0, microsecond=0)
    except ValueError:
        raise _bad() from None


def _moment(value: Any) -> dt.datetime | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise _bad()
    try:
        return dt.datetime.fromisoformat(value.strip())
    except ValueError:
        raise _bad() from None


def _age(value: Any, birth: dt.date | None, on: dt.date) -> int | None:
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 130:
        return value
    if birth is None or birth > on:
        return None
    years = on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))
    return years if years <= 130 else None


def _sex(value: Any) -> str | None:
    return _SEX.get(value.strip().upper()[:1]) if isinstance(value, str) and value.strip() else None


def map_response(payload: Any, on: dt.date, field_map: Mapping[str, str]) -> LookupResult:
    """The service's ``200`` answer in canonical form. An empty list raises LookupNoMatch; a missing
    required field or an appointment on another day raises LookupUnavailable(``bad_response``)."""
    if not isinstance(payload, dict):
        raise _bad()
    rest = copy.deepcopy(payload)
    items = _take(rest, _path(field_map, "appointments"))
    if not isinstance(items, list):
        raise _bad()
    if not items:
        raise LookupNoMatch

    def root(name: str) -> Any:
        return _take(rest, _path(field_map, f"patient.{name}"))

    birth = _date(root("birth_date"))
    patient = Patient(
        first_name=_required(root("first_name")),
        last_name=_required(root("last_name")),
        sex=_sex(root("sex")),
        age_years=_age(root("age_years"), birth, on),
        birth_date=birth,
        patient_id=_text(root("patient_id")),
    )
    return LookupResult(
        patient=patient,
        appointments=tuple(_appointment(item, on, field_map) for item in items),
        extra=rest,
    )


def _appointment(item: Any, on: dt.date, field_map: Mapping[str, str]) -> Appointment:
    if not isinstance(item, dict):
        raise _bad()

    def take(name: str) -> Any:
        return _take(item, _path(field_map, _PER_APPOINTMENT + name))

    appointment_id = _required(take("appointment_id"))
    starts_at = _moment(take("starts_at"))
    day = _date(take("date")) or (starts_at.date() if starts_at else on)
    if day != on:
        raise _bad()
    time = _time(take("time")) or (starts_at.time().replace(second=0, microsecond=0) if starts_at else None)
    identifiers = take("identifiers")
    if identifiers is None:
        identifiers = {}
    if not isinstance(identifiers, dict):
        raise _bad()
    return Appointment(
        appointment_id=appointment_id,
        date=day,
        time=time,
        department_name=_required(take("department.name")),
        department_code=_text(take("department.code")),
        department_id=_text(take("department.id")),
        doctor_name=_required(take("doctor.name")),
        doctor_id=_text(take("doctor.id")),
        starts_at=starts_at,
        identifiers=identifiers,
        previous_context=take("previous_context"),
        extra={key: value for key, value in item.items() if value is not None},
    )


def identifiers_document(result: LookupResult, appointment: Appointment) -> dict[str, Any]:
    """``previsit_record.identifiers`` for one appointment (section 4.1): everything the service returned
    for it, with the fields the contract does not name under ``extra``."""
    patient = result.patient
    return {
        "schema": IDENTIFIERS_SCHEMA,
        "appointment_id": appointment.appointment_id,
        "patient": {
            "first_name": patient.first_name,
            "last_name": patient.last_name,
            "sex": patient.sex,
            "age_years": patient.age_years,
            "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
            "patient_id": patient.patient_id,
        },
        "department": {
            "name": appointment.department_name,
            "code": appointment.department_code,
            **({"id": appointment.department_id} if appointment.department_id else {}),
        },
        "doctor": {"name": appointment.doctor_name, "id": appointment.doctor_id},
        "appointment": {
            "date": appointment.date.isoformat(),
            "time": appointment.time.strftime("%H:%M") if appointment.time else None,
        },
        "extra": {**result.extra, **appointment.extra, **appointment.identifiers},
    }


# ---------------------------------------------------------------------------------------------------------
# adapters
# ---------------------------------------------------------------------------------------------------------


class HttpAppointmentLookup:
    """``POST {url}`` with ``{"tc", "date"}``; one retry on a connect error only."""

    name = "http"

    def __init__(
        self,
        url: str,
        *,
        timeout_s: float = 5.0,
        field_map: Mapping[str, str] | None = None,
        api_key: str | Callable[[], str] = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = url
        self._timeout_s = timeout_s
        self._field_map = validate_field_map(field_map or {})
        self._api_key = api_key
        self._client = client
        #: True once an answer carried the stand-in server's marker header: the pod is not on the real
        #: service yet, and the health profile says ``fake``.
        self.stand_in = False

    async def find(self, tc: str, on: dt.date) -> LookupResult:
        if self._client is not None:
            answer = await self._post(self._client, tc, on)
        else:
            async with httpx.AsyncClient() as client:
                answer = await self._post(client, tc, on)
        self.stand_in = STAND_IN_HEADER in answer.headers
        status = answer.status_code
        if status == 404:
            raise LookupNoMatch
        if status in (401, 403):
            raise LookupUnavailable("unauthorized")
        if status == 429 or status >= 500:
            raise LookupUnavailable("unavailable")
        if status != 200 or len(answer.content) > MAX_RESPONSE_BYTES:
            raise _bad()
        try:
            payload = answer.json()
        except ValueError:
            # ``from None``: the decoder's message may quote the body.
            raise _bad() from None
        return map_response(payload, on, self._field_map)

    async def _post(self, client: httpx.AsyncClient, tc: str, on: dt.date) -> httpx.Response:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        key = self._api_key() if callable(self._api_key) else self._api_key
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {"tc": tc, "date": on.isoformat()}
        failed = False
        for attempt in (1, 2):
            try:
                return await client.post(
                    self._url,
                    json=body,
                    headers=headers,
                    timeout=self._timeout_s,
                    extensions={"onvizit_endpoint": "appointments", "onvizit_attempt": attempt - 1},
                )
            except httpx.ConnectError:
                failed = attempt == 2
            except (httpx.HTTPError, httpx.InvalidURL):
                failed = True
            if failed:
                break
        # Raised outside the handlers, so the transport's exception (which may name the address or
        # repeat the request) is neither the cause nor the context of this one.
        raise LookupUnavailable("unavailable")


class NotConfiguredLookup:
    """No appointment service is set: every lookup is unavailable, and staff-started sessions remain."""

    name = "not_configured"

    async def find(self, tc: str, on: dt.date) -> LookupResult:
        raise LookupUnavailable("not_configured")


def build_lookup(
    settings: Any, client: httpx.AsyncClient | None, api_key: str | Callable[[], str] | None = None
) -> AppointmentLookup:
    """The adapter the start settings select. ``fake`` names the in-process test double, which lives with
    the tests and is put in place by them; on its own it means that no service is set, so lookups answer
    "no result" and never invented appointments."""
    return lookup_for(
        {
            "appointments.adapter": settings.appointments_adapter,
            "appointments.url": settings.appointments_url,
            "appointments.timeout_ms": settings.appointments_timeout_ms,
            "appointments.field_map": settings.appointments_field_map,
        },
        client,
        settings.appointments_api_key if api_key is None else api_key,
    )


def lookup_for(
    values: Mapping[str, Any], client: httpx.AsyncClient | None, api_key: str | Callable[[], str]
) -> AppointmentLookup:
    """The adapter the ``appointments.*`` settings select (the start values or the panel's)."""
    if values["appointments.adapter"] == "http" and values["appointments.url"]:
        return HttpAppointmentLookup(
            values["appointments.url"],
            timeout_s=values["appointments.timeout_ms"] / 1000,
            field_map=values["appointments.field_map"],
            api_key=api_key,
            client=client,
        )
    return NotConfiguredLookup()
