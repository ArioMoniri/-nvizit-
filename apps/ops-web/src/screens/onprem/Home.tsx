"use client";
/**
 * "Genel bakış" (on-site spec 7983156093 C6), the panel's home at `/`: what is degraded (the endpoints that are
 * down or failing, a core outage in one line, the pod's own health), today's visits (started, completed,
 * abandoned), the red flags of today, the line reports nobody has handled, the certificates that expire soon,
 * and the installed version. Every tile links to its page; the page has one primary action at most: the most
 * urgent of "Bağlantıları aç" and "Bildirimlere bak". Each part is read once when the page opens (never
 * polled) and only where the role may read it: a part the API refuses says so instead of a number.
 */
import { PageHeader } from "@onvizit/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useEffect, useState, type ReactNode } from "react";
import { NavIcon } from "@/components/NavIcon";
import { adminRequest, isAdminApiError } from "@/lib/adminApi";
import { useI18n } from "@/onprem/i18n";
import { hasRole, REPORT_READERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { endpointName, outageLine } from "./Connections";
import { alertText, seesPodHealth, type PodHealthDoc } from "./PodHealth";

type Part<T> = { status: "loading" } | { status: "ready"; data: T } | { status: "denied" } | { status: "error" };

/** One GET for the home page; `allowed` false skips it (the role may not read it) without asking. */
function usePart<T>(path: string, allowed = true): Part<T> {
  const [part, setPart] = useState<Part<T>>(allowed ? { status: "loading" } : { status: "denied" });
  useEffect(() => {
    if (!allowed) return;
    const ctrl = new AbortController();
    adminRequest<T>("GET", path, { signal: ctrl.signal })
      .then((data) => setPart({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError" || (isAdminApiError(e) && e.status === 401)) return;
        setPart(isAdminApiError(e) && e.status === 403 ? { status: "denied" } : { status: "error" });
      });
    return () => ctrl.abort();
  }, [path, allowed]);
  return part;
}

/** This browser's calendar day, `YYYY-MM-DD` (the hospital's own clock). */
export function localDay(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

type EndpointLite = { service: string; endpoint: string; state: "up" | "degraded" | "down" | "unknown"; availability?: { mode: string } | null };
type Outage = { endpoint: string; code: string | null; since: string | null; for_s: number };
type Visits = { sessions: number; completed: number; left: number; timed_out: number; in_progress: number };
type CertDoc = { warn_days: number[]; endpoints: Array<{ endpoint: string; status: string; days_left?: number; not_after?: string }> };
type About = { version: string; commit: string | null; deployment: string; started_at: string };

const OPERATOR = ["platform_operator"];
/** A certificate within this many days of its end is named on the home page. */
const CERT_SOON_DAYS = 30;

export function HomeScreen() {
  const { t } = useI18n();
  const { roles } = useAdminSession();
  const today = localDay();
  const operator = hasRole(roles, OPERATOR);
  const endpoints = usePart<{ endpoints: EndpointLite[] }>("/telemetry/endpoints");
  const outages = usePart<{ outages: Outage[] }>("/telemetry/alerts");
  const pod = usePart<PodHealthDoc>("/telemetry/pod-health", seesPodHealth(roles));
  const visits = usePart<Visits>(`/telemetry/previsit?from=${today}&to=${today}`, operator);
  const red = usePart<{ traces: number; red: number }>(`/traces/summary?from=${today}&to=${today}`, operator);
  const reports = usePart<{ total: number }>("/line-reports?handled=false&limit=1", hasRole(roles, REPORT_READERS));
  const certs = usePart<CertDoc>("/telemetry/certificates");
  const about = usePart<About>("/about");

  const bad = endpoints.status === "ready" ? endpoints.data.endpoints.filter((e) => e.state === "down" || e.state === "degraded") : [];
  const pending = reports.status === "ready" ? reports.data.total : 0;
  const primary = bad.length ? { href: "/baglantilar/", label: t("home.primary") } : pending ? { href: "/bildirimler/?handled=false", label: t("home.primary.reports") } : null;
  const soon = certs.status === "ready" ? certs.data.endpoints.filter((c) => c.days_left !== undefined && c.days_left <= CERT_SOON_DAYS) : [];
  const podAlerts = pod.status === "ready" && pod.data.configured ? pod.data.alerts : [];

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title={t("home.title")}
        subtitle={t("home.lead")}
        primaryAction={
          primary ? (
            <a className="ops-btn ops-btn--primary ops-btn--sm" href={primary.href}>
              {primary.label}
            </a>
          ) : undefined
        }
      />
      <div className="onp-page onp-home">
        <section className="ops-card onp-home__health" aria-labelledby="home-health-h">
          <h2 className="ops-cardhead__title" id="home-health-h">
            <a href="/baglantilar/">{t("nav.connections")}</a>
          </h2>
          {endpoints.status === "error" ? <p className="ops-muted">{t("home.unread")}</p> : null}
          {endpoints.status === "ready" ? (
            <p className={bad.length ? "ops-st ops-st--bad" : "ops-st"} role="status">
              {bad.length ? t("home.degraded.some", { n: bad.length }) : podAlerts.length ? t("home.degraded.some", { n: podAlerts.length }) : t("home.degraded.none")}
            </p>
          ) : null}
          {outages.status === "ready" && outages.data.outages.length ? (
            <ul className="onp-home__outages" aria-label={t("home.degraded.list")}>
              {outages.data.outages.map((o) => (
                <li key={o.endpoint} className="ops-st ops-st--bad">
                  {outageLine(o)}
                </li>
              ))}
            </ul>
          ) : null}
          {bad.length ? (
            <ul className="onp-home__list" aria-label={t("home.degraded.list")}>
              {bad.map((e) => (
                <li key={`${e.service}:${e.endpoint}`}>
                  <span className={e.state === "down" ? "ops-st ops-st--bad" : "ops-st ops-st--warn"}>{e.state === "down" ? "Hata" : "Kısmen hatalı"}</span> {endpointName(e.endpoint)}
                </li>
              ))}
            </ul>
          ) : null}
          {podAlerts.length ? (
            <ul className="onp-home__list" aria-label="Sunucu durumu">
              {podAlerts.slice(0, 4).map((a) => (
                <li key={a.check}>
                  <span className={a.status === "fail" ? "ops-st ops-st--bad" : "ops-st ops-st--warn"}>{a.status === "fail" ? "Acil" : "Uyarı"}</span> {alertText(a)}
                </li>
              ))}
            </ul>
          ) : null}
        </section>

        <div className="ops-stat-strip onp-home__stats" role="list" aria-label={t("home.visits")}>
          <Tile label={t("home.visits.started")} href={`/izler/?from=${today}&to=${today}`} part={visits} value={(v) => v.sessions} />
          <Tile label={t("home.visits.completed")} href={`/katilim/?from=${today}&to=${today}`} part={visits} value={(v) => v.completed} />
          <Tile label={t("home.visits.abandoned")} href={`/katilim/?from=${today}&to=${today}`} part={visits} value={(v) => v.left + v.timed_out} />
          <Tile label={t("home.red")} href={`/izler/?from=${today}&to=${today}&red=true`} part={red} value={(r) => r.red} tone="red" />
          <Tile label={t("home.reports")} href="/bildirimler/?handled=false" part={reports} value={(r) => r.total} />
        </div>

        <div className="onp-home__row">
          <section className="ops-card onp-home__card" aria-labelledby="home-certs-h">
            <h2 className="ops-cardhead__title" id="home-certs-h">
              <a href="/baglantilar/?sekme=sertifikalar">{t("home.certs")}</a>
            </h2>
            {certs.status === "ready" ? (
              soon.length ? (
                <>
                  <p className="ops-st ops-st--warn">{t("home.certs.soon", { n: soon.length })}</p>
                  <ul className="onp-home__list">
                    {soon.map((c) => (
                      <li key={c.endpoint}>
                        {endpointName(c.endpoint)} · <span className="ops-mono">{c.not_after ? fmtDateTime(c.not_after) : "—"}</span> · {fmtNumber(c.days_left ?? 0)} gün · Hastane BT&apos;den yenilenmesini isteyin
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p className="ops-st">{t("home.certs.ok")}</p>
              )
            ) : (
              <PartState part={certs} />
            )}
          </section>
          <section className="ops-card onp-home__card" aria-labelledby="home-kit-h">
            <h2 className="ops-cardhead__title" id="home-kit-h">
              {t("home.kit")}
            </h2>
            {about.status === "ready" ? (
              <p>
                <span className="ops-mono">{t("home.kit.version", { version: about.data.version })}</span>
                {about.data.commit ? <span className="ops-mono ops-muted"> · {t("home.kit.commit", { commit: about.data.commit })}</span> : null}
                <br />
                <span className="ops-muted">{t("home.kit.since", { at: fmtDateTime(about.data.started_at) })}</span>
              </p>
            ) : (
              <PartState part={about} />
            )}
          </section>
        </div>
      </div>
    </>
  );
}

function PartState({ part }: { part: Part<unknown> }) {
  const { t } = useI18n();
  if (part.status === "loading") return <p className="ops-muted">{t("app.loading")}</p>;
  if (part.status === "denied") return <p className="ops-muted">{t("home.noAccess")}</p>;
  if (part.status === "error") return <p className="ops-muted">{t("home.unread")}</p>;
  return null;
}

function Tile<T>({ label, href, part, value, tone }: { label: string; href: string; part: Part<T>; value: (d: T) => number; tone?: "red" }) {
  const { t } = useI18n();
  let figure: ReactNode;
  if (part.status === "ready") figure = <span className={tone === "red" && value(part.data) > 0 ? "ops-stat__value onp-home__red" : "ops-stat__value"}>{fmtNumber(value(part.data))}</span>;
  else figure = <span className="ops-stat__value ops-muted">—</span>;
  const note = part.status === "denied" ? t("home.noAccess") : part.status === "error" ? t("home.unread") : t("home.today");
  return (
    <a className="ops-stat onp-home__tile" href={href} role="listitem">
      <span className="ops-stat__label">{label}</span>
      {figure}
      <span className="ops-stat__note">
        {note} <NavIcon id="ileri" size={12} />
      </span>
    </a>
  );
}
