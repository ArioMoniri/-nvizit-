"""Readable health for the ops panel: component states, firing alerts in plain Turkish, GlitchTip issues
and the allow-listed time-series panels.

Every text here is staff-facing Turkish. Raw PromQL, free-form labels and upstream messages never leave
the server; alert labels are cut to an allow-list of infrastructure codes.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from .timeutil import iso
from .upstream import UpstreamError, _get_json
from .views import Context

# --- components ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Component:
    id: str
    name_tr: str
    # Probe kinds the blackbox exporter runs for it (probe-healthz job) and whether Prometheus scrapes it.
    probes: tuple[str, ...]
    scraped: bool


COMPONENTS = (
    Component("api", "API (hasta ve personel servisi)", ("healthz", "readyz"), True),
    Component("inference", "Yapay zekâ servisi", ("healthz", "readyz"), True),
    Component("metrics", "İzleme servisi", ("healthz", "readyz"), True),
    Component("patient-web", "Hasta ekranı", ("healthz",), True),
    Component("ops-web", "İzleme merkezi", ("healthz",), True),
    Component("keycloak", "Kimlik doğrulama (Keycloak)", ("healthz",), False),
    Component("openbao", "Anahtar kasası (OpenBao)", ("healthz",), False),
    Component("unleash", "Özellik bayrakları (Unleash)", ("healthz",), False),
    Component("glitchtip", "Hata izleme (GlitchTip)", ("healthz",), False),
    Component("otel-collector", "Telemetri toplayıcı", ("healthz",), False),
    Component("caddy", "Giriş kapısı (Caddy)", ("healthz",), False),
    Component("prometheus", "Prometheus", (), True),
)
NAME_TR = {c.id: c.name_tr for c in COMPONENTS}

READY_ACTION = {
    "api": "Veritabanı ve OpenBao bağlantısını kontrol edin; API günlüklerinde readyz hatasına bakın.",
    "inference": "API ve GPU denetleyicisinin durumunu kontrol edin; inference günlüklerine bakın.",
    "metrics": "Prometheus bağlantısını kontrol edin; izleme servisi günlüklerine bakın.",
}
OK_ACTION = "Bir şey yapmanız gerekmiyor."
UNKNOWN_ACTION = "Prometheus ve blackbox yoklama ayarlarını kontrol edin (infra/observability)."
DOWN_ACTION = "Konteynerin çalıştığını ve son günlüklerini kontrol edin; gerekirse yeniden başlatın."
SCRAPE_ACTION = "Servisin /metrics yolunun yanıt verdiğini ve Prometheus hedef ayarını kontrol edin."

# --- alerts -------------------------------------------------------------------------------------------------

ALERT_LABELS = ("job", "instance", "service", "slo", "target_service", "lane")
_ID = re.compile(r"^[A-Za-z0-9_.:@/\-]{1,128}$")
_ALERT_PREFIX = {
    "Keycloak": "keycloak",
    "OpenBao": "openbao",
    "Unleash": "unleash",
    "GlitchTip": "glitchtip",
    "OtelCollector": "otel-collector",
    "EdgeProxy": "caddy",
    "Api": "api",
    "Inference": "inference",
    "Metrics": "metrics",
    "PatientWeb": "patient-web",
    "OpsWeb": "ops-web",
}
_SLO_COMPONENT = {
    "platform/identity": "keycloak",
    "platform/secrets": "openbao",
    "platform/edge": "caddy",
}
SLO_TR = {
    "availability": "erişilebilirlik",
    "latency": "yanıt süresi",
    "identity": "kimlik doğrulama",
    "secrets": "anahtar kasası",
    "flags-and-errors": "bayrak ve hata izleme",
    "telemetry": "telemetri",
    "edge": "giriş kapısı",
}
_BURN = re.compile(r"ErrorBudgetBurn(Fast|Slow)$")


def _clean_labels(labels: dict[str, Any]) -> dict[str, str]:
    return {
        k: str(labels[k]) for k in ALERT_LABELS if isinstance(labels.get(k), str) and _ID.match(labels[k])
    }


def alert_component(name: str, labels: dict[str, str]) -> str | None:
    for key in ("target_service", "job"):
        if labels.get(key) in NAME_TR:
            return labels[key]
    if name.startswith("PlatformIdentity"):
        return "keycloak"
    for prefix, cid in _ALERT_PREFIX.items():
        if name.startswith(prefix) and not name.startswith("Platform"):
            return cid
    if labels.get("slo") in _SLO_COMPONENT:
        return _SLO_COMPONENT[labels["slo"]]
    return labels.get("service") if labels.get("service") in NAME_TR else None


def alert_text(name: str, labels: dict[str, str], summary: str | None) -> tuple[str, str]:
    """Plain Turkish one-liner and what to do, for an alert by name and its (cleaned) labels."""
    component = alert_component(name, labels)
    who = NAME_TR.get(component or "", labels.get("job") or labels.get("service") or "Bir servis")
    if name == "ScrapeTargetDown":
        where = f" ({labels['instance']})" if labels.get("instance") else ""
        return (f"Prometheus, {who} servisinin ölçümlerini okuyamıyor{where}.", SCRAPE_ACTION)
    if name == "KeycloakAdminApiFailing":
        return (
            "API, Keycloak yönetim arayüzünü okuyamıyor: Erişim ekranı ve dört göz anahtar kontrolü "
            "çalışmaz.",
            "ONVIZIT_KEYCLOAK_ADMIN_URL ayarının iç Keycloak adresini (http://keycloak:8080) gösterdiğini "
            "kontrol edin.",
        )
    burn = _BURN.search(name)
    if burn:
        service, _, slo = (labels.get("slo") or "").partition("/")
        slo_tr = SLO_TR.get(slo, slo or "hizmet")
        fast = burn.group(1) == "Fast"
        if labels.get("slo") == "platform/identity" and not fast:
            return (
                "Kimlik doğrulama hedefi: Keycloak sağlık yoklaması son saatlerde ara ara başarısız oldu, "
                "hata bütçesi yavaş tükeniyor.",
                "Keycloak konteynerinin yeniden başlama sayısına ve /health/ready yanıt süresine bakın; "
                "6 saat sorunsuz geçerse alarm kendiliğinden kapanır.",
            )
        target = NAME_TR.get(component or "", service or who)
        if fast:
            return (
                f"{target} · {slo_tr} hedefi: hata bütçesi son saatte hızla tükeniyor.",
                "Hemen bakın: servisin hata oranını, son dağıtımı ve bağımlılıklarını kontrol edin.",
            )
        return (
            f"{target} · {slo_tr} hedefi: hata bütçesi son günlerde yavaş yavaş tükeniyor.",
            "Gün içinde bakın: tekrarlayan kısa kesintiler veya artan hata oranı var.",
        )
    if name.endswith("ProbeFailing"):
        return (f"{who} sağlık yoklamasına yanıt vermiyor.", DOWN_ACTION)
    text = (
        f"{name}: {summary.strip().rstrip('.')}." if summary and summary.strip() else f"{name} alarmı etkin."
    )
    return (text, "Alarm kuralının açıklamasına ve ilgili servisin günlüklerine bakın.")


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    # Prometheus writes nanoseconds; Python parses up to microseconds.
    text = re.sub(r"(\.\d{6})\d+", r"\1", value.replace("Z", "+00:00"))
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).replace(microsecond=0)


_STATE_ORDER = {"firing": 0, "pending": 1}
_SEVERITY_ORDER = {"page": 0, "critical": 0, "ticket": 1}


async def alerts(ctx: Context) -> dict:
    raw = await ctx.prom.alerts()
    out = []
    for a in raw:
        labels = a.get("labels") or {}
        name = str(labels.get("alertname", ""))
        state = a.get("state")
        if not _ID.match(name) or state not in _STATE_ORDER:
            continue
        clean = _clean_labels(labels)
        summary = (a.get("annotations") or {}).get("summary")
        text_tr, action_tr = alert_text(name, clean, summary if isinstance(summary, str) else None)
        since = _parse_ts(a.get("activeAt"))
        severity = (
            labels.get("severity")
            if labels.get("severity") in ("page", "critical", "ticket", "info")
            else None
        )
        out.append(
            {
                "name": name,
                "state": state,
                "severity": severity,
                "component": alert_component(name, clean),
                "since": iso(since) if since else None,
                "text_tr": text_tr,
                "action_tr": action_tr,
                "labels": clean,
            }
        )
    out.sort(
        key=lambda x: (
            _STATE_ORDER[x["state"]],
            _SEVERITY_ORDER.get(x["severity"] or "", 2),
            x["since"] or "",
        )
    )
    return {"alerts": out}


# --- health -------------------------------------------------------------------------------------------------

HEALTH_WINDOW = timedelta(hours=24)
HEALTH_STEP_S = 300


def _last_change(points: list[tuple[int, float]], current: float) -> int | None:
    """Timestamp from which the series has had its current value; None if unchanged in the window."""
    since = None
    for t, v in reversed(points):
        if (v >= 1) != (current >= 1):
            return since
        since = t
    return None


async def health(ctx: Context) -> dict:
    cat = ctx.catalogue
    now = ctx.now()
    end_ts = int(now.timestamp()) - int(now.timestamp()) % HEALTH_STEP_S
    end = datetime.fromtimestamp(end_ts, tz=UTC)
    start = end - HEALTH_WINDOW
    probes, ups, series, active = await asyncio.gather(
        ctx.prom.query(cat.expr("health_probe")),
        ctx.prom.query(cat.expr("health_up")),
        ctx.prom.query_range(cat.expr("health_probe_range"), start, end, HEALTH_STEP_S),
        alerts(ctx),
    )
    probe = {(s.labels.get("target_service"), s.labels.get("probe")): s.value for s in probes}
    up = {s.labels.get("job"): s.value for s in ups}
    hist = {s.labels.get("target_service"): s.points for s in series}
    by_component: dict[str, list[dict]] = {}
    for a in active["alerts"]:
        if a["component"]:
            by_component.setdefault(a["component"], []).append(a)

    rows = []
    for c in COMPONENTS:
        values = {p: probe.get((c.id, p)) for p in c.probes}
        known = {p: v for p, v in values.items() if v is not None}
        scrape = up.get(c.id) if c.scraped else None
        firing = [a for a in by_component.get(c.id, []) if a["state"] == "firing"]
        state, reason, action, since, exact = (
            "unknown",
            "Bu bileşen için yoklama verisi yok.",
            UNKNOWN_ACTION,
            None,
            False,
        )

        def probe_since(target: str = c.id, ok: bool = True) -> tuple[str, bool]:
            pts = hist.get(target, [])
            t = _last_change(pts, 1.0 if ok else 0.0)
            if t is None:
                return iso(start), False
            return iso(t), True

        if known.get("healthz") == 0:
            state, reason, action = "error", "Sağlık yoklamasına yanıt vermiyor (/healthz).", DOWN_ACTION
            since, exact = probe_since(ok=False)
        elif known.get("readyz") == 0:
            state = "error"
            reason = "Çalışıyor ama hazır değil (/readyz): bağımlılıklarından biri yanıt vermiyor."
            action = READY_ACTION.get(c.id, DOWN_ACTION)
            since, exact = probe_since(ok=False)
        elif firing:
            worst = firing[0]
            state = "error" if worst["severity"] in ("page", "critical") else "warning"
            reason, action = worst["text_tr"], worst["action_tr"]
            since, exact = worst["since"], worst["since"] is not None
        elif scrape == 0:
            state, reason, action = (
                "warning",
                "Çalışıyor ama Prometheus ölçümlerini okuyamıyor (/metrics).",
                SCRAPE_ACTION,
            )
            since, exact = None, False
        elif known or scrape == 1:
            state, action = "ok", OK_ACTION
            reason = "Sağlık yoklaması başarılı." if known else "Prometheus ölçümlerini okuyor."
            if c.scraped and scrape == 1 and known:
                reason = "Sağlık yoklaması başarılı, ölçümler okunuyor."
            if known:
                since, exact = probe_since(ok=True)
            else:
                since, exact = None, False
        pending = [a for a in by_component.get(c.id, []) if a["state"] == "pending"]
        if state == "ok" and pending:
            state, reason, action = (
                "warning",
                f"Yaklaşan alarm: {pending[0]['text_tr']}",
                pending[0]["action_tr"],
            )
            since, exact = pending[0]["since"], pending[0]["since"] is not None
        rows.append(
            {
                "id": c.id,
                "name_tr": c.name_tr,
                "state": state,
                "reason_tr": reason,
                "since": since,
                "since_exact": exact,
                "action_tr": action,
                "alerts": [a["name"] for a in by_component.get(c.id, [])],
            }
        )
    counts = {k: sum(r["state"] == k for r in rows) for k in ("ok", "warning", "error", "unknown")}
    return {
        "window_start": iso(start),
        "counts": counts,
        "components": rows,
        "alerts": active["alerts"],
    }


# --- GlitchTip issues ---------------------------------------------------------------------------------------

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_LONG_NUM = re.compile(r"\d{5,}")
_SAFE_TEXT = re.compile(r"^[A-Za-z0-9_.:/<>()\[\] \-…]{1,160}$")
_LEVELS = {"fatal", "error", "warning", "info", "debug"}
ISSUE_LIMIT = 25
RELEASE_LOOKUPS = 20


def _mask(text: str) -> str:
    return _LONG_NUM.sub("…", _UUID.sub("…", text))


def _issue_title(issue: dict) -> str:
    """The exception type only: messages may carry free text and never leave the server."""
    meta = issue.get("metadata") if isinstance(issue.get("metadata"), dict) else {}
    kind = meta.get("type") if isinstance(meta.get("type"), str) else None
    title = kind or str(issue.get("title") or "").split(":", 1)[0]
    title = _mask(title.strip())[:120]
    return title if _SAFE_TEXT.match(title) else "Hata"


def _issue_culprit(issue: dict) -> str | None:
    culprit = issue.get("culprit")
    if not isinstance(culprit, str) or not culprit.strip():
        return None
    text = _mask(culprit.strip())[:160]
    return text if _SAFE_TEXT.match(text) else None


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _event_tags(event: Any) -> dict[str, str]:
    """release and server_name (the reporting service) from an event's tags, ids only."""
    out: dict[str, str] = {}
    if not isinstance(event, dict):
        return out
    for tag in event.get("tags") or []:
        if not isinstance(tag, dict) or tag.get("key") not in ("release", "server_name"):
            continue
        value = tag.get("value")
        if isinstance(value, str) and _ID.match(value):
            out[str(tag["key"])] = value[:40]
    return out


async def errors(ctx: Context) -> dict:
    s = ctx.settings
    link_base = (
        f"{s.glitchtip_public_url}/{s.glitchtip_org}" if s.glitchtip_public_url and s.glitchtip_org else None
    )
    if not (s.glitchtip_url and s.glitchtip_org and s.glitchtip_token):
        return {"configured": False, "issues": [], "link": None}
    headers = {"Authorization": f"Bearer {s.glitchtip_token}"}
    issues = await _get_json(
        ctx.http,
        f"{s.glitchtip_url}/api/0/organizations/{s.glitchtip_org}/issues/",
        "glitchtip",
        params={"query": "is:unresolved", "limit": ISSUE_LIMIT, "sort": "date"},
        headers=headers,
    )
    rows = [i for i in issues if isinstance(i, dict) and _ID.match(str(i.get("id", "")))][:ISSUE_LIMIT]

    async def latest(issue_id: str) -> dict[str, str]:
        try:
            event = await _get_json(
                ctx.http,
                f"{s.glitchtip_url}/api/0/issues/{issue_id}/events/latest/",
                "glitchtip",
                headers=headers,
            )
        except UpstreamError:
            return {}
        return _event_tags(event)

    tags = await asyncio.gather(*[latest(str(i["id"])) for i in rows[:RELEASE_LOOKUPS]])
    out = []
    for n, issue in enumerate(rows):
        project = issue.get("project") if isinstance(issue.get("project"), dict) else {}
        slug = project.get("slug")
        ev = tags[n] if n < len(tags) else {}
        service = ev.get("server_name") or (slug if isinstance(slug, str) and _ID.match(slug) else None)
        level = issue.get("level")
        first, last = _parse_ts(issue.get("firstSeen")), _parse_ts(issue.get("lastSeen"))
        out.append(
            {
                "id": str(issue["id"]),
                "title": _issue_title(issue),
                "culprit": _issue_culprit(issue),
                "count": _int(issue.get("count")),
                "first_seen": iso(first) if first else None,
                "last_seen": iso(last) if last else None,
                "level": level if level in _LEVELS else None,
                "service": service,
                "release": ev.get("release"),
                "link": f"{link_base}/issues/{issue['id']}" if link_base else None,
            }
        )
    return {"configured": True, "issues": out, "link": f"{link_base}/issues" if link_base else None}


# --- time-series panels -------------------------------------------------------------------------------------

# range → (span, step seconds, rate window)
TS_RANGES = {
    "1h": (timedelta(hours=1), 60, "5m"),
    "24h": (timedelta(hours=24), 300, "5m"),
    "7d": (timedelta(days=7), 3600, "1h"),
}


@dataclass(frozen=True)
class PanelSeries:
    key: str
    label_tr: str
    query: str
    scale: float = 1.0
    by: str | None = None  # split by this label (one series per value)


PANELS: dict[str, tuple[str, tuple[PanelSeries, ...]]] = {
    "api_latency": (
        "ms",
        (
            PanelSeries("p50", "p50 (ortanca)", "panel_api_latency_p50", 1000.0),
            PanelSeries("p95", "p95", "panel_api_latency_p95", 1000.0),
        ),
    ),
    "error_rate": ("ratio", (PanelSeries("job", "", "panel_error_rate", by="job"),)),
    "sessions": (
        "count",
        (
            PanelSeries("active", "Etkin oturum", "panel_sessions_active"),
            PanelSeries("started", "Başlatılan oturum", "panel_sessions_started"),
        ),
    ),
}


async def timeseries(ctx: Context, panel: str, range_name: str) -> dict:
    unit, specs = PANELS[panel]
    span, step, rate = TS_RANGES[range_name]
    now = int(ctx.now().timestamp())
    end = datetime.fromtimestamp(now - now % step, tz=UTC)
    start = end - span
    results = await asyncio.gather(
        *[ctx.prom.query_range(ctx.catalogue.expr(sp.query, rate=rate), start, end, step) for sp in specs]
    )
    series = []
    for sp, res in zip(specs, results, strict=True):
        if sp.by:
            for s in sorted(res, key=lambda s: s.labels.get(sp.by or "", "")):
                key = s.labels.get(sp.by)
                if not key or not _ID.match(key):
                    continue
                series.append(
                    {
                        "key": key,
                        "label_tr": NAME_TR.get(key, key),
                        "points": [{"t": iso(t), "value": max(0.0, v) * sp.scale} for t, v in s.points],
                    }
                )
        else:
            pts = res[0].points if res else []
            series.append(
                {
                    "key": sp.key,
                    "label_tr": sp.label_tr,
                    "points": [{"t": iso(t), "value": max(0.0, v) * sp.scale} for t, v in pts],
                }
            )
    return {
        "panel": panel,
        "range": range_name,
        "start": iso(start),
        "end": iso(end),
        "step_s": step,
        "unit": unit,
        "series": series,
    }


__all__ = ["alerts", "errors", "health", "timeseries"]
