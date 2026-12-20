"""Prompt versions made in the admin panel (``prompt_version``): the model lanes' prompts and the video
provider's prompts, as drafts that are activated or rolled back.

The prompt a release ships (``baseline``, listed by the speech and model service) is version N of its
file; a draft made in the panel gets the next free number. At most one version is active; with none
active the baseline is used, so a rollback to the baseline retires the active version. The lanes read
the active versions from ``GET /internal/prompts/active``. Prompts are not signed clinical text, but
every change is an audit row (prompt, version, the text's hash; never the text).
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.ids import uuid7
from onvizit_api.models import PromptVersion

WRITERS = ("platform_operator",)
MAX_BODY = 32_000
PROMPT_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
LOCK = "prompt_version"


def not_found() -> SafeError:
    return SafeError("unknown_prompt", "Böyle bir istem ya da sürüm yok.", status_code=404)


def parse_baselines(body: Any) -> dict[str, dict[str, Any]]:
    """The speech and model service's list (``GET /internal/prompts``) by prompt id; shape-checked."""
    out: dict[str, dict[str, Any]] = {}
    for item in body.get("prompts", []) if isinstance(body, dict) else []:
        if (
            isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and PROMPT_ID.match(item["id"])
            and item.get("kind") in ("lane", "video")
            and type(item.get("version")) is int
            and isinstance(item.get("text"), str)
        ):
            out[item["id"]] = {"kind": item["kind"], "version": item["version"], "text": item["text"]}
    return out


def _view(row: PromptVersion, *, text: bool) -> dict[str, Any]:
    out = {
        "version": row.version,
        "status": row.status,
        "note": row.note,
        "sha256": row.body_sha256,
        "created_at": iso(row.created_at),
        "created_by": row.created_by,
        "activated_at": iso(row.activated_at) if row.activated_at else None,
    }
    return out | {"text": row.body} if text else out


async def overview(db: AsyncSession, baselines: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    active = {
        r.prompt_id: r.version
        for r in (await db.execute(select(PromptVersion).where(PromptVersion.status == "active"))).scalars()
    }
    drafts = dict(
        (
            await db.execute(
                select(PromptVersion.prompt_id, func.count())
                .where(PromptVersion.status == "draft")
                .group_by(PromptVersion.prompt_id)
            )
        ).all()
    )
    return [
        {
            "id": pid,
            "kind": base["kind"],
            "baseline_version": base["version"],
            "active_version": active.get(pid, base["version"]),
            "drafts": drafts.get(pid, 0),
        }
        for pid, base in sorted(baselines.items(), key=lambda kv: (kv[1]["kind"], kv[0]))
    ]


async def detail(db: AsyncSession, baselines: dict[str, dict[str, Any]], prompt_id: str) -> dict[str, Any]:
    base = baselines.get(prompt_id)
    if base is None:
        raise not_found()
    rows = (
        await db.execute(
            select(PromptVersion)
            .where(PromptVersion.prompt_id == prompt_id)
            .order_by(PromptVersion.version.desc())
        )
    ).scalars()
    versions = [_view(r, text=True) for r in rows]
    active = next((v["version"] for v in versions if v["status"] == "active"), base["version"])
    return {
        "id": prompt_id,
        "kind": base["kind"],
        "baseline": {"version": base["version"], "text": base["text"]},
        "active_version": active,
        "versions": versions,
    }


async def _audit(
    db: AsyncSession, actor: Principal, action: str, prompt_id: str, details: dict[str, Any]
) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type="prompt",
        target_id=prompt_id,
        details=details | {"assertion": actor.assertion()},
    )


async def save_draft(
    db: AsyncSession,
    baselines: dict[str, dict[str, Any]],
    prompt_id: str,
    text: str,
    note: str,
    actor: Principal,
) -> dict[str, Any]:
    base = baselines.get(prompt_id)
    if base is None:
        raise not_found()
    text = text.strip()
    if not text or len(text) > MAX_BODY or "\x00" in text:
        raise SafeError("prompt_invalid", "İstem boş, çok uzun ya da geçersiz.", status_code=422)
    await lock_chain(db, LOCK)
    last = (
        await db.execute(select(func.max(PromptVersion.version)).where(PromptVersion.prompt_id == prompt_id))
    ).scalar_one_or_none()
    sha = hashlib.sha256(text.encode()).hexdigest()
    row = PromptVersion(
        id=uuid7(),
        prompt_id=prompt_id,
        version=max(base["version"], last or 0) + 1,
        body=text,
        body_sha256=sha,
        note=note.strip()[:200],
        status="draft",
        created_at=utcnow(),
        created_by=actor.sub,
    )
    db.add(row)
    await db.flush()
    await _audit(db, actor, "prompt.draft", prompt_id, {"version": row.version, "sha256": sha})
    return _view(row, text=True)


async def discard_draft(db: AsyncSession, prompt_id: str, version: int, actor: Principal) -> None:
    gone = await db.execute(
        delete(PromptVersion)
        .where(
            PromptVersion.prompt_id == prompt_id,
            PromptVersion.version == version,
            PromptVersion.status == "draft",
        )
        .returning(PromptVersion.version)
    )
    if gone.scalar_one_or_none() is None:
        raise not_found()
    await _audit(db, actor, "prompt.discard", prompt_id, {"version": version})


async def activate(
    db: AsyncSession, baselines: dict[str, dict[str, Any]], prompt_id: str, version: int, actor: Principal
) -> dict[str, Any]:
    """Make ``version`` the one in use: a draft (activate) or an earlier version or the baseline
    (rollback). The version in use before is retired."""
    base = baselines.get(prompt_id)
    if base is None:
        raise not_found()
    await lock_chain(db, LOCK)
    now = utcnow()
    current = (
        await db.execute(
            select(PromptVersion).where(
                PromptVersion.prompt_id == prompt_id, PromptVersion.status == "active"
            )
        )
    ).scalar_one_or_none()
    before = current.version if current else base["version"]
    if version == before:
        return {"id": prompt_id, "active_version": before}
    target = None
    if version != base["version"]:
        target = (
            await db.execute(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == prompt_id, PromptVersion.version == version
                )
            )
        ).scalar_one_or_none()
        if target is None:
            raise not_found()
    await db.execute(
        update(PromptVersion)
        .where(PromptVersion.prompt_id == prompt_id, PromptVersion.status == "active")
        .values(status="retired")
    )
    await db.flush()
    if target is not None:
        target.status, target.activated_at, target.activated_by = "active", now, actor.sub
    action = "prompt.activate" if version > before else "prompt.rollback"
    sha = target.body_sha256 if target else hashlib.sha256(base["text"].encode()).hexdigest()
    await _audit(db, actor, action, prompt_id, {"from": before, "to": version, "sha256": sha})
    await db.flush()
    return {"id": prompt_id, "active_version": version}


async def active(db: AsyncSession) -> dict[str, dict[str, Any]]:
    """What the lanes use instead of their baseline: prompt id -> version and text."""
    rows = (await db.execute(select(PromptVersion).where(PromptVersion.status == "active"))).scalars()
    return {r.prompt_id: {"version": r.version, "text": r.body} for r in rows}
