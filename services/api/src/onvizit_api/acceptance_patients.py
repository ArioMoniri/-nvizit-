"""Acceptance test patients (owner decision 99; migration 0017): the go-live test identities the owner
creates in the admin panel at move time, each with one appointment on the day it is looked up.

- The booth's lookup answers such a T.C. number from this table (:func:`lookup_result`), never from the
  appointment service. The appointment id is ``TEST-<label>`` and the identifiers carry
  ``extra.onvizit_test = true``; the pre-visit row it leads to is ``is_test`` (left out of the records list
  and its counts, and offered no research).
- ``onvizitctl acceptance`` reads them (``onvizit-admin acceptance identities``) instead of a file.
- The T.C. number must pass the checksum. It is never logged, never in an audit row and never answered
  whole: the panel sees its last two digits only.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import tc as tc_number
from onvizit_api.appointments import Appointment, LookupResult, Patient
from onvizit_api.canonical import utcnow
from onvizit_api.models import AcceptancePatient

#: The identifiers' marker of a test appointment (``identifiers.extra``).
TEST_MARK = "onvizit_test"
APPOINTMENT_PREFIX = "TEST-"
MAX_PATIENTS = 50
_LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_TIME = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_TEXT = {"first_name": 64, "last_name": 64, "department_code": 64, "department_name": 128, "doctor_name": 128}


def _invalid(field: str) -> SafeError:
    return SafeError("invalid_field", f"Geçersiz alan: {field}.", status_code=422, ids={"field": field})


def is_test(identifiers: Any) -> bool:
    """Whether an identifiers document (a lookup ticket's choice) is a test appointment's."""
    extra = identifiers.get("extra") if isinstance(identifiers, dict) else None
    return isinstance(extra, dict) and extra.get(TEST_MARK) is True


def _mask(number: str) -> str:
    """Test identities show their last four digits (on-site spec 7983156093 A); the rest on a reveal only."""
    return "*" * 7 + number[-4:]


def view(row: AcceptancePatient) -> dict[str, Any]:
    """The panel's view: the T.C. number's last four digits only (the whole number only through a reveal)."""
    return {
        "id": str(row.id),
        "label": row.label,
        "tc_masked": _mask(row.tc),
        "first_name": row.first_name,
        "last_name": row.last_name,
        "sex": row.sex,
        "age_years": row.age_years,
        "department_code": row.department_code,
        "department_name": row.department_name,
        "doctor_name": row.doctor_name,
        "appointment_time": row.appointment_time.strftime("%H:%M") if row.appointment_time else None,
        "appointment_id": APPOINTMENT_PREFIX + row.label,
        "updated_at": row.updated_at.isoformat(),
    }


def clean(body: Any, *, partial: bool = False) -> dict[str, Any]:
    """The checked fields of a create (all required but sex, age and time) or an update (any of them)."""
    if not isinstance(body, dict):
        raise _invalid("body")
    out: dict[str, Any] = {}
    known = {"label", "tc", "sex", "age_years", "appointment_time", *_TEXT}
    if set(body) - known:
        raise _invalid(sorted(set(body) - known)[0])
    for key in ("label", "tc", *_TEXT):
        if key not in body:
            if not partial:
                raise _invalid(key)
            continue
        value = body[key]
        if not isinstance(value, str) or not value.strip():
            raise _invalid(key)
        value = value.strip()
        if key == "label" and not _LABEL.match(value):
            raise _invalid(key)
        if key == "tc" and not tc_number.is_valid(value):
            raise _invalid(key)  # the checksum (and the rest of the T.C. rules) must hold
        if key in _TEXT and len(value) > _TEXT[key]:
            raise _invalid(key)
        out[key] = value
    if "sex" in body:
        if body["sex"] not in (None, "F", "M"):
            raise _invalid("sex")
        out["sex"] = body["sex"]
    if "age_years" in body:
        age = body["age_years"]
        if age is not None and (not isinstance(age, int) or isinstance(age, bool) or not 0 <= age <= 120):
            raise _invalid("age_years")
        out["age_years"] = age
    if "appointment_time" in body:
        raw = body["appointment_time"]
        if raw is not None and (not isinstance(raw, str) or not _TIME.match(raw)):
            raise _invalid("appointment_time")
        out["appointment_time"] = dt.time.fromisoformat(raw) if raw else None
    return out


async def list_all(db: AsyncSession) -> list[AcceptancePatient]:
    return list((await db.execute(select(AcceptancePatient).order_by(AcceptancePatient.label))).scalars())


async def get(db: AsyncSession, patient_id: str) -> AcceptancePatient:
    try:
        key = uuid.UUID(patient_id)
    except ValueError:
        raise SafeError("not_found", "Bulunamadı.", status_code=404) from None
    row = await db.get(AcceptancePatient, key, with_for_update=True)
    if row is None:
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    return row


def _taken() -> SafeError:
    return SafeError(
        "acceptance_patient_exists", "Bu etiket ya da kimlik numarası zaten kayıtlı.", status_code=409
    )


async def create(db: AsyncSession, fields: dict[str, Any], actor: str) -> AcceptancePatient:
    if len(await list_all(db)) >= MAX_PATIENTS:
        raise SafeError("too_many", "En çok 50 test hastası olabilir.", status_code=422)
    row = AcceptancePatient(**fields, updated_by=actor, created_at=utcnow(), updated_at=utcnow())
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        raise _taken() from None
    return row


async def update(db: AsyncSession, row: AcceptancePatient, fields: dict[str, Any], actor: str) -> None:
    try:
        async with db.begin_nested():
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_by, row.updated_at = actor, utcnow()
            await db.flush()
    except IntegrityError:
        raise _taken() from None


async def lookup_result(db: AsyncSession, number: str, on: dt.date) -> LookupResult | None:
    """The test patient of ``number`` with its appointment on ``on``; None when it is no test patient."""
    row = (
        await db.execute(select(AcceptancePatient).where(AcceptancePatient.tc == number))
    ).scalar_one_or_none()
    if row is None:
        return None
    appointment = Appointment(
        appointment_id=APPOINTMENT_PREFIX + row.label,
        date=on,
        time=row.appointment_time,
        department_name=row.department_name,
        doctor_name=row.doctor_name,
        department_code=row.department_code,
        identifiers={TEST_MARK: True},
    )
    patient = Patient(row.first_name, row.last_name, row.sex, row.age_years)
    return LookupResult(patient=patient, appointments=(appointment,))


async def identities(db: AsyncSession) -> dict[str, dict[str, str]]:
    """``{"<label>": {"tc": "<11 digits>"}}`` for ``onvizitctl acceptance`` (stdout of the admin tool)."""
    return {row.label: {"tc": row.tc} for row in await list_all(db)}
