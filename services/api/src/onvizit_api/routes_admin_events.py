"""The admin panel's "Olay akışı" card on the pod (on-site report, kit gf29989b003: ``http_404``).

In the cloud the card reads the metrics service's ``GET /ops/v1/events`` (operational events from Loki). The
pod has neither: its operational record is the admin audit chain (``admin_audit.v1``). This route gives the
card the same shape from that chain, newest first, over the last 24 hours: what was done (a closed action
code with a Turkish label), when, at which level, the department when the record names one, and the ids
the card links to. Never the actor, a detail value, a setting's value or any text of a patient; the
``data_access.v1`` stream (who opened which visit) is not part of it.

Every signed-in admin may read it (the pages that show the card are open to every admin role).
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import select

from onvizit_api import audit
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import admin_principal, tx
from onvizit_api.models import AuditRecord

router = APIRouter(prefix="/admin/v1", tags=["admin"])

WINDOW = timedelta(hours=24)
_ID = re.compile(r"^[A-Za-z0-9_.:@\-]{1,128}$")
#: Action families -> the card's Turkish line. An action of no family shows its code.
FAMILY_TR = {
    "settings": "Ayar değiştirildi",
    "secret": "Anahtar değiştirildi",
    "account": "Yönetici hesabı değiştirildi",
    "auth": "Yönetici oturumu",
    "forms": "Bölüm formları değiştirildi",
    "catalogue": "Soru metni ya da medyası değiştirildi",
    "question": "Soru yapısı değiştirildi",
    "clip_kit": "Klip talebi",
    "icd": "Kod tablosu işlemi",
    "action": "Dört göz onayı",
    "gpu": "GPU komutu",
    "research": "Araştırma kaydı",
    "line_report": "Satır bildirimi",
    "traces": "Konuşma izleri",
    "acceptance_patient": "Test hastası değiştirildi",
    "red": "KIRMIZI bildirim",
    "staff": "Personel işlemi",
    "previsit": "Ön vizit kaydı açıldı",
}
#: Exact actions with a line of their own.
ACTION_TR = {
    "settings.update": "Ayar değiştirildi",
    "secret.rotated": "Anahtar yenilendi",
    "secret.delete": "Anahtar silindi",
    "forms.import": "Bölüm formları yüklendi",
    "forms.activate": "Bölüm formu etkinleştirildi",
    "forms.rollback": "Bölüm formu geri alındı",
    "forms.service_import": "Randevu sistemindeki bölümler alındı",
    "catalogue.media_regenerate": "Ses/video yenileme başlatıldı",
    "catalogue.approved": "Soru metni onaylandı",
    "action.requested": "Dört göz onayı istendi",
    "action.approved": "Dört göz onayı verildi",
    "action.executed": "Onaylanan işlem uygulandı",
    "action.expired": "Dört göz onayı süresi doldu",
    "red.acknowledged": "KIRMIZI bildirim görüldü",
    "staff.story_red_flag": "Hikâyede KIRMIZI işaret",
    "icd.self_check": "Kod tablosu öz denetimi",
}
#: Actions shown as a warning or an alarm; the rest are information.
WARNING = re.compile(r"(\.expired|\.failed|\.locked|\.lock|\.delete|\.rolled_back|\.rollback|\.withdrawn)$")
ALARM = re.compile(r"^(red\.|staff\.story_red_flag)")
#: Topics of the card (``feedTopic``) -> the action families they show.
TOPICS = {
    "safety": ("red", "staff"),
    "forms": ("forms",),
    "media": ("catalogue", "clip_kit"),
    "settings": ("settings", "secret"),
    "access": ("account", "auth", "action"),
}
#: Target types whose id the card may link to, under the name it reads.
REF_OF = {"ops": "action_id", "media_job": "job_id", "conversation_trace": "trace_id"}


def family(action: str) -> str:
    return action.split(".", 1)[0]


def text_of(action: str) -> str | None:
    return ACTION_TR.get(action) or FAMILY_TR.get(family(action))


def level_of(action: str) -> str:
    if ALARM.search(action):
        return "alarm"
    return "warning" if WARNING.search(action) else "info"


def event_view(r: AuditRecord) -> dict[str, Any]:
    action = r.action if _ID.match(r.action or "") else "unknown"
    details = r.details if isinstance(r.details, dict) else {}
    department = details.get("department")
    ref_key = REF_OF.get(r.target_type)
    return {
        "at": iso(r.at),
        "event": action,
        "level": level_of(action),
        "text_tr": text_of(action),
        "department": department if isinstance(department, str) and _ID.match(department) else None,
        "service": "api",
        "ref": {ref_key: r.target_id} if ref_key and _ID.match(r.target_id or "") else {},
    }


@router.get("/events")
async def events(
    request: Request,
    response: Response,
    limit: int = Query(20, ge=1, le=100),
    topic: str | None = Query(None, pattern=r"^[a-z_]{1,32}$"),
) -> dict[str, Any]:
    """The card's events in the metrics service's envelope (``source`` ``audit``)."""
    await admin_principal(request)
    now = utcnow()
    query = (
        select(AuditRecord)
        .where(AuditRecord.stream == audit.ADMIN, AuditRecord.at >= now - WINDOW)
        .order_by(AuditRecord.id.desc())
    )
    families = TOPICS.get(topic or "")
    out: list[dict[str, Any]] = []
    async with tx(request) as db:
        # Read in pages: a topic keeps only some of the rows.
        offset = 0
        while len(out) < limit:
            rows = list((await db.execute(query.offset(offset).limit(200))).scalars())
            if not rows:
                break
            offset += len(rows)
            for row in rows:
                if families is None or family(row.action) in families:
                    out.append(event_view(row))
                    if len(out) >= limit:
                        break
    response.headers["Cache-Control"] = "no-store"
    return {"source": "audit", "updated_at": iso(now), "data": out}
