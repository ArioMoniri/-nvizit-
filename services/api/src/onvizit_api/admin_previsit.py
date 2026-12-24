"""Read-only view of the pre-visit rows for the admin panel (on-prem profile): what the booth wrote to
``previsit_record`` and ``previsit_revision`` (migration 0008), so an operator can check it without SQL.

Nothing here writes to those tables (a reopening is an audit row only), and nothing here exports: the
owner's service reads the rows with SQL. An opened row carries ``checks``: what the write path checks before
a write (the history chain, the form JSON against its signed map, the page's content hash, red and the
approval against the columns, the ICD block), run again on what is stored now, as codes and field paths
only. The list shows no identity beyond the last two digits of the TC number and the initials; the full TC
and name are given for one row at a time, on request, a limited number of times. Every list, open, revision,
reveal and reopening is one admin audit row (who, with which roles, which row, which action) and never any
content. Nothing from a row is logged or counted in a metric.

The content is read defensively: a row written by an older or newer booth may lack a block (the ICD
suggestions arrive with a later change), and a missing block is shown as missing, not as an error.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols import previsit
from onvizit_protocols.form_map import FieldMap, FieldMapError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, previsit_output
from onvizit_api import previsit_store as store
from onvizit_api.auth import Principal
from onvizit_api.canonical import canonical_json, iso, sha256_hex, utcnow
from onvizit_api.models import PrevisitRecord, PrevisitRevision

#: Who may see the rows: the pod's operator, the records viewer and the auditor (the rows hold health data).
VIEWERS = ("platform_operator", "records_viewer", "auditor")
#: Who may reopen a completed pre-visit so the patient can do it again: the pod's operator and the
#: clinical admin role (one pre-visit per appointment, on-site request 2026-12-23).
REOPENERS = ("platform_operator", "clinical_approver")
STATUSES = ("empty", "in_progress", "filled")
PAGE_DEFAULT, PAGE_MAX = 25, 100
#: Identity reveals one account may make in a window.
REVEAL_LIMIT, REVEAL_WINDOW_S = 10, 10 * 60

#: Top-level parts and ``_onvizit`` blocks a complete content document has (the ``required`` lists of
#: docs/contracts/schemas/previsit-content.schema.json; a test keeps the two equal).
CONTENT_PARTS = (
    "schema",
    "form_map_version",
    "frmnewcomplaint",
    "ExaminationNoteForm",
    "other",
    "diagnosisPopup_TaniEkle",
    "_onvizit",
)
ONVIZIT_BLOCKS = (
    "red",
    "icd_suggestions",
    "unfilled_required",
    "followups",
    "respondent",
    "approval",
    "used_previous_context",
    "written_at",
    "pack",
    "language",
    "important",
    "filler",
)


def not_found() -> SafeError:
    return SafeError("record_not_found", "Kayıt bulunamadı.", status_code=404)


def bad_filter() -> SafeError:
    return SafeError("invalid_filter", "Süzgeç değeri geçersiz.", status_code=422)


class RevealLimiter:
    """Identity reveals per account in a sliding window, in memory (it starts again with the api)."""

    def __init__(
        self,
        clock: Callable[[], datetime] = utcnow,
        limit: int = REVEAL_LIMIT,
        window_s: int = REVEAL_WINDOW_S,
    ) -> None:
        self.clock, self.limit, self.window_s = clock, limit, window_s
        self._seen: dict[str, list[float]] = {}

    def take(self, account: str) -> int:
        """0 when this reveal may go ahead (and is counted), else the seconds to wait."""
        now = self.clock().timestamp()
        recent = [t for t in self._seen.get(account, []) if now - t < self.window_s]
        if len(recent) >= self.limit:
            self._seen[account] = recent
            return int(self.window_s - (now - recent[0])) + 1
        self._seen[account] = [*recent, now]
        return 0


# --- reading the content defensively -------------------------------------------------------------------


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _onvizit(content: Any) -> dict[str, Any]:
    return _dict(_dict(content).get("_onvizit"))


def icd_block(content: Any) -> dict[str, Any] | None:
    """The ICD suggestion block, or None when the row has none."""
    block = _onvizit(content).get("icd_suggestions")
    return block if isinstance(block, dict) and block else None


def icd_present(content: Any) -> bool:
    block = icd_block(content)
    if block is not None and isinstance(block.get("items"), list) and block["items"]:
        return True
    # The general form's popup rows, or a department form's diagnosis list (its ``entries``).
    found = _dict(content)
    rows = _dict(found.get("diagnosisPopup_TaniEkle")).get("rows")
    listed = [_dict(v).get("entries") for v in found.values() if isinstance(v, dict) and "entries" in v]
    return (isinstance(rows, list) and bool(rows)) or any(isinstance(e, list) and e for e in listed)


def red_rule_ids(content: Any) -> list[str]:
    """Ids of the signed rules that set red, in the order they fired, without repeats."""
    sources = _dict(_onvizit(content).get("red")).get("sources")
    found: list[str] = []
    for source in sources if isinstance(sources, list) else []:
        rule = _dict(source).get("rule_id")
        if isinstance(rule, str) and rule and rule not in found:
            found.append(rule)
    return found


def structure(content: Any, field_map: FieldMap | None = None) -> dict[str, Any] | None:
    """Which parts of the content document are there: the general form's (:data:`CONTENT_PARTS`), or
    those of the map the content names when it is known (a department's form). Not a full schema
    check: names of missing parts only, never a value."""
    if not isinstance(content, dict):
        return None
    parts = (
        CONTENT_PARTS
        if field_map is None
        else (
            "schema",
            "form_map_version",
            *(p.id for p in field_map.parts),
            field_map.diagnosis.part,
            "_onvizit",
        )
    )
    missing = [p for p in parts if p not in content]
    block = content.get("_onvizit")
    if isinstance(block, dict):
        missing += [f"_onvizit.{b}" for b in ONVIZIT_BLOCKS if b not in block]
    unknown = sorted(str(k)[:64] for k in content if k not in parts)
    return {"complete": not missing and not unknown, "missing": missing, "unknown": unknown[:10]}


# --- identity ------------------------------------------------------------------------------------------


def mask_tc(tc: str) -> str:
    return "*" * max(0, len(tc) - 2) + tc[-2:] if len(tc) >= 2 else "*" * len(tc)


def _patient(row: PrevisitRecord) -> dict[str, Any]:
    return _dict(_dict(row.identifiers).get("patient"))


def initials(row: PrevisitRecord) -> str:
    patient = _patient(row)
    parts = [patient.get("first_name"), patient.get("last_name")]
    letters = [p.strip()[0].upper() + "." for p in parts if isinstance(p, str) and p.strip()]
    return " ".join(letters)


def _erased(row: PrevisitRecord) -> bool:
    return row.tc == store.ERASED_TC


def _finished_early(row: PrevisitRecord) -> dict[str, Any] | None:
    block = _dict(_dict(row.content_json).get("_onvizit")).get("finished_early")
    if not isinstance(block, dict):
        return None
    unasked = [u for u in block.get("unasked") or [] if isinstance(u, dict)]
    return {
        "line_tr": block.get("line_tr"),
        "unasked": len(unasked),
        "labels_tr": [str(u.get("label_tr") or u.get("item_id")) for u in unasked],
        "story_unapproved": row.patient_story_approved_at is None,
    }


def _summary(row: PrevisitRecord) -> dict[str, Any]:
    erased = _erased(row)
    return {
        "id": str(row.id),
        "visit_date": row.visit_date.isoformat(),
        "department": row.department,
        "department_code": row.department_code,
        "status": row.status,
        "red": bool(row.red),
        "clinicalSeverity": "red" if row.red else (row.clinical_severity or "non_red"),
        "revision": row.revision,
        "updated_at": iso(row.updated_at),
        "story_approved": row.patient_story_approved_at is not None,
        # C-MED rule 8030730655 («Bitir»): the «Erken bitirildi» mark of the queue row (absent otherwise).
        **({"finished_early": early} if (early := _finished_early(row)) is not None else {}),
        "icd_present": icd_present(row.content_json),
        "tc_masked": "" if erased else mask_tc(row.tc),
        "initials": "" if erased else initials(row),
        "erased": erased,
        "test": bool(row.is_test),
    }


# --- queries -------------------------------------------------------------------------------------------


async def _audit(db: AsyncSession, who: Principal, action: str, target_id: str, **details: Any) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="previsit",
        target_id=target_id,
        details={"roles": sorted(who.roles), **details},
    )


def _day(raw: str | None) -> date | None:
    if raw is None or raw == "":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise bad_filter() from None


async def list_rows(
    db: AsyncSession,
    who: Principal,
    *,
    day: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    department: str | None = None,
    red: bool | None = None,
    status: str | None = None,
    limit: int = PAGE_DEFAULT,
    offset: int = 0,
    test: bool = False,
) -> dict[str, Any]:
    """The rows matching the filters. Acceptance test patients' rows (``is_test``, owner decision 99) are
    never mixed with real ones: listed and counted only with ``test``."""
    first, last = _day(date_from), _day(date_to)
    one_day = _day(day)
    if one_day is not None:
        if (first and first != one_day) or (last and last != one_day):
            raise bad_filter()
        first = last = one_day
    if status not in (None, "", *STATUSES) or (first and last and first > last):
        raise bad_filter()
    if not 1 <= limit <= PAGE_MAX or not 0 <= offset <= 1_000_000:
        raise bad_filter()
    where = [PrevisitRecord.is_test.is_(test)]
    if first:
        where.append(PrevisitRecord.visit_date >= first)
    if last:
        where.append(PrevisitRecord.visit_date <= last)
    if department:
        where.append(PrevisitRecord.department_code == department[:64])
    if red is not None:
        where.append(PrevisitRecord.red.is_(red))
    if status:
        where.append(PrevisitRecord.status == status)
    total = (await db.execute(select(func.count()).select_from(PrevisitRecord).where(*where))).scalar_one()
    rows = (
        await db.execute(
            select(PrevisitRecord)
            .where(*where)
            .order_by(PrevisitRecord.visit_date.desc(), PrevisitRecord.updated_at.desc(), PrevisitRecord.id)
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    items = [_summary(r) for r in rows]
    known = await db.execute(
        select(PrevisitRecord.department_code, func.min(PrevisitRecord.department))
        .where(PrevisitRecord.department_code.is_not(None), PrevisitRecord.is_test.is_(test))
        .group_by(PrevisitRecord.department_code)
        .order_by(PrevisitRecord.department_code)
    )
    filters = {
        "from": first.isoformat() if first else None,
        "to": last.isoformat() if last else None,
        "department": department[:64] if department else None,
        "red": red,
        "status": status or None,
        "test": test,
    }
    await _audit(db, who, "previsit.listed", "list", filters=filters, offset=offset, shown=len(items))
    return {
        "items": items,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "departments": [{"code": code, "name": name} for code, name in known.all()],
        "statuses": list(STATUSES),
    }


async def _row(db: AsyncSession, record_id: str) -> PrevisitRecord:
    try:
        key = uuid.UUID(str(record_id))
    except ValueError:
        raise not_found() from None
    row = (await db.execute(select(PrevisitRecord).where(PrevisitRecord.id == key))).scalar_one_or_none()
    if row is None:
        raise not_found()
    return row


def _model_note(content: Any) -> dict[str, Any] | None:
    found = _onvizit(content).get("model_note")
    if not isinstance(found, Mapping) or found.get("origin") != "model":
        return None
    return {k: str(found.get(k) or "") for k in ("label_tr", "complaint", "oyku")}


def _map_of(content: Any, field_map: Callable[[str], FieldMap | None]) -> FieldMap | None:
    try:
        return field_map(str(_dict(content).get("form_map_version") or ""))
    except (KeyError, FieldMapError, OSError):
        return None


def _check(name: str, problems: list[str]) -> dict[str, Any]:
    return {"check": name, "ok": not problems, "problems": problems}


def checks(
    row: PrevisitRecord, chain: str | None, field_map: Callable[[str], FieldMap | None]
) -> list[dict[str, Any]]:
    """What the write path checks, run again on what is stored now. Codes and field paths only, never a
    value. An empty, in-progress or erased row has the ``history`` check only."""
    out = [_check("history", [chain] if chain else [])]
    content = row.content_json
    if _erased(row) or not isinstance(content, dict) or not content:
        return out
    try:
        found_map = field_map(str(content.get("form_map_version") or ""))
    except (KeyError, FieldMapError, OSError):
        found_map = None
    if found_map is None:
        out.append(_check("form_json", ["form_map_unknown"]))
    else:
        found = previsit.problems(content, found_map, visit_date=row.visit_date, red_column=bool(row.red))
        out.append(_check("form_json", sorted({f"{p.code}:{p.path}" for p in found})))
    page = previsit_output.page_content_sha256(row.html or "")
    out.append(_check("page", [] if page == sha256_hex(canonical_json(content)) else ["page_not_of_content"]))
    extras = _onvizit(content)
    red = _dict(extras.get("red"))
    out.append(_check("red", [] if red.get("value") is bool(row.red) else ["red_column_differs"]))
    approval = _dict(extras.get("approval"))
    approved = approval.get("story_approved") is True
    story: list[str] = []
    if approved != (row.patient_story_approved_at is not None):
        story.append("approval_differs")
    if approved and approval.get("approved_at") != (
        row.patient_story_approved_at.isoformat() if row.patient_story_approved_at else None
    ):
        story.append("approved_at_differs")
    if not row.patient_story:
        story.append("no_story")
    out.append(_check("story", story))
    block = extras.get("icd_suggestions")
    if isinstance(block, Mapping):
        out.append(_check("icd", [p.code for p in previsit.icd_problems(block)]))
    return out


async def open_row(
    db: AsyncSession,
    who: Principal,
    record_id: str,
    field_map: Callable[[str], FieldMap | None] = lambda _version: None,
) -> dict[str, Any]:
    """The head of one row (its latest revision), the list of its revisions without their content, and
    the checks. ``field_map`` finds the signed map a content names (None: not loaded)."""
    row = await _row(db, record_id)
    chain = await store.check(db, row.id)
    revisions = (
        await db.execute(
            select(
                PrevisitRevision.revision,
                PrevisitRevision.change_kind,
                PrevisitRevision.changed_parts,
                PrevisitRevision.written_at,
                PrevisitRevision.red,
                PrevisitRevision.content_sha256,
            )
            .where(PrevisitRevision.previsit_id == row.id)
            .order_by(PrevisitRevision.revision.desc())
        )
    ).all()
    await _audit(db, who, "previsit.opened", str(row.id), revision=row.revision)
    red_at = _dict(_onvizit(row.content_json).get("red")).get("at")
    return {
        **_summary(row),
        "appointment_time": row.appointment_time.isoformat(timespec="minutes")
        if row.appointment_time
        else None,
        "created_at": iso(row.created_at),
        "written_at": iso(row.written_at) if row.written_at else None,
        "content_json": row.content_json,
        "html": row.html,
        "patient_story": row.patient_story,
        "patient_story_approved_at": (
            iso(row.patient_story_approved_at) if row.patient_story_approved_at else None
        ),
        "red_detail": {
            "value": bool(row.red),
            "at": iso(row.red_at) if row.red_at else (red_at if isinstance(red_at, str) else None),
            "rule_ids": red_rule_ids(row.content_json),
        },
        "icd": icd_block(row.content_json),
        # Owner decision 207: the model's note added after the patient approved the template texts,
        # marked as model-written (None when there is none).
        "model_note": _model_note(row.content_json),
        "structure": structure(row.content_json, _map_of(row.content_json, field_map)),
        "checks": checks(row, chain, field_map),
        "revisions": [
            {
                "revision": r.revision,
                "change_kind": r.change_kind,
                "changed_parts": list(r.changed_parts or []),
                "written_at": iso(r.written_at),
                "red": bool(r.red),
                "content_sha256": r.content_sha256,
                # Owner rule (24 Dec 2026): only the newest revision is the pre-visit; an earlier one
                # (a redo superseded it) is kept for audit and never shown as current.
                "superseded": r.revision != row.revision,
            }
            for r in revisions
        ],
    }


async def open_revision(db: AsyncSession, who: Principal, record_id: str, revision: int) -> dict[str, Any]:
    """One stored revision whole: what the row held after that write."""
    row = await _row(db, record_id)
    found = await store.read_revision(db, row.id, revision)
    if found is None:
        raise not_found()
    await _audit(db, who, "previsit.revision_opened", str(row.id), revision=revision)
    return {
        "id": str(row.id),
        "revision": found.revision,
        "change_kind": found.change_kind,
        "changed_parts": list(found.changed_parts),
        "written_at": iso(found.written_at),
        "red": bool(found.red),
        "content_sha256": found.content_sha256,
        "content_json": found.content_json,
        "html": found.html,
        "patient_story": found.patient_story,
    }


async def reveal(db: AsyncSession, who: Principal, record_id: str) -> dict[str, Any]:
    """The full TC number and name of one row."""
    row = await _row(db, record_id)
    if _erased(row):
        raise SafeError("record_erased", "Bu kaydın kimlik bilgisi silinmiş.", status_code=410)
    await _audit(db, who, "previsit.identity_revealed", str(row.id))
    patient = _patient(row)

    def text(key: str) -> str:
        value = patient.get(key)
        return value if isinstance(value, str) else ""

    return {"id": str(row.id), "tc": row.tc, "first_name": text("first_name"), "last_name": text("last_name")}


async def reopen(db: AsyncSession, who: Principal, record_id: str, reason: str) -> dict[str, Any]:
    """Let the patient do this completed pre-visit again, once: the booth then offers to start over and the
    next session writes a ``restart`` revision. The admin audit row names who, with which roles, and the
    reason code. 409 ``not_reopenable`` for a row with no completed pre-visit or one already reopened."""
    if reason not in store.REOPEN_REASONS:
        raise SafeError("invalid_field", "Geçersiz alan: reason.", status_code=422, ids={"field": "reason"})
    row = await _row(db, record_id)
    if _erased(row):
        raise SafeError("record_erased", "Bu kaydın kimlik bilgisi silinmiş.", status_code=410)
    done = await store.reopen(
        db, row.id, actor_sub=who.sub, actor_realm=who.realm, roles=sorted(who.roles), reason=reason
    )
    if not done:
        raise SafeError(
            "not_reopenable", "Bu kayıtta yeniden açılacak tamamlanmış bir ön görüşme yok.", status_code=409
        )
    return {"id": str(row.id), "reopened": True, "reason": reason}
