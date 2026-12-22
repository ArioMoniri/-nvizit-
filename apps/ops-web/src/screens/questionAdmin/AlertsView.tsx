"use client";
import { Card, CardHeader, EmptyState, InlineError, Skeleton, StatusBadge } from "@onvizit/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useEffect, useState } from "react";
import { ShortId } from "@/components/ShortId";
import { adminRequest } from "@/lib/adminApi";
import { roleLabel } from "@/lib/labels";
import { ALERT_TR, problemTr, type AlertCounts, type Alerts } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";

const ORDER: (keyof AlertCounts)[] = ["drafts", "check_failures", "outdated_clips", "signed_since_kit", "deactivated", "unrouted"];
const URGENT: ReadonlySet<keyof AlertCounts> = new Set(["drafts", "check_failures", "outdated_clips"]);

/** The counts as tiles: the dashboard card of question management. */
export function AlertTiles({ alerts, href }: { alerts: Alerts; href?: (k: keyof AlertCounts) => string }) {
  return (
    <ul className="qa-tiles" aria-label="Soru yönetimi uyarıları">
      {ORDER.map((k) => {
        const n = alerts.counts[k];
        const body = (
          <>
            <span className="qa-tile__n">{fmtNumber(n)}</span>
            <span className="qa-tile__label">{ALERT_TR[k]}</span>
          </>
        );
        return (
          <li key={k} className={n && URGENT.has(k) ? "qa-tile is-hot" : n ? "qa-tile is-on" : "qa-tile"}>
            {href ? (
              <a href={href(k)} className="qa-tile__link">
                {body}
              </a>
            ) : (
              body
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Uyarılar: what waits across every department, each list with the department and the role. */
export function AlertsView({ alerts, onRetry }: { alerts: Load<Alerts>; onRetry: () => void }) {
  if (alerts.status === "loading") return <Skeleton variant="card" label="Uyarılar yükleniyor" />;
  if (alerts.status === "error") return <InlineError reason={alerts.message} onRetry={onRetry} />;
  const a = alerts.data;
  return (
    <div className="qa-tree">
      <Card as="section" aria-label="Uyarı özeti" className="ops-card glass-thick qa-group">
        <CardHeader label="Uyarı özeti" icon="bell" tone="neutral" meta={a.last_kit ? `Son klip kiti: ${fmtDateTime(a.last_kit.at)}` : "Henüz klip kiti yok"} />
        <AlertTiles alerts={a} href={(k) => `#uyari-${k}`} />
      </Card>
      {!a.total ? <EmptyState compact title="Bekleyen bir şey yok" description="Taslak, güncel olmayan klip, denetim hatası ya da yönlendirmesi olmayan bölüm yok." /> : null}
      <Section id="drafts" title={ALERT_TR.drafts} count={a.counts.drafts}>
        {a.drafts.map((d, n) => (
          <li key={n} className="qa-rule">
            <div className="qa-rule__head">
              <StatusBadge status="waiting" label={d.kind === "wording" ? "Metin taslağı" : "Yapı taslağı"} size="sm" />
              <a href={d.kind === "wording" ? `/sorular/?department=${d.department}&item=${d.item_id ?? ""}` : `/soru-yonetimi/?department=${d.department}&view=changes`}>
                {d.department}
                {d.kind === "wording" ? ` · ${d.label}` : ` · ${fmtNumber(d.changes)} değişiklik`}
              </a>
              {d.kind === "wording" && d.red_flag ? <StatusBadge status="alarm" label="Kırmızı bayrak" size="sm" /> : null}
              {d.kind === "structure" && !d.signable ? <StatusBadge status="alarm" label="İmzalanamaz" size="sm" /> : null}
            </div>
            <p className="ops-sub">
              {roleLabel(d.author_role)} · {fmtDateTime(d.updated_at)}
            </p>
          </li>
        ))}
      </Section>
      <Section id="check_failures" title={ALERT_TR.check_failures} count={a.counts.check_failures}>
        {a.check_failures.map((f, n) => (
          <li key={n} className="qa-rule qa-rule--red">
            <div className="qa-rule__head">
              <a href={`/soru-yonetimi/?department=${f.department}&view=changes`}>{f.department}</a>
              <span className="ops-sub">{f.where === "draft" ? "taslak" : "yürürlükteki revizyon"}</span>
            </div>
            <ul>
              {f.problems.map((p) => (
                <li key={p}>{problemTr(p)}</li>
              ))}
            </ul>
          </li>
        ))}
      </Section>
      <Section id="outdated_clips" title={ALERT_TR.outdated_clips} count={a.counts.outdated_clips}>
        {a.outdated_clips.map((x) => (
          <li key={`${x.department}/${x.language}/${x.key}`} className="qa-rule">
            <div className="qa-rule__head">
              <a href="/soru-yonetimi/?view=clips">
                {x.department} · {x.label}
              </a>
              <span className="ops-sub">{x.language}</span>
              <ShortId id={x.clip.clip_sha256} />
            </div>
          </li>
        ))}
      </Section>
      <Section id="signed_since_kit" title={ALERT_TR.signed_since_kit} count={a.counts.signed_since_kit}>
        {a.signed_since_kit.map((s, n) => (
          <li key={n} className="qa-rule">
            <div className="qa-rule__head">
              <StatusBadge status={s.action === "rollback" ? "info" : "ok"} label={s.action === "rollback" ? "Geri alındı" : "İmzalandı"} size="sm" />
              <span>
                {s.department} · {s.kind === "wording" ? s.key : "yapı revizyonu"}
              </span>
              <span className="ops-sub">
                {roleLabel(s.role)} · {fmtDateTime(s.at)}
              </span>
            </div>
          </li>
        ))}
      </Section>
      <Section id="deactivated" title={ALERT_TR.deactivated} count={a.counts.deactivated}>
        {a.deactivated.map((d) => (
          <li key={`${d.department}/${d.kind}/${d.id}`} className="qa-rule is-off">
            <div className="qa-rule__head">
              <span>
                {d.department} · {d.kind === "item" ? d.label : <code>{d.id}</code>}
              </span>
              <span className="ops-sub">{d.kind === "item" ? "soru" : "ek soru kuralı"}</span>
            </div>
          </li>
        ))}
      </Section>
      <Section id="unrouted" title={ALERT_TR.unrouted} count={a.counts.unrouted}>
        {a.unrouted.map((u) => (
          <li key={u.match_key} className="qa-rule">
            <div className="qa-rule__head">
              <a href="/formlar/">
                {u.name || u.code} {u.code ? <code>{u.code}</code> : null}
              </a>
              <span className="ops-sub">
                son 7 günde {fmtNumber(u.count)} kez genel pakete gitti · son: {u.last_seen}
              </span>
            </div>
          </li>
        ))}
      </Section>
    </div>
  );
}

function Section({ id, title, count, children }: { id: string; title: string; count: number; children: React.ReactNode }) {
  if (!count) return null;
  return (
    <Card as="section" aria-label={title} className="ops-card glass-thick qa-group" id={`uyari-${id}`}>
      <CardHeader label={title} icon="alert" tone="neutral" meta={fmtNumber(count)} />
      <ul className="qa-rules">{children}</ul>
    </Card>
  );
}

/** On every page of the panel while something waits in question management: one line with the counts. */
/** The urgent question-management counts (`GET /catalogue/alerts`); null until known or when none is urgent. */
export function useQuestionAlerts(): Alerts | null {
  const [alerts, setAlerts] = useState<Alerts | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    adminRequest<Alerts>("GET", "/catalogue/alerts", { signal: ctrl.signal })
      .then(setAlerts)
      .catch(() => undefined); // a reminder only; the page shows the details
    return () => ctrl.abort();
  }, []);
  if (!alerts || !alerts.counts) return null;
  return ORDER.some((k) => URGENT.has(k) && alerts.counts[k] > 0) ? alerts : null;
}

/** The notification of {@link useQuestionAlerts}, in the panel's notifications area (session.tsx). */
export function QuestionAlertsNotice({ alerts }: { alerts: Alerts }) {
  const urgent = ORDER.filter((k) => URGENT.has(k) && alerts.counts[k] > 0);
  return (
    <div className="qa-banner" role="note" aria-label="Soru yönetimi uyarısı">
      <strong>Soru yönetimi:</strong> {urgent.map((k) => `${fmtNumber(alerts.counts[k])} ${ALERT_TR[k].toLocaleLowerCase("tr")}`).join(" · ")}.{" "}
      <a href="/soru-yonetimi/?view=alerts">Uyarıları aç</a>
    </div>
  );
}
