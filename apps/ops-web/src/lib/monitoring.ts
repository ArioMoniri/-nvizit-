/**
 * The admin panel's monitoring: the time ranges and refresh choices of the dashboard, the steps each range is
 * read at, and the answers of `/admin/v1/metrics/series` and `/admin/v1/endpoints/calls`.
 */
import type { ColorRole } from "@onvizit/ui";

export type RangePreset = "1h" | "24h" | "7d" | "30d" | "custom";
export type Refresh = "off" | "30s" | "1m" | "5m";

export const RANGE_PRESETS: ReadonlyArray<{ value: RangePreset; label: string }> = [
  { value: "1h", label: "1 sa" },
  { value: "24h", label: "24 sa" },
  { value: "7d", label: "7 gün" },
  { value: "30d", label: "30 gün" },
  { value: "custom", label: "Özel" },
];

/** What a range is compared with: the same length just before it (owner decision 150: a change names its comparison). */
export type Comparison = { current: string; previous: string; /** "dünden" */ from: string; /** "dün" */ name: string; /** "dünle" */ with: string };
export const COMPARISON: Record<RangePreset, Comparison> = {
  "1h": { current: "Son 1 sa", previous: "Önceki saat", from: "önceki saatten", name: "önceki saat", with: "önceki saatle" },
  "24h": { current: "Bugün", previous: "Dün", from: "dünden", name: "dün", with: "dünle" },
  "7d": { current: "Bu hafta", previous: "Geçen hafta", from: "geçen haftadan", name: "geçen hafta", with: "geçen haftayla" },
  "30d": { current: "Son 30 gün", previous: "Önceki 30 gün", from: "önceki 30 günden", name: "önceki 30 gün", with: "önceki 30 günle" },
  custom: { current: "Bu aralık", previous: "Önceki aralık", from: "önceki aralıktan", name: "önceki aralık", with: "önceki aralıkla" },
};

/** The range of the same length just before `r`. */
export function previousRange(r: TimeRange): TimeRange {
  const span = r.to.getTime() - r.from.getTime();
  return { from: new Date(r.from.getTime() - span), to: new Date(r.from.getTime()) };
}

/** "dünden 9 fazla", "dünden 3 az", "dünle aynı": the change of a count against the previous period. */
export function countChange(current: number, previous: number, c: Comparison, fmt: (n: number) => string): string {
  const d = Math.round(current) - Math.round(previous);
  if (d === 0) return `${c.with} aynı`;
  return `${c.from} ${fmt(Math.abs(d))} ${d > 0 ? "fazla" : "az"}`;
}

/** The start of the last bucket with a value above zero, or null. */
export function lastNonZero(points: ReadonlyArray<SeriesPoint>): SeriesPoint | null {
  for (let i = points.length - 1; i >= 0; i--) if ((points[i]!.value ?? 0) > 0) return points[i]!;
  return null;
}
export const REFRESH_OPTIONS: ReadonlyArray<{ value: Refresh; label: string }> = [
  { value: "off", label: "Kapalı" },
  { value: "30s", label: "30 sn" },
  { value: "1m", label: "1 dk" },
  { value: "5m", label: "5 dk" },
];
export const REFRESH_MS: Record<Refresh, number | null> = { off: null, "30s": 30_000, "1m": 60_000, "5m": 300_000 };
/** Auto-refresh pauses after this long without a key, pointer or scroll: an unattended panel still signs out. */
export const IDLE_PAUSE_MS = 5 * 60_000;

const HOUR = 3600_000;
export const PRESET_MS: Record<Exclude<RangePreset, "custom">, number> = { "1h": HOUR, "24h": 24 * HOUR, "7d": 7 * 24 * HOUR, "30d": 30 * 24 * HOUR };

/** The steps the API reads at (seconds), as `metric_rollup.STEPS`. */
export const STEPS = [60, 300, 900, 3600, 21600, 86400] as const;

/** A step for a span: the smallest that gives at most `points` points. */
export function stepFor(spanMs: number, points = 160): number {
  return STEPS.find((s) => spanMs / 1000 / s <= points) ?? STEPS[STEPS.length - 1]!;
}

/** Visits per hour up to a week, per day beyond (owner: "visits per hour/day"); per 5 minutes within 2 hours. */
export function visitStep(spanMs: number): number {
  if (spanMs <= 2 * HOUR) return 300;
  if (spanMs <= 8 * 24 * HOUR) return 3600;
  return 86400;
}

export type TimeRange = { from: Date; to: Date };

export function rangeOf(preset: RangePreset, now: Date, custom: TimeRange | null): TimeRange {
  if (preset === "custom" && custom) return custom;
  const span = PRESET_MS[preset === "custom" ? "24h" : preset];
  return { from: new Date(now.getTime() - span), to: now };
}

/** `datetime-local` value (local time, minutes) of a date, and back. */
export function toLocalInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export function fromLocalInput(v: string): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(v)) return null;
  const d = new Date(v);
  return Number.isFinite(d.getTime()) ? d : null;
}

/** A custom range the API accepts: from before to, at most 366 days. */
export function validRange(r: TimeRange | null): r is TimeRange {
  return r !== null && r.from < r.to && r.to.getTime() - r.from.getTime() <= 366 * 24 * HOUR;
}

export function seriesPath(metric: string, range: TimeRange, step: number, series?: ReadonlyArray<string>): string {
  const q = new URLSearchParams({ metric, from: range.from.toISOString(), to: range.to.toISOString(), step: String(step) });
  if (series?.length) q.set("series", series.join(","));
  return `/metrics/series?${q.toString()}`;
}

export type SeriesPoint = { t: string; value: number | null };
export type SeriesLine = { key: string; series: string; stat: string; n: number; summary: number | null; points: SeriesPoint[] };
export type SeriesDoc = { metric: string; kind: "count" | "ratio" | "gauge" | "latency"; unit: string; from: string; to: string; step: number; series: SeriesLine[] };

export type EndpointCall = {
  id: number;
  at: string;
  service: string;
  endpoint: string;
  method: string | null;
  route: string;
  query: string | null;
  status: string;
  ok: boolean;
  ms: number;
  bytes: number | null;
  retries: number;
  caller: string | null;
  error_code: string | null;
  error_shape: unknown;
  request_shape: unknown;
};
export type CallsDoc = {
  from: string;
  to: string;
  filters: { endpoint: string | null; status: string | null; route: string | null };
  statuses: string[];
  endpoints: { service: string; endpoint: string; calls: number; errors: number }[];
  calls: EndpointCall[];
  next_before_id: number | null;
  timeline: { step: number; points: { t: string; calls: number; errors: number; p50_ms: number | null; p95_ms: number | null }[] };
};

export function callsPath(f: { endpoint?: string; status?: string; route?: string; from?: Date; to?: Date; beforeId?: number | null; limit?: number }): string {
  const q = new URLSearchParams();
  if (f.endpoint) q.set("endpoint", f.endpoint);
  if (f.status) q.set("status", f.status);
  if (f.route) q.set("route", f.route);
  if (f.from) q.set("from", f.from.toISOString());
  if (f.to) q.set("to", f.to.toISOString());
  if (f.beforeId) q.set("before_id", String(f.beforeId));
  if (f.limit) q.set("limit", String(f.limit));
  const s = q.toString();
  return s ? `/endpoints/calls?${s}` : "/endpoints/calls";
}

/**
 * One categorical order for every chart of the panel (validated with the dataviz check on the light surface:
 * lightness, chroma, adjacent colour-blind separation, contrast). A chart takes its slots from the start.
 * Red stays the alarm colour: only the red-count chart uses it.
 */
export const CHART_ROLES: ReadonlyArray<ColorRole> = ["green", "indigo", "orange", "blue", "pink"];

/** A fixed colour per known entity, so a filter never repaints a series. */
export const ENTITY_ROLE: Record<string, ColorRole> = {
  extraction: "green",
  planner: "indigo",
  judge: "orange",
  story: "blue",
  note: "pink",
  model: "green",
  stt: "indigo",
  tts: "orange",
  appointments: "blue",
  completed: "green",
  dropped: "orange",
  queued: "orange",
  running: "indigo",
  p50: "green",
  p95: "indigo",
  calls: "indigo",
  errors: "orange",
};

/** The role of a series: its entity's, else the next free slot of {@link CHART_ROLES} in the given order. */
export function rolesFor(keys: ReadonlyArray<string>): Record<string, ColorRole> {
  const out: Record<string, ColorRole> = {};
  const used = new Set<ColorRole>();
  for (const k of keys) {
    const tail = k.includes(":") ? k.slice(k.indexOf(":") + 1) : k;
    const fixed = ENTITY_ROLE[tail] ?? ENTITY_ROLE[k];
    if (fixed && !used.has(fixed)) {
      out[k] = fixed;
      used.add(fixed);
    }
  }
  for (const k of keys) {
    if (out[k]) continue;
    const free = CHART_ROLES.find((r) => !used.has(r));
    out[k] = free ?? CHART_ROLES[keys.indexOf(k) % CHART_ROLES.length]!;
    if (free) used.add(free);
  }
  return out;
}

export const LANE_TR: Record<string, string> = { extraction: "Bilgi çıkarma", planner: "Planlayıcı", judge: "Denetçi (judge)", story: "Öykü", note: "Doktor notu" };
export const COMPLETION_TR: Record<string, string> = { completed: "Tamamlanan", dropped: "Yarıda bırakılan" };
export const QUEUE_TR: Record<string, string> = { queued: "Sırada", running: "Üretiliyor" };

/** The total of a count series; the share of drop-offs among finished visits. */
export function dropOffRate(doc: SeriesDoc | null): number | null {
  if (!doc) return null;
  const get = (k: string) => doc.series.find((s) => s.key === k)?.summary ?? 0;
  const done = get("completed") + get("dropped");
  return done > 0 ? get("dropped") / done : null;
}

/** A short text for a call's body shape: its field names and value kinds, never a value. */
export function shapeText(shape: unknown): string {
  if (shape === null || shape === undefined) return "—";
  if (typeof shape === "string") return shape;
  if (typeof shape !== "object") return "—";
  return `{ ${Object.entries(shape as Record<string, unknown>)
    .map(([k, v]) => `${k}: ${typeof v === "object" && v !== null ? shapeText(v) : String(v)}`)
    .join(", ")} }`;
}
