"""Appointment lookup adapter (docs/contracts/onprem-v1.md section 5.1 and 5.2).

``AppointmentLookup.find(tc, on)`` answers with the person and every appointment of that day, or raises
:class:`LookupNoMatch` or :class:`LookupUnavailable`. ``appointments.field_map`` (a setting) maps the
canonical field paths below onto the service's own, and the wire settings (:class:`Wire`: method, key
header, request body template, where the patient fields are, accepted date formats, an optional doctor, a
synthesised appointment id) bridge a service whose shape differs further, so wiring the real service is a
settings change. Every default is the canonical shape. Whatever the service sends that this contract does
not name is kept (``extra``), never dropped.

The TC number is passed in memory and in the request body only. Nothing in this module logs, and no error
raised here carries the number, the service's answer or an exception that might repeat either.
"""

from __future__ import annotations

import contextlib
import copy
import datetime as dt
import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from onvizit_obs import onnet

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
    "UnavailableReason",
    "Wire",
    "build_lookup",
    "identifiers_document",
    "map_response",
    "render_request",
    "synthesized_id",
    "validate_date_formats",
    "validate_field_map",
    "validate_request_template",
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
    "appointments[].branch_code",
    "appointments[].facility",
    "appointments[].slot",
    "appointments[].cancelled",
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
#: Fields never kept from an answer, whatever the field map says: the identity number again (the row has
#: it in its own column) and any phone number (nothing here needs one). Matched on the folded field name.
_NOT_KEPT = re.compile(
    r"(^|_)(tc|tckn|tckimlik|tckimlikno|kimlik|kimlikno|identity|national|nationalid)(_|$)"
    r"|phone|telefon|gsm|mobile|(^|_)(tel|cep|ceptel|ceptelefon)(_|$)"
)
#: A ``cancelled`` value that says the appointment is cancelled.
_CANCELLED = frozenset({"1", "true", "e", "evet", "y", "yes", "iptal", "cancelled", "canceled"})
_SEX = {"F": "F", "K": "F", "M": "M", "E": "M"}
UnavailableReason = Literal[
    "unavailable", "unauthorized", "request_rejected", "bad_response", "not_configured"
]
#: Answers that say the request itself is not what the service takes (body, method, media type): a
#: configuration fault, like a refused key.
_REQUEST_REJECTED = frozenset({400, 405, 415, 422})
_PATIENT = ("first_name", "last_name", "sex", "age_years", "birth_date", "patient_id")

# --- the wire shape (section 5.1, "Services of another shape") ------------------------------------------

#: The date formats read when ``appointments.date_formats`` is empty: ISO ``YYYY-MM-DD`` and the form's
#: ``DD.MM.YYYY``. ``iso`` is an ISO date, ``iso_datetime`` an ISO date and time; anything else is a
#: ``strptime`` format.
DEFAULT_DATE_FORMATS: tuple[str, ...] = ("iso", "%d.%m.%Y")
ISO_DATE, ISO_DATETIME = "iso", "iso_datetime"
MAX_DATE_FORMATS = 8
_FORMAT = re.compile(r"[%A-Za-z0-9 .:/_,T-]{2,32}")
_DIRECTIVE = re.compile(r"%(.)")
_DIRECTIVES = frozenset("dmyYHMSbBjIpfz%")
_TIME_DIRECTIVES = frozenset("HIMS")
#: Placeholders of a request body template: the number, the day in ISO form, the day in a strftime form.
_MARK = re.compile(r"\{(tc|date|date_fmt:([^{}]*))\}")
TC_MARK = "{tc}"
MAX_TEMPLATE_NODES = 64
MAX_TEMPLATE_DEPTH = 4
MAX_TEMPLATE_TEXT = 256
#: A synthesised appointment id: ``OV1-`` and 32 hex characters of SHA-256 over this namespace, the
#: number, the day, the time and the department (contract section 5.1). Never the number in clear.
SYNTH_PREFIX = "OV1-"
SYNTH_NAMESPACE = "onvizit.appointment-id/1"


def _format_ok(fmt: Any, *, with_time: bool | None = None) -> bool:
    if not isinstance(fmt, str) or not _FORMAT.fullmatch(fmt) or "%" not in fmt:
        return False
    found = set(_DIRECTIVE.findall(fmt))
    if not found <= _DIRECTIVES or fmt.count("%") != len(_DIRECTIVE.findall(fmt)):
        return False
    day = "j" in found or ("d" in found and found & {"m", "b", "B"})
    if not (day and found & {"Y", "y"}):
        return False
    return with_time is None or bool(found & _TIME_DIRECTIVES) == with_time


def validate_date_formats(value: Any) -> tuple[str, ...]:
    """``appointments.date_formats``: up to 8 entries, each ``iso``, ``iso_datetime`` or a ``strptime``
    format with a day, a month and a year (``%d.%m.%Y``, ``%Y%m%d``, ``%d.%m.%Y %H:%M``).
    Raises ValueError."""
    if not isinstance(value, (list, tuple)) or len(value) > MAX_DATE_FORMATS:
        raise ValueError(f"appointments.date_formats is a list of at most {MAX_DATE_FORMATS} formats")
    for fmt in value:
        if fmt not in (ISO_DATE, ISO_DATETIME) and not _format_ok(fmt):
            raise ValueError(
                "appointments.date_formats: iso, iso_datetime or a strptime format with %d %m %Y"
            )
    return tuple(value)


def validate_request_template(value: Any) -> dict[str, Any]:
    """``appointments.request_template``: a JSON object whose strings may carry ``{tc}``, ``{date}`` and
    ``{date_fmt:<strftime>}``; ``{tc}`` must appear. Empty: the canonical body. Raises ValueError."""
    if not isinstance(value, Mapping):
        raise ValueError("appointments.request_template must be an object")
    if not value:
        return {}
    nodes = 0
    has_tc = False

    def walk(node: Any, depth: int) -> None:
        nonlocal nodes, has_tc
        nodes += 1
        if nodes > MAX_TEMPLATE_NODES or depth > MAX_TEMPLATE_DEPTH:
            raise ValueError("appointments.request_template is too large or too deep")
        if isinstance(node, Mapping):
            for key, item in node.items():
                if not isinstance(key, str) or not 0 < len(key) <= 64 or "{" in key or "}" in key:
                    raise ValueError("appointments.request_template: field names are 1-64 chars, no braces")
                walk(item, depth + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
        elif isinstance(node, str):
            if len(node) > MAX_TEMPLATE_TEXT:
                raise ValueError("appointments.request_template: a text is at most 256 chars")
            for mark in _MARK.finditer(node):
                has_tc |= mark.group(1) == "tc"
                if mark.group(2) is not None and not _format_ok(mark.group(2), with_time=False):
                    raise ValueError("appointments.request_template: {date_fmt:...} needs %d, %m and %Y")
            if "{" in _MARK.sub("", node) or "}" in _MARK.sub("", node):
                raise ValueError("appointments.request_template: only {tc}, {date} and {date_fmt:...}")
        elif node is not None and not isinstance(node, (bool, int, float)):
            raise ValueError("appointments.request_template holds JSON values only")

    walk(value, 0)
    if not has_tc:
        raise ValueError("appointments.request_template must say where the number goes ({tc})")
    return copy.deepcopy(dict(value))


def render_request(template: Mapping[str, Any], tc: str, on: dt.date) -> dict[str, Any]:
    """The request body: the canonical ``{"tc", "date"}`` for an empty template, else the template with
    its placeholders filled in. Only strings are filled; every value put in is a string."""
    if not template:
        return {"tc": tc, "date": on.isoformat()}

    def fill(text: str) -> str:
        def one(mark: re.Match[str]) -> str:
            if mark.group(1) == "tc":
                return tc
            return on.strftime(mark.group(2)) if mark.group(2) is not None else on.isoformat()

        return _MARK.sub(one, text)

    def walk(node: Any) -> Any:
        if isinstance(node, Mapping):
            return {key: walk(item) for key, item in node.items()}
        if isinstance(node, list):
            return [walk(item) for item in node]
        return fill(node) if isinstance(node, str) else node

    return walk(template)


@dataclass(frozen=True)
class Wire:
    """How the service is spoken to and how its answer is read, beyond the field map. The defaults are
    the canonical shape of section 5.1; each field is the ``appointments.<name>`` setting."""

    method: Literal["POST", "GET"] = "POST"
    #: The header that carries ``appointments.api_key`` (a gateway may drop ``Authorization``).
    auth_header: str = "Authorization"
    #: Put before the key with one space; empty: the key alone.
    auth_prefix: str = "Bearer"
    request_template: Mapping[str, Any] = field(default_factory=dict)
    #: ``root``: the patient fields are at the top of the answer; ``appointment``: in each appointment
    #: (field-map paths relative to the element), the top of the answer read where an element has none.
    patient_scope: Literal["root", "appointment"] = "root"
    date_formats: tuple[str, ...] = ()
    doctor_optional: bool = False
    #: No appointment id in the answer: a stable one is made from the number, day, time and department.
    synthesize_id: bool = False

    @classmethod
    def from_values(cls, values: Mapping[str, Any]) -> Wire:
        """The ``appointments.*`` values (settings snapshot or start values); a key left out is canonical."""
        found = {f.name: values[k] for f in fields(cls) if (k := f"appointments.{f.name}") in values}
        if "request_template" in found:
            found["request_template"] = validate_request_template(found["request_template"])
        if "date_formats" in found:
            found["date_formats"] = validate_date_formats(found["date_formats"])
        return cls(**found)

    def headers(self, key: str) -> dict[str, str]:
        if not key:
            return {}
        return {self.auth_header: f"{self.auth_prefix} {key}" if self.auth_prefix else key}


CANONICAL = Wire()


def synthesized_id(tc: str, day: dt.date, time: dt.time | None, department: str) -> str:
    """The stable appointment id of a service that sends none (contract section 5.1): the same number,
    day, time and department give the same id on every lookup, so one row per appointment still holds."""
    material = "|".join(
        (SYNTH_NAMESPACE, tc, day.isoformat(), time.strftime("%H:%M") if time else "", department)
    )
    return SYNTH_PREFIX + hashlib.sha256(material.encode()).hexdigest()[:32]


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
    #: None only where ``appointments.doctor_optional`` lets the service leave it out.
    doctor_name: str | None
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
    #: The branch (şube) code, the facility name and the service's own slot value, when it sends them.
    branch_code: str | None = None
    facility: str | None = None
    slot: str | None = None

    @property
    def synthesized(self) -> bool:
        """The service sent no appointment number (PAS no): the id is the stable ``OV1-`` one."""
        return bool(self.extra.get("onvizit_synthesized_id"))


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
    internet, and a public address here is a mistake). A host name must have a host name's shape (and be on
    ``[network] allowed_hosts`` when that is set); every connection to it checks that it resolves to the pod
    network only (``onvizit_obs.onnet``)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("appointments.url must be an http(s) URL")
    if parts.query or parts.fragment:
        raise ValueError("appointments.url takes no query string")
    if not onnet.GUARD.url_on_net(url, resolve=False):
        raise ValueError("appointments.url must be a loopback or private address")
    onnet.GUARD.require(url)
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


def _when(value: Any, formats: tuple[str, ...]) -> tuple[dt.date, dt.time | None] | None:
    """A day (and the time, when the format carries one) in the first of ``formats`` that reads it
    (:data:`DEFAULT_DATE_FORMATS` when empty); None when absent; a value no format reads raises."""
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)  # 20261219 sent as a number
    if not isinstance(value, str):
        raise _bad()
    text = value.strip()
    for fmt in formats or DEFAULT_DATE_FORMATS:
        try:
            if fmt == ISO_DATE:
                return dt.date.fromisoformat(text), None
            if fmt == ISO_DATETIME:
                moment = dt.datetime.fromisoformat(text)
                return moment.date(), moment.time().replace(second=0, microsecond=0)
            moment = dt.datetime.strptime(text, fmt)  # noqa: DTZ007 - a calendar day, no zone
        except ValueError:
            continue
        timed = bool(set(_DIRECTIVE.findall(fmt)) & _TIME_DIRECTIVES)
        return moment.date(), moment.time().replace(second=0, microsecond=0) if timed else None
    raise _bad()


def _date(value: Any, formats: tuple[str, ...] = ()) -> dt.date | None:
    when = _when(value, formats)
    return when[0] if when else None


def _time(value: Any) -> dt.time | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", value.strip()):
        raise _bad()
    try:
        return dt.time.fromisoformat(value.strip()).replace(second=0, microsecond=0)
    except ValueError:
        raise _bad() from None


def _moment(value: Any, formats: tuple[str, ...] = ()) -> dt.datetime | None:
    """One ISO date-time (``starts_at``); with ``appointments.date_formats`` set, a value in one of those
    formats that carries a time is read too."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise _bad()
    with contextlib.suppress(ValueError):
        return dt.datetime.fromisoformat(value.strip())
    when = _when(value, formats) if formats else None
    if when is None or when[1] is None:
        raise _bad()
    return dt.datetime.combine(when[0], when[1])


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


def _cancelled(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = _text(value)
    return text is not None and text.casefold() in _CANCELLED


def _folded_key(key: Any) -> str:
    text = str(key).replace("İ", "i").replace("I", "ı").lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _kept(source: dict[str, Any], tc: str | None) -> dict[str, Any]:
    """``source`` without what is never kept: an identity number or phone field by its name, any value
    equal to the number looked up, and empty values. Nested objects are cleaned the same way."""
    out: dict[str, Any] = {}
    for key, value in source.items():
        if value is None or _NOT_KEPT.search(_folded_key(key)):
            continue
        if tc is not None and isinstance(value, (str, int)) and str(value).strip() == tc:
            continue
        out[key] = _kept(value, tc) if isinstance(value, dict) else value
    return out


def map_response(
    payload: Any,
    on: dt.date,
    field_map: Mapping[str, str],
    wire: Wire = CANONICAL,
    tc: str | None = None,
) -> LookupResult:
    """The service's ``200`` answer in canonical form. An empty list raises LookupNoMatch; a missing
    required field or an appointment on another day raises LookupUnavailable(``bad_response``). ``tc`` is
    needed only to synthesise appointment ids (``wire.synthesize_id``)."""
    if not isinstance(payload, dict):
        raise _bad()
    rest = copy.deepcopy(payload)
    items = _take(rest, _path(field_map, "appointments"))
    if not isinstance(items, list):
        raise _bad()
    if not items:
        raise LookupNoMatch
    if not all(isinstance(item, dict) for item in items):
        raise _bad()

    def read(source: dict[str, Any]) -> dict[str, Any]:
        return {name: _take(source, _path(field_map, f"patient.{name}")) for name in _PATIENT}

    top = read(rest)
    raw = top
    if wire.patient_scope == "appointment":
        each = [read(item) for item in items]
        # One person: elements that name the person differently are not one lookup's answer.
        for name in ("first_name", "last_name", "patient_id"):
            if len({t.casefold() for e in each if (t := _text(e[name])) is not None}) > 1:
                raise _bad()
        raw = {
            name: next((e[name] for e in each if e[name] not in (None, "")), top[name]) for name in _PATIENT
        }
    birth = _date(raw["birth_date"], wire.date_formats)
    patient = Patient(
        first_name=_required(raw["first_name"]),
        last_name=_required(raw["last_name"]),
        sex=_sex(raw["sex"]),
        age_years=_age(raw["age_years"], birth, on),
        birth_date=birth,
        patient_id=_text(raw["patient_id"]),
    )
    appointments: list[Appointment] = []
    for item in items:
        appt = _appointment(item, on, field_map, wire, tc)
        if appt is None:
            continue  # cancelled: not offered, and its record is not returned (section 17)
        if wire.synthesize_id and any(a.appointment_id == appt.appointment_id for a in appointments):
            continue  # the same day, time and department twice: one appointment
        appointments.append(appt)
    if not appointments:
        raise LookupNoMatch
    return LookupResult(patient=patient, appointments=tuple(appointments), extra=_kept(rest, tc))


def _appointment(
    item: dict[str, Any], on: dt.date, field_map: Mapping[str, str], wire: Wire, tc: str | None
) -> Appointment | None:
    """One appointment of the answer; None when the service marks it cancelled."""

    def take(name: str) -> Any:
        return _take(item, _path(field_map, _PER_APPOINTMENT + name))

    if _cancelled(take("cancelled")):
        return None
    appointment_id = _text(take("appointment_id"))
    if appointment_id is None and not wire.synthesize_id:
        raise _bad()
    starts_at = _moment(take("starts_at"), wire.date_formats)
    when = _when(take("date"), wire.date_formats)
    day = when[0] if when else (starts_at.date() if starts_at else on)
    if day != on:
        raise _bad()
    time = _time(take("time")) or (when[1] if when else None)
    if time is None and starts_at:
        time = starts_at.time().replace(second=0, microsecond=0)
    identifiers = take("identifiers")
    if identifiers is None:
        identifiers = {}
    if not isinstance(identifiers, dict):
        raise _bad()
    department_name = _required(take("department.name"))
    department_code = _text(take("department.code"))
    department_id = _text(take("department.id"))
    doctor = take("doctor.name")
    doctor_name = _text(doctor) if wire.doctor_optional else _required(doctor)
    doctor_id = _text(take("doctor.id"))
    previous_context = take("previous_context")
    branch_code, facility, slot = (_text(take(name)) for name in ("branch_code", "facility", "slot"))
    identifiers = _kept(identifiers, tc)
    extra = _kept(item, tc)
    if appointment_id is None:
        if tc is None:
            raise _bad()
        appointment_id = synthesized_id(tc, day, time, department_code or department_name)
        extra["onvizit_synthesized_id"] = True
    return Appointment(
        appointment_id=appointment_id,
        date=day,
        time=time,
        department_name=department_name,
        department_code=department_code,
        department_id=department_id,
        doctor_name=doctor_name,
        doctor_id=doctor_id,
        starts_at=starts_at,
        identifiers=identifiers,
        previous_context=previous_context,
        extra=extra,
        branch_code=branch_code,
        facility=facility,
        slot=slot,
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
            "slot": appointment.slot,
            "branch_code": appointment.branch_code,
            "facility": appointment.facility,
        },
        "extra": {**result.extra, **appointment.extra, **appointment.identifiers},
    }


# ---------------------------------------------------------------------------------------------------------
# adapters
# ---------------------------------------------------------------------------------------------------------


class HttpAppointmentLookup:
    """``POST {url}`` with ``{"tc", "date"}`` (or the method, key header and body the :class:`Wire`
    names); one retry on a connect error only."""

    name = "http"

    def __init__(
        self,
        url: str,
        *,
        timeout_s: float = 5.0,
        field_map: Mapping[str, str] | None = None,
        api_key: str | Callable[[], str] = "",
        client: httpx.AsyncClient | None = None,
        wire: Wire = CANONICAL,
    ) -> None:
        self._url = url
        self._timeout_s = timeout_s
        self._field_map = validate_field_map(field_map or {})
        self._api_key = api_key
        self._client = client
        self.wire = wire
        #: True once an answer carried the stand-in server's marker header: the pod is not on the real
        #: service yet, and the health profile says ``fake``.
        self.stand_in = False

    async def find(self, tc: str, on: dt.date) -> LookupResult:
        if self._client is not None:
            answer = await self._send(self._client, tc, on)
        else:
            async with httpx.AsyncClient() as client:
                answer = await self._send(client, tc, on)
        self.stand_in = STAND_IN_HEADER in answer.headers
        status = answer.status_code
        if status == 404:
            raise LookupNoMatch
        if status in (401, 403):
            raise LookupUnavailable("unauthorized")
        if status in _REQUEST_REJECTED:
            raise LookupUnavailable("request_rejected")
        if status == 429 or status >= 500:
            raise LookupUnavailable("unavailable")
        if status != 200 or len(answer.content) > MAX_RESPONSE_BYTES:
            raise _bad()
        try:
            payload = answer.json()
        except ValueError:
            # ``from None``: the decoder's message may quote the body.
            raise _bad() from None
        return map_response(payload, on, self._field_map, self.wire, tc)

    async def _send(self, client: httpx.AsyncClient, tc: str, on: dt.date) -> httpx.Response:
        key = self._api_key() if callable(self._api_key) else self._api_key
        headers = {"Content-Type": "application/json", "Accept": "application/json", **self.wire.headers(key)}
        # The number goes in the body with GET too: never in the address or the query.
        body = render_request(self.wire.request_template, tc, on)
        failed = False
        for attempt in (1, 2):
            try:
                return await client.request(
                    self.wire.method,
                    self._url,
                    json=body,
                    headers=headers,
                    timeout=self._timeout_s,
                    # A 404 is the service's "no appointment for this number": an answer, not a failure.
                    extensions={
                        "onvizit_endpoint": "appointments",
                        "onvizit_attempt": attempt - 1,
                        "onvizit_answered": (404,),
                    },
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


def start_values(settings: Any) -> dict[str, Any]:
    """The ``appointments.*`` values the process was started with. The wire keys have no start variable:
    they are canonical until the panel or ``onvizitctl settings set`` changes them."""
    return {
        "appointments.adapter": settings.appointments_adapter,
        "appointments.url": settings.appointments_url,
        "appointments.timeout_ms": settings.appointments_timeout_ms,
        "appointments.field_map": settings.appointments_field_map,
    }


def build_lookup(
    settings: Any, client: httpx.AsyncClient | None, api_key: str | Callable[[], str] | None = None
) -> AppointmentLookup:
    """The adapter the start settings select. ``fake`` names the in-process test double, which lives with
    the tests and is put in place by them; on its own it means that no service is set, so lookups answer
    "no result" and never invented appointments."""
    return lookup_for(
        start_values(settings), client, settings.appointments_api_key if api_key is None else api_key
    )


def lookup_for(
    values: Mapping[str, Any], client: httpx.AsyncClient | None, api_key: str | Callable[[], str]
) -> AppointmentLookup:
    """The adapter the ``appointments.*`` settings select (the start values or the panel's)."""
    if values["appointments.adapter"] == "http" and values["appointments.url"]:
        onnet.GUARD.require(values["appointments.url"])  # every connection checks the name again
        return HttpAppointmentLookup(
            values["appointments.url"],
            timeout_s=values["appointments.timeout_ms"] / 1000,
            field_map=values["appointments.field_map"],
            api_key=api_key,
            client=client,
            wire=Wire.from_values(values),
        )
    return NotConfiguredLookup()
