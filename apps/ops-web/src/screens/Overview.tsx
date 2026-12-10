"use client";
import { CompareTable, InlineError, KpiCard, StatusBadge } from "@onvizit/ui";
import { AnomalyBand, ForecastBand, HeatMap, Histogram, Sparkline, StackedArea } from "@onvizit/ui/charts";
import { fmtNumber, fmtTime } from "@onvizit/ui/format";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { useRange } from "@/components/useRange";
import { anomalyPoints, cumulative, histBins, latencyHeat, modeStack, percentiles, values } from "@/lib/charts";
import { departmentLabel, modeLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { overviewSentence } from "@/lib/sentence";
import { MONITOR_BADGE } from "@/lib/status";
import type { Monitor, Overview as OverviewData } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const MODE_ROLE = { voice: "indigo", typed: "teal" } as const;

export function OverviewScreen() {
  const [range, setRange] = useRange();
  const overview = useOps<OverviewData>("overview", { range });
  const monitors = useOps<Monitor[]>("monitors");
  const d = overview.status === "ready" ? overview.data.data : null;
  const mons = monitors.status === "ready" ? monitors.data.data : [];
  const alarming = mons.filter((m) => m.state === "alarm").length;
  const warning = mons.filter((m) => m.state === "warning").length;
  const lastHeat = d?.turn_latency_heatmap.at(-1);

  return (
    <Screen
      title="İzleme merkezi"
      meta={metaLine(
        overview.status === "ready" ? overview.data.updated_at : null,
        "Tüm bölümler",
        d && d.completed.now !== null ? `${fmtNumber(d.completed.now)} önvizit` : null,
      )}
      range={{ value: range, onChange: setRange }}
      source={overview.status === "ready" ? overview.data : null}
      focal={
        overview.status === "error"
          ? { state: "error", error: <InlineError reason={overview.error.message} onRetry={overview.reload} /> }
          : d
            ? {
                state: "ready",
                sentence: overviewSentence(d),
                kpis: [
                  { label: "Şimdi", value: d.completed.now === null ? "—" : fmtNumber(d.completed.now), context: "tamamlanan önvizit" },
                  { label: "Olağan", value: d.completed.usual === null ? "—" : fmtNumber(Math.round(d.completed.usual)), context: "aynı saatlerin geçmiş ortancası" },
                  { label: "Hedef", value: d.completed.target === null ? "—" : fmtNumber(d.completed.target), context: d.completed.target === null ? "hedef tanımlı değil" : "planlanan" },
                ],
                chart: (
                  <AnomalyBand
                    ariaLabel="Saatlik tamamlanan önvizit sayısı ve beklenen aralık"
                    data={anomalyPoints(d.intakes)}
                    now={d.end}
                    unit="önvizit"
                    height={220}
                    empty={{ title: "Karşılaştırılabilir veri yok", description: "Tamamlanan önvizitler ve en az bir haftalık geçmiş oluştuğunda beklenen aralık çizilir." }}
                  />
                ),
              }
            : { state: "loading" }
      }
      side={
        <>
      <DataCard id="monitorler" title="Monitörler" meta={monitors.status === "ready" ? `${mons.length} monitör · son 24 saat` : "son 24 saat"} state={monitors} skeleton="row">
        {(rows) => <MonitorTable rows={rows} />}
      </DataCard>
          <KpiCard
            label="Etkin oturum"
            value={d?.active_sessions == null ? "—" : fmtNumber(d.active_sessions)}
            context="şu anda açık"
            trend={d ? d.intakes.flatMap((p) => (p.value === null ? [] : [p.value])) : undefined}
            trendLabel="Saatlik tamamlanan önvizit eğilimi"
            href="/hasta-yuku"
          />
          <KpiCard
            label="Monitörler"
            value={monitors.status === "ready" ? `${alarming} alarm` : "—"}
            context={monitors.status === "ready" ? `${warning} uyarı · ${mons.length} kural` : "yükleniyor"}
            status={alarming ? <StatusBadge status="alarm" label="Alarm" size="sm" /> : undefined}
            href="#monitorler"
          />
          <KpiCard
            label="Tur gecikmesi p95"
            value={lastHeat ? `${fmtNumber(lastHeat.p95_ms)} ms` : "—"}
            context="son saat"
            trend={d?.turn_latency_heatmap.map((c) => c.p95_ms)}
            trendLabel="Tur gecikmesi p95 eğilimi"
            trendRole="teal"
            href="/kapasite"
          />
        </>
      }
    >
      {d && d.range === "day" ? (
        <DataCard title="Gün sonu tahmini" meta="Birikimli tamamlanan önvizit, belirsizlik aralığıyla" state={overview}>
          {(o) => (
            <ForecastBand
              ariaLabel="Gün içinde birikimli tamamlanan önvizit ve gün sonu tahmini"
              actual={cumulative(o.intakes)}
              forecast={o.forecast}
              now={o.end}
              unit="önvizit"
              empty={{ title: "Tahmin için yeterli veri yok", description: "Gün içinde en az üç saatlik ölçüm oluştuğunda tahmin çizilir." }}
            />
          )}
        </DataCard>
      ) : null}
      <div className="ops-row3">
        <DataCard title="Yönteme göre oturumlar" meta="Sesli ve yazılı başlatılan oturumlar" state={overview}>
          {(o) => {
            const { data, keys } = modeStack(o.sessions_by_mode);
            return (
              <StackedArea
                ariaLabel="Yönteme göre başlatılan oturum sayısı"
                data={data}
                series={keys.map((k) => ({ key: k, label: modeLabel(k), role: MODE_ROLE[k as keyof typeof MODE_ROLE] ?? "blue" }))}
                now={o.end}
                unit="oturum"
              />
            );
          }}
        </DataCard>
        <DataCard title="Saate göre tur gecikmesi" meta="Yanıt gönderme p95, ms" state={overview}>
          {(o) => {
            const h = latencyHeat(o.turn_latency_heatmap);
            return (
              <HeatMap
                ariaLabel="Gün ve saate göre tur gecikmesi p95, milisaniye"
                rows={h.rows}
                columns={h.columns}
                values={h.values}
                now={fmtTime(o.end).slice(0, 2)}
                unit="ms"
                rowHeader="Gün"
              />
            );
          }}
        </DataCard>
        <DataCard id="soru-suresi" title="Soru başına süre" meta="p50 · p95 · p99" state={overview}>
        {(o) => (
          <Histogram
            ariaLabel="Soru başına geçen sürenin dağılımı, saniye"
            bins={histBins(o.question_time)}
            percentiles={percentiles(o.question_time)}
            unit="sn"
            empty={{ title: "Soru süresi ölçümü yok", description: "Hastalar soruları yanıtladıkça soru başına süre dağılımı burada görünür." }}
          />
        )}
      </DataCard>
      </div>
      <DataCard title="Bölümlere göre tamamlanan önvizit" meta="Önceki eşit döneme göre değişim" state={overview} skeleton="row">
        {(o) => (
          <CompareTable
            caption="Bölümlere göre tamamlanan önvizit"
            hideCaption
            meaning="good-up"
            columns={{ label: "Bölüm", value: "Önvizit", delta: "Önceki döneme göre" }}
            deltaUnit="önvizit"
            rows={o.by_department.map((r) => ({
              id: r.department,
              label: departmentLabel(r.department),
              value: r.count,
              display: fmtNumber(r.count),
              delta: r.previous === null ? undefined : r.count - r.previous,
            }))}
          />
        )}
      </DataCard>
    </Screen>
  );
}

export function monitorCounts(rows: Monitor[]) {
  return {
    ok: rows.filter((m) => m.state === "ok").length,
    warning: rows.filter((m) => m.state === "warning").length,
    alarm: rows.filter((m) => m.state === "alarm").length,
    unknown: rows.filter((m) => m.state === "unknown").length,
  };
}

const fmtMonitorValue = (m: Monitor) =>
  m.value === null ? "—" : m.kind === "slo" ? `%${fmtNumber(m.value * 100, { digits: 2 })}` : `${fmtNumber(m.value)} etkin`;

export function MonitorTable({ rows }: { rows: Monitor[] }) {
  if (!rows.length) {
    return <p>Tanımlı SLO veya alarm kuralı bulunamadı. Prometheus kuralları yüklendiğinde burada listelenir.</p>;
  }
  const c = monitorCounts(rows);
  const total = rows.length;
  return (
    <>
      <div className="ops-statusbar" aria-hidden="true">
        {(["ok", "warning", "alarm", "unknown"] as const).map((k) =>
          c[k] ? <span key={k} data-state={k} style={{ flexGrow: c[k] / total }} /> : null,
        )}
      </div>
      <p className="ops-statuscount">
        <span data-state="ok">{c.ok} OK</span> · <span data-state="warning">{c.warning} uyarı</span> ·{" "}
        <span data-state="alarm">{c.alarm} alarm</span>
        {c.unknown ? <> · <span>{c.unknown} veri yok</span></> : null}
      </p>
      <table className="ops-table ops-monitors">
        <caption className="ops-visually-hidden">Monitörler: ad, eşik, son 24 saat, değer ve durum</caption>
        <thead className="ops-visually-hidden">
          <tr>
            <th scope="col">Ad ve eşik</th>
            <th scope="col">Son 24 saat</th>
            <th scope="col">Değer</th>
            <th scope="col">Durum</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => {
            const b = MONITOR_BADGE[m.state];
            return (
              <tr key={m.id}>
                <th scope="row">
                  {m.summary ?? m.name}
                  <div className="ops-sub">
                    {m.kind === "slo" ? "SLO" : "Alarm"} · eşik{" "}
                    <code className="ops-monitor-threshold" title={m.threshold}>
                      {m.threshold}
                    </code>
                  </div>
                </th>
                <td className="ops-monitor-spark">
                  {m.series.length > 1 ? (
                    <Sparkline data={values(m.series)} ariaLabel={`${m.name} son 24 saat`} width={64} height={24} area={false} role={m.state === "alarm" ? "red" : m.state === "warning" ? "orange" : "green"} />
                  ) : (
                    <span className="ops-sub">veri yok</span>
                  )}
                </td>
                <td className="num">{fmtMonitorValue(m)}</td>
                <td>
                  <StatusBadge status={b.status} label={b.label} size="sm" />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
