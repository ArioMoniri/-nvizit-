import type { Page, Route } from "@playwright/test";

/**
 * Answers of the monitoring routes for the static panel tests: `/admin/v1/metrics/series` drawn from a fixed
 * seed (counts and durations only, as the API's rollups), `/admin/v1/telemetry/endpoints` and
 * `/admin/v1/endpoints/calls` with route labels, parameter names and body shapes only. Made up for the tests.
 */
const LANES = ["extraction", "planner", "judge", "story", "note"];
const SERIES: Record<string, { kind: string; unit: string; series: string[] }> = {
  visits: { kind: "count", unit: "visits", series: ["started"] },
  completion: { kind: "count", unit: "sessions", series: ["completed", "dropped"] },
  lane_latency: { kind: "latency", unit: "ms", series: LANES },
  answer_next: { kind: "latency", unit: "ms", series: ["all"] },
  errors: { kind: "ratio", unit: "ratio", series: ["lane:extraction", "lane:planner", "endpoint:stt", "endpoint:appointments", "route:POST /sessions/{session_id}/answers"] },
  red: { kind: "count", unit: "visits", series: ["red"] },
  endpoint_health: { kind: "ratio", unit: "ratio", series: ["model", "stt", "tts", "appointments"] },
  media_queue: { kind: "gauge", unit: "jobs", series: ["queued", "running"] },
  // Issue 396 (#353): the hearing prompts, every kiosk and two kiosks apart.
  hearing: { kind: "count", unit: "prompts", series: ["far", "close", "noisy", "unclear", "far|kiosk-a", "noisy|kiosk-a", "far|kiosk-b"] },
};

/** A smooth, repeatable value per (series, i): no randomness, so screenshots compare. */
function wave(seed: number, i: number, base: number, amp: number) {
  return Math.max(0, base + amp * Math.sin(i / 5 + seed) + (amp / 3) * Math.sin(i / 1.7 + seed * 2));
}

export function seriesDoc(url: URL) {
  const metric = url.searchParams.get("metric") ?? "";
  const spec = SERIES[metric];
  if (!spec) return null;
  const from = Date.parse(url.searchParams.get("from") ?? "");
  const to = Date.parse(url.searchParams.get("to") ?? "");
  const step = Number(url.searchParams.get("step") ?? 900);
  const times: number[] = [];
  for (let t = Math.floor(from / 1000 / step) * step; t <= to / 1000; t += step) times.push(t);
  const iso = (t: number) => new Date(t * 1000).toISOString().replace(".000Z", "Z");
  const day = (t: number) => {
    const h = new Date(t * 1000).getUTCHours() + 3;
    return h % 24 >= 7 && h % 24 <= 18 ? 1 : 0.15;
  };
  const scale = step / 3600;
  // Each window of the day differs a little (the dashboard compares a period with the one before it).
  const day0 = Math.floor(from / 3_600_000) % 7;
  const lines = spec.series.flatMap((s, j) => {
    const k = j + day0 * 0.37;
    const value = (i: number, t: number): number | null => {
      if (metric === "visits") return Math.round(wave(k, i, 9, 4) * day(t) * scale);
      if (metric === "completion") return Math.round((s === "completed" ? wave(k, i, 7, 3) : wave(k, i, 1.2, 1)) * day(t) * scale);
      if (metric === "red") return i % 9 === 4 ? 1 : 0;
      if (metric === "errors") return Math.round(wave(k, i, 0.01 + k * 0.004, 0.008) * 1000) / 1000;
      if (metric === "endpoint_health") return s === "stt" && i % 17 === 3 ? 0.82 : Math.min(1, 0.985 + wave(k, i, 0, 0.012));
      if (metric === "hearing") return s.includes("|") ? (i % 5 === 1 ? 1 : 0) : s === "far" ? (i % 4 === 0 ? 2 : 0) : s === "noisy" ? (i % 7 === 2 ? 1 : 0) : 0;
      if (metric === "media_queue") return Math.round(s === "queued" ? wave(k, i, 1.5, 2) : wave(k, i, 0.5, 0.8));
      return null;
    };
    if (spec.kind === "latency") {
      const base = metric === "answer_next" ? 320 : [900, 1400, 2600, 4200, 3600][j]!;
      return ["p50", "p95"].map((stat) => {
        const f = stat === "p95" ? 2.1 : 1;
        const points = times.map((t, i) => ({ t: iso(t), value: Math.round(wave(k, i, base, base / 5) * f) }));
        return { key: `${s}:${stat}`, series: s, stat, n: 100, summary: Math.round(base * f), points };
      });
    }
    const points = times.map((t, i) => ({ t: iso(t), value: value(i, t) }));
    const vals = points.map((p) => p.value ?? 0);
    const summary = spec.kind === "count" ? vals.reduce((a, b) => a + b, 0) : vals.reduce((a, b) => a + b, 0) / Math.max(1, vals.length);
    return [{ key: s, series: s, stat: spec.kind === "count" ? "sum" : "mean", n: vals.length, summary, points }];
  });
  return { metric, kind: spec.kind, unit: spec.unit, from: new Date(from).toISOString(), to: new Date(to).toISOString(), step, bucket_s: 60, series: lines };
}

/**
 * Times are relative to the moment the tests run, never fixed dates: the panel shows the last 24 hours, so a
 * fixed date falls out of the window a day later and the tests fail by the calendar.
 */
const NOW = Date.now();
/** The time `s` seconds before the run started (negative: after it), as the API writes it. */
export const ago = (s: number) => new Date(NOW - s * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
/** When the appointment service last failed (503): three minutes before the run. */
export const APPOINTMENTS_ERROR_AT = ago(180);

const row = { last_success_at: ago(60), last_error_at: null, last_error_code: null, calls_1h: 120, calls_24h: 2400, error_rate_1h: 0, error_rate_24h: 0.002, recent: [] };
export const TELEMETRY = {
  inference_reachable: true,
  endpoints: [
    { ...row, service: "api", endpoint: "api", state: "up", p50_ms: 38, p95_ms: 240 },
    { ...row, service: "api", endpoint: "appointments", state: "down", last_error_code: "503", last_error_at: new Date(Date.now() - 62 * 60_000).toISOString(), p50_ms: 120, p95_ms: 640, error_rate_1h: 0.08 },
    { ...row, service: "api", endpoint: "database", state: "up", p50_ms: 2, p95_ms: 9 },
    { ...row, service: "inference", endpoint: "model", state: "up", p50_ms: 1300, p95_ms: 4100 },
    { ...row, service: "inference", endpoint: "stt", state: "up", p50_ms: 420, p95_ms: 980 },
    { ...row, service: "inference", endpoint: "tts", state: "up", p50_ms: 300, p95_ms: 700 },
  ],
};

export function callsDoc(url: URL) {
  const endpoint = url.searchParams.get("endpoint");
  const status = url.searchParams.get("status");
  const all = [
    { id: 9, at: ago(90), service: "api", endpoint: "appointments", method: "POST", route: "POST /api/appointments/lookup", query: "tarih=…", status: "503", ok: false, ms: 640, bytes: 96, retries: 1, caller: "lookup", error_code: "upstream_unavailable", error_shape: { error: { code: "text", message: "text" } }, request_shape: { tc: "text", date: "text" } },
    { id: 8, at: ago(120), service: "inference", endpoint: "model", method: "POST", route: "POST /v1/responses", query: null, status: "200", ok: true, ms: 1320, bytes: 2210, retries: 0, caller: "extraction", error_code: null, error_shape: null, request_shape: { model: "text", input: "text", max_output_tokens: "number" } },
    { id: 7, at: ago(140), service: "inference", endpoint: "stt", method: "POST", route: "POST /v1/audio/transcriptions", query: "language=…", status: "200", ok: true, ms: 410, bytes: 180, retries: 0, caller: "stt", error_code: null, error_shape: null, request_shape: null },
    { id: 6, at: ago(170), service: "api", endpoint: "api", method: "POST", route: "POST /sessions/{session_id}/answers", query: null, status: "200", ok: true, ms: 280, bytes: 3120, retries: 0, caller: "answers", error_code: null, error_shape: null, request_shape: { item_id: "text", value: "text", mode: "text" } },
  ];
  const limit = Number(url.searchParams.get("limit") ?? 100);
  const calls = all.filter((c) => (!endpoint || c.endpoint === endpoint) && (!status || (status === "error" ? !c.ok : status === "ok" ? c.ok : c.status.startsWith(status[0]!))));
  const from = Date.parse(url.searchParams.get("from") ?? ago(60 + 86_400));
  const to = Date.parse(url.searchParams.get("to") ?? ago(60));
  const step = 900;
  const points = [];
  for (let t = Math.floor(from / 1000 / step) * step, i = 0; t <= to / 1000; t += step, i++)
    // Errors only where the appointment service failed (an unfiltered read sees them too).
    points.push({ t: new Date(t * 1000).toISOString(), calls: Math.round(wave(1, i, 30, 12)), errors: (!endpoint || endpoint === "appointments") && i % 11 === 2 ? 3 : 0, p50_ms: Math.round(wave(2, i, 300, 60)), p95_ms: Math.round(wave(2, i, 800, 160)) });
  return {
    from: new Date(from).toISOString(),
    to: new Date(to).toISOString(),
    filters: { endpoint, status, route: url.searchParams.get("route") },
    statuses: ["ok", "error", "2xx", "3xx", "4xx", "5xx"],
    endpoints: [
      { service: "api", endpoint: "api", calls: 4200, errors: 3 },
      { service: "api", endpoint: "appointments", calls: 180, errors: 12 },
      { service: "inference", endpoint: "model", calls: 900, errors: 2 },
      { service: "inference", endpoint: "stt", calls: 400, errors: 0 },
    ],
    calls: calls.slice(0, limit),
    next_before_id: null,
    timeline: { step, points },
  };
}

/** Routes the monitoring, connection and media reads of the page to the stand-ins above. */
export async function monitoringRoutes(page: Page): Promise<string[]> {
  const seen: string[] = [];
  const answer = (route: Route, body: unknown) => route.fulfill({ status: 200, json: body, headers: { "Cache-Control": "no-store" } });
  await page.route("**/admin/v1/metrics/series?*", (route) => {
    const url = new URL(route.request().url());
    seen.push(`series:${url.searchParams.get("metric")}`);
    const doc = seriesDoc(url);
    return doc ? answer(route, doc) : route.fulfill({ status: 404, json: { error: { code: "unknown_metric", message_tr: "Yok.", retryable: false } } });
  });
  await page.route("**/admin/v1/endpoints/calls*", (route) => {
    const url = new URL(route.request().url());
    seen.push(`calls:${url.search}`);
    return answer(route, callsDoc(url));
  });
  await page.route("**/admin/v1/telemetry/endpoints", (route) => answer(route, TELEMETRY));
  await page.route("**/admin/v1/telemetry/slo", (route) =>
    answer(route, {
      status: "pass",
      min_calls: 10,
      slos: [{ name: "stt-availability", kind: "availability", objective: 98, threshold_ms: null, status: "pass", windows: [{ window: "1h", calls: 40, bad: 0, burn: 0, page_at: 14.4, status: "ok" }] }],
    }),
  );
  await page.route("**/admin/v1/eval-runs", (route) => answer(route, { lanes: ["extraction"], runs: [] }));
  await page.route("**/admin/v1/catalogue/media/missing", (route) => answer(route, { total: 12, credits_per_line: 18.48, credits: 221.76, lines: 12, departments: [{ department: "kardiyoloji", missing: 12 }] }));
  await page.route("**/admin/v1/catalogue/alerts", (route) =>
    answer(route, { counts: { drafts: 2, check_failures: 0, outdated_clips: 1, signed_since_kit: 0, deactivated: 0, unrouted: 0 }, drafts: [], check_failures: [], outdated_clips: [], signed_since_kit: [], deactivated: [], unrouted: [] }),
  );
  await page.route("**/admin/v1/forms", (route) => answer(route, { services: [], packs: [], last_import: null, unmapped: [], discovered: [], service_import: null }));
  return seen;
}

/**
 * The question catalogue for the Sorular page (`/admin/v1/catalogue/...`): departments with their counts and one
 * department's questions. Wordings, counts and the pack hash are made up for the tests.
 */
const DEPARTMENTS: Array<[string, string, number]> = [
  ["beyin_cerrahisi", "Beyin ve Sinir Cerrahisi", 125],
  ["dahiliye", "Dahiliye", 146],
  ["dermatoloji", "Dermatoloji", 132],
  ["dis", "Diş Hekimliği", 124],
  ["endokrinoloji", "Endokrinoloji", 134],
  ["enfeksiyon", "Enfeksiyon Hastalıkları", 126],
  ["ftr", "Fiziksel Tıp ve Rehabilitasyon", 126],
  ["gastroenteroloji", "Gastroenteroloji", 125],
  ["genel_cerrahi", "Genel Cerrahi", 131],
  ["gogus", "Göğüs Hastalıkları", 128],
  ["goz", "Göz Hastalıkları", 119],
  ["kadin_dogum", "Kadın Hastalıkları ve Doğum", 137],
  ["kardiyoloji", "Kardiyoloji", 141],
  ["kbb", "Kulak Burun Boğaz", 122],
  ["noroloji", "Nöroloji", 133],
  ["ortopedi", "Ortopedi", 127],
  ["uroloji", "Üroloji", 118],
];
const WORDINGS = ["Bu belirtiyi daha önce yaşadınız mı?", "Şikâyetiniz ne zaman başladı ve o günden beri nasıl değişti?", "Düzenli kullandığınız bir ilaç var mı?", "Ailenizde benzer bir rahatsızlık geçiren oldu mu?", "Ağrınız bir yere yayılıyor mu?"];
const SECTIONS = ["complaint", "history", "medication", "family", "allergy"];

export function questionRows(department: string) {
  const total = DEPARTMENTS.find((d) => d[0] === department)?.[2] ?? 40;
  return Array.from({ length: total }, (_, i) => {
    const n = i + 1;
    const stale = n % 6 === 1;
    return {
      item_id: `soru_${String(n).padStart(3, "0")}`,
      label: `Soru ${n}`,
      kind: n % 3 === 0 ? "scale" : "single_choice",
      tier: "T0",
      section: SECTIONS[i % SECTIONS.length]!,
      module: null,
      red_flag: n % 9 === 1,
      text: WORDINGS[i % WORDINGS.length]!,
      texts: 2,
      overlays: n === 4 ? 1 : 0,
      drafts_pending: n % 25 === 1 ? 1 : 0,
      stale_media: stale ? 1 : 0,
      voice: stale ? "stale" : n % 11 === 5 ? "missing" : "ready",
      video: n % 7 === 0 ? "lip_sync" : "plate",
      followups: n % 5,
      live_followups: n % 2 === 0,
    };
  });
}

export async function catalogueRoutes(page: Page): Promise<string[]> {
  const seen: string[] = [];
  const answer = (route: Route, body: unknown, status = 200) => route.fulfill({ status, json: body, headers: { "Cache-Control": "no-store" } });
  await page.route("**/admin/v1/catalogue/**", (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^.*\/admin\/v1\/catalogue\//, "");
    seen.push(`${route.request().method()} ${path}${url.search}`);
    if (path === "departments") {
      return answer(route, {
        departments: DEPARTMENTS.map(([code, name, questions]) => ({ code, name, questions, drafts_pending: code === "dahiliye" ? 6 : 0, overlays: 0 })),
        languages: ["tr", "en", "ar", "ru"],
        filters: ["no_voice", "red_flag", "stale_media", "drafts_pending", "no_video"],
      });
    }
    if (path === "media/providers") {
      const cap = { limit: 5000, used: 0, remaining: 5000 };
      return answer(route, {
        reachable: true,
        // The pod renders voices itself (on-prem): the cloud is off there.
        voice: { choice: "auto", selected: "on_prem", cloud: { connected: false }, on_prem: { configured: true }, cap },
        video: { choice: "auto", selected: "voice_only", cloud: { connected: false, needs_vendor_details: true }, on_prem: { configured: false }, cap },
      });
    }
    if (path === "media/jobs") return answer(route, { jobs: [] });
    if (path === "alerts") return answer(route, { counts: { drafts: 2, check_failures: 0, outdated_clips: 1, signed_since_kit: 0, deactivated: 0, unrouted: 0 }, drafts: [], check_failures: [], outdated_clips: [], signed_since_kit: [], deactivated: [], unrouted: [] });
    if (path === "media/missing") return answer(route, { total: 12, credits_per_line: 18.48, credits: 221.76, lines: 12, departments: [{ department: "kardiyoloji", missing: 12 }] });
    if (path === "media/quote") {
      return answer(route, { kind: "voice", provider: "on_prem", paid: false, item_count: 2, characters: 58, credits: null, cap: { limit: 5000, used: 0, remaining: 5000 }, within_cap: true, confirm_token: "onay-kodu-".padEnd(43, "x"), expires_at: "2026-12-22T10:10:00Z" });
    }
    const m = /^departments\/([a-z_]+)\/questions$/.exec(path);
    if (m) {
      const all = questionRows(m[1]!);
      const q = (url.searchParams.get("q") ?? "").toLocaleLowerCase("tr");
      const searched = q ? all.filter((r) => `${r.item_id} ${r.label} ${r.text}`.toLocaleLowerCase("tr").includes(q)) : all;
      const only = url.searchParams.get("only");
      const items = searched.filter((r) => (only === "stale_media" ? r.stale_media > 0 : only === "drafts_pending" ? r.drafts_pending > 0 : only === "no_video" ? r.video !== "lip_sync" : only === "no_voice" ? r.voice === "missing" : only === "red_flag" ? r.red_flag : true));
      const name = DEPARTMENTS.find((d) => d[0] === m[1])?.[1] ?? m[1]!;
      return answer(route, {
        department: { code: m[1], name, pack_hash: "9f3c1a2b".padEnd(64, "0") },
        language: url.searchParams.get("language") ?? "tr",
        languages: ["tr", "en", "ar", "ru"],
        counts: {
          all: searched.length,
          no_voice: searched.filter((r) => r.voice === "missing").length,
          red_flag: searched.filter((r) => r.red_flag).length,
          drafts_pending: searched.filter((r) => r.drafts_pending > 0).length,
          stale_media: searched.filter((r) => r.stale_media > 0).length,
          no_video: searched.filter((r) => r.video !== "lip_sync").length,
        },
        items,
      });
    }
    return answer(route, { error: { code: "not_found", message_tr: "Yok.", retryable: false } }, 404);
  });
  return seen;
}
