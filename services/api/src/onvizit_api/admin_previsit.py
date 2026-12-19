"""Read-only view of the pre-visit rows for the admin panel (on-prem profile): what the booth wrote to
``previsit_record`` and ``previsit_revision`` (migration 0008), so an operator can check it without SQL.

Nothing here writes to those tables, and nothing here exports: the owner's service reads the rows with
SQL. The list shows no identity beyond the last two digits of the TC number and the initials; the full
TC and name are given for one row at a time, on request, a limited number of times. Every list, open and
reveal is one admin audit row (who, with which roles, which row, which action) and never any content.
Nothing from a row is logged or counted in a metric.

The content is read defensively: a row written by an older or newer booth may lack a block (the ICD
suggestions arrive with a later change), and a missing block is shown as missing, not as an error.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api import previsit_store as store
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.models import PrevisitRecord, PrevisitRevision

#: Who may see the rows.
VIEWERS = ("platform_operator", "records_viewer")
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
    rows = _dict(_dict(content).get("diagnosisPopup_TaniEkle")).get("rows")
    return isinstance(rows, list) and bool(rows)


def red_rule_ids(content: Any) -> list[str]:
    """Ids of the signed rules that set red, in the order they fired, without repeats."""
    sources = _dict(_onvizit(content).get("red")).get("sources")
    found: list[str] = []
    for source in sources if isinstance(sources, list) else []:
        rule = _dict(source).get("rule_id")
        if isinstance(rule, str) and rule and rule not in found:
            found.append(rule)
    return found


def structure(content: Any) -> dict[str, Any] | None:
    """Which parts of the content document are there. Not a full schema check: names of missing parts
    only, never a value."""
    if not isinstance(content, dict):
        return None
    missing = [p for p in CONTENT_PARTS if p not in content]
    block = content.get("_onvizit")
    if isinstance(block, dict):
        missing += [f"_onvizit.{b}" for b in ONVIZIT_BLOCKS if b not in block]
    unknown = sorted(str(k)[:64] for k in content if k not in CONTENT_PARTS)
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


def _summary(row: PrevisitRecord) -> dict[str, Any]:
    erased = _erased(row)
    return {
        "id": str(row.id),
        "visit_date": row.visit_date.isoformat(),
        "department": row.department,
        "department_code": row.department_code,
        "status": row.status,
        "red": bool(row.red),
        "revision": row.revision,
        "updated_at": iso(row.updated_at),
        "story_approved": row.patient_story_approved_at is not None,
        "icd_present": icd_present(row.content_json),
        "tc_masked": "" if erased else mask_tc(row.tc),
        "initials": "" if erased else initials(row),
        "erased": erased,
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
    date_from: str | None = None,
    date_to: str | None = None,
    department: str | None = None,
    red: bool | None = None,
    status: str | None = None,
    limit: int = PAGE_DEFAULT,
    offset: int = 0,
) -> dict[str, Any]:
    first, last = _day(date_from), _day(date_to)
    if status not in (None, "", *STATUSES) or (first and last and first > last):
        raise bad_filter()
    if not 1 <= limit <= PAGE_MAX or not 0 <= offset <= 1_000_000:
        raise bad_filter()
    where = []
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
        .where(PrevisitRecord.department_code.is_not(None))
        .group_by(PrevisitRecord.department_code)
        .order_by(PrevisitRecord.department_code)
    )
    filters = {
        "from": first.isoformat() if first else None,
        "to": last.isoformat() if last else None,
        "department": department[:64] if department else None,
        "red": red,
        "status": status or None,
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


async def open_row(db: AsyncSession, who: Principal, record_id: str) -> dict[str, Any]:
    """The head of one row (its latest revision) and the list of its revisions, without their content."""
    row = await _row(db, record_id)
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
        "structure": structure(row.content_json),
        "revisions": [
            {
                "revision": r.revision,
                "change_kind": r.change_kind,
                "changed_parts": list(r.changed_parts or []),
                "written_at": iso(r.written_at),
                "red": bool(r.red),
                "content_sha256": r.content_sha256,
            }
            for r in revisions
        ],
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
