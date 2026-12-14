"use client";
import { SegmentedControl, type ColorRole } from "@onvizit/ui";
import { TimeSeries } from "@onvizit/ui/charts/TimeSeries";
import { fmtNumber } from "@onvizit/ui/format";
import { useState } from "react";
import { DataCard } from "@/components/DataCard";
import type { TimeSeriesData, TsPanel, TsRange } from "@/lib/types";
import { useOps } from "@/lib/useOps";

export const TS_RANGE_OPTIONS: ReadonlyArray<{ value: TsRange; label: string }> = [
  { value: "1h", label: "1 saat" },
  { value: "24h", label: "24 saat" },
  { value: "7d", label: "7 gün" },
];

/** One colour per series key on every screen: p50/p95, active/started, and services in the error-rate panel. */
const ROLE: Record<string, ColorRole> = {
  p50: "teal",
  p95: "orange",
  active: "indigo",
  started: "teal",
  api: "blue",
  inference: "pink",
  metrics: "brown",
  "patient-web": "green",
  "ops-web": "indigo",
};

const pct = new Intl.NumberFormat("tr-TR", { style: "percent", maximumFractionDigits: 2 });

const PANEL: Record<TsPanel, { title: string; meta: string; aria: string; area: boolean; format: (v: number) => string; empty: { title: string; description: string } }> = {
  api_latency: {
    title: "API gecikmesi",
    meta: "İstek süresi p50 ve p95, milisaniye",
    aria: "API istek süresi, p50 ve p95, milisaniye",
    area: false,
    format: (v) => `${fmtNumber(Math.round(v))} ms`,
    empty: { title: "Bu aralıkta API isteği ölçülmedi", description: "API istek aldıkça p50 ve p95 gecikme burada çizilir." },
  },
  error_rate: {
    title: "Hata oranı",
    meta: "Sunucu hatası (5xx) veren isteklerin oranı, servise göre",
    aria: "Servislere göre sunucu hatası veren isteklerin oranı",
    area: false,
    format: (v) => pct.format(v),
    empty: { title: "Bu aralıkta istek ölçülmedi", description: "Servisler istek aldıkça hata oranı burada çizilir; istek yoksa oran hesaplanamaz." },
  },
  sessions: {
    title: "Oturumlar",
    meta: "Etkin ve başlatılan hasta oturumları",
    aria: "Etkin ve başlatılan hasta oturumu sayısı",
    area: true,
    format: (v) => fmtNumber(Math.round(v * 10) / 10),
    empty: { title: "Bu aralıkta oturum ölçümü yok", description: "Hastalar önvizit başlattıkça oturum sayıları burada çizilir." },
  },
};

function Panel({ panel, range }: { panel: TsPanel; range: TsRange }) {
  const state = useOps<TimeSeriesData>("timeseries", { panel, range });
  const p = PANEL[panel];
  return (
    <DataCard title={p.title} meta={p.meta} state={state}>
      {(d) => (
        <TimeSeries
          ariaLabel={p.aria}
          series={d.series.map((s) => ({ key: s.key, label: s.label_tr || s.key, role: ROLE[s.key], points: s.points }))}
          area={p.area}
          formatValue={p.format}
          height={200}
          empty={p.empty}
        />
      )}
    </DataCard>
  );
}

/** Grafana-style trend charts from fixed, server-side Prometheus queries, with a shared 1 saat / 24 saat / 7 gün selector. */
export function TrendPanels({ panels }: { panels: ReadonlyArray<TsPanel> }) {
  const [range, setRange] = useState<TsRange>("24h");
  return (
    <section className="ops-trends" aria-label="Eğilim grafikleri">
      <div className="ops-trends__bar">
        <p className="ops-trends__title">Eğilimler</p>
        <div className="ops-range glass-pill">
          <SegmentedControl<TsRange> label="Grafik aralığı" options={TS_RANGE_OPTIONS} value={range} onChange={setRange} />
        </div>
      </div>
      <div className={panels.length >= 3 ? "ops-row3" : panels.length === 2 ? "ops-row" : "ops-trends__one"}>
        {panels.map((panel) => (
          <Panel key={panel} panel={panel} range={range} />
        ))}
      </div>
    </section>
  );
}
