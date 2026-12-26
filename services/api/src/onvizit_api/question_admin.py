"""Question management in the admin panel: every department's question tree, structure revisions signed by a
clinician, and the alerts that track them.

* :func:`tree_view`: the questions of one department as the patient meets them (sections, modules, the
  follow-up rules that open them, the red flags, the RED rules, the non-red rules and the RED scripts), each
  line with its signed and active wording, their hashes, its sign-off and its clip status;
* structure revisions (``onvizit_protocols.revision``): a draft switches questions and follow-ups off or
  changes a follow-up's condition. It reaches a patient only once a clinician signs it in the panel, after
  the protocol checks pass, on exactly the change set they were shown (``approved_sha256``). The sign-off
  rows are write-once; a rollback goes back to the previous signed revision in one action;
* :func:`alerts_view`: drafts waiting for sign-off, signed changes since the last clip kit, outdated clips,
  questions switched off, protocol-check failures and departments the appointment service sends that
  have no route.

Red flags, RED rules and RED scripts can never be switched off here; a follow-up that opens a red-flag
question can neither be switched off nor changed. Every action writes an audit row (ids, roles and
hashes, never wording). Nothing here reads or writes patient data.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols.i18n import LocalClip
from onvizit_protocols.mascot_states import video_eligible
from onvizit_protocols.overlay import parse_key, text_sha256
from onvizit_protocols.revision import (
    StructureChanges,
    lock_reason,
    revised_pack,
    revision_problems,
    revision_sha256,
    trigger_lock_reason,
    trigger_opens,
)
from onvizit_protocols.signoff import read_signoff_record, wording_status
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, department_routes
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.catalogue import (
    APPROVE_ROLES,
    EDIT_ROLES,
    Catalogue,
    Media,
    _drafts,
    _keys_of,
    _plain_predicate,
    _predicate_items,
    _signoffs,
    acting_role,
    conflict,
    latest_signoffs,
    latest_structures,
    line_source,
    load_media,
)
from onvizit_api.chain import lock_chain
from onvizit_api.ids import uuid7
from onvizit_api.models import ClipKit, QuestionOverlayDraft, StructureDraft, StructureSignoff

LOCK = "question_structure"
CLIP_STATES = ("current", "outdated", "missing")
MAX_LIST = 200


def invalid(code: str, message: str, **ids: str) -> SafeError:
    return SafeError(code, message, status_code=422, ids=ids or None)


# --- clip status ----------------------------------------------------------------------------------------


def clip_status(
    media: Media, active: LocalClip, signed: LocalClip, source: Any, *, changed: bool
) -> dict[str, Any]:
    """Whether the line's clip in Viva's voice matches the wording in use.

    ``current`` ("Klip güncel"): a clip of exactly this wording in Viva's cloud voice exists and, for a
    changed line that had a lip-sync video, its video too. ``outdated`` ("Klip güncel değil"): the wording
    was changed in the panel and nothing of Viva matches it yet; the booth says it live through the
    hospital's speech service, never with the old clip. ``missing``: a signed line with no clip yet (the
    missing-media banner)."""
    voice = media.voice_of(active, signed)
    video = media.video_of(active, source)
    # ``changed``: the wording in use comes from a sign-off in the panel (not the signed pack or a signed
    # overlay file such as the RB-22 open prompts, whose clips the offline build makes).
    vivas = voice["state"] == "ready" and voice.get("speaker") == "viva"
    needs_video = changed and video_eligible(source) and media.has_video(signed.sha256)
    if changed:
        state = "current" if vivas and (not needs_video or video["state"] == "lip_sync") else "outdated"
    else:
        state = "current" if voice["state"] == "ready" else "missing"
    return {
        "state": state,
        "voice": voice["state"],
        "speaker": voice.get("speaker"),
        "video": video["state"],
        "needs_video": needs_video,
        # The booth plays no clip for it: the line is spoken live (owner decisions 103, 104: by Vela).
        "live_tts": voice["state"] != "ready",
        "clip_sha256": active.sha256,
    }


# --- signed status --------------------------------------------------------------------------------------


@cache
def _signoff_record(packs_dir: str) -> Any:
    return read_signoff_record(Path(packs_dir) / "SIGNOFF.md")


def signed_status(cat: Catalogue, packs_dir: str, department: str) -> str:
    """``signed`` | ``pending`` | ``unsigned``: the department's signed pack in SIGNOFF.md."""
    digest = cat.registry.signed_pack_hash(department)
    return wording_status({department: digest}, _signoff_record(packs_dir))[department]


# --- structure revisions in the database ----------------------------------------------------------------


def _changes(raw: Mapping[str, Any] | None) -> StructureChanges:
    return StructureChanges.model_validate(dict(raw or {}))


async def _structure_rows(db: AsyncSession, department: str) -> list[StructureSignoff]:
    row = StructureSignoff
    query = select(row).where(row.department == department).order_by(row.id)
    return list((await db.execute(query)).scalars())


def structure_stack(rows: Iterable[StructureSignoff]) -> list[StructureSignoff]:
    """The signed revisions in force, oldest first: a sign adds one, a rollback takes the last one away."""
    stack: list[StructureSignoff] = []
    for row in rows:
        if row.action == "sign":
            stack.append(row)
        elif stack:
            stack.pop()
    return stack


async def _structure_draft(db: AsyncSession, department: str) -> StructureDraft | None:
    query = select(StructureDraft).where(StructureDraft.department == department)
    return (await db.execute(query)).scalar_one_or_none()


def _signoff_view(row: StructureSignoff | None) -> dict[str, Any] | None:
    if row is None:
        return None
    changes = _changes(row.changes)
    return {
        "id": row.id,
        "action": row.action,
        "approved_sha256": row.approved_sha256,
        "base_pack_hash": row.base_pack_hash,
        "pack_hash": row.pack_hash,
        "signer_role": row.signer_role,
        "author_role": row.author_role,
        "decided_at": iso(row.decided_at),
        "changes": changes.canonical(),
        "empty": changes.empty,
    }


def diff(pack: Any, before: StructureChanges, after: StructureChanges) -> list[dict[str, Any]]:
    """What signing ``after`` changes against ``before`` (the revision in force), line by line."""
    out: list[dict[str, Any]] = []
    b, a = before.canonical(), after.canonical()

    def label(item_id: str) -> str:
        item = pack.items.get(item_id)
        return item.label_tr if item is not None else item_id

    for item_id in sorted(set(a["deactivate_items"]) - set(b["deactivate_items"])):
        out.append({"change": "item_off", "id": item_id, "label": label(item_id)})
    for item_id in sorted(set(b["deactivate_items"]) - set(a["deactivate_items"])):
        out.append({"change": "item_on", "id": item_id, "label": label(item_id)})
    for trigger_id in sorted(set(a["deactivate_triggers"]) - set(b["deactivate_triggers"])):
        out.append({"change": "followup_off", "id": trigger_id, "label": trigger_id})
    for trigger_id in sorted(set(b["deactivate_triggers"]) - set(a["deactivate_triggers"])):
        out.append({"change": "followup_on", "id": trigger_id, "label": trigger_id})
    signed = {t.id: t for t in pack.triggers}
    for trigger_id in sorted(set(a["trigger_edits"]) | set(b["trigger_edits"])):
        was, now = b["trigger_edits"].get(trigger_id), a["trigger_edits"].get(trigger_id)
        if was == now:
            continue
        original = signed.get(trigger_id)
        base = (
            {
                "when": _plain_predicate(original.when),
                "activate_items": list(original.activate_items),
                "activate_modules": list(original.activate_modules),
            }
            if original is not None
            else {}
        )
        out.append(
            {
                "change": "followup_edit" if now is not None else "followup_edit_undone",
                "id": trigger_id,
                "label": trigger_id,
                "before": {**base, **(was or {})},
                "after": {**base, **(now or {})},
            }
        )
    return out


def _draft_view(cat: Catalogue, department: str, draft: StructureDraft, active: StructureChanges) -> dict:
    changes = _changes(draft.changes)
    signed = cat.registry.signed_pack(department)
    stale = draft.base_pack_hash != signed.hash
    problems = ["signed_pack_changed"] if stale else revision_problems(cat.registry.specs(), signed, changes)
    if not problems and changes.canonical() == active.canonical():
        problems = ["no_change"]
    return {
        "id": str(draft.id),
        "revision_sha256": draft.revision_sha256,
        "base_pack_hash": draft.base_pack_hash,
        "author_role": draft.author_role,
        "updated_at": iso(draft.updated_at),
        "changes": changes.canonical(),
        "diff": diff(signed, active, changes),
        "problems": problems,
        "signable": not problems,
    }


async def structure_view(db: AsyncSession, cat: Catalogue, department: str) -> dict[str, Any]:
    """The revision a department runs on, its draft with the protocol checks and the diff, and history."""
    cat.pack(department)
    rows = await _structure_rows(db, department)
    stack = structure_stack(rows)
    active = stack[-1] if stack else None
    active_changes = _changes(active.changes if active is not None else None)
    draft = await _structure_draft(db, department)
    applied = cat.registry.revision(department)
    return {
        "department": department,
        "signed_pack_hash": cat.registry.signed_pack_hash(department),
        "pack_hash": cat.registry.pack_hash(department),
        "active": _signoff_view(active),
        # A signed revision that no longer applies (its signed pack was re-signed): the signed pack is used.
        "active_applies": active is None or active_changes.empty or applied is not None,
        "draft": _draft_view(cat, department, draft, active_changes) if draft is not None else None,
        "history": [_signoff_view(r) for r in reversed(rows[-20:])],
        "can_rollback": bool(stack),
    }


async def _audit(db: AsyncSession, actor: Principal, action: str, department: str, **details: Any) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type="question_structure",
        target_id=department[:128],
        details={**details, "assertion": actor.assertion()},
    )


def _counts(changes: StructureChanges) -> dict[str, int]:
    c = changes.canonical()
    return {k: len(v) for k, v in c.items()}


async def save_structure_draft(
    db: AsyncSession, cat: Catalogue, actor: Principal, *, department: str, changes: Mapping[str, Any]
) -> StructureDraft:
    """Create or replace the department's draft revision. A question or follow-up that can never be switched
    off (red flags, RED-rule inputs, the core, follow-ups that open red-flag questions) is refused here;
    the other protocol checks are shown on the draft and decide whether it can be signed."""
    role = acting_role(actor, EDIT_ROLES)
    cat.pack(department)
    signed = cat.registry.signed_pack(department)
    try:
        parsed = StructureChanges.model_validate(dict(changes))
    except ValidationError as exc:
        raise invalid("invalid_changes", "Değişiklik biçimi geçersiz.", error=type(exc).__name__) from exc
    for item_id in parsed.deactivate_items:
        reason = lock_reason(signed, item_id)
        if reason is not None:
            raise invalid("locked", "Bu soru panelden kapatılamaz.", reason=reason, id=item_id)
    for trigger_id in {*parsed.deactivate_triggers, *parsed.trigger_edits}:
        reason = trigger_lock_reason(signed, trigger_id)
        if reason is not None:
            raise invalid(
                "locked", "Bu ek soru kuralı panelden değiştirilemez.", reason=reason, id=trigger_id
            )
    await lock_chain(db, LOCK)
    now = utcnow()
    draft = await _structure_draft(db, department)
    if draft is None:
        draft = StructureDraft(id=uuid7(), department=department, created_at=now)
        db.add(draft)
    draft.base_pack_hash = signed.hash
    draft.changes = parsed.canonical()
    draft.revision_sha256 = revision_sha256(department, signed.hash, parsed)
    draft.author_sub, draft.author_role, draft.updated_at = actor.sub, role, now
    await db.flush()
    await _audit(
        db,
        actor,
        "question_admin.structure_draft_saved",
        department,
        role=role,
        revision_sha256=draft.revision_sha256,
        base_pack_hash=signed.hash,
        **_counts(parsed),
    )
    return draft


async def discard_structure_draft(
    db: AsyncSession, cat: Catalogue, actor: Principal, department: str
) -> None:
    role = acting_role(actor, (*EDIT_ROLES, *APPROVE_ROLES))
    cat.pack(department)
    await lock_chain(db, LOCK)
    draft = await _structure_draft(db, department)
    if draft is None:
        raise SafeError("unknown_draft", "Taslak bulunamadı.", status_code=404)
    await db.execute(delete(StructureDraft).where(StructureDraft.id == draft.id))
    await _audit(
        db,
        actor,
        "question_admin.structure_draft_discarded",
        department,
        role=role,
        revision_sha256=draft.revision_sha256,
    )


def _pack_hash(cat: Catalogue, department: str, changes: StructureChanges) -> str:
    signed = cat.registry.signed_pack(department)
    return signed.hash if changes.empty else revised_pack(cat.registry.specs(), signed, changes).hash


async def sign_structure(
    db: AsyncSession,
    cat: Catalogue,
    actor: Principal,
    department: str,
    *,
    revision_sha256_seen: str,
    two_person: bool,
) -> StructureSignoff:
    """Sign the department's draft: the clinician names the hash of the change set they were shown. The
    protocol checks run again here; a draft that fails one is never signed."""
    role = acting_role(actor, APPROVE_ROLES)
    cat.pack(department)
    await lock_chain(db, LOCK)
    draft = await _structure_draft(db, department)
    if draft is None:
        raise SafeError("unknown_draft", "Taslak bulunamadı.", status_code=404)
    if revision_sha256_seen != draft.revision_sha256:
        raise conflict("draft_changed", "Taslak siz okurken değişti. Yeniden okuyup imzalayın.")
    if two_person and actor.sub == draft.author_sub:
        raise SafeError("second_person_required", "Taslağı yazan kişi imzalayamaz.", status_code=403)
    rows = await _structure_rows(db, department)
    stack = structure_stack(rows)
    active = _changes(stack[-1].changes if stack else None)
    view = _draft_view(cat, department, draft, active)
    if view["problems"]:
        raise SafeError(
            "checks_failed",
            "Taslak protokol denetimlerinden geçmedi; imzalanamaz.",
            status_code=422,
            ids={"problems": ",".join(view["problems"])[:500]},
        )
    changes = _changes(draft.changes)
    row = StructureSignoff(
        department=department,
        action="sign",
        base_pack_hash=draft.base_pack_hash,
        changes=changes.canonical(),
        approved_sha256=draft.revision_sha256,
        pack_hash=_pack_hash(cat, department, changes),
        replaced_sha256=stack[-1].approved_sha256 if stack else None,
        author_sub=draft.author_sub,
        author_role=draft.author_role,
        signer_sub=actor.sub,
        signer_role=role,
        decided_at=utcnow(),
    )
    db.add(row)
    await db.execute(delete(StructureDraft).where(StructureDraft.id == draft.id))
    await db.flush()
    await _audit(
        db,
        actor,
        "question_admin.structure_signed",
        department,
        signoff_id=row.id,
        signer_role=role,
        author_role=row.author_role,
        approved_sha256=row.approved_sha256,
        base_pack_hash=row.base_pack_hash,
        pack_hash=row.pack_hash,
        replaced_sha256=row.replaced_sha256,
        **_counts(changes),
    )
    await cat.refresh(db)
    return row


async def rollback_structure(
    db: AsyncSession, cat: Catalogue, actor: Principal, department: str
) -> StructureSignoff:
    """Back to the previous signed revision (none: the signed pack) in one action."""
    role = acting_role(actor, APPROVE_ROLES)
    cat.pack(department)
    await lock_chain(db, LOCK)
    stack = structure_stack(await _structure_rows(db, department))
    if not stack:
        raise conflict("no_revision", "Bu bölüm zaten imzalı paketle çalışıyor.")
    replaced = stack.pop()
    changes = _changes(stack[-1].changes if stack else None)
    base = cat.registry.signed_pack_hash(department)
    row = StructureSignoff(
        department=department,
        action="rollback",
        base_pack_hash=base,
        changes=changes.canonical(),
        approved_sha256=revision_sha256(department, base, changes),
        pack_hash=_pack_hash(cat, department, changes),
        replaced_sha256=replaced.approved_sha256,
        signer_sub=actor.sub,
        signer_role=role,
        decided_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    await _audit(
        db,
        actor,
        "question_admin.structure_rolled_back",
        department,
        signoff_id=row.id,
        signer_role=role,
        approved_sha256=row.approved_sha256,
        replaced_sha256=row.replaced_sha256,
        pack_hash=row.pack_hash,
    )
    await cat.refresh(db)
    return row


# --- the tree -------------------------------------------------------------------------------------------


def _fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").casefold()


async def tree_view(
    db: AsyncSession, cat: Catalogue, packs_dir: str, department: str, language: str, *, search: str = ""
) -> dict[str, Any]:
    """The question tree of one department in one language. Structure is read-only here (a change is a
    structure draft); each line carries its signed and active wording, hashes, sign-off and clip status."""
    pack = cat.pack(department)
    signed_pack = cat.registry.signed_pack(department)
    texts = cat.texts(department, cat.check_language(language))
    media = await load_media(db, cat.manifest)
    drafts = await _drafts(db, department, language)
    signoffs = await _signoffs(db, department, language)
    loc = cat.registry.localized(department, language)
    needle = _fold(search.strip())
    trigger_of = {t.id: t for t in pack.triggers}
    opened_by: dict[str, list[str]] = {}
    for t in pack.triggers:
        for i in trigger_opens(pack, t):
            opened_by.setdefault(i, []).append(t.id)
    items = []
    for item_id in pack.item_order:
        item, signed_item = pack.items[item_id], signed_pack.items[item_id]
        keys = _keys_of(texts, item_id)
        if not keys:
            continue  # a derived item is never asked
        lines = []
        for key in keys:
            signed, active = texts[key]
            parsed = parse_key(key)
            assert parsed is not None  # noqa: S101 - editable_keys
            signoff = signoffs.get(key)
            lines.append(
                {
                    "key": key,
                    "field": parsed.field,
                    "part": parsed.part,
                    "text": active.text,
                    "signed_text": signed.text,
                    "text_sha256": text_sha256(active.text),
                    "signed_sha256": text_sha256(signed.text),
                    "state": "overlay" if active.text != signed.text else "signed",
                    "approved_sha256": signoff.text_sha256 if signoff is not None and signoff.text else None,
                    "signoff": (
                        {
                            "action": signoff.action,
                            "role": signoff.approver_role,
                            "at": iso(signoff.decided_at),
                        }
                        if signoff is not None
                        else None
                    ),
                    "draft": key in drafts,
                    "clip": clip_status(
                        media,
                        active,
                        signed,
                        line_source(item, parsed),
                        changed=signoff is not None and signoff.text is not None,
                    ),
                }
            )
        main = next(line for line in lines if line["field"] == "text")
        haystack = _fold(" ".join([item_id, item.label_tr, *(line["text"] for line in lines)]))
        items.append(
            {
                "item_id": item_id,
                "label": item.label_tr,
                "kind": item.kind,
                "tier": item.tier,
                "section": item.section,
                "module": item.module,
                "red_flag": item.red_flag,
                "lock": lock_reason(signed_pack, item_id),
                "deactivated": bool(item.doctor_completes and not signed_item.doctor_completes),
                "not_asked": bool(signed_item.doctor_completes),
                "text": main["text"],
                "opened_by": opened_by.get(item_id, []),
                "reads": [t.id for t in pack.triggers if item_id in _predicate_items(t.when)],
                "lines": lines,
                "match": not needle or needle in haystack,
            }
        )
    triggers = []
    for t in signed_pack.triggers:
        now = trigger_of.get(t.id)
        shown = now or t
        triggers.append(
            {
                "trigger_id": t.id,
                "when": _plain_predicate(shown.when),
                "reads": sorted(_predicate_items(shown.when)),
                "opens": sorted(trigger_opens(pack, shown), key=pack.item_order.index),
                "modules": list(shown.activate_modules),
                "items": list(shown.activate_items),
                "lock": trigger_lock_reason(signed_pack, t.id),
                "state": "off" if now is None else ("edited" if now != t else "signed"),
            }
        )
    rules = {
        "red": [
            {
                "rule_id": r.id,
                "when": _plain_predicate(r.when),
                "reads": sorted(_predicate_items(r.when)),
                "script_id": r.script_id,
                "script_text": loc.red_scripts.get(r.script_id, ""),
                "locked": True,
            }
            for r in pack.red_rules
        ],
        # Owner decision 145: severity is red or non-red only. The packs' other rules (signed ids kept)
        # add information and never a level; ``name`` is the id as staff read it, without its prefix.
        "non_red": [
            {
                "rule_id": r.id,
                "name": r.id.removeprefix("y_"),
                "when": _plain_predicate(r.when),
                "reads": sorted(_predicate_items(r.when)),
            }
            for r in pack.yellow_rules
        ],
    }
    modules = [
        {
            "module_id": m.id,
            "title": loc.modules.get(m.id, m.title_tr),
            "opened_by": [t.id for t in pack.triggers if m.id in t.activate_modules],
        }
        for m in pack.modules.values()
    ]
    revision = cat.registry.revision(department)
    return {
        "department": {
            "code": department,
            "name": pack.name_tr,
            "pack_hash": pack.hash,
            "signed_pack_hash": signed_pack.hash,
            "signed_status": signed_status(cat, packs_dir, department),
            "revision_sha256": revision.approved_sha256 if revision is not None else None,
        },
        "language": language,
        "languages": cat.languages(),
        "sections": [
            {"section_id": s.id, "title": loc.sections.get(s.id, s.title_tr)} for s in pack.sections
        ],
        "modules": modules,
        "items": items,
        "triggers": triggers,
        "rules": rules,
        "counts": {
            "items": len(items),
            "red_flags": sum(i["red_flag"] for i in items),
            "deactivated": sum(i["deactivated"] for i in items),
            "outdated_clips": sum(line["clip"]["state"] == "outdated" for i in items for line in i["lines"]),
            "drafts": sum(line["draft"] for i in items for line in i["lines"]),
            "matches": sum(i["match"] for i in items),
        },
    }


# --- alerts ---------------------------------------------------------------------------------------------


async def last_kit(db: AsyncSession) -> ClipKit | None:
    query = select(ClipKit).where(ClipKit.direction == "export").order_by(ClipKit.created_at.desc()).limit(1)
    return (await db.execute(query)).scalar_one_or_none()


async def outdated_lines(
    db: AsyncSession, cat: Catalogue, media: Media | None = None
) -> list[dict[str, Any]]:
    """Every line whose wording was changed in the panel and whose clip in Viva's voice is not current."""
    media = media or await load_media(db, cat.manifest)
    out = []
    changed = [row for row in await latest_signoffs(db) if row.text is not None]
    for row in changed:
        if not cat.registry.has(row.department) or row.language not in cat.languages():
            continue
        texts = cat.texts(row.department, row.language)
        pair = texts.get(row.item_key)
        parsed = parse_key(row.item_key)
        if pair is None or parsed is None:
            continue
        signed, active = pair
        item = cat.pack(row.department).items[parsed.item_id]
        status = clip_status(media, active, signed, line_source(item, parsed), changed=True)
        if status["state"] == "outdated":
            out.append(
                {
                    "department": row.department,
                    "language": row.language,
                    "key": row.item_key,
                    "item_id": parsed.item_id,
                    "label": item.label_tr,
                    "red_flag": item.red_flag,
                    "clip": status,
                }
            )
    return out


async def alerts_view(db: AsyncSession, cat: Catalogue) -> dict[str, Any]:
    """What waits for the owner across every department (each list capped, the counts are whole)."""
    wording_drafts = list(
        (await db.execute(select(QuestionOverlayDraft).order_by(QuestionOverlayDraft.updated_at))).scalars()
    )
    drafts: list[dict[str, Any]] = []
    for d in wording_drafts:
        parsed = parse_key(d.item_key)
        item = (
            cat.pack(d.department).items.get(parsed.item_id)
            if parsed and cat.registry.has(d.department)
            else None
        )
        drafts.append(
            {
                "kind": "wording",
                "department": d.department,
                "language": d.language,
                "key": d.item_key,
                "item_id": parsed.item_id if parsed else None,
                "label": item.label_tr if item is not None else d.item_key,
                "red_flag": bool(item is not None and item.red_flag),
                "author_role": d.author_role,
                "updated_at": iso(d.updated_at),
            }
        )
    failures: list[dict[str, Any]] = []
    for d in (await db.execute(select(StructureDraft).order_by(StructureDraft.updated_at))).scalars():
        if not cat.registry.has(d.department):
            continue
        stack = structure_stack(await _structure_rows(db, d.department))
        view = _draft_view(cat, d.department, d, _changes(stack[-1].changes if stack else None))
        drafts.append(
            {
                "kind": "structure",
                "department": d.department,
                "revision_sha256": d.revision_sha256,
                "changes": len(view["diff"]),
                "author_role": d.author_role,
                "updated_at": iso(d.updated_at),
                "signable": view["signable"],
            }
        )
        if view["problems"] and view["problems"] != ["no_change"]:
            failures.append({"department": d.department, "where": "draft", "problems": view["problems"]})
    deactivated: list[dict[str, Any]] = []
    for row in await latest_structures(db):
        if not cat.registry.has(row.department):
            continue
        changes = _changes(row.changes)
        if not changes.empty and cat.registry.revision(row.department) is None:
            failures.append(
                {"department": row.department, "where": "active", "problems": ["signed_revision_not_applied"]}
            )
        pack = cat.registry.signed_pack(row.department)
        for item_id in changes.canonical()["deactivate_items"]:
            item = pack.items.get(item_id)
            deactivated.append(
                {
                    "kind": "item",
                    "department": row.department,
                    "id": item_id,
                    "label": item.label_tr if item is not None else item_id,
                }
            )
        for trigger_id in changes.canonical()["deactivate_triggers"]:
            deactivated.append(
                {"kind": "followup", "department": row.department, "id": trigger_id, "label": trigger_id}
            )
    kit = await last_kit(db)
    since = kit.created_at if kit is not None else None
    signed: list[dict[str, Any]] = []
    for row in await latest_signoffs(db):
        if since is None or row.decided_at > since:
            signed.append(
                {
                    "kind": "wording",
                    "department": row.department,
                    "language": row.language,
                    "key": row.item_key,
                    "action": row.action,
                    "role": row.approver_role,
                    "at": iso(row.decided_at),
                }
            )
    for row in await latest_structures(db):
        if since is None or row.decided_at > since:
            signed.append(
                {
                    "kind": "structure",
                    "department": row.department,
                    "action": row.action,
                    "role": row.signer_role,
                    "at": iso(row.decided_at),
                }
            )
    signed.sort(key=lambda r: r["at"], reverse=True)
    outdated = await outdated_lines(db, cat)
    unrouted = await department_routes.unmapped(db)
    lists = {
        "drafts": drafts,
        "signed_since_kit": signed,
        "outdated_clips": outdated,
        "deactivated": deactivated,
        "check_failures": failures,
        "unrouted": unrouted,
    }
    return {
        "counts": {k: len(v) for k, v in lists.items()},
        **{k: v[:MAX_LIST] for k, v in lists.items()},
        "last_kit": (
            {"at": iso(kit.created_at), "lines": kit.lines, "file_sha256": kit.file_sha256}
            if kit is not None
            else None
        ),
        "total": sum(len(v) for v in lists.values()),
    }
