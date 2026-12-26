"use client";
import { KpiCard, StatusBadge, type Status } from "@onvizit/ui";
import { Timeline } from "@onvizit/ui/charts/Timeline";
import { fmtDateTime, fmtDuration, fmtNumber, fmtPercent, fmtTime } from "@onvizit/ui/format";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { useRange } from "@/components/useRange";
import { departmentLabel } from "@/lib/labels";
import { ShortId } from "@/components/ShortId";
import { metaLine } from "@/lib/meta";
import { safetyHealth, safetySentence } from "@/lib/sentence";
import type { Safety } from "@/lib/types";
import { useOps } from "@/lib/useOps";

// Owner decision 145: severity is red or non-red only. Any other grade reads "KIRMIZI DEĞİL".
const LEVELS = ["RED", "NON_RED"] as const;
type Severity = "RED" | "NON_RED";
const LEVEL_TR: Record<Severity, string> = { RED: "KIRMIZI", NON_RED: "KIRMIZI DEĞİL" };
const severityOf = (level: string): Severity => (level === "RED" ? "RED" : "NON_RED");
const PROP_BADGE: Record<string, { status: Status; label: string }> = {
  pass: { status: "ok", label: "Geçti" },
  fail: { status: "alarm", label: "Kaldı" },
  unknown: { status: "neutral", label: "Sonuç yok" },
};

export function agreementRate(rows: Safety["agreement"]): number | null {
  const total = rows.reduce((a, r) => a + r.count, 0);
  if (!total) return null;
  return rows.filter((r) => r.rules_level === r.ek4_grade).reduce((a, r) => a + r.count, 0) / total;
}

export function SafetyScreen() {
  const [range, setRange] = useRange();
  const safety = useOps<Safety>("safety", { range });
  const d = safety.status === "ready" ? safety.data.data : null;
  const agree = d ? agreementRate(d.agreement) : null;
  const health = d ? safetyHealth(d) : null;
  const failing = d?.build ? health!.failed.length + health!.unknown.length : null;

  return (
    <Screen
      title="Güvenlik ve triyaj"
      meta={metaLine(safety.status === "ready" ? safety.data.updated_at : null, "Tüm bölümler", d ? `${fmtNumber(d.red_events_today.length)} KIRMIZI olay` : null)}
      range={{ value: range, onChange: setRange }}
      feedTopic="safety"
      source={safety.status === "ready" ? safety.data : null}
      focal={
        safety.status === "error"
          ? { state: "error", error: <OpsErrorBox error={safety.error} onRetry={safety.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Triyaj güvenliği",
                icon: "alert",
                tone: health?.tone,
                sentence: safetySentence(d),
                kpis: [
                  { label: "Şimdi", value: fmtNumber(d.red_events_today.length), context: "bugün KIRMIZI olay" },
                  { label: "Olağan", value: agree === null ? "—" : fmtPercent(agree), context: "kurallar ile EK-4 uyumu" },
                  { label: "Hedef", value: "%100", context: "kırmızı bayrak kapsamı" },
                ],
                chart: (
                  <Timeline
                    ariaLabel="Bugünkü KIRMIZI olaylar ve personel uyarısına kadar geçen süre"
                    items={d.red_events_today.map((e) => ({
                      id: e.session_id,
                      lane: departmentLabel(e.department),
                      label: e.rule_id ?? "KIRMIZI",
                      start: e.at,
                      end: e.time_to_staff_alert_ms === undefined ? undefined : new Date(new Date(e.at).getTime() + e.time_to_staff_alert_ms),
                      status: "alarm",
                      statusLabel: e.time_to_staff_alert_ms === undefined ? "Uyarı bekleniyor" : `Uyarı ${fmtDuration(e.time_to_staff_alert_ms)}`,
                    }))}
                    now={safety.status === "ready" ? safety.data.updated_at : undefined}
                    height={160}
                    empty={{ title: "Bugün KIRMIZI olay yok", description: "Bir kural KIRMIZI tetiklediğinde olay ve personel uyarısına kadar geçen süre burada çizilir." }}
                  />
                ),
              }
            : { state: "loading" }
      }
      kpis={
        <>
          <KpiCard className="glass"
            label="Kırmızı bayrak kapsamı"
            value={!health || health.coverageComplete === null ? "—" : health.coverageComplete ? "%100" : "Eksik"}
            context={
              health && health.missing.length
                ? `${fmtNumber(health.missing.length)} bölüm ölçülmedi`
                : health && health.failed.length
                  ? `${health.failed.join(", ")} kaldı`
                  : undefined
            }
            status={
              health && health.gateOpen !== null ? (
                <StatusBadge status={health.gateOpen ? "ok" : "alarm"} label={health.gateOpen ? "Kapı açık" : "Kapı kapalı"} size="sm" />
              ) : undefined
            }
            href="#kapsam"
          />
          <KpiCard className="glass"
            label="P1–P15"
            value={failing === null ? "—" : failing === 0 ? "Hepsi geçti" : health!.failed.length ? `${fmtNumber(health!.failed.length)} kaldı` : `${fmtNumber(failing)} sonuçsuz`}
            context={d?.build?.build_id ? `derleme ${d.build.build_id}` : "derleme bilgisi yok"}
            status={
              health && health.failed.length ? (
                <StatusBadge status="alarm" label={`Kaldı: ${health.failed.join(", ")}`} size="sm" />
              ) : health && health.unknown.length ? (
                <StatusBadge status="waiting" label="Sonuç bekleniyor" size="sm" />
              ) : undefined
            }
            href="#ozellikler"
          />
          <KpiCard className="glass" label="Eksik triyaj uyarısı" value={d ? fmtNumber(d.under_triage.length) : "—"} context="kurallar < hemşire EK-4" href="#eksik-triyaj" />
        </>
      }
    >
      <DataCard id="eksik-triyaj" title="Eksik triyaj uyarıları" meta="Kural düzeyi hemşire EK-4 derecesinin altında kaldı" state={safety} skeleton="row">
        {(s) =>
          s.under_triage.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Eksik triyaj uyarıları</caption>
              <thead>
                <tr>
                  <th scope="col">Oturum</th>
                  <th scope="col">Bölüm</th>
                  <th scope="col">Kurallar</th>
                  <th scope="col">EK-4</th>
                  <th scope="col">Zaman</th>
                </tr>
              </thead>
              <tbody>
                {s.under_triage.map((u) => (
                  <tr key={u.session_id}>
                    <th scope="row">
                      <ShortId id={u.session_id} />
                    </th>
                    <td>{departmentLabel(u.department)}</td>
                    <td>{LEVEL_TR[severityOf(u.rules_level)]}</td>
                    <td>
                      <StatusBadge status={u.ek4_grade === "RED" ? "alarm" : "waiting"} label={LEVEL_TR[severityOf(u.ek4_grade)]} size="sm" />
                    </td>
                    <td>{fmtDateTime(u.at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Bu aralıkta eksik triyaj uyarısı yok.</p>
          )
        }
      </DataCard>
      <div className="ops-row">
        <DataCard id="kapsam" title="Kırmızı bayrak kapsamı" meta="Her bölümde %100 olmalı (P6)" state={safety} skeleton="row">
          {(s) =>
            safetyHealth(s).coverage.length ? (
              <table className="ops-table">
                <caption className="ops-visually-hidden">Bölümlere göre kırmızı bayrak kapsamı</caption>
                <thead>
                  <tr>
                    <th scope="col">Bölüm</th>
                    <th scope="col" className="num">Kapsam</th>
                    <th scope="col">Durum</th>
                  </tr>
                </thead>
                <tbody>
                  {safetyHealth(s).coverage.map((c) => (
                    <tr key={c.department}>
                      <th scope="row">{departmentLabel(c.department)}</th>
                      <td className="num">{c.coverage === null ? "—" : fmtPercent(c.coverage, { digits: 1 })}</td>
                      <td>
                        <StatusBadge status={c.ok ? "ok" : "alarm"} label={c.ok ? "Tam" : c.coverage === null ? "Ölçülmedi" : "Eksik"} size="sm" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p>Kırmızı bayrak kapsamı ölçümü yok.</p>
            )
          }
        </DataCard>
        <DataCard id="ozellikler" title="Güvenlik özellikleri P1–P15" meta="Yayındaki derlemenin CI sonucu" state={safety} skeleton="row">
          {(s) =>
            s.build ? (
              <>
                <dl className="ops-kv">
                  <dt>Derleme</dt>
                  <dd>
                    <code>{s.build.build_id ?? "—"}</code>
                  </dd>
                  <dt>Commit</dt>
                  <dd>
                    <code>{s.build.commit ?? "—"}</code>
                  </dd>
                  <dt>Yayın</dt>
                  <dd>{s.build.deployed_at ? fmtDateTime(s.build.deployed_at) : "—"}</dd>
                </dl>
                <table className="ops-table">
                  <caption className="ops-visually-hidden">P1–P15 sonuçları</caption>
                  <thead>
                    <tr>
                      <th scope="col">Özellik</th>
                      <th scope="col">Sonuç</th>
                    </tr>
                  </thead>
                  <tbody>
                    {s.build.properties.map((p) => (
                      <tr key={p.id}>
                        <th scope="row">{p.id}</th>
                        <td>
                          <StatusBadge status={PROP_BADGE[p.status]?.status ?? "neutral"} label={PROP_BADGE[p.status]?.label ?? p.status} size="sm" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            ) : (
              <p>Derleme bilgisi (build-info) okunamadı ya da yapılandırılmadı.</p>
            )
          }
        </DataCard>
      </div>
      <DataCard title="Kurallar ve EK-4 uyumu" meta="Satır: kurallar motoru · sütun: hemşire EK-4" state={safety} skeleton="row">
        {(s) => {
          if (!s.agreement.length) return <p>Bu aralıkta karşılaştırılabilir EK-4 değerlendirmesi yok.</p>;
          const cell = (r: string, g: string) =>
            s.agreement
              .filter((a) => severityOf(a.rules_level) === r && severityOf(a.ek4_grade) === g)
              .reduce((n, a) => n + a.count, 0);
          return (
            <table className="ops-table">
              <caption>
                Uyum: {agreementRate(s.agreement) === null ? "—" : fmtPercent(agreementRate(s.agreement) ?? 0, { digits: 1 })} ·{" "}
                {fmtNumber(s.agreement.reduce((a, r) => a + r.count, 0))} değerlendirme
              </caption>
              <thead>
                <tr>
                  <th scope="col">Kurallar \ EK-4</th>
                  {LEVELS.map((g) => (
                    <th key={g} scope="col" className="num">
                      {LEVEL_TR[g]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {LEVELS.map((r) => (
                  <tr key={r}>
                    <th scope="row">{LEVEL_TR[r]}</th>
                    {LEVELS.map((g) => (
                      <td key={g} className="num">
                        {fmtNumber(cell(r, g))}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          );
        }}
      </DataCard>
      <DataCard title="Bugünkü KIRMIZI olaylar" meta="Personel uyarısına kadar geçen süre" state={safety} skeleton="row">
        {(s) =>
          s.red_events_today.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Bugünkü KIRMIZI olaylar</caption>
              <thead>
                <tr>
                  <th scope="col">Oturum</th>
                  <th scope="col">Bölüm</th>
                  <th scope="col">Kural</th>
                  <th scope="col">Zaman</th>
                  <th scope="col" className="num">Uyarıya kadar</th>
                </tr>
              </thead>
              <tbody>
                {s.red_events_today.map((e) => (
                  <tr key={e.session_id}>
                    <th scope="row">
                      <ShortId id={e.session_id} />
                    </th>
                    <td>{departmentLabel(e.department)}</td>
                    <td>
                      <code>{e.rule_id ?? "—"}</code>
                    </td>
                    <td>{fmtTime(e.at, { seconds: true })}</td>
                    <td className="num">{e.time_to_staff_alert_ms === undefined ? "bekleniyor" : fmtDuration(e.time_to_staff_alert_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Bugün KIRMIZI olay yok.</p>
          )
        }
      </DataCard>
    </Screen>
  );
}
