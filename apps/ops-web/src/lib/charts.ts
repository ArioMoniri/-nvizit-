import type { AnomalyPoint } from "@onvizit/ui/charts/AnomalyBand";
import type { ForecastActual, ForecastPoint } from "@onvizit/ui/charts/ForecastBand";
import type { HistogramBin } from "@onvizit/ui/charts/Histogram";
import type { StackDatum } from "@onvizit/ui/charts/StackedArea";
import type { BandPoint, ForecastPt, Hist, Overview, Point } from "./types";

/** Points that have both an observation and an expected band; others cannot be drawn honestly. */
export function anomalyPoints(points: BandPoint[]): AnomalyPoint[] {
  return points.flatMap((p) =>
    p.value !== null && p.lower !== null && p.upper !== null ? [{ t: p.t, value: p.value, lower: p.lower, upper: p.upper }] : [],
  );
}

export function cumulative(points: BandPoint[]): ForecastActual[] {
  let acc = 0;
  return points.flatMap((p) => (p.value === null ? [] : [{ t: p.t, value: (acc += p.value) }]));
}

export const forecastPoints = (f: ForecastPt[]): ForecastPoint[] => f.map((p) => ({ ...p }));
export const actualPoints = (s: Point[]): ForecastActual[] => s.map((p) => ({ t: p.t, value: p.value }));

export function modeStack(rows: Overview["sessions_by_mode"]): { data: StackDatum[]; keys: string[] } {
  const keys = new Set<string>();
  const data = rows.map((r) => {
    const values: Record<string, number> = {};
    for (const [k, v] of Object.entries(r)) {
      if (k === "t" || typeof v !== "number") continue;
      keys.add(k);
      values[k] = v;
    }
    return { t: r.t, values };
  });
  const all = [...keys].sort();
  for (const d of data) for (const k of all) (d.values as Record<string, number>)[k] ??= 0;
  return { data, keys: all };
}

const HOURS = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0"));

export function latencyHeat(cells: Overview["turn_latency_heatmap"]): { rows: string[]; columns: string[]; values: (number | null)[][] } {
  const days = [...new Set(cells.map((c) => c.day))].sort();
  const values = days.map((d) => HOURS.map((_, h) => cells.find((c) => c.day === d && c.hour === h)?.p95_ms ?? null));
  const rows = days.map((d) => new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(`${d}T00:00:00Z`)));
  return { rows, columns: HOURS, values };
}

/** Closed bins only: the open-ended top bucket has no upper edge to draw. */
export function histBins(h: Hist, scale = 1): HistogramBin[] {
  return h.bins.flatMap((b) => (b.upper === null ? [] : [{ x0: b.lower * scale, x1: b.upper * scale, count: b.count }]));
}

export function percentiles(h: Hist, scale = 1) {
  const s = (v: number | null) => (v === null ? undefined : v * scale);
  return { p50: s(h.p50), p95: s(h.p95), p99: s(h.p99) };
}

export const values = (s: Point[]) => s.map((p) => p.value);
