"use client";

/**
 * The pod's own health in the admin panel (`/admin/v1/telemetry/pod-health`): the warnings of
 * `onvizitctl health`, which the API renews every 15 minutes, so nobody has to watch the server's terminal.
 *
 * - `PodHealthBanner`: one line at the top of every page when something needs attention (disk, backups,
 *   the clock, a certificate, a process down, a migration pending ...), with a link to the list. Read once
 *   when a page opens; it never polls (a poll would keep an unattended session alive).
 * - `PodHealthSection`: the whole list on the Bağlantılar page.
 */

import { useEffect, useState } from "react";
import { adminRequest } from "@/lib/adminApi";

export type PodAlert = {
  kind: string;
  check: string;
  status: "warn" | "fail";
  required: boolean;
  code: string;
  note?: string;
  days_left?: number;
  free_percent?: number;
  skew_s?: number;
  age_h?: number;
  expected?: string;
};

export type PodHealthDoc = {
  configured: boolean;
  status?: "ok" | "warn" | "fail" | "unknown";
  generated_at?: string | null;
  stale?: boolean;
  alerts: PodAlert[];
};

/** What each kind of alert is about, as the panel names it. */
export const KIND_TR: Record<string, string> = {
  migration_pending: "Veritabanı güncellemesi bekliyor",
  service_down: "Hizmet çalışmıyor",
  disk: "Disk alanı",
  backup: "Yedekleme",
  clock: "Sunucu saati",
  certificate: "Sertifika",
  endpoint: "Hastane hizmeti",
  resources: "Bellek / işlemci",
  other: "Diğer",
};

/** One line per alert: its kind, and the most telling number or the note. */
export function alertText(a: PodAlert): string {
  const kind = KIND_TR[a.kind] ?? KIND_TR.other;
  const facts: string[] = [];
  if (a.kind === "migration_pending" && a.expected) facts.push(`beklenen sürüm ${a.expected}; sunucuda onvizitctl migrate`);
  if (typeof a.free_percent === "number") facts.push(`%${a.free_percent} boş`);
  if (typeof a.skew_s === "number") facts.push(`${Math.abs(a.skew_s)} sn ${a.skew_s > 0 ? "geride" : "ileride"}`);
  if (typeof a.days_left === "number") facts.push(a.days_left < 0 ? "süresi doldu" : `${a.days_left} gün kaldı`);
  if (typeof a.age_h === "number") facts.push(`son yedek ${a.age_h} saat önce`);
  const detail = facts.length ? facts.join(", ") : (a.note ?? a.code);
  return `${kind} (${a.check}): ${detail}`;
}

/** Who sees the pod's own health: an operator's concern (the API answers 403 to other roles). */
export const POD_HEALTH_ROLES = ["platform_operator", "auditor"] as const;

export function seesPodHealth(roles: ReadonlyArray<string>): boolean {
  return roles.some((r) => (POD_HEALTH_ROLES as ReadonlyArray<string>).includes(r));
}

function usePodHealth(allowed: boolean): PodHealthDoc | null {
  const [doc, setDoc] = useState<PodHealthDoc | null>(null);
  useEffect(() => {
    if (!allowed) return;
    const ctrl = new AbortController();
    adminRequest<PodHealthDoc>("GET", "/telemetry/pod-health", { signal: ctrl.signal })
      .then(setDoc)
      .catch(() => undefined); // a reminder only: the server's `onvizitctl health` says the same
    return () => ctrl.abort();
  }, [allowed]);
  return allowed ? doc : null;
}

export function PodHealthBanner({ roles }: { roles: ReadonlyArray<string> }) {
  const doc = usePodHealth(seesPodHealth(roles));
  if (!doc || !doc.configured) return null;
  const failing = doc.alerts.filter((a) => a.status === "fail");
  if (!doc.alerts.length && !doc.stale) return null;
  const head = doc.alerts.length
    ? `${doc.alerts.length} uyarı${failing.length ? `, ${failing.length} tanesi acil` : ""}`
    : "durum raporu güncel değil";
  const first = failing[0] ?? doc.alerts[0];
  return (
    <aside className="ops-note ops-note--warn pod-health-banner" data-urgent={failing.length > 0} aria-label="Sunucu durumu uyarısı">
      <strong>Sunucu durumu:</strong> {head}
      {first ? `. ${alertText(first)}` : ""}.{" "}
      <a href="/baglantilar/#sunucu-durumu">Tümünü göster</a>
    </aside>
  );
}

export function PodHealthSection({ roles }: { roles: ReadonlyArray<string> }) {
  const doc = usePodHealth(seesPodHealth(roles));
  if (!doc) return null;
  if (!doc.configured) return null;
  return (
    <section className="ops-card glass-thick" id="sunucu-durumu" aria-labelledby="sunucu-durumu-h">
      <h2 className="onp-group__title" id="sunucu-durumu-h">
        Sunucu durumu
      </h2>
      <p className="ops-lead">
        Sunucudaki <code>onvizitctl health</code> denetimlerinin uyarıları; API bunları 15 dakikada bir yeniler.
        {doc.generated_at ? ` Son rapor: ${doc.generated_at}.` : ""}
        {doc.stale ? " Rapor güncel değil: sunucuda onvizitctl health komutunu çalıştırın." : ""}
      </p>
      {doc.alerts.length === 0 ? (
        <p>Uyarı yok.</p>
      ) : (
        <ul className="pod-health-list">
          {doc.alerts.map((a) => (
            <li key={a.check} data-status={a.status}>
              <strong>{a.status === "fail" ? "Acil" : "Uyarı"}</strong> {alertText(a)}
              {a.note ? <span className="pod-health-note"> {a.note}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
