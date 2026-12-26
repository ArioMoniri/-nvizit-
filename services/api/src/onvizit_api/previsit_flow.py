"""Flow 2, the pod's flow: an interview started from an appointment lookup and written to the
pre-visit row (docs/contracts/onprem-v1.md, sections 3, 5.4, 10.6 and 11).

What this module does, and nothing else does:

- :meth:`PrevisitFlow.start_from_ticket` turns a confirmed lookup ticket into a session bound to
  exactly one pre-visit row. Name, sex, age, department and doctor come from the appointment and are
  never asked. The owner's rules of 24 Dec 2026 for an appointment's pre-visit at the booth: an open,
  unfinished one always goes on where it was left after the patient verifies their T.C. number at any
  booth (another booth, a booth reset or a new cookie, a resume window passed): the same session, the
  same answers, the next unanswered item, a red already raised still raised; never ``previsit_busy``. A
  completed one is said kindly (``previsit_done``, an info screen at the booth, not an error) with two
  choices, finish or redo; redo (``on_existing`` ``redo``, or ``restart``) starts a new interview whose
  write is the row's newest revision: staff, the summary board and exports read only the row, so the
  newest replaces the old, which stays only as a superseded revision (audit). The key is the row of
  (T.C., appointment, visit date) the booth already binds to: nothing new holds the number. A consent
  text that changed since is asked again first.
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
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from onvizit_protocols import localisation, previsit
from onvizit_protocols.form_map import FieldMap, FieldMapError
from onvizit_protocols.form_maps import FormMapRegistry
from onvizit_protocols.staff_lines import told_for_lines
from onvizit_protocols.story import readback_closing
from onvizit_protocols.summary import render_value, told_from_pending
from sqlalchemy import event as sa_event
from sqlalchemy import func, select, text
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
    localise_booth,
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
from onvizit_api.inference import InferenceClient, LaneResult
from onvizit_api.metrics import (
    PREVISIT_BACKFILL,
    PREVISIT_ICD,
    PREVISIT_RED,
    PREVISIT_SESSIONS,
    PREVISIT_STORY_DECISIONS,
    PREVISIT_TEXTS,
    PREVISIT_WRITES,
)
from onvizit_api.model_text import (
    KINDS,
    MAX_COMPLAINT,
    MODEL_UNAVAILABLE,
    VaultTextStore,
    for_record,
    local_template,
    model_texts,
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
#: Audit action of a redo: a completed pre-visit superseded by a new interview (owner rule, 24 Dec 2026).
REDO = "previsit.redo"
WRITTEN = "previsit_written"
FAILED = "previsit_write_failed"
#: Site N7: a staff read of a row in the admin panel; a row read is never backfilled.
OPENED = ("previsit.opened", "previsit.revision_opened", "previsit.identity_revealed")
ISTANBUL = dt.timezone(dt.timedelta(hours=3))
_BACKFILL = text(
    """
SELECT r.id, r.session_id,
       (r.appointment_time IS NULL OR r.appointment_time > :now)
       AND NOT EXISTS (
           SELECT 1 FROM audit_log a
            WHERE a.target_type = 'previsit' AND a.target_id = r.id::text AND a.action = ANY(:opened)
       ) AS eligible
  FROM previsit_record r
 WHERE r.status = 'filled' AND r.visit_date = :today
   AND r.content_json -> '_onvizit' -> 'degraded' ->> 'model' = 'true'
   -- 12-24 review C: never a visit still under way (the backfill raced the live session's own writes)
   AND EXISTS (
       SELECT 1 FROM session_projection p WHERE p.session_id = r.session_id AND p.closed_at IS NOT NULL
   )
 ORDER BY r.written_at
"""
)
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
class _HeldTexts:
    """A text store that reads through to the stored texts and keeps what is made in memory."""

    store: Any = None
    made: dict[tuple[uuid.UUID, str], dict[str, Any]] = field(default_factory=dict)
    #: Owner decision 207: background jobs (the late model note) started once what is made is stored; the
    #: writer's own session is rolled back, so they cannot wait for its commit. Each with its cleanup.
    jobs: list[tuple[Any, Any]] = field(default_factory=list)

    async def get(self, session_id: uuid.UUID, key: str) -> dict[str, Any] | None:
        if (session_id, key) in self.made:
            return self.made[(session_id, key)]
        return await self.store.get(session_id, key) if self.store is not None else None

    async def put(self, session_id: uuid.UUID, key: str, value: dict[str, Any]) -> None:
        self.made.setdefault((session_id, key), value)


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
        #: Booth latency: sessions whose note and story are being made in the background (``write_texts``).
        self._writing: set[uuid.UUID] = set()
        self._writers: set[asyncio.Task[Any]] = set()
        self._icd_running: set[tuple[uuid.UUID, str]] = set()
        self._note_running: set[tuple[uuid.UUID, str]] = set()
        self.last_write = "none"
        #: Site N7: the backfill of visits completed while the model did not answer (for the panel).
        self.backfill_state: dict[str, Any] = {"done": 0, "last_round_at": None, "last_outcome": "none"}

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

    async def drain_writes(self) -> None:
        """Wait for the note and story being made in the background and the writes after them (tests)."""
        while self._writers:
            await asyncio.gather(*list(self._writers), return_exceptions=True)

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

        The session is bound to that appointment's row and to no other (owner rules, 24 Dec 2026). An open,
        unfinished session is given back (``resumed``) at this booth, whichever booth started it and however
        long ago; one closed before its end is followed by a new interview on the row. A completed row is
        answered ``previsit_done`` (the booth's info screen: finish or redo) unless an admin reopened it;
        ``on_existing`` ``redo`` (or ``restart``) starts a new interview that supersedes it. ``resume`` is
        accepted and changes nothing (an open visit is always resumed). ``consent_sha256``: the hashes of
        the consent texts the booth shows now; a resumed session whose consent was given to other texts (or
        the booth sent none) asks the consent again before the interview goes on."""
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
        redo = False
        existing = await previsit_store.find_for_appointment(db, ticket.tc, appointment_id, ticket.visit_date)
        if existing is not None and existing.in_use and existing.session_id is not None:
            holder = await self._holder(svc, db, existing.session_id, kiosk)
            if holder is not None and holder[1]:
                held = holder[0]
                projection = await db.get(SessionProjection, held.session_id)
                assert projection is not None
                PREVISIT_SESSIONS.labels(outcome="resumed").inc()
                return held.session_id, projection.resume_until, await svc.render_state(db, held), True
            # Owner rule (24 Dec 2026): the patient verified their T.C. number here, so the open visit goes
            # on at this booth, wherever it was started and however long ago: its answers are kept.
            after = "other_booth" if holder is not None else "reset"
            resumed = await self._resume(svc, db, existing.session_id, kiosk, consent_sha256, after=after)
            if resumed is not None:
                return resumed
            takeover = True  # the earlier session was closed without writing: a new one takes the row
        if existing is not None and previsit_store.is_complete(existing):
            if not await previsit_store.reopened(db, existing):
                if on_existing not in ("redo", "restart"):
                    # Owner rule: said kindly at the booth (finish or redo), no detail of it.
                    raise _refused("previsit_done", "Bu randevu için ön görüşmeniz tamamlandı.")
                redo = True
        elif existing is not None and existing.filled and existing.session_id is not None:
            # Stopped before its end (timed out, or the booth was reset) and written as incomplete.
            resumed = await self._resume(svc, db, existing.session_id, kiosk, consent_sha256)
            if resumed is not None:
                return resumed
            # Its session was closed: never a dead end, a new interview takes the row (owner rule).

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
                patient_number=_text_of(doc.get("patient"), "patient_id"),
                doctor_code=_text_of(doc.get("doctor"), "id"),
                branch_code=_text_of(appointment, "branch_code"),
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
            payload["on_existing"] = "restart"  # a redo too: its write is a ``restart`` revision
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
            details={"flow": FLOW, "existing": "redo" if redo else payload.get("on_existing", "none")},
        )
        if redo and existing is not None:
            # The completed pre-visit is superseded: it stays only as an earlier revision of the row.
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub=kiosk,
                actor_realm="booth",
                action=REDO,
                target_type="previsit",
                target_id=str(existing.previsit_id),
                details={
                    "flow": FLOW,
                    "superseded_revision": existing.revision,
                    "session_id": str(session_id),
                },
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
        """The session left mid-way, given back on any booth (owner rule, 24 Dec 2026): open and not
        signed. Its events are its answers, so the state is the next unanswered item, with a red already
        raised still raised; one whose questions are done but whose row is not written yet comes back at
        its story. The resume window does not end an unfinished pre-visit of the pod. None when it cannot
        go on (closed, signed, or not a pod session)."""
        from onvizit_api.booth_service import Loaded
        from onvizit_api.projections import project

        await eventstore.lock(db, session_id)
        events = await eventstore.load(db, session_id)
        if not events or flow_of(Loaded(session_id, events[:1], None)) != FLOW:
            return None
        held = Loaded(session_id, events, svc.replay(events))
        if held.closed or held.signed:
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
        tap = loaded.started  # the request's start, kept if the log is read again below
        # Every writer takes the session's log first and the row second. A caller that read the log
        # before another writer finished writes from the log as it is now, never from an older one.
        if await eventstore.lock(db, loaded.session_id) != loaded.events[-1].seq:
            loaded = await svc.load(db, loaded.session_id)
            if not self.finished(loaded):
                return False
        if self.s.settings.previsit_texts == "background" and not await self._texts_ready(
            svc, db, loaded, previsit_id
        ):
            # Booth latency (site run 2026-12-22: ~21 s after the end check): the note and the story are
            # made in the background while the closing screens go on; the row is written when they are in.
            self.write_texts(loaded.session_id, since=tap)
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
        backfill: dict[str, Any] | None = None,
        story: dict[str, Any] | None = None,
    ) -> bool:
        """One revision from the log as it is. ``stop`` (RB-63) is why a session that did not reach its
        end is written now (``abandoned``, ``timeout``): the signed template texts, no model call and no
        ICD suggestions, ``completion = incomplete``. ``backfill`` (site N7) is the provenance of texts the
        model wrote after the visit, recorded with the write in the session's log. ``story`` (the backfill
        of a story the patient approved) is the story text kept as it was, with its approval."""
        m = await self._materials(svc, db, loaded, previsit_id, models=stop is None)
        assert m is not None
        if story is not None:
            m.texts = {**m.texts, "story": story}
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
        # Site N7: the visit ran without the model (its note and story lanes did not answer): the row says
        # so and keeps the patient's own words whole (the complaint field holds them cut to its length).
        without_model = stop is None and m.ai_allowed and bool(m.texts["note"].get(MODEL_UNAVAILABLE))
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
                # Site N7: the model's texts written later make a new revision even should they read as the
                # templates did (left out of every other write: their basis is unchanged).
                **({"without_model": True} if without_model else {}),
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
        start = loaded.events[0].payload
        verbatim = (
            [t for t in (await svc.narrative_text(db, loaded)).split("\n") if t.strip()]
            if without_model
            else []
        )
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
            # Owner decision 221: every written visit carries its completion status (and, as machine data
            # only, the ids of what was left without an answer); an unanswered item stays empty.
            completion=completion_block(state, m.sheets.rows, stopped),
            degraded={"model": True} if without_model else None,
            narrative_verbatim=verbatim,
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
                **({"backfilled": backfill} if backfill else {}),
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
        ahead: int | None = None,
        ready: bool = False,
        held: _HeldTexts | None = None,
    ) -> _Materials | None:
        """Everything one write is made from. ``ahead`` (an event seq): ``loaded`` is a future of the
        session played ahead (prefetch.py); its note and story are only asked ahead and None is returned.
        ``ready``: None when the note and the story would need a model call now (they are not stored).
        ``held``: the texts made are kept there, not stored (the background writer stores them itself, in
        a short transaction of its own)."""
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
        if ahead is not None:
            # Booth latency (prefetch.py): the note and the story this future is written with, asked ahead
            # exactly as ``note_and_story`` asks them, unless they are stored already. A story in another
            # language than Turkish is the signed template (#314): only the note is asked then.
            store = VaultTextStore(db, self.s.vault)
            made = {"note": sheets.note, "story": sheets.story}
            stored = [await store.get(loaded.session_id, text_key(k, made[k])) for k in KINDS]
            if allowed and models and any(v is None for v in stored):
                votes = int(values.get("guard.judge_votes") or 0)
                with self.s.inference.speculating(loaded.session_id, ahead):
                    await self.s.inference.note(
                        loaded.session_id, sheets.note, identifiers, judge_votes=votes
                    )
                    if language == "tr":
                        await self.s.inference.story(
                            loaded.session_id, sheets.story, identifiers, judge_votes=votes
                        )
            return None
        if ready and allowed and models:
            store = VaultTextStore(db, self.s.vault)
            made = {"note": sheets.note, "story": sheets.story}
            if any([await store.get(loaded.session_id, text_key(k, made[k])) is None for k in KINDS]):
                return None
        # Owner decision 207: the end of the confirmations waits for the model's texts at most
        # model.summary_budget_ms (6 s), whatever the longer lane deadline.
        budget_ms = int(values.get(SUMMARY_BUDGET) or SUMMARY_BUDGET_DEFAULT_MS)
        deadline_s = self.s.settings.previsit_text_deadline_s
        # Counted from the start of the request (the patient's tap; the background writer is given it), as
        # the interactive budget: what was already spent before the lanes are called is gone (kit 3f).
        left_s = max(0.1, budget_ms / 1000 - (time.monotonic() - loaded.started))
        lanes = _TextLanes(
            self.s.inference,
            min(deadline_s, left_s),
            allowed and models,
            budget_ms if left_s < deadline_s else None,
        )
        store: Any = VaultTextStore(db, self.s.vault)
        if held is not None:
            held.store = store
            store = held
        texts = await note_and_story(
            store,
            lanes,  # type: ignore[arg-type]
            loaded.session_id,
            {"note": sheets.note, "story": sheets.story},
            identifiers,
            judge_votes=int(values.get("guard.judge_votes") or 0),
            story_language=language,
        )
        lines, suffix = await localise_booth.note_additions(svc, db, loaded)
        if lines or suffix:
            # RB-58/RB-60 (settings localisation.*, signed drafts only): the place of the pain, and the
            # answers to the questions it opened, in Öykü and Yakınma.
            texts = {**texts, "note": localisation.apply_to_note(texts["note"], lines, suffix, MAX_COMPLAINT)}
        model_note = await self._model_note(
            db, loaded.session_id, sheets.note, texts, lanes, identifiers, held
        )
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

    async def _texts_ready(
        self, svc: BoothService, db: AsyncSession, loaded: Loaded, previsit_id: uuid.UUID
    ) -> bool:
        """Can the row be written now without a model call (the note and the story for what the log holds
        are stored, or no model may word them)? A failure to tell is "yes": the write reports it."""
        try:
            return bool(await self._materials(svc, db, loaded, previsit_id, ready=True))
        except Exception:  # noqa: BLE001 - the write itself records what is wrong
            return True

    def write_texts(self, session_id: uuid.UUID, since: float | None = None) -> None:
        """Make the note and the story in the background (once per session at a time), then write the row.
        The calls made ahead for them (prefetch.py) are kept for this until it has taken them."""
        if session_id in self._writing:
            return
        self._writing.add(session_id)
        self.s.prefetch.pin(session_id)
        task = asyncio.create_task(self._write_texts(session_id, since))
        for held in (self._tasks, self._writers):
            held.add(task)
            task.add_done_callback(held.discard)

    async def _write_texts(self, session_id: uuid.UUID, since: float | None = None) -> None:
        """The note and the story made with no transaction held open while the model works (the patient's
        requests never wait on it), stored in a short transaction of their own (the read-back is served
        from then on), then the row written. ``since`` (the end check's start, the patient's tap): the
        summary budget counts from it (decision 207): the end check's work and the writer's are inside it."""
        svc = self._booth()
        held = _HeldTexts()
        try:
            async with self.s.sessionmaker() as db:
                async with db.begin():
                    # The log lock is free once the request that started this has committed.
                    await eventstore.lock(db, session_id)
                loaded = await svc.load(db, session_id)
                if since is not None:
                    loaded.started = since
                previsit_id = previsit_id_of(loaded)
                if previsit_id is not None and self.finished(loaded):
                    await self._materials(svc, db, loaded, previsit_id, held=held)
                await db.rollback()
        except Exception as exc:  # noqa: BLE001 - background work: the retry loop writes the row later
            logger.warning("previsit_texts_failed session_id=%s error=%s", session_id, type(exc).__name__)

        finally:
            self._writing.discard(session_id)
            self.s.prefetch.unpin(session_id)
        try:
            if held.made:
                async with self.s.sessionmaker() as db, db.begin():
                    # The session's log first, as every writer takes it (``checkpoint``): one stores a text
                    # at a time. Committed on its own: the read-back is served from these texts at once,
                    # never after the row's write below (its forms and ICD work took seconds more).
                    await eventstore.lock(db, session_id)
                    store = VaultTextStore(db, self.s.vault)
                    for (sid, key), value in held.made.items():
                        await store.put(sid, key, value)
                async with self.s.sessionmaker() as db, db.begin():
                    await eventstore.lock(db, session_id)
                    await self.checkpoint(svc, db, await svc.load(db, session_id))
        except BaseException:
            for job, dropped in held.jobs:
                job.close()
                dropped()
            raise
        # Owner decision 207: the late model note, once the texts the patient is shown are stored.
        for job, _dropped in held.jobs:
            self._spawn(job)

    async def prefetch_texts(self, svc: BoothService, db: AsyncSession, future: Loaded, seq: int) -> None:
        """Booth latency (prefetch.py): ``future`` is the session played ahead to the end of its questions
        (never stored); the note and the story its row would be written with are asked ahead."""
        previsit_id = previsit_id_of(future)
        if previsit_id is None or not self.finished(future):
            return
        await self._materials(svc, db, future, previsit_id, ahead=seq)

    # ── the model's note after the template (owner decision 207) ────────────────────────────────────

    async def _model_note(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        sheet: dict[str, Any],
        texts: dict[str, dict[str, Any]],
        lanes: _TextLanes,
        identifiers: list[str],
        held: _HeldTexts | None = None,
    ) -> dict[str, Any] | None:
        """The model's note kept for these facts, for staff only. The texts the patient was shown are
        the templates (a lane was cut, or the two did not hold together); a note the model wrote for the
        same facts is kept beside them, never in their place. One cut at the summary budget is awaited in
        the background and the row is written again once it is kept. ``held``: the background writer's
        store (its session is rolled back): the note is kept there and the job is started by the writer."""
        key = hash_obj({"kind": "model_note", "note": text_key("note", sheet)})
        store: Any = held if held is not None else VaultTextStore(db, self.s.vault)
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

            def dropped() -> None:
                self._note_running.discard((session_id, key))

            if held is not None:
                held.jobs.append((job, dropped))
            else:
                self._after_commit(db, job, dropped)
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
        facts each sentence states (for "Düzelt"). Never the doctor's note, a code or the red value. While
        it is being made in the background, ``409 story_not_ready`` (the booth shows its preparing view)."""
        loaded = await svc.load(db, session_id)
        previsit_id = self._require_story(loaded)
        if self.s.settings.previsit_texts == "background" and not await self._texts_ready(
            svc, db, loaded, previsit_id
        ):
            self.write_texts(session_id)
            raise _refused("story_not_ready", "Öykünüz henüz hazır değil.")
        m = await self._materials(svc, db, loaded, previsit_id)
        assert m is not None
        view = _story_view(loaded, m)
        # Owner decision (2026-12-24): the patient's questions for the doctor on their own end summary too.
        view["patient_questions"] = await closing_question.own_words(svc, db, loaded)
        return view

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
        assert m is not None
        if str(m.texts["story"]["story_sha256"]) != story_sha256:
            raise _refused("story_changed", "Öykünüz değişti. Lütfen yeniden dinleyin.")
        await svc.append(
            db,
            loaded,
            "story_decided",
            {
                "decision": decision,
                "story_sha256": story_sha256,
                # The version decided on is the session language's; the doctor's Turkish text of the same
                # facts is recorded with it (both from the same fact sheets, model_text.note_and_story).
                "language": m.language,
                # The öykü as the row writes it (with the told-and-denied lines), so the row's approval
                # and this event name the same text (#314).
                "note_sha256": previsit_output.oyku_sha256(
                    previsit_output.written_oyku(
                        str(m.texts["note"].get("oyku") or ""),
                        m.pack,
                        previsit.told_denied(m.pack, to_plain(get(loaded.state, "told_denied_marks")) or []),
                        previsit.told_denied_gate(
                            m.pack, to_plain(get(loaded.state, "told_denied_gate_marks")) or []
                        ),
                        await closing_question.told(svc, db, loaded),
                    )
                )
                if m.texts["note"].get("oyku_sha256")
                else None,
            },
        )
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

    # ── backfill of visits completed without the model (site N7) ────────────────────────────────────

    async def backfill_candidates(self, db: AsyncSession, limit: int | None = None) -> dict[str, Any]:
        """The rows written while the model did not answer (``_onvizit.degraded.model``) that may still get
        the model's note and story: today's, whose appointment has not begun (the doctor reads the card at
        the appointment, and the hospital's reader may take the row then), and never opened by staff in
        the admin panel (``previsit.opened``, ``previsit.revision_opened``, ``previsit.identity_revealed``).
        ``{"rows": [(row id, session id)], "pending": n, "skipped": n}``."""
        now = utcnow().astimezone(ISTANBUL)
        rows = (
            await db.execute(
                _BACKFILL,
                {"today": now.date(), "now": now.time().replace(tzinfo=None), "opened": list(OPENED)},
            )
        ).all()
        eligible = [(r.id, r.session_id) for r in rows if r.eligible and r.session_id is not None]
        return {
            "rows": eligible[:limit] if limit is not None else eligible,
            "pending": len(eligible),
            "skipped": len(rows) - len(eligible),
        }

    async def backfill_one(self, previsit_id: uuid.UUID, session_id: uuid.UUID) -> str:
        """The model's note and story for one closed visit completed without it, written as the row's next
        revision. A story the patient approved is kept, with its approval (12-24 review C): only the
        doctor's note is the model's then. A story not approved is the model's.
        ``written``, ``model_unavailable`` (nothing changed), or ``skipped``."""
        svc = self._booth()
        async with self.s.sessionmaker() as db, db.begin():
            loaded = await svc.load(db, session_id)
            row = await previsit_store.read(db, previsit_id)
            if row.session_id != session_id or not loaded.closed or not self.finished(loaded):
                return "skipped"  # a visit still under way writes its own texts
            if consent.AI_CROSS_BORDER not in await consent.current_scopes(db, session_id):
                return "skipped"
            m = await self._materials(svc, db, loaded, previsit_id, models=False)
            if not m.texts["note"].get(MODEL_UNAVAILABLE):
                return "skipped"  # its texts are the model's already
            decision = to_plain(get(loaded.state, "story_decision")) or {}
            kept = (
                m.texts["story"]
                if decision.get("decision") == "approved"
                and decision.get("story_sha256") == m.texts["story"]["story_sha256"]
                else None
            )
            texts = await model_texts(
                VaultTextStore(db, self.s.vault),
                self.s.inference,
                session_id,
                {"note": m.sheets.note, "story": m.sheets.story},
                m.identifiers,
                judge_votes=int(m.settings.get("guard.judge_votes") or 0),
            )
            if texts is None:
                return "model_unavailable"
            if kept is not None:
                # The story the patient heard and approved stays the story every later write takes.
                await VaultTextStore(db, self.s.vault).replace(
                    session_id, text_key("story", m.sheets.story), kept
                )
            if await eventstore.lock(db, session_id) != loaded.events[-1].seq:
                loaded = await svc.load(db, session_id)
            backfill = {
                "from_revision": row.revision,
                "note_run_id": str(texts["note"].get("run_id") or ""),
                "story_run_id": "" if kept else str(texts["story"].get("run_id") or ""),
                **({"story_kept": "approved"} if kept else {}),
            }
            async with db.begin_nested():
                written = await self._write(svc, db, loaded, previsit_id, backfill=backfill, story=kept)
        if written:
            logger.info(
                "previsit_backfilled session_id=%s from_revision=%d", session_id, backfill["from_revision"]
            )
            PREVISIT_BACKFILL.labels(outcome="written").inc()
            return "written"
        return "skipped"

    async def backfill_round(self, per_round: int | None = None) -> dict[str, Any]:
        """At most ``per_round`` visits (``ONVIZIT_PREVISIT_BACKFILL_PER_ROUND``), one after the other, so
        the model that has just come back is not swamped. The first visit is the probe: while the model
        still does not answer the round stops there."""
        limit = self.s.settings.previsit_backfill_per_round if per_round is None else per_round
        async with self.s.sessionmaker() as db, db.begin():
            found = await self.backfill_candidates(db, limit)
        outcome, written = "none", 0
        for previsit_id, session_id in found["rows"]:
            try:
                result = await self.backfill_one(previsit_id, session_id)
            except Exception as exc:  # noqa: BLE001 - one visit never stops the others
                logger.warning(
                    "previsit_backfill_failed session_id=%s error=%s", session_id, type(exc).__name__
                )
                PREVISIT_BACKFILL.labels(outcome="error").inc()
                outcome = "error"
                continue
            if result == "model_unavailable":
                PREVISIT_BACKFILL.labels(outcome="model_unavailable").inc()
                outcome = result
                break
            written += result == "written"
            outcome = "ok" if written else outcome
        self.backfill_state["done"] += written
        self.backfill_state["last_round_at"] = utcnow().isoformat()
        self.backfill_state["last_outcome"] = outcome
        return {"written": written, "outcome": outcome}

    async def backfill_status(self) -> dict[str, Any]:
        """For the panel: how many visits wait for the model's texts, how many were skipped (opened by
        staff, or their appointment has begun), how many were written since this process started."""
        async with self.s.sessionmaker() as db, db.begin():
            found = await self.backfill_candidates(db)
        return {"pending": found["pending"], "skipped": found["skipped"], **self.backfill_state}

    async def run_backfill(self) -> None:
        """The backfill loop of the api process (on-prem profile): a round every
        ``ONVIZIT_PREVISIT_BACKFILL_INTERVAL_S``."""
        interval = self.s.settings.previsit_backfill_interval_s
        while interval > 0:
            await asyncio.sleep(interval)
            try:
                await self.backfill_round()
            except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
                logger.warning("previsit_backfill_round_failed error=%s", type(exc).__name__)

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


def completion_block(
    state: Any, rows: Iterable[Mapping[str, Any]], stopped: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Owner decision 221, ``_onvizit.completion``: the status (``complete``, ``ended_early`` when the
    patient asked to finish, ``abandoned`` when the page was left or timed out) and, as machine data only
    (never rendered as a list for the doctor or staff), the ids of the items without an answer:
    ``presented_unanswered`` (put to the patient, no answer before the end), ``not_reached`` (still to be
    asked when the visit stopped), ``skipped_by_patient``, ``not_asked_by_design`` (gated out, not
    applicable) and ``covered_by`` (an item another answer covers: the covering item). A stopped visit
    also keeps where it stopped (RB-63: reason, screen, item, minute, counts). Ids and counts only."""
    answers = to_plain(get(state, "answers")) or {}
    skipped = [str(i) for i in to_plain(get(state, "skipped")) or []]
    waived = to_plain(get(state, "waived")) or {}
    done = set(answers) | set(skipped)
    presented: list[str] = []
    for entry in to_plain(get(state, "presented")) or []:
        item = str((entry or {}).get("item_id") or "")
        if item and item not in done and item not in presented:
            presented.append(item)
    reached = done | set(presented)
    not_reached = (
        list(dict.fromkeys(str(i) for i in to_plain(get(state, "askable")) or [] if str(i) not in reached))
        if stopped
        else []
    )
    covered = {str(i): str(by[0]) for i, by in waived.items() if by and str(i) not in done}
    left = reached | set(not_reached) | set(covered)
    by_design = [
        str(r["item_id"])
        for r in rows
        if r.get("status") == "not_asked" and r.get("item_id") and str(r["item_id"]) not in left
    ]
    status = (
        previsit_store.STATUS_OF_STOP.get(str(stopped["reason"]), previsit_store.ABANDONED)
        if stopped
        else previsit_store.COMPLETE
    )
    return {
        "status": status,
        **({k: v for k, v in stopped.items() if k != "status"} if stopped else {}),
        "presented_unanswered": presented,
        "not_reached": not_reached,
        "skipped_by_patient": list(dict.fromkeys(i for i in skipped if i not in answers)),
        "not_asked_by_design": list(dict.fromkeys(by_design)),
        "covered_by": covered,
    }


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


def _text_of(block: Any, key: str) -> str | None:
    """``block[key]`` of the ticket's identifiers document as text, None when it is not there."""
    value = block.get(key) if isinstance(block, Mapping) else None
    return (value.strip() or None) if isinstance(value, str) else None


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
    closing = readback_closing(m.language, relative=respondent_of(loaded.state) == "relative")
    sha = str(story["story_sha256"])
    decision = to_plain(get(loaded.state, "story_decision"))
    current = decision if decision and decision.get("story_sha256") == sha else None
    return {
        "session_id": str(loaded.session_id),
        "language": m.language,
        "story_sha256": sha,
        # The stored story the patient approves (``patient_story``); the closing is a booth line only.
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
        ]
        # Owner request 2026-12-24: said once at the end, a line with no facts (no «Düzelt»).
        + [
            {
                "n": len(story["sentences"]) + 1,
                "text": closing,
                "fact_ids": [],
                "words": research_timing.words(closing),
            }
        ],
        "decision": current["decision"] if current else None,
        "can_decide": get(loaded.state, "screen") == "story" and not loaded.closed,
    }
