"""Flow 2, the pod's flow: an interview started from an appointment lookup and written to the
pre-visit row (docs/contracts/onprem-v1.md, sections 3, 5.4, 10.6 and 11).

What this module does, and nothing else does:

- :meth:`PrevisitFlow.start_from_ticket` turns a confirmed lookup ticket into a session bound to
  exactly one pre-visit row. Name, sex, age, department and doctor come from the appointment and are
  never asked. One pre-visit per appointment (owner rule, on-site request 2026-12-23): a completed one
  blocks a new one (``previsit_done``) until an admin reopens it; one left mid-way (in progress, or
  written as incomplete when it timed out) is resumed when the same person picks the same appointment
  again, after a booth reset too: the same session, the same answers, the next unanswered item, a red
  already raised still raised. The key is the row of (T.C., appointment, visit date) the booth already
  binds to: nothing new holds the number. A consent text that changed since is asked again first.
- :meth:`PrevisitFlow.latch_red` latches the row's red value in the transaction of the answer that
  satisfied a signed RED rule. The interview is not stopped and nobody is alerted (owner decision).
- :meth:`PrevisitFlow.checkpoint` writes the row once the questions are done, and again when the
  patient decides on their story, corrects a fact, or the ICD suggestions arrive: the form JSON, its
  page, the patient story and the plain columns, as a new revision. A write that fails is recorded
  with a closed code and written again by :meth:`PrevisitFlow.retry_pending`; the session goes on.
- :meth:`PrevisitFlow.stop` (RB-63, ``previsit.save_incomplete``): a session that ends before its
  questions are done (the patient left, or it timed out: :meth:`PrevisitFlow.sweep_idle`) writes what
  was gathered, with ``completion = incomplete`` and where it stopped; a patient's own finish-early is
  written as incomplete too. Every write sets ``completion``.
- :meth:`PrevisitFlow.story` and :meth:`PrevisitFlow.decide` are the read-back of the patient story
  and its approval. An approval names the hash of the story the patient heard; a story that changed
  since is not approved by it.

The cloud deployment (flow 1) never reaches this module: every entry point refuses a session that
was not started from a ticket, and tickets exist only in the on-prem profile.

Nothing here logs a value: codes, counts, row ids and session ids only.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from onvizit_protocols import previsit
from onvizit_protocols.form_map import FieldMap, FieldMapError
from onvizit_protocols.form_maps import FormMapRegistry
from onvizit_protocols.staff_lines import told_for_lines
from onvizit_protocols.summary import render_value, told_from_pending
from sqlalchemy import event as sa_event
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import (
    acceptance_patients,
    audit,
    closing_question,
    consent,
    department_routes,
    eventstore,
    followups,
    forms_admin,
    languages,
    previsit_output,
    previsit_store,
    research_timing,
    settings_store,
    side_replies,
    voice_identity,
)
from onvizit_api.anonymise import scrub_for_record
from onvizit_api.canonical import hash_obj, utcnow
from onvizit_api.engine_adapter import department_code, get, to_plain
from onvizit_api.ids import uuid7
from onvizit_api.inference import InferenceClient, LaneResult, set_route
from onvizit_api.metrics import (
    PREVISIT_ICD,
    PREVISIT_RED,
    PREVISIT_SESSIONS,
    PREVISIT_STORY_DECISIONS,
    PREVISIT_TEXTS,
    PREVISIT_WRITES,
)
from onvizit_api.model_text import (
    KINDS,
    VaultTextStore,
    for_record,
    local_template,
    note_and_story,
    text_key,
    unusable,
)
from onvizit_api.models import Event, PrevisitRecord, SessionProjection
from onvizit_api.previsit_output import OutputRefused
from onvizit_api.previsit_store import PrevisitError
from onvizit_api.projections import SYSTEM_STOPS, red_switches

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded
    from onvizit_api.container import Services

__all__ = ["FLOW", "PrevisitFlow", "flow_of", "previsit_id_of"]

logger = logging.getLogger("onvizit.previsit_flow")

FLOW = 2
WRITTEN = "previsit_written"
FAILED = "previsit_write_failed"
#: A session whose write failed this many times is no longer retried by itself; health shows it.
MAX_ATTEMPTS = 20
#: The screens of a flow 2 session whose questions are done.
STORY_SCREENS = frozenset({"story", "research", "done"})
_SEX_CODE = {"F": "kadin", "M": "erkek"}
_NOT_COMPLAINT = frozenset({"age_years", "sex"})
_COMPLAINT_STEPS = frozenset({"complaint", "symptoms", "negatives", "unknown"})
_ICD_UNAVAILABLE: dict[str, Any] = {"status": "unavailable", "kind": "suggestion", "items": []}
_EARLIER = "earlier_session"
#: RB-63: the runtime switch for writing a pre-visit stopped before its end (and the card's mark).
SAVE_INCOMPLETE = "previsit.save_incomplete"
#: Owner decision 207: the longest the end of the confirmations waits for the model's note and story.
SUMMARY_BUDGET = "model.summary_budget_ms"
SUMMARY_BUDGET_DEFAULT_MS = 6000


def flow_of(loaded: Loaded) -> int:
    """1 for a staff-started session (and every session of the cloud deployment), 2 for one started
    from a lookup ticket."""
    return int(loaded.events[0].payload.get("flow") or 1) if loaded.events else 1


def previsit_id_of(loaded: Loaded) -> uuid.UUID | None:
    raw = loaded.events[0].payload.get("previsit_id") if loaded.events else None
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


def _refused(code: str, message: str, status: int = 409) -> SafeError:
    return SafeError(code, message, status_code=status)


def late_alerts(loaded: Loaded) -> list[dict[str, Any]]:
    """Owner decision 207 (T2-VERIFY note 3): the items late story readings found once the patient could
    no longer be asked (``late_story_alert``), each once, in the order they came."""
    out: dict[str, dict[str, Any]] = {}
    for e in loaded.events:
        if e.type == "late_story_alert":
            for item in e.payload.get("items") or []:
                if isinstance(item, Mapping) and item.get("item_id"):
                    out.setdefault(str(item["item_id"]), dict(item))
    return list(out.values())


def _quiet(task: asyncio.Future[Any]) -> None:
    if not task.cancelled():
        task.exception()


class _TextLanes:
    """The note and story lanes with one deadline and the patient's AI consent in front of them. A
    lane that is not allowed or does not answer in time is a failed lane: ``note_and_story`` then
    writes both texts from the signed templates, so the patient never waits for a model.

    Owner decision 207: the deadline is ``model.summary_budget_ms`` (6 s) when that is the shorter. A
    lane that is cut there is not cancelled: it goes on in ``late``, and the note it brings is added
    for staff afterwards, marked as model-written (:meth:`PrevisitFlow._model_note`). ``budget_ms``:
    the summary budget when it set the deadline (a cut is then logged as ``summary_budget_cut``)."""

    def __init__(
        self, client: InferenceClient, deadline_s: float, allowed: bool, budget_ms: int | None = None
    ) -> None:
        self.client, self.deadline_s, self.allowed, self.budget_ms = client, deadline_s, allowed, budget_ms
        self.late: dict[str, asyncio.Future[LaneResult]] = {}
        self.results: dict[str, LaneResult] = {}

    async def _call(self, kind: str, call: Any, *args: Any, **kw: Any) -> LaneResult:
        started = time.perf_counter()
        outcome = "no_consent"
        if self.allowed:
            task = asyncio.ensure_future(call(*args, **kw))
            done, _ = await asyncio.wait({task}, timeout=self.deadline_s)
            if done:
                self.results[kind] = task.result()
                return self.results[kind]
            outcome = "deadline"
            task.add_done_callback(_quiet)
            self.late[kind] = task
            if self.budget_ms is not None:
                # Codes and numbers only (decision 207): the template text stands for the patient.
                logger.warning(
                    "summary_budget_cut lane=%s budget_ms=%d latency_ms=%d",
                    kind,
                    self.budget_ms,
                    int((time.perf_counter() - started) * 1000),
                )
        # The lane call was cut here (the end of the interview waits ONVIZIT_PREVISIT_TEXT_DEADLINE_S at
        # most) or not made: the client never got to write its line, so this one says so.
        logging.getLogger("onvizit.api.inference").log(
            logging.WARNING if outcome == "deadline" else logging.INFO,
            "inference_call lane=%s path=/internal/%s deadline_ms=%d outcome=%s detail=previsit_%s "
            "latency_ms=%d",
            kind,
            kind,
            int(self.deadline_s * 1000),
            "timeout" if outcome == "deadline" else "skipped",
            outcome,
            int((time.perf_counter() - started) * 1000),
        )
        return LaneResult(
            lane="summary",
            run_id=uuid7(),
            ok=False,
            body=None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            outcome=outcome,
            input_ref="",
        )

    async def note(self, *args: Any, **kw: Any) -> LaneResult:
        return await self._call("note", self.client.note, *args, **kw)

    async def story(self, *args: Any, **kw: Any) -> LaneResult:
        return await self._call("story", self.client.story, *args, **kw)


@dataclass
class _Materials:
    """Everything one write (or one read of the story) is made from."""

    row: previsit_store.PrevisitRow
    pack: Any
    field_map: FieldMap
    language: str
    answers: dict[str, Any]
    sheets: previsit.Sheets
    identifiers: list[str]
    texts: dict[str, dict[str, Any]]
    settings: dict[str, Any]
    ai_allowed: bool
    #: The filler's map of the department's form (empty when no form was imported).
    selectors: Mapping[str, Any]
    #: Owner decision 207: the model's note that came after the template texts were shown, for staff
    #: only and marked as model-written (None: none, or not yet).
    model_note: dict[str, Any] | None = None


class PrevisitFlow:
    def __init__(self, services: Services) -> None:
        self.s = services
        self.enabled = services.settings.deployment == "onprem"
        self._maps: FormMapRegistry | None = None
        #: The department forms imported in the admin panel, beside the signed file maps.
        self.forms = forms_admin.Forms(self.maps)
        self._tasks: set[asyncio.Task[Any]] = set()
        self._icd_running: set[tuple[uuid.UUID, str]] = set()
        self._note_running: set[tuple[uuid.UUID, str]] = set()
        self.last_write = "none"

    # ── set-up ──────────────────────────────────────────────────────────────────────────────────────

    def forms_dir(self) -> Path:
        settings = self.s.settings
        return Path(settings.forms_dir) if settings.forms_dir else Path(settings.packs_dir).parent / "forms"

    def maps(self) -> FormMapRegistry:
        """The signed form maps. A draft is never loaded: what the booth writes with is signed."""
        if self._maps is None:
            self._maps = FormMapRegistry.load(self.forms_dir())
        return self._maps

    def _booth(self) -> BoothService:
        from onvizit_api.booth_service import BoothService

        return BoothService(self.s)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Wait for the background work started so far (the ICD jobs). For tests and shutdown."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    # ── session from a lookup ticket ────────────────────────────────────────────────────────────────

    async def start_from_ticket(
        self,
        svc: BoothService,
        db: AsyncSession,
        kiosk: str,
        lookup_id: uuid.UUID,
        choice_id: str,
        *,
        on_existing: str | None = None,
        language: str = "tr",
        mode: str = "typed",
        consent_sha256: Mapping[str, str] | None = None,
    ) -> tuple[uuid.UUID, dt.datetime, dict[str, Any], bool]:
        """``(session id, resume until, state, resumed)`` for the appointment the patient confirmed.

        The session is bound to that appointment's row and to no other. A row another booth is filling
        is refused (``previsit_busy``) unless the patient chose to go on here (``on_existing`` ``resume``);
        the same booth gets its own session back. A completed row is
        refused (``previsit_done``) unless an admin reopened it; a reopened one, or one stopped before its
        end whose session can no longer go on, needs ``on_existing`` ``restart``. A session left mid-way is
        given back (``resumed``) within its resume window. ``consent_sha256``: the hashes of the consent
        texts the booth shows now; a resumed session whose consent was given to other texts (or the booth
        sent none) asks the consent again before the interview goes on."""
        from onvizit_api.booth_service import Loaded

        if not self.enabled:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        if language not in languages.enabled(self.s.registry, self.s.settings):
            raise SafeError("language_unavailable", "Bu dil şu anda kullanılamıyor.", status_code=422)
        ticket = await self.s.lookup.open_ticket(db, lookup_id, kiosk)
        if ticket is None:
            raise _refused(
                "lookup_expired", "Doğrulama süresi doldu. Lütfen kimlik numaranızı yeniden girin.", 410
            )
        choice = ticket.choice(choice_id)
        if choice is None:
            raise _refused("choice_unknown", "Seçilen randevu bulunamadı.", 422)
        doc = choice["identifiers"]
        appointment_id = str(choice["appointment_id"])
        department = doc.get("department") or {}
        requested = str(department.get("code") or department.get("name") or "")
        pack_code, routed_code = await self._resolve(db, department)
        if pack_code is None:
            raise _refused("department_unavailable", "Bu bölüm için ön görüşme yapılamıyor.", 422)

        takeover = False
        existing = await previsit_store.find_for_appointment(db, ticket.tc, appointment_id, ticket.visit_date)
        if existing is not None and existing.in_use and existing.session_id is not None:
            holder = await self._holder(svc, db, existing.session_id, kiosk)
            if holder is not None:
                held, same_kiosk = holder
                if not same_kiosk:
                    if on_existing != "resume":
                        raise _refused("previsit_busy", "Bu randevu için başka bir kabinde görüşme sürüyor.")
                    # The patient verified their T.C. number at this booth and chose to go on here (a
                    # booth reset or re-issued its cookie, or they moved): the open visit is given back
                    # where they stand, its answers kept, never a second pre-visit.
                    moved = await self._resume(svc, db, held.session_id, kiosk, consent_sha256, after="other_booth")
                    if moved is not None:
                        return moved
                    raise _refused("previsit_busy", "Bu randevu için başka bir kabinde görüşme sürüyor.")
                projection = await db.get(SessionProjection, held.session_id)
                assert projection is not None
                PREVISIT_SESSIONS.labels(outcome="resumed").inc()
                return held.session_id, projection.resume_until, await svc.render_state(db, held), True
            resumed = await self._resume(svc, db, existing.session_id, kiosk, consent_sha256)
            if resumed is not None:
                return resumed
            takeover = True  # the earlier session ended or its resume window closed without writing
        if existing is not None and previsit_store.is_complete(existing):
            if not await previsit_store.reopened(db, existing):
                # Owner rule: one pre-visit per appointment. No detail of it is said at the booth.
                raise _refused("previsit_done", "Bu randevu için ön görüşmeniz tamamlandı.")
        elif existing is not None and existing.filled and existing.session_id is not None:
            # Stopped before its end (timed out, or the booth was reset) and written as incomplete.
            resumed = await self._resume(svc, db, existing.session_id, kiosk, consent_sha256)
            if resumed is not None:
                return resumed
        if existing is not None and existing.filled and not existing.in_use and on_existing != "restart":
            raise _refused("previsit_exists", "Bu randevu için ön görüşme daha önce doldurulmuş.")

        session_id = uuid7()
        appointment = doc.get("appointment") or {}
        try:
            binding = await previsit_store.create_or_bind(
                db,
                tc=ticket.tc,
                appointment_id=appointment_id,
                visit_date=ticket.visit_date,
                session_id=session_id,
                identifiers=dict(doc),
                appointment_time=_time(appointment.get("time")),
                department=str(department.get("name") or "") or None,
                department_code=pack_code,
                doctor=str((doc.get("doctor") or {}).get("name") or "") or None,
                takeover=takeover,
                test=acceptance_patients.is_test(doc),
            )
        except PrevisitError as exc:
            raise _refused(exc.code, "Bu randevu için başka bir görüşme sürüyor.", exc.status_code) from None
        payload: dict[str, Any] = {
            "flow": FLOW,
            "language": language,
            "department_booked": pack_code,
            "requested_department": requested,
            # The service code whose route matched (by id or code): it selects the department's form.
            **({"service_code": routed_code} if routed_code and routed_code != requested else {}),
            "kiosk": kiosk,
            "has_context": binding.has_context,
            **previsit_store.start_event_payload(binding),
            # Owner decision 103: each character's voice, fixed for the whole session.
            voice_identity.PINNED: voice_identity.build_pin(svc).payload(),
        }
        if acceptance_patients.is_test(doc):
            payload["test"] = True  # an acceptance test patient: no research is offered
        if existing is not None and existing.filled:
            payload["on_existing"] = "restart"
        started = await eventstore.append(db, session_id, "session_started", payload)
        loaded = Loaded(session_id, [started], svc.replay([started]))
        if mode == "voice":
            await svc.append(db, loaded, "mode_set", {"mode": "voice"})
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=kiosk,
            actor_realm="booth",
            action="session.created",
            target_type="session",
            target_id=str(session_id),
            details={"flow": FLOW, "existing": "restart" if "on_existing" in payload else "none"},
        )
        PREVISIT_SESSIONS.labels(outcome="restarted" if "on_existing" in payload else "created").inc()
        svc.warm_ai()
        from onvizit_api.projections import project

        projection = await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        state = await svc.render_state(db, loaded, projection.progress_fraction)
        return session_id, projection.resume_until, state, False

    async def _resolve(
        self, db: AsyncSession, department: Mapping[str, Any]
    ) -> tuple[str | None, str | None]:
        """The pack of the appointment's department (:mod:`onvizit_api.department_routes`): the panel's
        route of its numeric id or its service code, an admin alias, or the pack whose code or name it
        is in another spelling; else the general pack, and the code is counted as unmapped for the panel
        and health. With it, the service code of the route that matched (None: no route)."""
        if getattr(self.s.registry, "resolve", None) is None:
            return None, None
        packs = {str(d["code"]): str(d["name_tr"]) for d in _departments(self.s.registry)}
        code, name, ident = (
            value if isinstance(value, str) else None
            for value in (department.get("code"), department.get("name"), department.get("id"))
        )
        found = await department_routes.resolve(db, code, name, packs, service_id=ident)
        if not found.matched and found.pack is not None and (code or name or ident):
            await department_routes.record_miss(db, code or ident, name)
        return found.pack, found.service_code

    async def _resume(
        self,
        svc: BoothService,
        db: AsyncSession,
        session_id: uuid.UUID,
        kiosk: str,
        consent_sha256: Mapping[str, str] | None,
        *,
        after: str = "reset",
    ) -> tuple[uuid.UUID, dt.datetime, dict[str, Any], bool] | None:
        """The session left mid-way, given back on any booth once the one that ran it was reset or went
        quiet: open, not at its end, inside its resume window. Its events are its answers, so the state is
        the next unanswered item, with a red already raised still raised. None when it cannot go on."""
        from onvizit_api.booth_service import Loaded
        from onvizit_api.projections import project

        await eventstore.lock(db, session_id)
        events = await eventstore.load(db, session_id)
        if not events or flow_of(Loaded(session_id, events[:1], None)) != FLOW:
            return None
        held = Loaded(session_id, events, svc.replay(events))
        if held.closed or held.signed or self.finished(held):
            return None
        projection = await db.get(SessionProjection, session_id)
        if projection is None or utcnow() > projection.resume_until:
            return None
        renew = _consent_changed(held, consent_sha256)
        if renew and not held.renewal_pending:
            await svc.append(db, held, "consent_renewal_required", {"reason": renew})
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=kiosk,
            actor_realm="booth",
            action="session.resumed",
            target_type="session",
            target_id=str(session_id),
            details={"flow": FLOW, "after": after, "consent_renewal": bool(renew)},
        )
        PREVISIT_SESSIONS.labels(outcome="resumed").inc()
        projection = await project(db, session_id, held.events, held.state, self.s.settings.resume_days)
        state = await svc.render_state(db, held, projection.progress_fraction)
        return session_id, projection.resume_until, state, True

    async def _holder(
        self, svc: BoothService, db: AsyncSession, session_id: uuid.UUID, kiosk: str
    ) -> tuple[Loaded, bool] | None:
        """The session that holds a row, when it is still live: open and used within the idle window.
        With it, whether it runs on the kiosk that is asking now."""
        events = await eventstore.load(db, session_id)
        if not events:
            return None
        from onvizit_api.booth_service import Loaded

        held = Loaded(session_id, events, svc.replay(events))
        idle = dt.timedelta(minutes=self.s.settings.idle_minutes)
        if held.closed or utcnow() - events[-1].at > idle:
            return None
        return held, events[0].payload.get("kiosk") == kiosk

    async def enter_interview(self, svc: BoothService, db: AsyncSession, loaded: Loaded) -> None:
        """Right after consent: the department of the appointment is set and what the appointment gave
        (age, sex) is recorded as answered, so none of it is asked."""
        if flow_of(loaded) != FLOW or get(loaded.state, "department") is not None:
            return
        start = loaded.events[0].payload
        await svc.append(db, loaded, "department_set", {"code": start.get("department_booked")})
        patient: Mapping[str, Any] = {}
        previsit_id = previsit_id_of(loaded)
        if previsit_id is not None:
            row = await previsit_store.read(db, previsit_id)
            found = (row.identifiers or {}).get("patient")
            patient = found if isinstance(found, Mapping) else {}
        age = patient.get("age_years")
        await svc.append(
            db,
            loaded,
            "identity_verified",
            {
                "age_years": age if isinstance(age, int) and not isinstance(age, bool) else None,
                "sex": _SEX_CODE.get(str(patient.get("sex"))),
            },
        )

    async def identifiers(self, db: AsyncSession, loaded: Loaded) -> list[str]:
        """What the scrubbers mask in the patient's words: the names and numbers of the bound row. They
        are read from the row each time and are never copied anywhere else."""
        previsit_id = previsit_id_of(loaded)
        if previsit_id is None:
            return []
        return _identifiers(await previsit_store.read(db, previsit_id))

    # ── red ─────────────────────────────────────────────────────────────────────────────────────────

    async def latch_red(self, db: AsyncSession, loaded: Loaded) -> None:
        """Latch the row's red value when a signed RED rule holds, in the caller's transaction (the one
        that stores the answer). Nothing else happens: no alert, no screen, no stop."""
        marks = await red_marks_of(db, loaded.state)
        previsit_id = previsit_id_of(loaded)
        if not marks or previsit_id is None or loaded.closed:
            return
        if (await previsit_store.read(db, previsit_id)).red:
            return  # latched already: nothing to lock
        await eventstore.lock(db, loaded.session_id)  # the session's log first, then the row
        try:
            async with db.begin_nested():
                first = await previsit_store.set_red(
                    db, previsit_id, loaded.session_id, now=_when(marks[0].get("at"))
                )
        except PrevisitError as exc:
            # The row was taken over by a later session: this one can no longer write to it.
            logger.info("previsit_red_refused session_id=%s code=%s", loaded.session_id, exc.code)
            PREVISIT_RED.labels(outcome="refused").inc()
            return
        if first:
            PREVISIT_RED.labels(outcome="latched").inc()

    # ── the write ───────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def finished(loaded: Loaded) -> bool:
        """The questions and the end check are done: the row may be written."""
        state = loaded.state
        return (
            flow_of(loaded) == FLOW
            and bool(get(state, "stop"))
            and not (to_plain(get(state, "pending_confirmations")) or [])
            and get(state, "department") is not None
        )

    async def checkpoint(self, svc: BoothService, db: AsyncSession, loaded: Loaded) -> bool:
        """Write the row if the interview is finished and something changed since the last write. True
        when a revision was written. Never raises: a failure is recorded on the session and retried."""
        previsit_id = previsit_id_of(loaded)
        if previsit_id is None or not self.finished(loaded):
            return False
        # Every writer takes the session's log first and the row second. A caller that read the log
        # before another writer finished writes from the log as it is now, never from an older one.
        if await eventstore.lock(db, loaded.session_id) != loaded.events[-1].seq:
            loaded = await svc.load(db, loaded.session_id)
            if not self.finished(loaded):
                return False
        try:
            async with db.begin_nested():
                written = await self._write(svc, db, loaded, previsit_id)
        except Exception as exc:  # noqa: BLE001 - the patient's session never fails on the write
            code = _failure_code(exc)
            logger.warning("previsit_write_failed session_id=%s code=%s", loaded.session_id, code)
            PREVISIT_WRITES.labels(outcome=code).inc()
            self.last_write = code
            if code != previsit_store.PrevisitNotBound.code:
                # A session that lost its row to a later one has nothing to retry.
                await svc.append(db, loaded, FAILED, {"code": code})
            return False
        return written

    async def _write(
        self,
        svc: BoothService,
        db: AsyncSession,
        loaded: Loaded,
        previsit_id: uuid.UUID,
        stop: str | None = None,
    ) -> bool:
        """One revision from the log as it is. ``stop`` (RB-63) is why a session that did not reach its
        end is written now (``abandoned``, ``timeout``): the signed template texts, no model call and no
        ICD suggestions, ``completion = incomplete``."""
        m = await self._materials(svc, db, loaded, previsit_id, models=stop is None)
        state = loaded.state
        if stop is None:
            icd, icd_key, icd_facts = await self._icd(db, loaded, m)
        else:
            icd, icd_key, icd_facts = None, None, []
        stopped = stopped_at(loaded, stop) if stop is not None else _finished_early(loaded)
        decision = to_plain(get(state, "story_decision"))
        story_sha = str(m.texts["story"]["story_sha256"])
        approved_at = None
        if decision and decision.get("decision") == "approved" and decision.get("story_sha256") == story_sha:
            approved_at = next(e.at for e in reversed(loaded.events) if e.type == "story_decided")
        red = _red_sources(m.pack, await red_marks_of(db, state), m.row)
        from onvizit_api import staff_view

        # Kit 3e.1: the staff summary's signed medicine checks, for the row's staff lines.
        medicine_checks = await staff_view.row_medicine_checks(svc, db, loaded)
        basis = hash_obj(
            {
                "answers": to_plain(get(state, "answers")),
                "skipped": to_plain(get(state, "skipped")),
                "note": m.texts["note"].get("oyku_sha256"),
                "story": story_sha,
                "approved": approved_at is not None,
                "decision": decision,
                "red": sorted(str(s.get("rule_id") or s.get("item_id")) for s in red),
                "icd": [icd.get("status"), (icd.get("council") or {}).get("run_id")] if icd else None,
                "map": m.field_map.version,
                "pack": m.pack.hash,
                # Owner decision 207: the model's note kept after the templates (left out when none, so
                # the basis of every earlier row is unchanged).
                **({"model_note": m.model_note.get("oyku_sha256")} if m.model_note else {}),
                # Late story readings after the end check, for the staff lines (left out when none).
                **(
                    {"late_alerts": [a["item_id"] for a in alerts]} if (alerts := late_alerts(loaded)) else {}
                ),
                # Owner decision 106: a closing answer or a side question after a write writes again
                # (left out when there are none, so the basis of every earlier row is unchanged).
                **({"asked": asked} if (asked := _asked_seqs(loaded)) else {}),
                # RB-63: a stopped pre-visit (left out of a whole one: the basis of every earlier row
                # is unchanged).
                **({"stopped": stopped["reason"]} if stopped else {}),
                # Kit 3e.1: the medicine checks (left out when none: the basis of every earlier row is
                # unchanged).
                **(
                    {"medcheck": [[x["rule_id"], x["text_tr"]] for x in medicine_checks]}
                    if medicine_checks
                    else {}
                ),
            }
        )
        last = next((e for e in reversed(loaded.events) if e.type == WRITTEN), None)
        if last is not None and last.payload.get("basis") == basis:
            if stop is None:
                self._schedule_icd(db, loaded.session_id, icd_key, icd_facts, m)
            return False  # the same write again (a retry, a reload): nothing to do
        mark = bool(stopped) and bool(m.settings.get(SAVE_INCOMPLETE))
        start = loaded.events[0].payload
        written_at = utcnow()
        build = dict(
            pack=m.pack,
            field_map=m.field_map,
            answers=m.answers,
            sheets=m.sheets,
            visit_date=m.row.visit_date,
            written_at=written_at,
            language=m.language,
            requested_department=str(start.get("requested_department") or ""),
            red=red,
            approved_at=approved_at,
            respondent=respondent_of(state),
            told_denied_entries=previsit.told_denied(m.pack, to_plain(get(state, "told_denied_marks")) or []),
            told_denied_gate_entries=previsit.told_denied_gate(
                m.pack, to_plain(get(state, "told_denied_gate_marks")) or []
            ),
            used_previous_context=bool(start.get("has_context")),
            followups=await followups.records(svc, db, loaded),
            side_replies=await side_replies.records(svc, db, loaded),
            patient_questions=await closing_question.records(svc, db, loaded),
            icd_suggestions=icd,
            identifiers=m.identifiers,
            selectors=m.selectors,
            completion={"status": "incomplete", **stopped} if mark and stopped else None,
            model_note=m.model_note if stop is None else None,
            model_alerts=alerts,
            # K3E-STAFFLINES: the told, unconfirmed facts a red row's signed "Doktor dikkatine" line may read.
            told=told_for_lines(to_plain(get(state, "pending_confirmations")) or []),
            medicine_checks=medicine_checks,
        )
        texts = m.texts
        try:
            output = previsit_output.build(texts=texts, **build)
        except OutputRefused as exc:
            # A model text the last check does not accept never refuses the write: the signed templates.
            logger.info("previsit_text_refused session_id=%s problems=%s", loaded.session_id, exc)
            texts = {
                kind: for_record(
                    kind,
                    local_template(kind, getattr(m.sheets, kind), m.identifiers, degraded=True),
                    m.identifiers,
                )
                for kind in KINDS
            }
            if str(texts["story"]["story_sha256"]) != story_sha:
                build["approved_at"] = approved_at = None  # not the story the patient heard
            output = previsit_output.build(texts=texts, **build)
        first_of_session = last is None
        result = await previsit_output.write_output(
            db,
            previsit_id,
            loaded.session_id,
            output,
            field_map=m.field_map,
            visit_date=m.row.visit_date,
            approved_at=approved_at,
            change_kind="restart" if first_of_session and start.get("on_existing") == "restart" else None,
            completion="incomplete" if stopped else "complete",
            stopped_at=stopped,
            now=written_at,
        )
        await svc.append(
            db,
            loaded,
            WRITTEN,
            {
                "revision": result.revision,
                "basis": basis,
                "content_sha256": result.content_sha256,
                **({"stopped": stopped["reason"]} if stopped else {}),
            },
        )
        PREVISIT_WRITES.labels(outcome="ok" if stop is None else "partial").inc()
        PREVISIT_TEXTS.labels(mode=str(texts["note"].get("mode") or "template")).inc()
        self.last_write = "ok"
        if stop is None:
            self._schedule_icd(db, loaded.session_id, icd_key, icd_facts, m)
        return True

    async def _materials(
        self,
        svc: BoothService,
        db: AsyncSession,
        loaded: Loaded,
        previsit_id: uuid.UUID,
        *,
        models: bool = True,
    ) -> _Materials:
        from onvizit_api import staff_view

        state = loaded.state
        row = await previsit_store.read(db, previsit_id)
        department = department_code(state)
        assert department is not None
        pack = self.s.registry.pack(department)  # type: ignore[attr-defined]
        start = loaded.events[0].payload
        service_code = str(start.get("service_code") or start.get("requested_department") or "")
        try:
            choice = await self.forms.choose(db, service_code, department)
        except (FieldMapError, OSError) as exc:
            raise _Failure("form_map_unavailable") from exc
        field_map = choice.field_map
        language = svc.language_of(loaded)
        localized = self.s.registry.localized(department, language) if language != "tr" else None  # type: ignore[attr-defined]
        identifiers = _identifiers(row)
        # The patient's own words are masked as the record keeps them before anything is made from
        # them, so an identity number said aloud reaches neither a model lane nor the row.
        answers = _masked(
            await self.s.vault.resolve_refs(db, to_plain(get(state, "answers")) or {}), identifiers
        )
        provisional = set(to_plain(get(state, "provisional_items")) or [])
        sheets = previsit.sheets(
            pack,
            answers,
            active=[i for i in to_plain(get(state, "active_items")) or [] if i not in provisional],
            skipped=to_plain(get(state, "skipped")) or [],
            told=told_from_pending(to_plain(get(state, "pending_confirmations")) or []),
            localized=localized,
            lists=await staff_view.list_entries_by_item(svc, db, loaded),
        )
        values = (await settings_store.snapshot(db)).values
        allowed = consent.AI_CROSS_BORDER in await consent.current_scopes(db, loaded.session_id)
        # Owner decision 207: the end of the confirmations waits for the model's texts at most
        # model.summary_budget_ms (6 s), whatever the longer lane deadline.
        budget_ms = int(values.get(SUMMARY_BUDGET) or SUMMARY_BUDGET_DEFAULT_MS)
        deadline_s = self.s.settings.previsit_text_deadline_s
        # Counted from the start of the request (the patient's tap), as the interactive budget: what the
        # request already spent before the lanes are called is gone (T1/T2-VERIFY, kit 3f).
        left_s = max(0.1, budget_ms / 1000 - (time.monotonic() - loaded.started))
        lanes = _TextLanes(
            self.s.inference,
            min(deadline_s, left_s),
            allowed and models,
            budget_ms if left_s < deadline_s else None,
        )
        set_route("end_check")  # kit 3f: the model metrics' route label of the note and story
        texts = await note_and_story(
            VaultTextStore(db, self.s.vault),
            lanes,  # type: ignore[arg-type]
            loaded.session_id,
            {"note": sheets.note, "story": sheets.story},
            identifiers,
            judge_votes=int(values.get("guard.judge_votes") or 0),
        )
        model_note = await self._model_note(db, loaded.session_id, sheets.note, texts, lanes, identifiers)
        return _Materials(
            row,
            pack,
            field_map,
            language,
            answers,
            sheets,
            identifiers,
            texts,
            values,
            allowed,
            choice.selectors,
            model_note,
        )

    # ── the model's note after the template (owner decision 207) ────────────────────────────────────

    async def _model_note(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        sheet: dict[str, Any],
        texts: dict[str, dict[str, Any]],
        lanes: _TextLanes,
        identifiers: list[str],
    ) -> dict[str, Any] | None:
        """The model's note kept for these facts, for staff only. The texts the patient was shown are
        the templates (a lane was cut, or the two did not hold together); a note the model wrote for the
        same facts is kept beside them, never in their place. One cut at the summary budget is awaited in
        the background and the row is written again once it is kept."""
        key = hash_obj({"kind": "model_note", "note": text_key("note", sheet)})
        store = VaultTextStore(db, self.s.vault)
        stored = await store.get(session_id, key)
        if stored is not None and isinstance(stored.get("note"), dict):
            return stored["note"]
        if texts["note"].get("prompt") not in (None, "none"):
            return None  # the lanes' texts were used (no signed fallback of ours): nothing to add
        came = lanes.results.get("note")
        if came is not None and came.ok and unusable("note", came.body, sheet) is None:
            record = for_record("note", came.body or {}, identifiers)
            await store.put(session_id, key, {"note": record})
            return record
        late = lanes.late.get("note")
        if late is not None and (session_id, key) not in self._note_running:
            self._note_running.add((session_id, key))
            job = self._model_note_job(session_id, key, late, sheet, list(identifiers))
            self._after_commit(db, job, lambda: self._note_running.discard((session_id, key)))
        return None

    def _after_commit(self, db: AsyncSession, job: Any, dropped: Any) -> None:
        """Start ``job`` once the outermost transaction has committed (a savepoint's release fires the
        hooks too); a rollback drops it."""
        ended = False

        def after_commit(session: Any) -> None:
            nonlocal ended
            if ended or session.in_nested_transaction():
                return
            ended = True
            self._spawn(job)

        def after_rollback(session: Any) -> None:
            nonlocal ended
            if ended or session.in_nested_transaction():
                return
            ended = True
            job.close()
            dropped()

        sa_event.listen(db.sync_session, "after_commit", after_commit)
        sa_event.listen(db.sync_session, "after_rollback", after_rollback)

    async def _model_note_job(
        self,
        session_id: uuid.UUID,
        key: str,
        late: asyncio.Future[LaneResult],
        sheet: dict[str, Any],
        identifiers: list[str],
    ) -> None:
        try:
            result = await late
            why = unusable("note", result.body, sheet) if result.ok else ("not_ok", result.outcome)
            if why is not None:
                logger.info("model_note_late session_id=%s outcome=%s", session_id, why[0])
                return
            record = for_record("note", result.body or {}, identifiers)
            svc = self._booth()
            async with self.s.sessionmaker() as db, db.begin():
                await VaultTextStore(db, self.s.vault).put(session_id, key, {"note": record})
                loaded = await svc.load(db, session_id)
                await self.checkpoint(svc, db, loaded)
            logger.info("model_note_late session_id=%s outcome=kept", session_id)
        except Exception as exc:  # noqa: BLE001 - background work: logged, never raised
            logger.warning("model_note_failed session_id=%s error=%s", session_id, type(exc).__name__)
        finally:
            self._note_running.discard((session_id, key))

    # ── ICD suggestions ─────────────────────────────────────────────────────────────────────────────

    async def _icd(
        self, db: AsyncSession, loaded: Loaded, m: _Materials
    ) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
        """``(block, key, facts)``: the suggestions kept for these facts; ``unavailable`` until they
        have arrived (``key`` is then what to ask for); None when ICD is switched off."""
        if not m.settings.get("icd.enabled"):
            return None, None, []
        if not m.ai_allowed:
            return dict(_ICD_UNAVAILABLE), None, []
        facts = icd_facts(m.sheets.note)
        key = hash_obj({"kind": "icd", "facts": facts})
        stored = await VaultTextStore(db, self.s.vault).get(loaded.session_id, key)
        if stored is not None and isinstance(stored.get("block"), dict):
            return stored["block"], None, facts
        return dict(_ICD_UNAVAILABLE), key, facts

    def _schedule_icd(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        key: str | None,
        facts: list[dict[str, Any]],
        m: _Materials,
    ) -> None:
        """Ask for the suggestions once this transaction has committed; nobody waits for them. When
        they arrive they are kept for these facts and the row is written again with them."""
        if key is None or (session_id, key) in self._icd_running:
            return
        self._icd_running.add((session_id, key))
        patient = (m.row.identifiers or {}).get("patient")
        patient = patient if isinstance(patient, Mapping) else {}
        age = patient.get("age_years")
        request = dict(
            age_years=age if isinstance(age, int) and not isinstance(age, bool) and 0 <= age <= 130 else None,
            sex=patient.get("sex") if patient.get("sex") in ("F", "M") else None,
            enabled=True,
            seats=m.settings.get("icd.seats"),
            quorum=m.settings.get("icd.quorum"),
            max_suggestions=m.settings.get("icd.max_suggestions"),
        )
        identifiers = list(m.identifiers)
        ended = False

        # A savepoint's release or rollback (the checkpoint's own ``begin_nested``) fires these hooks
        # too. Only the outermost transaction counts: before it commits, the job's own session does
        # not see the finished log, finds the interview unfinished and never writes the suggestions.
        def after_commit(session: Any) -> None:
            nonlocal ended
            if ended or session.in_nested_transaction():
                return
            ended = True
            self._spawn(self._icd_job(session_id, key, facts, identifiers, request))

        def after_rollback(session: Any) -> None:
            nonlocal ended
            if ended or session.in_nested_transaction():
                return
            ended = True
            self._icd_running.discard((session_id, key))

        sa_event.listen(db.sync_session, "after_commit", after_commit)
        sa_event.listen(db.sync_session, "after_rollback", after_rollback)

    async def _icd_job(
        self,
        session_id: uuid.UUID,
        key: str,
        facts: list[dict[str, Any]],
        identifiers: list[str],
        request: dict[str, Any],
    ) -> None:
        try:
            result = await self.s.inference.icd(session_id, facts, identifiers, **request)
            block = (result.body or {}).get("icd_suggestions") if result.ok else None
            if not isinstance(block, dict) or previsit.icd_problems(block):
                block = dict(_ICD_UNAVAILABLE)
            PREVISIT_ICD.labels(status=str(block.get("status"))).inc()
            svc = self._booth()
            async with self.s.sessionmaker() as db, db.begin():
                await VaultTextStore(db, self.s.vault).put(session_id, key, {"block": block})
                loaded = await svc.load(db, session_id)
                await self.checkpoint(svc, db, loaded)
        except Exception as exc:  # noqa: BLE001 - background work: counted, never raised
            logger.warning("previsit_icd_failed session_id=%s error=%s", session_id, type(exc).__name__)
            PREVISIT_ICD.labels(status="error").inc()
        finally:
            self._icd_running.discard((session_id, key))

    # ── the patient story ───────────────────────────────────────────────────────────────────────────

    async def story(self, svc: BoothService, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
        """The patient's story for the read-back: their own account, sentence by sentence, with the
        facts each sentence states (for "Düzelt"). Never the doctor's note, a code or the red value."""
        loaded = await svc.load(db, session_id)
        previsit_id = self._require_story(loaded)
        m = await self._materials(svc, db, loaded, previsit_id)
        return _story_view(loaded, m)

    async def decide(
        self, svc: BoothService, db: AsyncSession, session_id: uuid.UUID, decision: str, story_sha256: str
    ) -> tuple[Loaded, Any, Any]:
        """Record the patient's decision on the story they heard. Refused with ``story_changed`` when
        that is no longer the story (a fact was corrected since): the booth reads the new one back."""
        from onvizit_api.engine_adapter import triage_of

        loaded = await svc.load_open(db, session_id)
        previsit_id = self._require_story(loaded)
        current = to_plain(get(loaded.state, "story_decision"))
        before = triage_of(loaded.state), get(loaded.state, "screen")
        if current == {"decision": decision, "story_sha256": story_sha256}:
            return loaded, *before  # the same decision again
        if get(loaded.state, "screen") != "story":
            raise _refused("invalid_screen", "Bu adım şu an yapılamaz.")
        m = await self._materials(svc, db, loaded, previsit_id)
        if str(m.texts["story"]["story_sha256"]) != story_sha256:
            raise _refused("story_changed", "Öykünüz değişti. Lütfen yeniden dinleyin.")
        await svc.append(db, loaded, "story_decided", {"decision": decision, "story_sha256": story_sha256})
        PREVISIT_STORY_DECISIONS.labels(outcome=decision).inc()
        return loaded, *before

    def _require_story(self, loaded: Loaded) -> uuid.UUID:
        previsit_id = previsit_id_of(loaded)
        if flow_of(loaded) != FLOW or previsit_id is None:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        if not self.finished(loaded):
            raise _refused("story_not_ready", "Öykünüz henüz hazır değil.")
        return previsit_id

    # ── the end of a session ────────────────────────────────────────────────────────────────────────

    async def close(self, svc: BoothService, db: AsyncSession, loaded: Loaded) -> None:
        """A session that ends before its questions are done: with ``previsit.save_incomplete`` on and
        something gathered, what was gathered is written (:meth:`stop`); otherwise it wrote nothing and
        its row is free again."""
        previsit_id = previsit_id_of(loaded)
        if flow_of(loaded) != FLOW or previsit_id is None or self.finished(loaded):
            return
        if any(e.type == WRITTEN for e in loaded.events):
            if _unsaved(loaded):  # resumed after a stop, and answered since: written again
                await self.stop(svc, db, loaded, "abandoned")
            return
        if await self.stop(svc, db, loaded, "abandoned"):
            return
        await eventstore.lock(db, loaded.session_id)  # the session's log first, then the row
        try:
            async with db.begin_nested():
                await previsit_store.release(db, previsit_id, loaded.session_id)
        except PrevisitError:
            return

    async def stop(self, svc: BoothService, db: AsyncSession, loaded: Loaded, reason: str) -> bool:
        """RB-63: write what a session that did not reach its end gathered, ``completion = incomplete``
        and where it stopped. Only with ``previsit.save_incomplete`` on, once the department is set and
        at least one answer was recorded. True when a revision was written. Never raises: a failure is
        logged and counted (it is not retried: the next stop or the session's own end writes again)."""
        previsit_id = previsit_id_of(loaded)
        if flow_of(loaded) != FLOW or previsit_id is None or loaded.closed or self.finished(loaded):
            return False
        if get(loaded.state, "department") is None or not _answered_items(loaded.events):
            return False
        if not bool((await settings_store.snapshot(db)).values.get(SAVE_INCOMPLETE)):
            return False
        if await eventstore.lock(db, loaded.session_id) != loaded.events[-1].seq:
            loaded = await svc.load(db, loaded.session_id)
            if loaded.closed or self.finished(loaded):
                return False
        try:
            async with db.begin_nested():
                written = await self._write(svc, db, loaded, previsit_id, stop=reason)
        except Exception as exc:  # noqa: BLE001 - the patient's session never fails on the write
            code = _failure_code(exc)
            logger.warning("previsit_partial_failed session_id=%s code=%s", loaded.session_id, code)
            PREVISIT_WRITES.labels(outcome=code).inc()
            return False
        return written

    async def sweep_idle(self, now: dt.datetime | None = None) -> int:
        """RB-63: the sessions bound to a row that went quiet past the idle window without reaching their
        end write what they gathered (reason ``timeout``). Returns how many were written."""
        if not self.enabled:
            return 0
        cutoff = (now or utcnow()) - dt.timedelta(minutes=self.s.settings.idle_minutes)
        async with self.s.sessionmaker() as db, db.begin():
            if not bool((await settings_store.snapshot(db)).values.get(SAVE_INCOMPLETE)):
                return 0
            rows = await db.execute(
                select(SessionProjection.session_id)
                .join(PrevisitRecord, PrevisitRecord.session_id == SessionProjection.session_id)
                .where(
                    SessionProjection.closed_at.is_(None),
                    SessionProjection.last_event_at < cutoff,
                    SessionProjection.last_event_at > cutoff - dt.timedelta(days=self.s.settings.resume_days),
                    # Never written, or resumed after a stop and answered since.
                    _last_seq("answer_recorded") > func.coalesce(_last_seq(WRITTEN), 0),
                )
                .order_by(SessionProjection.last_event_at)
                .limit(200)
            )
            candidates = [sid for (sid,) in rows.all()]
        svc = self._booth()
        done = 0
        for session_id in candidates:
            try:
                async with self.s.sessionmaker() as db, db.begin():
                    loaded = await svc.load(db, session_id)
                    if not _unsaved(loaded):
                        continue  # written already (a stop, or its own end): the next write is its own
                    done += bool(await self.stop(svc, db, loaded, "timeout"))
            except Exception as exc:  # noqa: BLE001 - one session never stops the others
                logger.warning("previsit_sweep_failed session_id=%s error=%s", session_id, type(exc).__name__)
        return done

    # ── retry and health ────────────────────────────────────────────────────────────────────────────

    async def _pending(self, db: AsyncSession) -> list[tuple[uuid.UUID, int]]:
        """Sessions whose last write failed: ``(session id, failed attempts)``."""
        failed = func.max(Event.seq).filter(Event.type == FAILED)
        written = func.coalesce(func.max(Event.seq).filter(Event.type == WRITTEN), 0)
        attempts = func.count().filter(Event.type == FAILED)
        rows = await db.execute(
            select(Event.session_id, attempts)
            .where(Event.type.in_((FAILED, WRITTEN)))
            .group_by(Event.session_id)
            .having(failed > written)
            .order_by(Event.session_id)
        )
        return [(sid, int(n)) for sid, n in rows.all()]

    async def retry_pending(self) -> int:
        """Write again every row whose write failed. Returns how many were written."""
        if not self.enabled:
            return 0
        async with self.s.sessionmaker() as db, db.begin():
            pending = await self._pending(db)
        done = 0
        svc = self._booth()
        for session_id, attempts in pending:
            if attempts >= MAX_ATTEMPTS:
                continue
            try:
                async with self.s.sessionmaker() as db, db.begin():
                    loaded = await svc.load(db, session_id)
                    done += bool(await self.checkpoint(svc, db, loaded))
            except Exception as exc:  # noqa: BLE001 - one session never stops the others
                logger.warning("previsit_retry_failed session_id=%s error=%s", session_id, type(exc).__name__)
        return done

    async def run(self) -> None:
        """The retry loop of the api process (on-prem profile)."""
        interval = self.s.settings.previsit_retry_interval_s
        while interval > 0:
            await asyncio.sleep(interval)
            try:
                await self.retry_pending()
            except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
                logger.warning("previsit_retry_round_failed error=%s", type(exc).__name__)
            try:
                await self.sweep_idle()
            except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
                logger.warning("previsit_sweep_round_failed error=%s", type(exc).__name__)

    async def health(self) -> dict[str, str]:
        """For ``/healthz/profile``: codes and counts only. ``previsit_write`` is ``ok``, ``none`` (no
        write yet), ``pending`` (a failed write waits for its retry) or ``stuck`` (one gave up)."""
        if not self.enabled:
            return {}
        try:
            maps = self.maps().general.version
        except (FieldMapError, OSError):
            maps = "missing"
        try:
            async with self.s.sessionmaker() as db, db.begin():
                pending = await self._pending(db)
        except Exception:  # noqa: BLE001 - health never raises
            return {"form_map": maps, "previsit_write": "unknown", "previsit_pending": "unknown"}
        if any(n >= MAX_ATTEMPTS for _, n in pending):
            state = "stuck"
        elif pending:
            state = "pending"
        else:
            state = "ok" if self.last_write == "ok" else "none"
        return {
            "form_map": maps,
            "previsit_write": state,
            "previsit_pending": str(len(pending)),
            "previsit_last": self.last_write,
        }


# ── helpers ─────────────────────────────────────────────────────────────────────────────────────────


class _Failure(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _has_event(kind: str) -> Any:
    return (
        select(Event.seq).where(Event.session_id == SessionProjection.session_id, Event.type == kind).exists()
    )


def _last_seq(kind: str) -> Any:
    return (
        select(func.max(Event.seq))
        .where(Event.session_id == SessionProjection.session_id, Event.type == kind)
        .scalar_subquery()
    )


def _unsaved(loaded: Loaded) -> bool:
    """An answer was recorded after the session's last pre-visit write (or it never wrote)."""
    answered = max((e.seq for e in loaded.events if e.type == "answer_recorded"), default=0)
    written = max((e.seq for e in loaded.events if e.type == WRITTEN), default=0)
    return answered > written


def _consent_changed(loaded: Loaded, current: Mapping[str, str] | None) -> str | None:
    """Why a resumed session asks its consent again: ``unknown`` when the booth did not say which texts
    it shows now, ``text_changed`` when a text the patient consented to has another hash now; None when
    every consented text is the one shown now (or no consent was given yet: the consent screen comes)."""
    given: Mapping[str, Any] | None = None
    for e in loaded.events:
        if e.type in ("consent_given", "consent_renewed"):
            given = e.payload.get("text_sha256") or {}
    if given is None:
        return None
    if not current:
        return "unknown"
    return "text_changed" if any(current.get(scope) != digest for scope, digest in given.items()) else None


def _answered_items(events: Any) -> set[str]:
    return {
        str(e.payload.get("item_id"))
        for e in events
        if e.type == "answer_recorded" and e.payload.get("item_id") and not e.payload.get("skipped")
    }


def _minute(start: dt.datetime | None, end: dt.datetime) -> float:
    return round(max(0.0, (end - start).total_seconds()) / 60, 1) if start is not None else 0.0


def stopped_at(loaded: Loaded, reason: str, upto: int | None = None) -> dict[str, Any]:
    """RB-63: where a pre-visit stopped: the reason, the screen and the item on it (the last question put
    before ``upto``, a sequence number), the minute since the consent, and how many questions were put
    and answered until then. Ids and counts only."""
    events = [e for e in loaded.events if upto is None or e.seq <= upto]
    asked = [e for e in events if e.type == "question_presented" and e.payload.get("item_id")]
    item = (to_plain(get(loaded.state, "question")) or {}).get("item_id") if upto is None else None
    if not item and asked:
        item = asked[-1].payload.get("item_id")
    start = next((e.at for e in events if e.type == "consent_given"), events[0].at if events else None)
    screen = "question" if upto is not None else get(loaded.state, "screen")
    return {
        "reason": reason,
        "screen": str(screen) if screen else None,
        "item_id": str(item) if item else None,
        "minute": _minute(start, events[-1].at) if events else 0.0,
        "asked": len({str(e.payload["item_id"]) for e in asked}),
        "answered": len(_answered_items(events)),
    }


def _finished_early(loaded: Loaded) -> dict[str, Any] | None:
    """RB-63: a whole interview the patient ended early themselves (not the decision model) is written as
    incomplete, stopped where they asked to finish."""
    asked = next(
        (
            e
            for e in loaded.events
            if e.type == "finish_early_requested" and e.payload.get("reason") not in SYSTEM_STOPS
        ),
        None,
    )
    return stopped_at(loaded, "finish_early", upto=asked.seq) if asked is not None else None


def _asked_seqs(loaded: Loaded) -> list[int]:
    """The events that add a patient question to the record (a skipped closing question adds none)."""
    return [
        e.seq
        for e in loaded.events
        if (e.type == side_replies.GIVEN and e.payload.get("topic") != "off_topic")
        or (e.type == closing_question.ANSWERED and e.payload.get("text_ref"))
    ]


def _failure_code(exc: BaseException) -> str:
    """A closed code for a failed write; never the exception's text."""
    if isinstance(exc, _Failure | PrevisitError):
        return exc.code
    if isinstance(exc, OutputRefused):
        return "output_refused"
    return "write_error"


def _departments(registry: Any) -> list[dict[str, Any]]:
    from onvizit_api.engine_adapter import departments_list

    return departments_list(registry)


def _time(value: Any) -> dt.time | None:
    try:
        return dt.time.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _when(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _identifiers(row: previsit_store.PrevisitRow) -> list[str]:
    """The names and numbers of the row the scrubbers mask in the patient's words, most telling first
    (the lanes take ten at most). Not the TC number: it never leaves the row, and an identity number
    a patient says aloud is masked by its shape wherever a text is kept."""
    doc = row.identifiers or {}
    patient = doc.get("patient") if isinstance(doc.get("patient"), Mapping) else {}
    extra = doc.get("extra") if isinstance(doc.get("extra"), Mapping) else {}
    found = [
        patient.get("first_name"),
        patient.get("last_name"),
        patient.get("patient_id"),
        row.appointment_id,
        *extra.values(),
    ]
    out: list[str] = []
    for value in found:
        if isinstance(value, str) and value.strip() and value not in out:
            out.append(value)
    return out


def _masked(answers: Mapping[str, Any], identifiers: list[str]) -> dict[str, Any]:
    """``answers`` with every free text (a typed reply, the words kept with a coded answer) scrubbed for
    the record. A medicine or allergy reply keeps its numbers: a dose is never altered."""
    out: dict[str, Any] = {}
    for item, answer in answers.items():
        if not isinstance(answer, Mapping):
            out[item] = answer
            continue
        keep = previsit.states_a_dose([item])
        kept = dict(answer)
        if isinstance(kept.get("value"), str):
            kept["value"] = scrub_for_record(kept["value"], identifiers, keep_numbers=keep)
        kept["evidence"] = [
            {**e, "ref": scrub_for_record(e["ref"], identifiers, keep_numbers=keep)}
            if isinstance(e, Mapping) and e.get("kind") == "note" and isinstance(e.get("ref"), str)
            else e
            for e in kept.get("evidence") or []
        ]
        out[item] = kept
    return out


async def red_marks_of(db: AsyncSession, state: Any) -> list[dict[str, Any]]:
    """The marks that make the row red: every signed RED rule that held (``red_marks``) and, where the
    site counts a red flag left unknown as red (``triage.unknown_red_flag = red``), every signed
    "Yanıtlanmadı" rule that held (``unknown_marks``, recorded as ``unknown_red_flag`` sources)."""
    marks = [dict(m) for m in to_plain(get(state, "red_marks")) or []]
    switches = await red_switches(db)
    if switches.unknown:
        marks += [{**m, "kind": UNKNOWN_KIND} for m in to_plain(get(state, "unknown_marks")) or []]
    if switches.told_then_denied:
        marks += [
            {
                **m,
                "kind": previsit.TOLD_DENIED,
                "rule_id": f"told_denied_{m['item_id']}",
                "items": [m["item_id"]],
            }
            for m in to_plain(get(state, "told_denied_marks")) or []
        ]
    return sorted(marks, key=lambda m: int(m.get("seq") or 0))


def respondent_of(state: Any) -> str:
    """``_onvizit.respondent.kind``: who answered. A child's visit names the answerer chosen at its start
    (``parent`` or ``child``; RB-47); a relative typing for an adult is ``relative``; else ``patient``. Site
    test 2026-12-22, finding 4: a paediatric visit was recorded as answered by the patient."""
    answerer = get(state, "answerer")
    if answerer in ("parent", "child"):
        return str(answerer)
    return "relative" if get(state, "informant") == "proxy" else "patient"


#: ``_onvizit.red.sources[].kind`` of a red flag left unknown counted as red (``triage.unknown_red_flag``).
UNKNOWN_KIND = "unknown_red_flag"


def _expected(when: Any, item_id: str) -> Any:
    """The value a rule's leaf on ``item_id`` asks for (``eq``, else the first of ``in``), or None."""
    if when is None:
        return None
    if getattr(when, "item", None) == item_id:
        return when.eq if when.eq is not None else (when.in_[0] if when.in_ else None)
    for child in (*(when.all_ or ()), *(when.any_ or ())):
        found = _expected(child, item_id)
        if found is not None:
            return found
    return None


def _reason(pack: Any, rule_id: str, items: list[str]) -> dict[str, str]:
    """A red source's reason in signed words only (site retest 2026-12-22, finding 1): the first item
    that satisfied the rule (``item_id``), the signed labels of every such item (``label``, also
    ``label_tr``) and the answer each gave as the pack words it (``answer``: "Evet", an option text)."""
    if not items:
        return {}
    rule = next((r for r in (*pack.red_rules, *pack.yellow_rules) if r.id == rule_id), None)
    answers = []
    for i in items:
        value = _expected(rule.when, i) if rule is not None else None
        if value is not None:
            try:
                answers.append(render_value(pack.items[i], value))
            except (KeyError, TypeError, ValueError):
                answers.append(str(value))
    label = ", ".join(pack.items[i].label_tr for i in items)
    return {
        "item_id": items[0],
        "label": label,
        "label_tr": label,
        **({"answer": ", ".join(answers)} if answers else {}),
    }


def _red_sources(
    pack: Any, marks: list[dict[str, Any]], row: previsit_store.PrevisitRow
) -> list[dict[str, Any]]:
    """Why the row is red: what an earlier write already recorded, then every signed rule this session
    satisfied, each from the event it first held at, with the labels of the answers that satisfied it.
    Latched like the column: a corrected answer removes nothing."""
    out: dict[str, dict[str, Any]] = {}
    earlier = ((row.content_json or {}).get("_onvizit") or {}).get("red") or {}
    for source in earlier.get("sources") or []:
        if isinstance(source, Mapping) and (source.get("rule_id") or source.get("item_id")):
            out[str(source.get("rule_id") or source.get("item_id"))] = dict(source)
    for mark in marks:
        at = _when(mark.get("at"))
        if at is None or not mark.get("rule_id"):
            continue
        kind = str(mark.get("kind") or "rule")
        items = [i for i in mark.get("items") or [] if i in pack.items]
        source: dict[str, Any] = {"kind": kind, "rule_id": str(mark["rule_id"]), "at": at.isoformat()}
        if kind == previsit.TOLD_DENIED and items:
            label = pack.items[items[0]].label_tr
            source |= {"item_id": items[0], "label": label, "label_tr": label}
            source["answer"] = render_value(pack.items[items[0]], "no")
        else:
            source |= _reason(pack, str(mark["rule_id"]), items)
        out.setdefault(source["rule_id"], source)
    if not out and row.red and row.red_at is not None:
        # Latched by a session that ended before it wrote: the value stays, its rule was not kept.
        out[_EARLIER] = {
            "kind": "rule",
            "rule_id": _EARLIER,
            "at": row.red_at.isoformat(),
            "label_tr": "Önceki oturumda kaydedildi",
        }
    return list(out.values())


def icd_facts(sheet: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The confirmed facts of the doctor's note as the ICD lane reads them. The role follows the topic
    the signed pack files a fact under: the complaint, its course and the accompanying symptoms are
    ``complaint``; a past or chronic illness the patient said they have is ``stated_condition``;
    everything else (medicines, allergies, family, habits, who the patient is) supports no code. A
    "don't know" is not sent; a "no" is sent as denied, and no code can rest on it."""
    step = {i: str(t.get("step")) for t in sheet.get("templates") or [] for i in t.get("fact_ids") or []}
    out: list[dict[str, Any]] = []
    for fact in sheet.get("facts") or []:
        polarity = fact.get("polarity")
        if polarity == "unknown":
            continue
        fact_id = str(fact["id"])
        if step.get(fact_id) in _COMPLAINT_STEPS and fact_id not in _NOT_COMPLAINT:
            role = "complaint"
        elif step.get(fact_id) == "past" and polarity != "no":
            role = "stated_condition"
        else:
            role = "other"
        out.append(
            {
                "id": fact_id,
                "role": role,
                "label": str(fact.get("label_tr") or "")[:200],
                "value": str(fact.get("value_tr") or "")[:600],
                "polarity": "absent" if polarity == "no" else "present",
                "status": "confirmed",
                "origin": "visit",
            }
        )
    return out[:200]


def _story_view(loaded: Loaded, m: _Materials) -> dict[str, Any]:
    story = m.texts["story"]
    sha = str(story["story_sha256"])
    decision = to_plain(get(loaded.state, "story_decision"))
    current = decision if decision and decision.get("story_sha256") == sha else None
    return {
        "session_id": str(loaded.session_id),
        "language": m.language,
        "story_sha256": sha,
        "text": str(story["text"]),
        "sentences": [
            {
                "n": int(s["n"]),
                "text": str(s["text"]),
                "fact_ids": [str(i) for i in s["fact_ids"]],
                # RB-64: the words the booth highlights while the sentence is read aloud.
                "words": research_timing.words(str(s["text"])),
            }
            for s in story["sentences"]
        ],
        "decision": current["decision"] if current else None,
        "can_decide": get(loaded.state, "screen") == "story" and not loaded.closed,
    }
