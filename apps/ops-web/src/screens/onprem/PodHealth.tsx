"use client";

/**
 * The pod's own health in the admin panel (`/admin/v1/telemetry/pod-health`): the warnings of
 * `onvizitctl health`, which the API renews every 15 minutes, so nobody has to watch the server's terminal.
 *
 * - `PodHealthBanner`: one line at the top of every page when something needs attention (disk, backups,
 *   the clock, a certificate, a process down, a migration pending ...), with a link to the list. Read once
 *   when a page opens; it never polls (a poll would keep an unattended session alive).
 * - `PodHealthSection`: the whole list on the Bağlantılar page, and the retention rounds' last runs.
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
  last_ok_at?: string;
  hours_since?: number;
  interval_s?: number;
};

/** One retention round (`retention.<job>` of `onvizitctl health`): when it last ran without an error. */
export type PodJob = {
  job: string;
  status: "ok" | "warn" | "fail" | "skipped";
  code: string;
  last_ok_at?: string;
  last_run_at?: string;
  hours_since?: number;
  interval_s?: number;
  outcome?: string;
  deleted?: number;
  reason?: string;
};

export type PodHealthDoc = {
  configured: boolean;
  status?: "ok" | "warn" | "fail" | "unknown";
  generated_at?: string | null;
  stale?: boolean;
  alerts: PodAlert[];
  jobs?: PodJob[];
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
  retention: "Saklama süresi (silme işi)",
  other: "Diğer",
};

/** The retention rounds by job, as the panel names them. */
export const JOB_TR: Record<string, string> = {
  research: "Araştırma kayıtları",
  traces: "Konuşma izleri ve satır bildirimleri",
  session_clips: "Oturum için üretilen ses klipleri",
};

/** How a retention round stands: never ran, overdue, its last round failed, or when it last ran. */
export function jobText(j: Pick<PodJob, "code" | "hours_since" | "last_ok_at" | "reason">): string {
  if (j.code === "never_ran") return "hiç çalışmadı";
  if (j.code === "never_succeeded") return "hiç hatasız çalışmadı";
  if (j.code === "not_scheduled") return "bu kurulumda çalışmıyor";
  if (j.code === "unreadable") return "son çalışma kaydı okunamadı";
  const when = typeof j.hours_since === "number" ? `son hatasız çalışma ${j.hours_since} saat önce` : "";
  if (j.code === "overdue") return `gecikti${when ? `: ${when}` : ""}`;
  if (j.code === "last_round_failed") return `son çalışma hata verdi${when ? `; ${when}` : ""}`;
  return when || (j.last_ok_at ?? j.code);
}

/** One line per alert: its kind, and the most telling number or the note. */
export function alertText(a: PodAlert): string {
  const kind = KIND_TR[a.kind] ?? KIND_TR.other;
  if (a.kind === "retention") {
    const job = a.check.replace(/^retention\./, "");
    return `${kind} (${JOB_TR[job] ?? job}): ${jobText(a)}`;
  }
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
      {doc.jobs && doc.jobs.length > 0 ? (
        <>
          <h3 className="onp-group__title">Saklama süresi işleri</h3>
          <ul className="pod-health-list pod-health-jobs">
            {doc.jobs.map((j) => (
              <li key={j.job} data-status={j.status}>
                <strong>{JOB_TR[j.job] ?? j.job}</strong>: {jobText(j)}
                {j.last_ok_at ? <span className="pod-health-note"> ({j.last_ok_at})</span> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}
