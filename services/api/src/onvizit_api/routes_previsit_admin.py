"""``/admin/v1/previsit``: the admin panel's check of what the booth wrote to the database (owner
decision 82; docs/contracts/onprem-v1.md section 10.7).

Read only. A signed-in platform operator or auditor lists the pre-visit rows of one visit day and opens
one row: the form JSON, the page, the patient story, red, the ICD suggestions and the revisions, with
the checks the write path itself runs (the history chain, the form JSON against its signed map, the
page's content hash, red and the approval against the columns). Nothing here changes a row: the owner
moves the rows to the doctor's side himself, with SQL.

The TC number, the appointment id and the identifiers document are never in an answer; the page shows
who the patient is, as it does in the database. Every opened row and every listed day is a
``data_access`` audit row (ids and counts only). Answers are not cached. Mounted only in the on-prem
profile, with the other admin routes.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from onvizit_obs import SafeError
from onvizit_protocols import previsit
from onvizit_protocols.form_map import FieldMapError

from onvizit_api import audit, previsit_output, previsit_store
from onvizit_api.canonical import canonical_json, iso, sha256_hex
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.previsit_store import PrevisitNotFound

router = APIRouter(prefix="/admin/v1/previsit", tags=["admin"])

#: Who may read the rows: the pod's operator and the auditor (the rows hold health data).
READERS = ("platform_operator", "auditor")
MAX_ROWS = 500
_EXTRAS = "_onvizit"


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _when(value: datetime | None) -> str | None:
    return iso(value) if value is not None else None


def _extras(content: Mapping[str, Any] | None) -> Mapping[str, Any]:
    found = (content or {}).get(_EXTRAS)
    return found if isinstance(found, Mapping) else {}


def _icd_status(content: Mapping[str, Any] | None) -> str | None:
    """``ok``, ``unavailable`` or ``disabled`` as written; None when the row holds no block (ICD off)."""
    block = _extras(content).get("icd_suggestions")
    return str(block.get("status")) if isinstance(block, Mapping) and block.get("status") else None


def _summary(row: previsit_store.PrevisitRow) -> dict[str, Any]:
    """One row as the day list shows it: no identity, no appointment id, no text."""
    return {
        "previsit_id": str(row.id),
        "visit_date": row.visit_date.isoformat(),
        "appointment_time": row.appointment_time.isoformat(timespec="minutes")
        if row.appointment_time
        else None,
        "department_code": row.department_code,
        "department": row.department,
        "status": "erased" if row.erased else row.status,
        "revision": row.revision,
        "red": row.red,
        "red_at": _when(row.red_at),
        "written_at": _when(row.written_at),
        "story_approved": row.patient_story_approved_at is not None,
        "icd_status": _icd_status(row.content_json),
        "form_map_version": (row.content_json or {}).get("form_map_version"),
        "has_previous_context": bool(row.previous_context),
    }


def _check(name: str, problems: list[str]) -> dict[str, Any]:
    return {"check": name, "ok": not problems, "problems": problems}


def _checks(request: Request, row: previsit_store.PrevisitRow, chain: str | None) -> list[dict[str, Any]]:
    """What the write path checks, run again on what is stored now. Codes and field paths only."""
    out = [_check("history", [chain] if chain else [])]
    content = row.content_json
    if row.erased or not content:
        return out
    flow = services(request).previsit
    version = str(content.get("form_map_version") or "")
    try:
        field_map = flow.maps().by_version(version) if flow is not None else None
    except (KeyError, FieldMapError, OSError):
        field_map = None
    if field_map is None:
        out.append(_check("form_json", ["form_map_unknown"]))
    else:
        found = previsit.problems(content, field_map, visit_date=row.visit_date, red_column=row.red)
        out.append(_check("form_json", sorted({f"{p.code}:{p.path}" for p in found})))
    page = previsit_output.page_content_sha256(row.html or "")
    digest = sha256_hex(canonical_json(content))
    out.append(_check("page", [] if page == digest else ["page_not_of_content"]))
    extras = _extras(content)
    red = extras.get("red") if isinstance(extras.get("red"), Mapping) else {}
    out.append(_check("red", [] if red.get("value") is row.red else ["red_column_differs"]))
    approval = extras.get("approval") if isinstance(extras.get("approval"), Mapping) else {}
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
    if block is not None:
        out.append(_check("icd", [p.code for p in previsit.icd_problems(block)]))
    return out


async def _read(db: Any, previsit_id: uuid.UUID) -> previsit_store.PrevisitRow:
    try:
        return await previsit_store.read(db, previsit_id)
    except PrevisitNotFound:
        raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404) from None


@router.get("")
async def list_rows(
    request: Request,
    response: Response,
    day: date | None = None,
    status: Literal["empty", "in_progress", "filled"] | None = None,
    red: bool | None = None,
    department_code: str | None = Query(default=None, max_length=64, pattern=r"^[a-z0-9_]+$"),
    limit: int = Query(default=200, ge=1, le=MAX_ROWS),
) -> dict[str, Any]:
    """The rows of one visit day (today on the pod's clock when ``day`` is left out)."""
    who = await admin_principal(request, *READERS)
    on = day or datetime.now(previsit_store.TZ).date()
    async with tx(request) as db:
        rows = await previsit_store.list_day(
            db, on, status=status, red=red, department_code=department_code, limit=limit + 1
        )
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="previsit.listed",
            target_type="previsit_day",
            target_id=on.isoformat(),
            details={"rows": min(len(rows), limit)},
        )
    _no_store(response)
    return {
        "day": on.isoformat(),
        "rows": [_summary(r) for r in rows[:limit]],
        "truncated": len(rows) > limit,
    }


@router.get("/{previsit_id}")
async def read_row(previsit_id: uuid.UUID, request: Request, response: Response) -> dict[str, Any]:
    """One row as it is stored now, its revisions and the checks."""
    who = await admin_principal(request, *READERS)
    async with tx(request) as db:
        row = await _read(db, previsit_id)
        chain = await previsit_store.check(db, previsit_id)
        revisions = await previsit_store.history(db, previsit_id)
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="previsit.viewed",
            target_type="previsit",
            target_id=str(previsit_id),
            details={"revision": row.revision},
        )
    _no_store(response)
    content = row.content_json
    return {
        **_summary(row),
        "written_on": row.written_on.isoformat() if row.written_on else None,
        "patient_story_approved_at": _when(row.patient_story_approved_at),
        "content_json": content,
        "html": row.html,
        "patient_story": row.patient_story,
        "icd_suggestions": _extras(content).get("icd_suggestions"),
        "checks": _checks(request, row, chain),
        "revisions": [
            {
                "revision": r.revision,
                "change_kind": r.change_kind,
                "changed_parts": list(r.changed_parts),
                "written_at": _when(r.written_at),
                "red": r.red,
                "content_sha256": sha256_hex(canonical_json(r.content_json)),
            }
            for r in revisions
        ],
    }


@router.get("/{previsit_id}/revisions/{revision}")
async def read_revision(
    previsit_id: uuid.UUID, revision: int, request: Request, response: Response
) -> dict[str, Any]:
    """One stored revision whole: what the row held after that write."""
    who = await admin_principal(request, *READERS)
    async with tx(request) as db:
        await _read(db, previsit_id)
        found = await previsit_store.read_revision(db, previsit_id, revision)
        if found is None:
            raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="previsit.viewed",
            target_type="previsit",
            target_id=str(previsit_id),
            details={"revision": revision},
        )
    _no_store(response)
    return {
        "previsit_id": str(previsit_id),
        "revision": found.revision,
        "change_kind": found.change_kind,
        "changed_parts": list(found.changed_parts),
        "written_at": _when(found.written_at),
        "red": found.red,
        "content_json": found.content_json,
        "html": found.html,
        "patient_story": found.patient_story,
    }
