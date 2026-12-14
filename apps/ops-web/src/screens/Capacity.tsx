"use client";
import { KpiCard, StatusBadge } from "@onvizit/ui";
import { ForecastBand } from "@onvizit/ui/charts/ForecastBand";
import { Sparkline } from "@onvizit/ui/charts/Sparkline";
import { fmtNumber, fmtPercent, fmtTime } from "@onvizit/ui/format";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { TrendPanels } from "@/components/TrendPanels";
import { Screen } from "@/components/Screen";
import { useRange } from "@/components/useRange";
import { actualPoints, values } from "@/lib/charts";
import { laneLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { sloSentence } from "@/lib/sentence";
import { MONITOR_BADGE } from "@/lib/status";
import type { Slo } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const pct = (v: number | null, digits = 1) => (v === null ? "—" : fmtPercent(v, { digits }));
const num = (v: number | null, digits = 1) => (v === null ? "—" : fmtNumber(v, { digits }));

export function CapacityScreen() {
  const [range, setRange] = useRange();
  const slo = useOps<Slo>("slo", { range });
  const d = slo.status === "ready" ? slo.data.data : null;
  const f = d?.focal ?? null;
  const current = f && f.burn_rate_1h !== null ? 1 - f.burn_rate_1h * (1 - f.objective) : null;

  return (
    <Screen
      title="Kapasite ve SLO"
      meta={metaLine(slo.status === "ready" ? slo.data.updated_at : null, "Tüm servisler", d ? `${d.slos.length} SLO` : null)}
      range={{ value: range, onChange: setRange }}
      source={slo.status === "ready" ? slo.data : null}
      focal={
        slo.status === "error"
          ? { state: "error", error: <OpsErrorBox error={slo.error} onRetry={slo.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Zamanında önvizit",
                icon: "clock",
                sentence: sloSentence(d),
                kpis: [
                  { label: "Şimdi", value: pct(current), context: "son 1 saat" },
                  { label: "Olağan", value: pct(f?.value ?? null), context: "28 günlük pencere" },
                  { label: "Hedef", value: f ? fmtPercent(f.objective, { digits: 1 }) : "—", context: d.focal_id },
                ],
                chart: (
                  <ForecastBand
                    ariaLabel="Zamanında önvizit oranı (yüzde) ve kısa vadeli tahmin"
                    actual={actualPoints(f?.series ?? []).map((p) => ({ ...p, value: p.value * 100 }))}
                    forecast={(f?.forecast ?? []).map((p) => ({ ...p, value: p.value * 100, lower: p.lower * 100, upper: Math.min(100, p.upper * 100) }))}
                    thresholds={f ? [{ value: f.objective * 100, label: "Hedef", valueLabel: fmtPercent(f.objective, { digits: 1 }), style: "dashed", role: "ink" }] : []}
                    now={slo.status === "ready" ? slo.data.updated_at : undefined}
                    unit=""
                    height={220}
                    empty={{ title: "SLO ölçümü yok", description: `${d.focal_id} SLO kaydı Prometheus'ta oluştuğunda oran ve tahmin burada çizilir.` }}
                  />
                ),
              }
            : { state: "loading" }
      }
      kpis={
        <>
          <KpiCard className="glass"
            label="Kalan hata bütçesi"
            icon="alert"
            tone={f?.state === "alarm" ? "red" : f?.state === "warning" ? "orange" : "green"}
            meta="28 gün"
            value={pct(f?.error_budget_left ?? null, 0)}
            context="28 gün"
            status={f ? <StatusBadge status={MONITOR_BADGE[f.state].status} label={MONITOR_BADGE[f.state].label} size="sm" /> : undefined}
            href="#slo-tablosu"
          />
          <KpiCard className="glass" label="Yanma hızı" icon="spark" meta="1 saat" value={num(f?.burn_rate_1h ?? null)} unit="×" context={`6 saatte ${num(f?.burn_rate_6h ?? null)}×`} href="#slo-tablosu" />
          <KpiCard className="glass"
            label="Ses tanıma RTF p95"
            icon="mic"
            value={num(d?.stt_rtf.p95 ?? null, 2)}
            context={d ? `hedef ≤ ${fmtNumber(d.stt_rtf.target_max, { digits: 1 })}` : undefined}
            trend={d ? values(d.stt_rtf.series) : undefined}
            trendLabel="Ses tanıma gerçek zaman katsayısı eğilimi"
            trendRole="teal"
            href="#stt"
          />
          <KpiCard className="glass"
            label="Sıralayıcı geri dönüş"
            icon="retry"
            value={pct(d?.ranker_fallback.rate ?? null)}
            context="statik sıraya dönülen kararlar"
            trend={d ? values(d.ranker_fallback.series) : undefined}
            trendLabel="Sıralayıcı geri dönüş oranı eğilimi"
            trendRole="orange"
            href="#siralayici"
          />
        </>
      }
    >
      <TrendPanels panels={["api_latency", "error_rate"]} />
      <DataCard id="slo-tablosu" title="Tüm SLO'lar" meta="28 günlük pencere, yanma hızı 1 sa / 6 sa" state={slo} skeleton="row">
        {(s) =>
          s.slos.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">SLO listesi</caption>
              <thead>
                <tr>
                  <th scope="col">SLO</th>
                  <th scope="col" className="num">Hedef</th>
                  <th scope="col" className="num">Gerçekleşen</th>
                  <th scope="col" className="num">Kalan bütçe</th>
                  <th scope="col" className="num">Yanma 1 sa</th>
                  <th scope="col">Durum</th>
                </tr>
              </thead>
              <tbody>
                {s.slos.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      <code>{r.id}</code>
                    </th>
                    <td className="num">{fmtPercent(r.objective, { digits: 1 })}</td>
                    <td className="num">{pct(r.value, 2)}</td>
                    <td className="num">{pct(r.error_budget_left, 0)}</td>
                    <td className="num">{num(r.burn_rate_1h)}</td>
                    <td>
                      <StatusBadge status={MONITOR_BADGE[r.state].status} label={MONITOR_BADGE[r.state].label} size="sm" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Prometheus’ta SLO kaydı yok. SLO kuralları yüklendiğinde burada listelenir.</p>
          )
        }
      </DataCard>
      <div className="ops-row">
        <DataCard id="slo-kart" title="SLO" meta={d?.focal_id ?? "28 gün"} state={slo}>
          {(x) =>
            x.focal ? (
              <>
                <p className="ops-sub">Zamanında önvizit · hedef {fmtPercent(x.focal.objective, { digits: 1 })}</p>
                <p className="ops-bignum">{pct(x.focal.value, 2)}</p>
                <p className="ops-sub">Kalan hata bütçesi · {pct(x.focal.error_budget_left, 0)}</p>
                <div
                  className="ops-budgetbar"
                  data-tone={x.focal.state === "ok" ? "ok" : x.focal.state}
                  role="img"
                  aria-label={`Kalan hata bütçesi ${pct(x.focal.error_budget_left, 0)}`}
                >
                  <span style={{ width: `${Math.max(0, Math.min(1, x.focal.error_budget_left ?? 0)) * 100}%` }} />
                </div>
                {x.focal.series.length > 1 ? (
                  <Sparkline data={values(x.focal.series)} ariaLabel="Zamanında önvizit oranı eğilimi" width={300} height={56} area={false} role="green" />
                ) : null}
                <p className="ops-sub">
                  Yanma hızı {num(x.focal.burn_rate_1h)}× (1 sa) · {num(x.focal.burn_rate_6h)}× (6 sa)
                  {x.focal.burn_rate_6h !== null ? (x.focal.burn_rate_6h <= 1 ? " · bütçe dönem sonuna kadar yetiyor." : " · bu hızla bütçe dönem sonundan önce biter.") : ""}
                </p>
              </>
            ) : (
              <p>{x.focal_id} SLO kaydı Prometheus’ta yok.</p>
            )
          }
        </DataCard>
        <DataCard id="gecikme" title="En yavaş hatlar" meta="p95 · hat bütçeleri sorgu kataloğundan" state={slo} skeleton="row">
          {(x) => {
            const rows = x.lanes.filter((l) => l.p95_ms !== null).sort((a, b) => (b.p95_ms ?? 0) - (a.p95_ms ?? 0));
            if (!rows.length) return <p>Bu aralıkta model gecikmesi ölçümü yok.</p>;
            const top = Math.max(...rows.map((r) => r.p95_ms ?? 0));
            return (
              <ol className="ops-ranked" aria-label="Hatlara göre p95 gecikme, yüksekten düşüğe">
                {rows.map((l) => {
                  const over = l.budget_ms !== null && (l.p95_ms ?? 0) > l.budget_ms;
                  return (
                    <li key={l.lane}>
                      <div className="ops-ranked__row">
                        <span>
                          {laneLabel(l.lane)}
                          {l.budget_ms !== null ? ` · bütçe ${fmtNumber(l.budget_ms)} ms` : ""}
                        </span>
                        <span>
                          {fmtNumber(l.p95_ms ?? 0)} ms{over ? " · bütçe aşıldı" : ""}
                        </span>
                      </div>
                      <div className="ops-ranked__bar" data-over={over} aria-hidden="true">
                        <span style={{ width: `${((l.p95_ms ?? 0) / top) * 100}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ol>
            );
          }}
        </DataCard>
      </div>
      <div className="ops-row">
        <DataCard id="stt" title="Ses tanıma gerçek zaman katsayısı" meta="p50 · p95; 1,0 üstü gerçek zamandan yavaş" state={slo}>
          {(s) => (
            <>
              <dl className="ops-kv">
                <dt>p50</dt>
                <dd>{num(s.stt_rtf.p50, 2)}</dd>
                <dt>p95</dt>
                <dd>{num(s.stt_rtf.p95, 2)}</dd>
              </dl>
              {s.stt_rtf.series.length > 1 ? (
                <Sparkline data={values(s.stt_rtf.series)} ariaLabel="Ses tanıma RTF p95 eğilimi" width={280} height={48} role="teal" />
              ) : null}
            </>
          )}
        </DataCard>
        <DataCard id="siralayici" title="Sıralayıcı geri dönüşleri" meta="Nedenlerine göre" state={slo} skeleton="row">
          {(s) =>
            s.ranker_fallback.by_reason.length ? (
              <table className="ops-table">
                <caption className="ops-visually-hidden">Sıralayıcı geri dönüş nedenleri</caption>
                <thead>
                  <tr>
                    <th scope="col">Neden</th>
                    <th scope="col" className="num">Sayı</th>
                  </tr>
                </thead>
                <tbody>
                  {s.ranker_fallback.by_reason.map((r) => (
                    <tr key={r.reason}>
                      <th scope="row">
                        <code>{r.reason}</code>
                      </th>
                      <td className="num">{fmtNumber(r.count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p>Bu aralıkta sıralayıcı statik sıraya dönmedi.</p>
            )
          }
        </DataCard>
      </div>
      <DataCard title="Yavaş model çağrıları" meta="Tempo · sorgu kataloğundaki gecikme eşiğini aşan izler" state={slo} skeleton="row" source="tempo">
        {(s) =>
          s.slow_traces.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Gecikme eşiğini aşan model çağrısı izleri</caption>
              <thead>
                <tr>
                  <th scope="col">İz</th>
                  <th scope="col">Servis</th>
                  <th scope="col" className="num">Süre</th>
                  <th scope="col">Başlangıç</th>
                </tr>
              </thead>
              <tbody>
                {s.slow_traces.map((t) => (
                  <tr key={t.trace_id}>
                    <th scope="row">
                      <code>{t.trace_id}</code>
                      <div className="ops-sub">{t.root}</div>
                    </th>
                    <td>{t.service ?? "—"}</td>
                    <td className="num">{t.duration_ms === null ? "—" : `${fmtNumber(t.duration_ms)} ms`}</td>
                    <td>{t.start ? fmtTime(t.start, { seconds: true }) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Bu aralıkta yavaş model çağrısı izi yok (Tempo).</p>
          )
        }
      </DataCard>
    </Screen>
  );
}
