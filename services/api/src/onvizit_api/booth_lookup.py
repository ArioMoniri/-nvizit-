"""TC-only appointment lookup for the booth (docs/contracts/onprem-v1.md section 5.3).

One lookup: check the limits, validate the number, read the existing pre-visit rows of that person and
day, call the appointment service once, keep the result in a ``lookup_ticket`` for the verification
screen, and write one ``data_access`` audit row with the kiosk and the outcome. No session and no
pre-visit row is created here; that happens when the patient confirms the verification screen.

The TC number lives in ``lookup_ticket`` and ``previsit_record`` only. It is not logged, not a metric
label, not in an audit row, and never part of an answer.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import uuid
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

import httpx
from onvizit_obs import SafeError
from onvizit_obs.tlspin import pin_key
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import (
    acceptance_patients,
    audit,
    department_discovery,
    kiosk_errors,
    previsit_store,
    settings_store,
    tc,
)
from onvizit_api.appointments import (
    AppointmentLookup,
    LookupNoMatch,
    LookupResult,
    LookupUnavailable,
    UnavailableReason,
    identifiers_document,
    lookup_for,
    start_values,
)
from onvizit_api.canonical import utcnow
from onvizit_api.metrics import APPOINTMENT_LOOKUPS
from onvizit_api.models import LookupTicket, PrevisitRecord
from onvizit_api.secrets_store import LiveSecrets

__all__ = ["LookupLimits", "LookupService", "RateLimiter", "Ticket", "lookup_limits"]

TICKET_SCHEMA = "onvizit.lookup-ticket/1"
#: Türkiye keeps one offset all year; "today" and the times shown to the booth are in it.
ISTANBUL = dt.timezone(dt.timedelta(hours=3))
ACTION_LOOKUP = "appointment.lookup"
ACTION_REJECTED = "appointment.lookup_rejected"
APPOINTMENT_KEYS = (
    "appointments.adapter",
    "appointments.url",
    "appointments.timeout_ms",
    "appointments.field_map",
    "appointments.method",
    "appointments.auth_header",
    "appointments.auth_prefix",
    "appointments.request_template",
    "appointments.patient_scope",
    "appointments.date_formats",
    "appointments.doctor_optional",
    "appointments.synthesize_id",
    "appointments.tls_pin_sha256",
)
#: The outcome of the latest call -> the configuration fault the health profile names (none otherwise):
#: the key refused, the request refused (body template, method), the answer not readable (field map,
#: date formats, a missing id or doctor).
FAULTS = {"unauthorized": "auth", "request_rejected": "request", "bad_response": "response"}
API_KEY = "appointments.api_key"
#: The health and panel warning when the service never sends its own appointment number.
PAS_MISSING = "pas_missing"
_MINUTE, _HOUR = 60.0, 3600.0
#: Top-level keys of the form JSON that are not parts of the form.
_NOT_PARTS = frozenset({"schema", "form_map_version"})


def appointment_values(snap: settings_store.Snapshot, settings: Any) -> dict[str, Any]:
    """The ``appointments.*`` values in force: the panel's where it set a key, else the start value."""
    values = {**snap.values, **start_values(settings)}
    values.update({k: snap.values[k] for k in APPOINTMENT_KEYS if k in snap.changed})
    return values


def _no_result() -> SafeError:
    # One answer for "no such person", "no appointment today" and "the service is down": the screen
    # cannot be used to learn which, and the audit row records it.
    return SafeError("lookup_no_result", "Randevunuzu bulamadık. Lütfen danışmaya başvurun.", status_code=404)


@dataclass(frozen=True)
class LookupLimits:
    ticket_ttl_s: int
    per_kiosk_per_min: int
    per_kiosk_per_hour: int
    global_per_min: int


#: Panel key -> start setting of each limit.
LIMIT_KEYS = {
    "lookup.ticket_ttl_s": "lookup_ticket_ttl_s",
    "lookup.rate_per_kiosk_per_min": "lookup_rate_per_kiosk_per_min",
    "lookup.rate_per_kiosk_per_hour": "lookup_rate_per_kiosk_per_hour",
    "lookup.rate_global_per_min": "lookup_rate_global_per_min",
}
KIOSK_LIMITS_KEY = "lookup.kiosk_limits"
#: What a kiosk is counted by (``deps.kiosk_id``): its enrolled device, else its source address.
_KIOSK = re.compile(r"^(addr|device):[A-Za-z0-9.:_%\[\]-]{1,80}$")
#: The bounds of a kiosk's own limits: the same as the limits for every kiosk.
KIOSK_BOUNDS = {"per_min": (1, 60), "per_hour": (1, 1000)}


def validate_kiosk_limits(value: Any) -> dict[str, dict[str, int]]:
    """``lookup.kiosk_limits``: kiosk (``addr:<ip>`` or ``device:<id>``) -> ``{per_min, per_hour}`` (either
    or both, each within the bounds of the limit for every kiosk). ValueError otherwise."""
    if not isinstance(value, dict) or len(value) > 64:
        raise ValueError("lookup.kiosk_limits: an object of at most 64 kiosks")
    for kiosk, limits in value.items():
        if not isinstance(kiosk, str) or not _KIOSK.match(kiosk):
            raise ValueError("lookup.kiosk_limits: a kiosk is addr:<address> or device:<id>")
        if not isinstance(limits, dict) or not limits or set(limits) - set(KIOSK_BOUNDS):
            raise ValueError("lookup.kiosk_limits: per_min and/or per_hour for each kiosk")
        for name, n in limits.items():
            low, high = KIOSK_BOUNDS[name]
            if type(n) is not int or not low <= n <= high:
                raise ValueError(f"lookup.kiosk_limits: {name} is {low}-{high}")
    return value


def lookup_limits(
    settings: Any, snap: settings_store.Snapshot | None = None, kiosk: str | None = None
) -> LookupLimits:
    """The limits as they are set now, read on every lookup so a change applies at once: a key set in the
    admin panel wins over the start setting, and a kiosk named in ``lookup.kiosk_limits`` has its own
    per-minute and per-hour limit (the others keep the limit for every kiosk). The limit is never off."""
    values = {attr: getattr(settings, attr) for attr in LIMIT_KEYS.values()}
    if snap is not None:
        values |= {attr: snap.values[key] for key, attr in LIMIT_KEYS.items() if key in snap.changed}
    own: Mapping[str, int] = {}
    if snap is not None and kiosk is not None:
        table = snap.values.get(KIOSK_LIMITS_KEY) or {}
        found = table.get(kiosk) if isinstance(table, dict) else None
        own = found if isinstance(found, dict) else {}
    return LookupLimits(
        ticket_ttl_s=values["lookup_ticket_ttl_s"],
        per_kiosk_per_min=int(own.get("per_min", values["lookup_rate_per_kiosk_per_min"])),
        per_kiosk_per_hour=int(own.get("per_hour", values["lookup_rate_per_kiosk_per_hour"])),
        global_per_min=values["lookup_rate_global_per_min"],
    )


class RateLimiter:
    """Sliding windows in memory: per kiosk per minute and per hour, and all kiosks per minute.

    The time is passed in, so a test moves it. A refused attempt is not counted, so a limit releases
    exactly one window after the attempts that filled it. The state is this process's own: the pod runs
    one API process; with several, each would count separately.
    """

    def __init__(self) -> None:
        self._kiosks: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()

    def acquire(self, kiosk: str, now: float, limits: LookupLimits) -> float | None:
        """Count one lookup for ``kiosk``. None when allowed, else the seconds until it would be."""
        self._forget(now)
        hits = self._kiosks.get(kiosk, deque())
        waits = [
            self._wait(self._all, now, _MINUTE, limits.global_per_min),
            self._wait(hits, now, _MINUTE, limits.per_kiosk_per_min),
            self._wait(hits, now, _HOUR, limits.per_kiosk_per_hour),
        ]
        wait = max(waits)
        if wait > 0:
            return wait
        hits.append(now)
        self._kiosks[kiosk] = hits
        self._all.append(now)
        return None

    def tracked(self) -> int:
        return len(self._kiosks)

    def reset(self, kiosk: str) -> int:
        """Forget ``kiosk``'s attempts (the admin's "reset the limit for this kiosk"); the limits stay as
        they are. Returns how many attempts were forgotten."""
        return len(self._kiosks.pop(kiosk, ()))

    def waiting(self, kiosk: str, now: float, limits: LookupLimits) -> float:
        """Seconds until ``kiosk`` may look up again by its own windows (0: it may now). Counts nothing."""
        hits = self._kiosks.get(kiosk, deque())
        return max(
            self._wait(hits, now, _MINUTE, limits.per_kiosk_per_min),
            self._wait(hits, now, _HOUR, limits.per_kiosk_per_hour),
        )

    @staticmethod
    def _wait(hits: deque[float], now: float, window: float, limit: int) -> float:
        inside = [t for t in hits if t > now - window]
        if len(inside) < limit:
            return 0.0
        # Allowed again when enough of the oldest attempts have left the window.
        return inside[len(inside) - limit] + window - now

    def _forget(self, now: float) -> None:
        while self._all and self._all[0] <= now - _MINUTE:
            self._all.popleft()
        for kiosk in list(self._kiosks):
            hits = self._kiosks[kiosk]
            while hits and hits[0] <= now - _HOUR:
                hits.popleft()
            if not hits:
                del self._kiosks[kiosk]


@dataclass(frozen=True)
class Ticket:
    """An open lookup ticket: what a session is created from once the patient has confirmed."""

    id: uuid.UUID
    kiosk_id: str
    tc: str
    visit_date: dt.date
    choices: tuple[Mapping[str, Any], ...]
    expires_at: dt.datetime

    def choice(self, choice_id: str) -> Mapping[str, Any] | None:
        """One appointment of the ticket: ``appointment_id``, ``identifiers`` (section 4.1) and the
        display copies. None for an id the ticket does not hold."""
        return next((c for c in self.choices if c.get("choice_id") == choice_id), None)


class LookupService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Any,
        adapter: AppointmentLookup,
        *,
        now: Callable[[], dt.datetime] = utcnow,
        client: httpx.AsyncClient | None = None,
        secrets: LiveSecrets | None = None,
        packs: Callable[[], Mapping[str, str]] | None = None,
        pins: dict[str, str] | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        # The question packs (code -> Turkish name) department discovery suggests from; None: no discovery.
        self.packs = packs
        # host:port -> the key the appointment service may keep using once its certificate has expired
        # (``appointments.tls_pin_sha256``); read by the http client's transport (onvizit_obs.tlspin).
        self.pins = pins if pins is not None else {}
        self.settings = settings
        self.adapter = adapter
        self.client = client
        self.secrets = secrets
        self._config: str | None = None
        self.now = now
        self.limiter = RateLimiter()
        self.last_outcome = "none"
        #: Appointments seen since the process started with the service's own number (PAS no) and with
        #: a synthesised one: only synthesised ones is the panel's warning "PAS no gelmiyor".
        self.ids_from_service = 0
        self.ids_synthesized = 0
        # Today's cloud deployment has no appointment lookup: unless a service is set there, the route
        # answers "no result" without reading or writing anything.
        self.enabled = settings.deployment == "onprem" or settings.appointments_adapter == "http"

    def status(self) -> dict[str, str]:
        """For the health profile: ``appointments`` is ``http``, ``fake`` (the in-process double, or an
        http address answered by the stand-in server) or ``not_configured``; ``appointments_last`` is the
        outcome code of the latest call, and ``appointments_fault`` the configuration fault it shows
        (``auth`` on 401/403, ``request`` on 400/405/415/422, ``response`` on an unreadable answer);
        ``appointments_warning`` is ``pas_missing`` when every appointment seen since the start came
        without the service's own number (the id was synthesised), else ``none``."""
        name = "fake" if getattr(self.adapter, "stand_in", False) else self.adapter.name
        return {
            "appointments": name,
            "appointments_last": self.last_outcome,
            "appointments_fault": FAULTS.get(self.last_outcome, "none"),
            "appointments_warning": self.warning(),
        }

    def warning(self) -> str:
        return PAS_MISSING if self.ids_synthesized and not self.ids_from_service else "none"

    def _seen(self, result: LookupResult) -> None:
        for appointment in result.appointments:
            if appointment.synthesized:
                self.ids_synthesized += 1
            else:
                self.ids_from_service += 1

    async def find(self, number: str, on: dt.date) -> LookupResult:
        """The service's answer for one person and day, for the query API (contract section 17): the
        adapter the settings select now, and the outcome kept for the health profile. Raises
        :class:`LookupNoMatch` or :class:`LookupUnavailable` (``not_configured`` without a service)."""
        if not self.enabled:
            raise LookupUnavailable("not_configured")
        async with self.sessionmaker() as db, db.begin():
            await self._configure(db)
        outcome, result = await self._ask(number, on)
        self.last_outcome = outcome
        if result is not None:
            return result
        if outcome == "no_match":
            raise LookupNoMatch
        raise LookupUnavailable(cast("UnavailableReason", outcome))

    # ── lookup ──────────────────────────────────────────────────────────────────────────────────────

    async def lookup(self, kiosk: str, number: str) -> dict[str, Any]:
        """The body of ``200``; raises the ``SafeError`` of section 5.3 otherwise."""
        async with self.sessionmaker() as db:
            snap = await settings_store.snapshot(db)
        limits = lookup_limits(self.settings, snap, kiosk)
        now = self.now()
        wait = self.limiter.acquire(kiosk, now.timestamp(), limits)
        if wait is not None:
            APPOINTMENT_LOOKUPS.labels(outcome="rate_limited").inc()
            raise SafeError(
                "lookup_rate_limited",
                "Çok fazla deneme yapıldı. Lütfen biraz bekleyip yeniden deneyin.",
                status_code=429,
                retryable=True,
                headers={"Retry-After": str(max(1, math.ceil(wait)))},
            )
        if not tc.is_valid(number):
            APPOINTMENT_LOOKUPS.labels(outcome="tc_invalid").inc()
            raise SafeError("tc_invalid", "T.C. kimlik numarası geçersiz.", status_code=422)
        today = now.astimezone(ISTANBUL).date()
        # An acceptance test patient (owner decision 99) is answered from the panel's table, never sent
        # to the appointment service.
        async with self.sessionmaker() as db, db.begin():
            test = await acceptance_patients.lookup_result(db, number, today)
        if test is None and not self.enabled:
            APPOINTMENT_LOOKUPS.labels(outcome="disabled").inc()
            raise _no_result()

        # The rows first (a short read), then the service with no transaction held open.
        async with self.sessionmaker() as db, db.begin():
            existing = await self._existing(db, number, today)
            if test is None:
                await self._configure(db)
        outcome, result = ("test", test) if test is not None else await self._ask(number, today)
        self.last_outcome = outcome

        body: dict[str, Any] | None = None
        async with self.sessionmaker() as db, db.begin():
            # Same effect as onvizit_sweep_lookup_tickets(), on this service's own clock.
            await db.execute(delete(LookupTicket).where(LookupTicket.expires_at <= now))
            details: dict[str, Any] = {"outcome": outcome}
            if result is not None:
                body = await self._issue(db, kiosk, number, today, result, existing, now, limits)
                if outcome == "found" and self.packs is not None:
                    # The departments only (code and name), never who asked or for which appointment.
                    departments = [
                        (a.department_code, a.department_name, a.department_id) for a in result.appointments
                    ]
                    await department_discovery.record(db, departments, self.packs())
                details["appointments"] = len(body["appointments"])
                details["existing"] = sum(1 for a in body["appointments"] if a["existing"] is not None)
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub=kiosk,
                actor_realm="booth",
                action=ACTION_LOOKUP,
                target_type="kiosk",
                target_id=kiosk,
                details=details,
            )
        APPOINTMENT_LOOKUPS.labels(outcome=outcome).inc()
        if body is None:
            # "No such appointment" is a normal outcome; a failed appointment service is a booth error for
            # the admin panel (the patient's answer is the same either way).
            failed = outcome not in ("no_match", "disabled", "found", "test")
            raise kiosk_errors.mark(_no_result(), "lookup_failed") if failed else _no_result()
        return body

    async def _configure(self, db: AsyncSession) -> None:
        """Follow the panel: once an ``appointments.*`` key has been set there, the adapter is the one
        those settings select (rebuilt when they change), with the key from the secrets store. A key the
        panel never set keeps the value the process was started with."""
        if self.secrets is not None:
            await self.secrets.refresh()
        snap = await settings_store.snapshot(db)
        if not any(k in snap.changed for k in APPOINTMENT_KEYS):
            return
        values = appointment_values(snap, self.settings)
        config = json.dumps([values[k] for k in APPOINTMENT_KEYS], sort_keys=True)
        if config != self._config:
            self.pins.clear()
            address = pin_key(values["appointments.url"])
            if address and values["appointments.tls_pin_sha256"]:
                self.pins[address] = values["appointments.tls_pin_sha256"]
            key = self.secrets.getter(API_KEY) if self.secrets is not None else ""
            self.adapter = lookup_for(values, self.client, key)
            self._config = config

    async def _ask(self, number: str, today: dt.date) -> tuple[str, LookupResult | None]:
        try:
            result = await self.adapter.find(number, today)
        except LookupNoMatch:
            return "no_match", None
        except LookupUnavailable as exc:
            return exc.reason, None
        self._seen(result)
        return "found", result

    @staticmethod
    async def _existing(db: AsyncSession, number: str, today: dt.date) -> dict[str, dict[str, Any]]:
        """The person's rows from today on, by appointment id (the row's visit date is its appointment's
        date, which need not be today). ``state``: ``complete`` for a whole pre-visit no admin reopened,
        else ``open`` (owner rules, 24 Dec 2026): the same rule ``start_from_ticket`` applies."""
        rows = (
            await db.execute(
                select(PrevisitRecord).where(PrevisitRecord.tc == number, PrevisitRecord.visit_date >= today)
            )
        ).scalars()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row.status == "empty":
                continue  # identifiers or context only: nothing the patient filled
            complete = previsit_store.is_complete(row) and not await previsit_store.reopened(db, row)
            written = row.written_at.astimezone(ISTANBUL).isoformat() if row.written_at else None
            out[row.appointment_id] = {
                "status": row.status,
                "written_at": written,
                "revision": row.revision,
                "parts": _filled_parts(row.content_json),
                "state": "complete" if complete else "open",
            }
        return out

    async def _issue(
        self,
        db: AsyncSession,
        kiosk: str,
        number: str,
        today: dt.date,
        result: LookupResult,
        existing: Mapping[str, dict[str, Any]],
        now: dt.datetime,
        limits: LookupLimits,
    ) -> dict[str, Any]:
        expires = now + dt.timedelta(seconds=limits.ticket_ttl_s)
        choices = [
            {
                "choice_id": f"c{n}",
                "appointment_id": appt.appointment_id,
                "identifiers": identifiers_document(result, appt),
            }
            for n, appt in enumerate(result.appointments, start=1)
        ]
        ticket = LookupTicket(
            id=uuid.uuid4(),
            kiosk_id=kiosk,
            tc=number,
            result={"schema": TICKET_SCHEMA, "date": today.isoformat(), "choices": choices},
            created_at=now,
            expires_at=expires,
        )
        db.add(ticket)
        await db.flush()
        return {
            "lookup_id": str(ticket.id),
            "expires_at": expires.astimezone(ISTANBUL).isoformat(),
            "appointments": [_display(choice, existing.get(choice["appointment_id"])) for choice in choices],
        }

    # ── ticket ──────────────────────────────────────────────────────────────────────────────────────

    async def open_ticket(self, db: AsyncSession, lookup_id: uuid.UUID, kiosk: str) -> Ticket | None:
        """The live ticket ``lookup_id`` of this kiosk; None when it is unknown, expired or another
        kiosk's. Session creation from a ticket reads it through here."""
        row = (
            await db.execute(select(LookupTicket).where(LookupTicket.id == lookup_id))
        ).scalar_one_or_none()
        if row is None or row.kiosk_id != kiosk or row.expires_at <= self.now():
            return None
        return Ticket(
            id=row.id,
            kiosk_id=row.kiosk_id,
            tc=row.tc,
            visit_date=dt.date.fromisoformat(row.result["date"]),
            choices=tuple(row.result.get("choices", ())),
            expires_at=row.expires_at,
        )

    async def reject(self, kiosk: str, lookup_id: uuid.UUID) -> None:
        """ "This is not me": the ticket is deleted and nothing is created. The answer is the same
        whether or not there was a ticket, so the route tells nothing about other kiosks' lookups."""
        if not self.enabled:
            return
        async with self.sessionmaker() as db, db.begin():
            done = await db.execute(
                delete(LookupTicket).where(LookupTicket.id == lookup_id, LookupTicket.kiosk_id == kiosk)
            )
            if not getattr(done, "rowcount", 0):
                return
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub=kiosk,
                actor_realm="booth",
                action=ACTION_REJECTED,
                target_type="kiosk",
                target_id=kiosk,
            )
        APPOINTMENT_LOOKUPS.labels(outcome="rejected").inc()


def _display(choice: Mapping[str, Any], existing: dict[str, Any] | None) -> dict[str, Any]:
    """What the verification screen shows for one appointment: no TC, no row id, no appointment id."""
    doc = choice["identifiers"]
    patient = doc["patient"]
    return {
        "choice_id": choice["choice_id"],
        "display_name": f"{patient['first_name']} {patient['last_name']}",
        "sex": patient["sex"],
        "age_years": patient["age_years"],
        "department": doc["department"]["name"],
        "doctor": doc["doctor"]["name"],
        "date": doc["appointment"]["date"],
        "time": doc["appointment"]["time"],
        "existing": existing,
    }


def _filled_parts(content: Any) -> list[str]:
    """Ids of the form parts that hold at least one value, sorted (jsonb keeps no order). Ids only."""
    if not isinstance(content, Mapping):
        return []
    return sorted(
        str(key)
        for key, part in content.items()
        if not str(key).startswith("_")
        and key not in _NOT_PARTS
        and isinstance(part, Mapping)
        and any(value not in (None, "", [], {}) for value in part.values())
    )
