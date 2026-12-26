"""The pre-visit query of the hospital's systems (docs/contracts/onprem-v1.md section 17).

``GET /api/v1/previsit?patient_number=…&doctor_code=…&date=…`` answers the approved pre-anamnesis of one
patient for one doctor on one day. The rules:

- Only an approved story is answered (``patient_story_approved_at`` set); a row is the latest revision.
- One record per appointment; several forms for one appointment: the one written last.
- No record: ``status`` ``kayit_yok``, never an error.
- The appointment service is asked again for that patient and day (by the TC number the rows hold):
  an appointment that moved (another date, time or doctor) is followed by its appointment number (PAS),
  else by the same department and the same slot, and the stored link is brought up to date (audited);
  a row whose appointment is no longer in the answer is cancelled and is not answered again.
- The service does not answer: the stored link is used and every record says ``verified: false``.

Two shapes: ``onvizit.previsit/2`` (default): the hospital's form blocks as the form filler reads them,
an identity block on top, a short summary for the doctor and the ICD suggestions; and
``onvizit.previsit-query/1`` (``schema=1``): the row's own ``content_json`` and page.

Nothing here logs a value: the TC number is passed to the appointment service in memory only, and the
audit rows carry row ids, counts and column names.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols.form_map import FieldMap
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit, previsit_store
from onvizit_api.appointments import Appointment, LookupNoMatch, LookupResult, LookupUnavailable
from onvizit_api.booth_lookup import ISTANBUL, LookupService
from onvizit_api.canonical import utcnow
from onvizit_api.department_routes import match_key
from onvizit_api.metrics import PREVISIT_QUERIES
from onvizit_api.previsit_store import PrevisitRow

__all__ = [
    "LOOKBACK_DAYS",
    "SCHEMA_V1",
    "SCHEMA_V2",
    "QUERY_KEY",
    "QueryService",
    "parse_code",
    "parse_day",
]

SCHEMA_V1 = "onvizit.previsit-query/1"
SCHEMA_V2 = "onvizit.previsit/2"
#: The secret the hospital's systems present (section 9): ``Authorization: Bearer <token>``.
QUERY_KEY = "previsit_query.token"
#: How far from the asked day a row may lie and still be the record of an appointment that moved.
LOOKBACK_DAYS = 30
ACTION_QUERY = "previsit.query"
ACTION_RELINKED = "previsit.link_updated"
ACTION_CANCELLED = "previsit.link_cancelled"
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}")
_NOT_PARTS = frozenset({"schema", "form_map_version"})
#: The hospital's form blocks in its own order, when the row's field map is not known.
FORM_ORDER = ("frmnewcomplaint", "ExaminationNoteForm", "other", "diagnosisPopup_TaniEkle")
EXTRAS = "_onvizit"

# --- the Turkish values of the summary (onvizit.previsit/2) ----------------------------------------------

KIND_TR = {
    "red_flag": "Kırmızı bayrak",
    "blood_thinner": "Kan sulandırıcı",
    "allergy": "Alerji",
    "medicine": "İlaç",
    "pregnancy": "Gebelik",
    "child_reported": "Çocuğun kendi beyanı",
}
QUESTION_SOURCE_TR = {"side": "görüşme sırasında", "closing": "sonda"}
UNANSWERED_TR = {
    "skipped": "atlandı",
    "not_asked": "sorulmadı",
    "dont_know": "bilmiyor",
    "unknown": "bilmiyor",
}
RESPONDENT_TR = {"patient": "hasta", "parent": "ebeveyn", "child": "çocuk", "relative": "hasta yakını"}
#: The fixed opening of an unconfirmed value: the block it is in already says so.
_UNCONFIRMED_PREFIX = re.compile(r"^Hasta anlattı \(doğrulanmadı\):\s*")
ID_SOURCE_TR = {False: "PAS", True: "Önvizit"}


def _completion_data(extras: Mapping[str, Any]) -> dict[str, Any]:
    """Owner decision 221: the machine part of ``_onvizit.completion`` for the EHR, ids only: the items
    put but not answered, not reached, skipped, not asked by design, and those another answer covers."""
    block = _map(extras.get("completion"))
    return {
        **{name: [str(i) for i in _list(block.get(key))] for key, name in COMPLETION_ID_KEYS.items()},
        "coveredBy": {str(k): str(v) for k, v in _map(block.get("covered_by")).items()},
    }


#: The id lists of ``_onvizit.completion`` (owner decision 221), as the EHR export names them.
COMPLETION_ID_KEYS = {
    "presented_unanswered": "presentedUnanswered",
    "not_reached": "notReached",
    "skipped_by_patient": "skippedByPatient",
    "not_asked_by_design": "notAskedByDesign",
}


def _invalid(field: str) -> SafeError:
    return SafeError("invalid_field", "Sorgu alanı geçersiz.", status_code=422, ids={"field": field})


def parse_day(text: str | None) -> dt.date:
    """``YYYY-MM-DD`` or ``DD.MM.YYYY``; anything else is ``422 invalid_field`` (``date``)."""
    value = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(value, fmt).date()  # noqa: DTZ007 - a calendar day
        except ValueError:
            continue
    raise _invalid("date")


def parse_code(text: str | None, field: str) -> str:
    """A patient number or a doctor staff code: 1-64 letters, digits and ``. _ / -``."""
    value = (text or "").strip()
    if not _CODE.fullmatch(value):
        raise _invalid(field)
    return value


def same_code(a: str | None, b: str | None) -> bool:
    """Two codes of the hospital are the same code: equal ignoring case, or equal numbers."""
    if not a or not b:
        return False
    a, b = a.strip(), b.strip()
    if a.isdigit() and b.isdigit():
        return int(a) == int(b)
    return a.casefold() == b.casefold()


def _map(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _iso(moment: dt.datetime | None) -> str | None:
    return moment.astimezone(ISTANBUL).isoformat() if moment is not None else None


def _hhmm(value: dt.time | None) -> str:
    return value.strftime("%H:%M") if value is not None else ""


def _approved(row: PrevisitRow) -> bool:
    return (
        row.status == "filled"
        and row.patient_story_approved_at is not None
        and isinstance(row.content_json, dict)
        and row.html is not None
        and row.link_cancelled_at is None
    )


def _latest(rows: Iterable[PrevisitRow]) -> PrevisitRow | None:
    """Of several forms for one appointment, the one written last."""
    ready = [r for r in rows if _approved(r)]
    epoch = dt.datetime.min.replace(tzinfo=dt.UTC)
    return max(ready, key=lambda r: (r.written_at or epoch, r.revision), default=None)


def _slot(row: PrevisitRow) -> str | None:
    found = _map(row.identifiers.get("appointment")).get("slot")
    return str(found) if found not in (None, "") else None


def _same_slot(row: PrevisitRow, appointment: Appointment) -> bool:
    mine = _slot(row)
    if mine is not None and appointment.slot is not None:
        return mine == appointment.slot
    return row.appointment_time is not None and row.appointment_time == appointment.time


def _same_department(row: PrevisitRow, appointment: Appointment) -> bool:
    stored = _map(row.identifiers.get("department"))
    code = stored.get("code")
    if isinstance(code, str) and code and appointment.department_code:
        return match_key(code) == match_key(appointment.department_code)
    name = row.department or stored.get("name") or ""
    return bool(name) and match_key(str(name)) == match_key(appointment.department_name)


def _doctor_of(row: PrevisitRow) -> str | None:
    return row.doctor_code or _map(row.identifiers.get("doctor")).get("id")


def _differs(row: PrevisitRow, appointment: Appointment) -> bool:
    """The stored link is not what the service says now (or the row was marked cancelled)."""
    return (
        row.link_cancelled_at is not None
        or (
            row.appointment_id,
            row.visit_date,
            row.appointment_time,
            row.doctor_code,
            row.branch_code,
        )
        != (
            appointment.appointment_id,
            appointment.date,
            appointment.time,
            appointment.doctor_id,
            appointment.branch_code,
        )
        or (appointment.doctor_name is not None and row.doctor != appointment.doctor_name)
    )


@dataclass(frozen=True)
class Hit:
    """One appointment of the day and the record answered for it."""

    row: PrevisitRow
    appointment: Appointment | None
    verified: bool


class QueryService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        lookup: LookupService,
        field_map: Callable[[str], FieldMap | None],
        *,
        now: Callable[[], dt.datetime] = utcnow,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.lookup = lookup
        self.field_map = field_map
        self.now = now

    async def answer(
        self, patient_number: str, doctor_code: str, day: dt.date, *, actor: str, schema: int = 2
    ) -> dict[str, Any]:
        async with self.sessionmaker() as db, db.begin():
            rows = await previsit_store.rows_of_patient(db, patient_number, day, LOOKBACK_DAYS)
        verified = True
        hits: list[Hit] = []
        if rows:
            try:
                hits = await self._verified(rows, doctor_code, day, actor)
            except LookupUnavailable:
                verified = False
                hits = self._stored(rows, doctor_code, day)
        outcome = "found" if hits else "kayit_yok"
        if hits and not verified:
            outcome = "unverified"
        async with self.sessionmaker() as db, db.begin():
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub=actor,
                actor_realm="hospital",
                action=ACTION_QUERY,
                target_type="previsit_query",
                target_id=day.isoformat(),
                details={
                    "outcome": outcome,
                    "verified": verified,
                    "previsit_ids": [str(h.row.id) for h in hits],
                },
            )
        PREVISIT_QUERIES.labels(outcome=outcome).inc()
        if schema == 1:
            return self._v1(hits, verified)
        return self._v2(hits, verified, patient_number)

    # ── matching ────────────────────────────────────────────────────────────────────────────────────

    async def _ask(self, tc: str, day: dt.date) -> LookupResult | None:
        try:
            return await self.lookup.find(tc, day)
        except LookupNoMatch:
            return None

    async def _verified(
        self, rows: list[PrevisitRow], doctor_code: str, day: dt.date, actor: str
    ) -> list[Hit]:
        """The day's appointments as the service lists them now, each with its record. Raises
        LookupUnavailable when the service does not answer."""
        hits: list[Hit] = []
        relinks: list[tuple[PrevisitRow, Appointment, str]] = []
        cancelled: list[PrevisitRow] = []
        for tc in sorted({r.tc for r in rows}):
            mine = [r for r in rows if r.tc == tc]
            result = await self._ask(tc, day)
            current = list(result.appointments) if result is not None else []
            ids_today = {a.appointment_id for a in current}
            used: set[uuid.UUID] = set()
            matched: list[tuple[Appointment, list[PrevisitRow]]] = []
            for appointment in current:
                same = [r for r in mine if r.appointment_id == appointment.appointment_id]
                used |= {r.id for r in same}
                matched.append((appointment, same))
            elsewhere: dict[dt.date, set[str] | None] = {}
            for appointment, same in matched:
                relinks += [
                    (row, appointment, "appointment_id") for row in same if _differs(row, appointment)
                ]
                if appointment.synthesized:
                    moved = await self._moved(tc, mine, used, ids_today, appointment, day, elsewhere)
                    if moved is not None:
                        same.append(moved)
                        used.add(moved.id)
                        relinks.append((moved, appointment, "slot"))
                if not same_code(appointment.doctor_id, doctor_code):
                    continue
                best = _latest(same)
                if best is not None:
                    hits.append(Hit(best, appointment, True))
            cancelled += [r for r in mine if r.visit_date == day and r.id not in used]
        await self._record(relinks, cancelled, actor)
        return hits

    async def _moved(
        self,
        tc: str,
        mine: list[PrevisitRow],
        used: set[uuid.UUID],
        ids_today: set[str],
        appointment: Appointment,
        day: dt.date,
        elsewhere: dict[dt.date, set[str] | None],
    ) -> PrevisitRow | None:
        """Without a PAS number: the row of the same department and the same slot whose own appointment
        the service no longer lists on its day (nearest day first). A row whose appointment is still
        there is another visit, not this one moved."""
        for row in sorted(mine, key=lambda r: abs((r.visit_date - day).days)):
            if row.id in used or row.appointment_id in ids_today:
                continue
            if not (_same_department(row, appointment) and _same_slot(row, appointment)):
                continue
            if row.visit_date != day:
                if row.visit_date not in elsewhere:
                    try:
                        there = await self._ask(tc, row.visit_date)
                    except LookupUnavailable:
                        elsewhere[row.visit_date] = None
                    else:
                        found = there.appointments if there is not None else ()
                        elsewhere[row.visit_date] = {a.appointment_id for a in found}
                still = elsewhere[row.visit_date]
                if still is None or row.appointment_id in still:
                    continue
            return row
        return None

    async def _record(
        self,
        relinks: list[tuple[PrevisitRow, Appointment, str]],
        cancelled: list[PrevisitRow],
        actor: str,
    ) -> None:
        """Bring the stored links up to date, each change audited with the column names only."""
        if not relinks and not cancelled:
            return
        async with self.sessionmaker() as db, db.begin():
            for row, appointment, via in relinks:
                changed = await previsit_store.relink(
                    db,
                    row.id,
                    appointment_id=appointment.appointment_id,
                    visit_date=appointment.date,
                    appointment_time=appointment.time,
                    doctor_code=appointment.doctor_id,
                    doctor=appointment.doctor_name,
                    branch_code=appointment.branch_code,
                )
                if changed:
                    await audit.write(
                        db,
                        audit.DATA_ACCESS,
                        actor_sub=actor,
                        actor_realm="hospital",
                        action=ACTION_RELINKED,
                        target_type="previsit",
                        target_id=str(row.id),
                        details={"fields": list(changed), "via": via},
                    )
            for row in cancelled:
                if await previsit_store.mark_cancelled(db, row.id, self.now()):
                    await audit.write(
                        db,
                        audit.DATA_ACCESS,
                        actor_sub=actor,
                        actor_realm="hospital",
                        action=ACTION_CANCELLED,
                        target_type="previsit",
                        target_id=str(row.id),
                    )

    @staticmethod
    def _stored(rows: list[PrevisitRow], doctor_code: str, day: dt.date) -> list[Hit]:
        """The service is not answering: the rows the stored link puts on that day with that doctor."""
        by_appointment: dict[str, list[PrevisitRow]] = {}
        for row in rows:
            if row.visit_date == day and same_code(_doctor_of(row), doctor_code):
                by_appointment.setdefault(row.appointment_id, []).append(row)
        found = [_latest(group) for group in by_appointment.values()]
        return [Hit(row, None, False) for row in found if row is not None]

    # ── the answer ──────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _identity(hit: Hit) -> dict[str, Any]:
        row, appointment = hit.row, hit.appointment
        if appointment is not None:
            return {
                "appointment_id": appointment.appointment_id,
                "synthesized": appointment.synthesized,
                "doctor_code": appointment.doctor_id or "",
                "date": appointment.date,
                "time": _hhmm(appointment.time),
                "branch_code": appointment.branch_code or "",
                "department": appointment.department_name,
            }
        return {
            "appointment_id": row.appointment_id,
            "synthesized": row.appointment_id.startswith("OV1-"),
            "doctor_code": _doctor_of(row) or "",
            "date": row.visit_date,
            "time": _hhmm(row.appointment_time),
            "branch_code": row.branch_code or "",
            "department": row.department or "",
        }

    def _v1(self, hits: list[Hit], verified: bool) -> dict[str, Any]:
        if not hits:
            return {"schema": SCHEMA_V1, "status": "kayit_yok", "verified": verified, "items": []}
        items = []
        for hit in sorted(hits, key=lambda h: self._identity(h)["time"]):
            row, who = hit.row, self._identity(hit)
            content = _map(row.content_json)
            items.append(
                {
                    "appointment_id": who["appointment_id"],
                    "appointment_id_source": "synthesized" if who["synthesized"] else "service",
                    "patient_number": row.patient_number or "",
                    "doctor_code": who["doctor_code"],
                    "appointment_date": who["date"].isoformat(),
                    "appointment_time": who["time"],
                    "branch_code": who["branch_code"],
                    "verified": hit.verified,
                    "clinical_severity": _severity(row),
                    "red_at": _iso(row.red_at),
                    "revision": row.revision,
                    "written_at": _iso(row.written_at),
                    "story_approved_at": _iso(row.patient_story_approved_at),
                    "content_json": content,
                    "html": row.html,
                }
            )
        return {"schema": SCHEMA_V1, "status": "ok", "verified": verified, "items": items}

    def _v2(self, hits: list[Hit], verified: bool, patient_number: str) -> dict[str, Any]:
        if not hits:
            return {"schema": SCHEMA_V2, "status": "kayit_yok", "verified": verified, "records": []}
        records = [
            self._record_v2(hit, patient_number)
            for hit in sorted(hits, key=lambda h: self._identity(h)["time"])
        ]
        return {"schema": SCHEMA_V2, "status": "ok", "verified": verified, "records": records}

    def _record_v2(self, hit: Hit, patient_number: str) -> dict[str, Any]:
        row, who = hit.row, self._identity(hit)
        content = _map(row.content_json)
        extras = _map(content.get(EXTRAS))
        version = str(content.get("form_map_version") or "")
        form: dict[str, Any] = {"formMapVersion": version, **self._form(version, content)}
        return {
            "appointmentNo": who["appointment_id"],
            "appointmentNoSource": ID_SOURCE_TR[who["synthesized"]],
            "patientNo": row.patient_number or patient_number,
            "doctorCode": who["doctor_code"],
            "date": who["date"].strftime("%d.%m.%Y"),
            "time": who["time"],
            "branchCode": who["branch_code"],
            "department": {"code": row.department_code or "", "name": who["department"]},
            "writtenAt": _iso(row.written_at),
            "revision": row.revision,
            "verified": hit.verified,
            "clinicalSeverity": _severity(row),
            "form": form,
            "summary": self._summary(row, extras, version),
            "completionData": _completion_data(extras),
            "icd": _icd(extras, content),
            "html": row.html,
        }

    def _summary(self, row: PrevisitRow, extras: Mapping[str, Any], version: str) -> dict[str, Any]:
        important = [_map(e) for e in _list(extras.get("important"))]
        status = previsit_store.completion_status(row.completion, {"_onvizit": dict(extras)})
        return {
            "redReasons": _red_reasons(row, extras),
            "storyApprovedAt": _iso(row.patient_story_approved_at),
            # Owner decision 221: the signed status, always filled; the ids of what was left without an
            # answer go in ``completionData`` (machine data, never a list for the doctor).
            "completion": previsit_store.COMPLETION_LABEL_TR[status],
            "completionStatus": status,
            "respondent": RESPONDENT_TR.get(str(_map(extras.get("respondent")).get("kind")), "hasta"),
            "important": _important(important),
            "patientQuestions": _questions(extras.get("patient_questions")),
            "followUps": [
                {"question": str(f.get("text") or ""), "answer": str(f.get("answer") or "")}
                for f in map(_map, _list(extras.get("followups")))
                if f.get("text")
            ],
            "unanswered": [
                {
                    "label": str(u.get("label_tr") or ""),
                    "reason": UNANSWERED_TR.get(str(u.get("status")), "sorulmadı"),
                }
                for u in map(_map, _list(extras.get("unanswered")))
            ],
            "unconfirmed": [
                {
                    "label": str(u.get("label_tr") or ""),
                    "value": _UNCONFIRMED_PREFIX.sub("", str(u.get("value_tr") or "")),
                }
                for u in map(_map, _list(extras.get("unconfirmed_told")))
            ],
            "missingFields": self._labels(version, _list(extras.get("unfilled_required"))),
            **_history(extras.get("history")),
        }

    def _map_of(self, version: str) -> FieldMap | None:
        try:
            return self.field_map(version) if version else None
        except (KeyError, OSError, ValueError):
            return None

    def _form(self, version: str, content: Mapping[str, Any]) -> dict[str, Any]:
        """The form's parts exactly as stored, in the form's own order: the parts and their fields as
        the field map lists them (a jsonb column keeps no order), anything else after them."""
        parts = {k: v for k, v in content.items() if k not in _NOT_PARTS and not str(k).startswith("_")}
        found = self._map_of(version)
        order = [p.id for p in found.parts] if found is not None else []
        order += [found.diagnosis.part] if found is not None else list(FORM_ORDER)
        fields = {p.id: [f.id for f in p.fields] for p in found.parts} if found is not None else {}
        out: dict[str, Any] = {}
        for name in [*order, *sorted(parts)]:
            if name not in parts or name in out:
                continue
            part = parts[name]
            if isinstance(part, Mapping) and name in fields:
                known = [f for f in fields[name] if f in part]
                part = {f: part[f] for f in [*known, *sorted(set(part) - set(known))]}
            out[name] = part
        return out

    def _labels(self, version: str, ids: list[Any]) -> list[str]:
        """The form's own Turkish labels of the required fields left empty (the id when unknown)."""
        found = self._map_of(version)
        labels = {f.id: f.label for f in found.fields()} if found is not None else {}
        return [labels.get(str(i), str(i)) for i in ids]


def _severity(row: PrevisitRow) -> str:
    """``red`` or ``non_red``: the column, which is ``red`` exactly when ``red`` is (contract 3.1)."""
    return "red" if row.red or row.clinical_severity == "red" else "non_red"


def _red_reasons(row: PrevisitRow, extras: Mapping[str, Any]) -> list[str]:
    """Why the visit is red: each red source's signed label with the answer given (``label: answer``,
    contract 10.3); empty when the clinical severity is ``non_red`` (two values only, owner decision 145)."""
    if _severity(row) != "red":
        return []
    reasons: list[str] = []
    for source in map(_map, _list(_map(extras.get("red")).get("sources"))):
        label = str(source.get("label") or source.get("label_tr") or "").strip()
        answer = str(source.get("answer") or "").strip()
        if label:
            reasons.append(f"{label}: {answer}" if answer else label)
    return list(dict.fromkeys(reasons)) or [KIND_TR["red_flag"]]


#: The history topics a map writes as values of their own (``_onvizit.history``, form map muayene-2):
#: the general form has no field for them, so the owner's service places them.
HISTORY_KEYS = ("allergies", "medicines", "surgeries", "smoking", "alcohol")


def _history(found: Any) -> dict[str, Any]:
    block = _map(found)
    if not block:
        return {}
    return {"history": {key: str(block.get(key) or "") for key in HISTORY_KEYS}}


#: Replies that say there is nothing (more) to tell: not a must-know chip.
_NOTHING = frozenset({"ek bilgim yok", "yok", "başka yok", "baska yok"})
#: The same for the reply to an "anything more?" prompt (``*_more``).
_NOTHING_MORE = frozenset({"hayır", "hayir"})


def _nothing(item: str, value: str) -> bool:
    folded = value.strip().rstrip(".!").strip().replace("İ", "i").lower()
    return not folded or folded in _NOTHING or (item.endswith("_more") and folded in _NOTHING_MORE)


def _kind(entry: Mapping[str, Any]) -> str:
    """The chip's kind; an allergy item (``allergy*``) is an allergy whatever section it sits in."""
    item = str(entry.get("item_id") or "")
    return "allergy" if item.startswith("allergy") else str(entry.get("kind") or "")


def _important(entries: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The must-know chips as ``{type, label, value}``, without the replies that tell nothing."""
    out = []
    for entry in entries:
        value = str(entry.get("value_tr") or "")
        if _nothing(str(entry.get("item_id") or ""), value):
            continue
        kind = _kind(entry)
        out.append(
            {"type": KIND_TR.get(kind, kind), "label": str(entry.get("label_tr") or ""), "value": value}
        )
    return out


def _questions(found: Any) -> list[dict[str, str]]:
    """The patient's questions for the doctor, one per line of what was said."""
    out: list[dict[str, str]] = []
    for question in map(_map, _list(found)):
        source = QUESTION_SOURCE_TR.get(str(question.get("source")), "görüşme sırasında")
        text = question.get("text_tr") or question.get("text") or ""
        out += [{"text": line.strip(), "source": source} for line in str(text).splitlines() if line.strip()]
    return out


def _icd(extras: Mapping[str, Any], content: Mapping[str, Any]) -> dict[str, Any]:
    block = _map(extras.get("icd_suggestions"))
    popup = _map(content.get("diagnosisPopup_TaniEkle"))
    version = str(popup.get("icdVersion") or "11")
    if block.get("status") != "ok":
        return {"version": version, "suggestions": []}

    def code(entry: Any) -> dict[str, str] | None:
        found = _map(entry)
        if not found.get("code"):
            return None
        return {"code": str(found["code"]), "title": str(found.get("title") or "")}

    return {
        "version": version,
        "suggestions": [
            {"icd10": code(item.get("icd10")), "icd11": code(item.get("icd11")), "kind": "öneri"}
            for item in map(_map, _list(block.get("items")))
        ],
    }
