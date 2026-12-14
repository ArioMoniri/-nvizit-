"use client";
import { KpiCard, StatusBadge, type Status } from "@onvizit/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { metaLine } from "@/lib/meta";
import type { Sentence } from "@/lib/sentence";
import type { ErrorIssue, Errors } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const LEVEL: Record<string, { status: Status; label: string }> = {
  fatal: { status: "alarm", label: "Kritik" },
  error: { status: "alarm", label: "Hata" },
  warning: { status: "waiting", label: "Uyarı" },
  info: { status: "info", label: "Bilgi" },
  debug: { status: "neutral", label: "Ayrıntı" },
};

const level = (l: string) => LEVEL[l] ?? { status: "neutral" as Status, label: l };
const when = (t: string | null) => (t ? fmtDateTime(t) : "—");

export function errorsSentence(d: Errors): Sentence {
  if (!d.configured) return ["Hata izleme bağlantısı kurulmamış."];
  if (!d.issues.length) return ["Son kayıtlarda hata yok."];
  const top = d.issues.reduce((a, b) => (b.count > a.count ? b : a));
  return [
    "Son kayıtlarda ",
    { text: `${fmtNumber(d.issues.length)} hata türü`, tone: "orange" },
    " var; en sık görülen ",
    { text: top.title, tone: "accent" },
    ` (${fmtNumber(top.count)} kez).`,
  ];
}

/** Recent error-tracking issues (GlitchTip), read server-side; the token never reaches the browser. */
export function ErrorsScreen() {
  const errors = useOps<Errors>("errors");
  const d = errors.status === "ready" ? errors.data.data : null;
  const total = d ? d.issues.reduce((n, i) => n + i.count, 0) : 0;
  return (
    <Screen
      title="Hatalar"
      meta={metaLine(errors.status === "ready" ? errors.data.updated_at : null, "API, hasta ekranı, izleme merkezi", d?.configured ? `${fmtNumber(d.issues.length)} hata türü` : null)}
      primary={
        d?.link ? (
          <a className="ov-btn ov-btn--primary ov-btn--md ops-primary" href={d.link} target="_blank" rel="noopener noreferrer">
            <span className="ov-btn__label">GlitchTip&apos;te aç</span>
          </a>
        ) : undefined
      }
      source={errors.status === "ready" ? errors.data : null}
      focal={
        errors.status === "error"
          ? { state: "error", error: <OpsErrorBox error={errors.error} onRetry={errors.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Hata izleme",
                icon: "alert",
                tone: d.configured && d.issues.length ? "orange" : "accent",
                sentence: errorsSentence(d),
                kpis: d.configured
                  ? [
                      { label: "Hata türü", value: fmtNumber(d.issues.length), context: "son kayıtlar" },
                      { label: "Toplam olay", value: fmtNumber(total), context: "bu türlerde" },
                      { label: "Servis", value: fmtNumber(new Set(d.issues.map((i) => i.service ?? "—")).size), context: "hata gönderen" },
                    ]
                  : undefined,
                chart: d.configured ? undefined : (
                  <p>
                    Servisler hatalarını GlitchTip&apos;e gönderir; bu ekran listeyi sunucu tarafında GlitchTip API&apos;sinden okur. Okuma anahtarı
                    (GLITCHTIP_API_TOKEN) OpenBao&apos;ya yazılıp GLITCHTIP_ORG ayarlandığında son hatalar burada görünür.
                  </p>
                ),
              }
            : { state: "loading" }
      }
      side={<KpiCard className="glass" label="Toplam olay" icon="alert" value={d?.configured ? fmtNumber(total) : "—"} context="listelenen hata türlerinde" href="#son-hatalar" />}
    >
      <DataCard id="son-hatalar" title="Son hatalar" meta="Başlık yalnızca hata türüdür; ileti, istek ve kullanıcı bilgisi gönderilmez" state={errors} skeleton="row">
        {(e) => (e.configured ? <IssueTable issues={e.issues} /> : <p>Hata izleme bağlantısı kurulmadığı için liste okunamıyor.</p>)}
      </DataCard>
    </Screen>
  );
}

function IssueTable({ issues }: { issues: ErrorIssue[] }) {
  if (!issues.length) return <p>Son kayıtlarda hata yok. Servisler hata gönderdiğinde burada listelenir.</p>;
  return (
    <div className="ops-table-scroll" role="region" aria-label="Son hatalar tablosu" tabIndex={0}>
      <table className="ops-table">
        <caption className="ov-sr-only">Son hatalar</caption>
        <thead>
          <tr>
            <th scope="col">Hata</th>
            <th scope="col">Sayı</th>
            <th scope="col">İlk görülme</th>
            <th scope="col">Son görülme</th>
            <th scope="col">Düzey</th>
            <th scope="col">Servis</th>
            <th scope="col">Sürüm</th>
          </tr>
        </thead>
        <tbody>
          {issues.map((i) => {
            const l = level(i.level);
            return (
              <tr key={i.id}>
                <th scope="row">
                  {i.link ? (
                    <a href={i.link} target="_blank" rel="noopener noreferrer">
                      {i.title}
                    </a>
                  ) : (
                    i.title
                  )}
                  {i.culprit ? <span className="ops-health__since"> {i.culprit}</span> : null}
                </th>
                <td>{fmtNumber(i.count)}</td>
                <td>{when(i.first_seen)}</td>
                <td>{when(i.last_seen)}</td>
                <td>
                  <StatusBadge status={l.status} label={l.label} size="sm" />
                </td>
                <td>{i.service ?? "—"}</td>
                <td>{i.release ? <code title={i.release}>{i.release.slice(0, 12)}</code> : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
