/* Deterministic fixture series for stories, tests and visual baselines. Never imported from src/. */
import type { AnomalyPoint, ChartEvent, ForecastActual, ForecastPoint, ForecastThreshold, StackDatum, HistogramBin, TimelineItem, FunnelStep } from "../../src/charts";
import type { FeedEvent, CompareRow } from "../../src";

export const NOW = new Date("2026-12-09T11:20:00Z"); // 14:20 Istanbul

function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

const hour = 3600_000;

export function anomalySeries(): AnomalyPoint[] {
  const r = rng(7);
  return Array.from({ length: 24 }, (_, i) => {
    const t = new Date(NOW.getTime() - (23 - i) * hour);
    const base = 40 + 18 * Math.sin((i / 24) * Math.PI * 2 - 1.2);
    const value = i === 17 ? base + 26 : i === 9 ? base - 19 : base + (r() - 0.5) * 8;
    return { t, value: Math.round(value * 10) / 10, lower: Math.round((base - 9) * 10) / 10, upper: Math.round((base + 9) * 10) / 10 };
  });
}

export function forecastSeries(): { actual: ForecastActual[]; forecast: ForecastPoint[] } {
  const r = rng(11);
  const actual = Array.from({ length: 10 }, (_, i) => ({ t: new Date(NOW.getTime() - (9 - i) * hour), value: Math.round(20 + i * 2.2 + (r() - 0.5) * 4) }));
  const last = actual[actual.length - 1]!.value;
  const forecast = Array.from({ length: 6 }, (_, i) => {
    const v = last + (i + 1) * 1.8;
    const spread = 2 + i * 1.6;
    return { t: new Date(NOW.getTime() + (i + 1) * hour), value: Math.round(v), lower: Math.round(v - spread), upper: Math.round(v + spread) };
  });
  return { actual, forecast };
}

export const stackSeries = [
  { key: "voice", label: "Sesli" },
  { key: "text", label: "Yazılı" },
  { key: "assisted", label: "Personel destekli" },
];

export function stackData(): StackDatum[] {
  const r = rng(3);
  return Array.from({ length: 12 }, (_, i) => ({
    t: new Date(NOW.getTime() - (11 - i) * hour),
    values: { voice: Math.round(8 + i * 0.8 + r() * 4), text: Math.round(4 + r() * 3), assisted: Math.round(1 + r() * 2) },
  }));
}

export const heatRows = ["Pzt", "Sal", "Çar", "Per", "Cum"];
export const heatCols = ["08", "09", "10", "11", "12", "13", "14", "15", "16", "17"];
export function heatValues(): (number | null)[][] {
  const r = rng(5);
  return heatRows.map((_, i) => heatCols.map((_, j) => (i === 4 && j > 6 ? null : Math.round(5 + 20 * Math.exp(-((j - 3) ** 2) / 8) + r() * 6))));
}

export function histogramBins(): HistogramBin[] {
  const counts = [2, 9, 24, 41, 38, 27, 16, 9, 5, 3, 2, 1];
  return counts.map((count, i) => ({ x0: i * 100, x1: (i + 1) * 100, count }));
}
export const histogramPercentiles = { p50: 380, p95: 820, p99: 1040 };

export function timelineItems(): TimelineItem[] {
  const m = 60_000;
  const t = (min: number) => new Date(NOW.getTime() + min * m);
  return [
    { id: "a", lane: "Kiosk 1", label: "Görüşme 3F2A", start: t(-110), end: t(-92), status: "ok", statusLabel: "Tamamlandı" },
    { id: "b", lane: "Kiosk 1", label: "Görüşme 9C1D", start: t(-80), end: t(-58), status: "ok", statusLabel: "Tamamlandı" },
    { id: "c", lane: "Kiosk 1", label: "Görüşme 77B0", start: t(-14), status: "action", statusLabel: "Sürüyor" },
    { id: "d", lane: "Kiosk 2", label: "Görüşme 1A0E", start: t(-100), end: t(-71), status: "waiting", statusLabel: "Hekim onayı bekliyor" },
    { id: "e", lane: "Kiosk 2", label: "Görüşme 52E9", start: t(-45), end: t(-30), status: "alarm", statusLabel: "Kırmızı bayrak" },
    { id: "f", lane: "Kiosk 3", label: "Bakım", start: t(-120), end: t(-60), status: "archive", statusLabel: "Bakım" },
  ];
}

export const funnelSteps: FunnelStep[] = [
  { label: "Kioska geldi", value: 412 },
  { label: "Onay verdi", value: 388 },
  { label: "Görüşmeyi bitirdi", value: 341 },
  { label: "Özeti onayladı", value: 326 },
  { label: "Hekim okudu", value: 301 },
];

export function feedEvents(): FeedEvent[] {
  const m = 60_000;
  return [
    { id: "1", at: new Date(NOW.getTime() - 2 * m), title: "Görüşme 77B0 başladı", detail: "Kiosk 1 · Dahiliye", status: "action", statusLabel: "Sürüyor" },
    { id: "2", at: new Date(NOW.getTime() - 9 * m), title: "Kırmızı bayrak: göğüs ağrısı", detail: "Kiosk 2 · Personel çağrıldı", status: "alarm", statusLabel: "Alarm" },
    { id: "3", at: new Date(NOW.getTime() - 21 * m), title: "Özet hekime iletildi", detail: "Görüşme 9C1D", status: "ok", statusLabel: "Tamamlandı", href: "#9c1d" },
    { id: "4", at: new Date(NOW.getTime() - 48 * m), title: "Kiosk 3 bakım modunda", status: "archive", statusLabel: "Bakım" },
  ];
}

export const compareRows: CompareRow[] = [
  { id: "dahiliye", label: "Dahiliye", sublabel: "3 kiosk", value: 0.86, display: "%86", previous: "%82", delta: 4, status: "ok" },
  { id: "kardiyoloji", label: "Kardiyoloji", sublabel: "2 kiosk", value: 0.78, display: "%78", previous: "%81", delta: -3, status: "ok" },
  { id: "noroloji", label: "Nöroloji", sublabel: "1 kiosk", value: 0.71, display: "%71", previous: "%71", delta: 0, status: "waiting" },
  { id: "ortopedi", label: "Ortopedi", sublabel: "1 kiosk", value: 0.58, display: "%58", previous: "%65", delta: -7, status: "alarm" },
];

export function anomalyEvents(): ChartEvent[] {
  return [{ t: new Date(NOW.getTime() - 15 * hour), label: "Sürüm 2.4", role: "indigo" }];
}

export const forecastThresholds: ForecastThreshold[] = [{ value: 48, label: "Kapasite 48", style: "dashed", role: "red" }];

export const sparkTrend = [31, 33, 32, 36, 35, 39, 42];

export const timeSeriesSeries = [
  { key: "p50", label: "p50 (ortanca)" },
  { key: "p95", label: "p95" },
];

/** Two latency lines over the last 24 hours; p95 has one gap (null). */
export function timeSeries() {
  const hour = 3600_000;
  return timeSeriesSeries.map((s, si) => ({
    ...s,
    points: Array.from({ length: 24 }, (_, i) => ({
      t: new Date(NOW.getTime() - (23 - i) * hour),
      value: si === 1 && i === 5 ? null : (si === 0 ? 40 : 180) + (i % 5) * (si === 0 ? 2 : 30),
    })),
  }));
}
