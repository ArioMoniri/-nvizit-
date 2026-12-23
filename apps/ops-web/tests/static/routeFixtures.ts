import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { BrowserContext, Page, Route } from "@playwright/test";
import type { LineReport, TestPatient } from "@/lib/adminApi";
import type { QuestionRow } from "@/lib/catalogue";
import type { FormService, FormsPage } from "@/lib/forms";
import { seriesDoc } from "./monitoringStubs";

/**
 * Answers for the admin API routes the panel stand-in (panelServer.ts) does not serve, so every page of the
 * route matrix shows its long list filled: 96 department forms, 60 questions, 40 line reports and traces,
 * 12 test patients. Everything here is made up for the tests: department names are generic, no person,
 * TC number or appointment is real, hashes are placeholders.
 */
const DEPARTMENTS = [
  "Dahiliye",
  "Kardiyoloji",
  "Nöroloji",
  "Göğüs Hastalıkları",
  "Gastroenteroloji",
  "Endokrinoloji",
  "Nefroloji",
  "Romatoloji",
  "Enfeksiyon Hastalıkları",
  "Genel Cerrahi",
  "Ortopedi ve Travmatoloji",
  "Üroloji",
  "Kadın Hastalıkları ve Doğum",
  "Çocuk Sağlığı ve Hastalıkları",
  "Kulak Burun Boğaz",
  "Göz Hastalıkları",
  "Dermatoloji",
  "Fiziksel Tıp ve Rehabilitasyon",
  "Psikiyatri",
  "Beyin ve Sinir Cerrahisi",
  "Kalp ve Damar Cerrahisi",
  "Plastik, Rekonstrüktif ve Estetik Cerrahi",
  "Tıbbi Onkoloji",
  "Hematoloji",
];
const PACKS = [
  { code: "genel", name: "Genel" },
  { code: "dahiliye", name: "Dahiliye" },
  { code: "kardiyoloji", name: "Kardiyoloji" },
  { code: "noroloji", name: "Nöroloji" },
  { code: "uroloji", name: "Üroloji" },
  { code: "cocuk", name: "Çocuk" },
];
const SHA = "0".repeat(64);
const day = (n: number) => new Date(Date.UTC(2026, 11, 21 - (n % 20), 9, n % 60)).toISOString();

export function formsPage(count = 96): FormsPage {
  const services: FormService[] = Array.from({ length: count }, (_, i) => {
    const name = DEPARTMENTS[i % DEPARTMENTS.length]!;
    const code = String(1000 + i * 7);
    const versions =
      i % 3 === 0
        ? []
        : [
            { version: `form-${code}-1`, created_at: day(i + 3), created_by: "yonetici-a", form_sha256: SHA, summary: { fields: 18 + (i % 9), own_fields: 4 + (i % 5), history_fields: i % 4, diagnosis: i % 2 ? ("list" as const) : ("popup" as const), skipped: {} } },
            ...(i % 5 === 0 ? [{ version: `form-${code}-2`, created_at: day(i), created_by: "yonetici-a", form_sha256: SHA, summary: { fields: 22, own_fields: 6, history_fields: 2, diagnosis: "list" as const, skipped: {} } }] : []),
          ];
    return {
      service_code: code,
      service_name: `${name}${i >= DEPARTMENTS.length ? ` ${Math.floor(i / DEPARTMENTS.length) + 1}. Poliklinik` : ""} Polikliniği`,
      department: PACKS[i % PACKS.length]!.code,
      active: versions.length ? versions[0]!.version : null,
      versions,
      service_id: String(200 + i),
      form_code: i % 11 === 0 ? String(900 + i) : code,
    };
  });
  return {
    services,
    packs: PACKS,
    aliases: Array.from({ length: 14 }, (_, i) => ({ match_key: `alias-${i}`, label: `${DEPARTMENTS[(i * 5) % DEPARTMENTS.length]} Kliniği`, department: PACKS[(i % (PACKS.length - 1)) + 1]!.code, updated_at: day(i) })),
    unmapped: [{ match_key: "4401", code: "4401", name: "Nükleer Tıp Polikliniği", count: 3, last_seen: "2026-12-20" }],
    discovered: [],
    last_import: { at: day(1), by: "yonetici-a", summary: { departments: count, fields: count * 20 } },
    service_import: null,
  };
}

export function questions(count = 60): { department: { code: string; name: string; pack_hash: string }; language: string; languages: string[]; items: QuestionRow[] } {
  const sections = ["complaint", "history", "medication", "allergy", "family"];
  return {
    department: { code: "dahiliye", name: "Dahiliye", pack_hash: SHA },
    language: "tr",
    languages: ["tr", "en", "ar", "ru"],
    items: Array.from({ length: count }, (_, i) => ({
      item_id: `soru_${String(i + 1).padStart(3, "0")}`,
      label: `Soru ${i + 1}`,
      kind: i % 3 ? "single_choice" : "scale",
      tier: i % 4 ? "T1" : "T0",
      section: sections[i % sections.length]!,
      module: null,
      red_flag: i % 9 === 0,
      text: i % 2 ? "Şikâyetiniz ne zaman başladı ve o günden bu yana nasıl değişti?" : "Bu belirtiyi daha önce yaşadınız mı?",
      texts: 1 + (i % 3),
      overlays: i % 7 === 0 ? 1 : 0,
      drafts_pending: i % 11 === 0 ? 1 : 0,
      stale_media: i % 6 === 0 ? 1 : 0,
      voice: i % 6 === 0 ? "stale" : i % 13 === 0 ? "missing" : "ready",
      video: i % 4 === 0 ? "lipsync" : "plate",
      followups: i % 5,
      live_followups: i % 2 === 0,
    })) as QuestionRow[],
  };
}

const uuid = (i: number) => `0193d2c4-7a10-4c3e-9b1a-${String(i).padStart(12, "0")}`;

export function lineReports(count = 40) {
  const categories = ["pronunciation", "question", "media", "other"] as const;
  const items: LineReport[] = Array.from({ length: count }, (_, i) => ({
    id: uuid(5000 + i),
    trace_id: i % 3 ? uuid(9000 + i) : null,
    reported_on: day(i).slice(0, 10),
    // The full time, the booth screen and builds, and the line's key (RB-57).
    reported_at: day(i),
    screen: "question",
    app_version: "0.1.0",
    kit_version: null,
    line_key: String(i % 30).padStart(32, "0"),
    category: categories[i % categories.length]!,
    department: i % 4 ? "dahiliye" : "kardiyoloji",
    item_id: `soru_${String((i % 30) + 1).padStart(3, "0")}`,
    wording_id: "7b8d42d9d4ab357e",
    clip_id: i % 2 ? "a".repeat(64) : null,
    live: i % 2 === 0,
    speaker: ["viva", "vida", "vela"][i % 3]!,
    language: ["tr", "en", "ar", "ru"][i % 4]!,
    note: i % 3 ? "[AD] ses bozuk, kelime yutulmuş gibi duyuluyor" : null,
    handled_at: i % 5 === 0 ? day(i) : null,
    handled_by: i % 5 === 0 ? "yonetici-a" : null,
  }));
  return { items, total: count, offset: 0, limit: 50, counts: { pronunciation: 10, question: 10, media: 10, other: 10 } };
}

export function traces(count = 40) {
  return {
    items: Array.from({ length: count }, (_, i) => ({
      trace_id: uuid(9000 + i),
      started_on: day(i).slice(0, 10),
      department: i % 4 ? "dahiliye" : "kardiyoloji",
      language: "tr",
      red: i % 7 === 0,
      closed: i % 9 !== 0,
      open: i % 9 === 0,
      end_reason: "done",
      questions: 10 + (i % 8),
      replies: 12 + (i % 8),
      unread: i % 3,
      reasks: i % 4,
      premise_denials: i % 2,
      side_questions: 0,
      model_calls: 9,
      model_errors: i % 5 === 0 ? 1 : 0,
    })),
    total: 120,
    offset: 0,
    limit: 50,
    enabled: true,
    retention_days: 90,
    departments: ["dahiliye", "kardiyoloji"],
  };
}

export function testPatients(count = 12): { items: TestPatient[]; max: number } {
  return {
    max: 50,
    items: Array.from({ length: count }, (_, i) => ({
      id: uuid(7000 + i),
      label: `kabul-${i + 1}`,
      tc_masked: "*******0146",
      first_name: "Test",
      last_name: `Hasta ${i + 1}`,
      sex: i % 2 ? "F" : "M",
      age_years: 30 + i,
      department_code: i % 2 ? "dahiliye" : "kardiyoloji",
      department_name: i % 2 ? "Dahiliye" : "Kardiyoloji",
      doctor_name: "Test Hekim",
      appointment_time: `${String(9 + (i % 8)).padStart(2, "0")}:30`,
      appointment_id: `TEST-kabul-${i + 1}`,
      updated_at: day(i),
    })),
  };
}

const json = (route: Route, body: unknown) => route.fulfill({ status: 200, json: body, headers: { "Cache-Control": "no-store" } });

/** Serves the long lists above; every other request goes on to the panel stand-in. */
export async function serveRouteFixtures(page: Page | BrowserContext, fixtures = join(process.cwd(), "tests/fixtures")): Promise<void> {
  const icd = JSON.parse(readFileSync(join(fixtures, "admin/icd-imported.json"), "utf8")) as unknown;
  const qadmin = (name: string) => JSON.parse(readFileSync(join(fixtures, "qadmin", `${name}.json`), "utf8")) as unknown;
  const forms = formsPage();
  await page.route("**/admin/v1/**", async (route) => {
    const req = route.request();
    if (req.method() !== "GET") return route.fallback();
    const url = new URL(req.url());
    const path = url.pathname.replace("/admin/v1", "");
    // Genel bakış: the release, today's visits (a one-day range) and the certificates.
    if (path === "/about") return json(route, { version: "0.1.0", commit: "abc1234def56", deployment: "onprem", started_at: "2026-12-21T06:00:00Z" });
    if (path === "/telemetry/previsit" && url.searchParams.get("from") && url.searchParams.get("from") === url.searchParams.get("to")) {
      return json(route, { from: url.searchParams.get("from"), to: url.searchParams.get("to"), department: null, departments: [], sessions: 42, completed: 31, left: 6, timed_out: 2, in_progress: 3, churn_rate: 0.2, stopped: { minute_histogram: [], minute_p50: null, asked_mean: null, answered_mean: null, by_item: [], recent: [] }, completion: { minute_histogram: [], minute_p50: null, minute_p90: null, asked_mean: null, answered_mean: null }, days: [] });
    }
    if (path === "/telemetry/certificates") {
      return json(route, { warn_days: [21, 7, 1], endpoints: [{ endpoint: "model", status: "warn", code: "expires_21d", pinned: false, days_left: 18, not_after: "2027-01-10T00:00:00Z" }, { endpoint: "appointments", status: "ok", code: "ok", pinned: false, days_left: 240, not_after: "2027-08-20T00:00:00Z" }] });
    }
    if (path === "/secrets") {
      return json(route, { items: [{ name: "appointments.api_key", used_by: "api", paired: false, set: true, fingerprint: "ab12cd34", updated_at: "2026-12-19T09:00:00Z", version: 2 }, { name: "model.api_key", used_by: "inference", paired: false, set: false, fingerprint: null, updated_at: null, version: 0 }] });
    }
    if (path === "/telemetry/endpoints") {
      const row = (service: string, endpoint: string, state: string, calls: number, extra: Record<string, unknown> = {}) => ({ service, endpoint, state, last_success_at: "2026-12-21T08:58:00Z", last_error_at: null, last_error_code: null, p50_ms: 120, p95_ms: 480, calls_1h: calls, calls_24h: calls * 12, error_rate_1h: 0, error_rate_24h: 0, recent: [], ...extra });
      return json(route, {
        inference_reachable: true,
        endpoints: [
          row("inference", "model", "down", 40, { last_success_at: "2026-12-21T02:56:00Z", last_error_at: "2026-12-21T08:59:00Z", last_error_code: "unreachable", error_rate_1h: 1, error_rate_24h: 0.6, down_since: "2026-12-21T02:56:00Z", down_for_s: 21600, down_code: "unreachable" }),
          row("api", "appointments", "up", 30),
          row("inference", "stt", "up", 25),
          row("inference", "tts", "up", 25),
          row("api", "database", "up", 400),
          row("inference", "elevenlabs", "unknown", 0, { availability: { mode: "off_onprem", reason: "paid_cloud" } }),
        ],
      });
    }
    if (path === "/telemetry/alerts") return json(route, { outages: [{ endpoint: "model", code: "unreachable", since: "2026-12-21T02:56:00Z", for_s: 21600 }] });
    if (path === "/catalogue/media/missing") return json(route, { total: 48, lines: 48, credits_per_line: 0, credits: 0, departments: [] });
    // İzleme's charts: the made-up series of the monitoring spec (the hearing prompts included).
    if (path === "/metrics/series") {
      const doc = seriesDoc(url);
      if (doc) return json(route, doc);
    }
    if (path === "/testing") {
      const rows = (n: number, bad: number) => Array.from({ length: n }, (_, i) => ({ name: i < 3 ? ["process.api", "process.inference", "database"][i]! : `interview kabul-${i - 2}`, ok: i >= bad, code: i >= bad ? "ok" : "lookup_failed" }));
      return json(route, {
        runs: [
          { id: "r3", kind: "acceptance", kit: "0.1.0+r33", phase: "commissioning", passed: true, failed: 0, rows: rows(6, 0), started_at: "2026-12-21T08:40:00Z", finished_at: "2026-12-21T08:46:00Z" },
          { id: "r2", kind: "drill", kit: "0.1.0+r33", phase: "commissioning", passed: true, failed: 0, rows: [{ name: "drill model", ok: true, code: "ok" }, { name: "drill stt", ok: true, code: "ok" }], started_at: "2026-12-20T17:00:00Z", finished_at: "2026-12-20T17:20:00Z" },
          { id: "r1", kind: "acceptance", kit: "0.1.0+r32", phase: "commissioning", passed: false, failed: 1, rows: rows(6, 1), started_at: "2026-12-19T09:00:00Z", finished_at: "2026-12-19T09:05:00Z" },
        ],
        devices: [
          { id: "d1", label: "sim-kiosk", test: true, enrolled_at: "2026-12-18T09:00:00Z", last_seen_at: "2026-12-21T08:46:00Z", revoked: false },
          { id: "d2", label: "poliklinik-1", test: false, enrolled_at: "2026-12-18T09:00:00Z", last_seen_at: "2026-12-21T08:58:00Z", revoked: false },
          { id: "d3", label: "poliklinik-2", test: false, enrolled_at: "2026-12-18T09:00:00Z", last_seen_at: null, revoked: false },
        ],
      });
    }
    if (path === "/icd") return json(route, icd);
    if (path === "/forms") return json(route, forms);
    if (path === "/line-reports") return json(route, lineReports());
    if (path === "/traces") return json(route, traces());
    if (path === "/traces/summary") return json(route, { traces: 120, red: 6, counts: {}, most_unread: [{ item_id: "soru_004", n: 7 }], most_reasked: [{ item_id: "soru_009", n: 4 }], most_premise_denied: [] });
    if (path === "/acceptance-patients") return json(route, testPatients());
    if (path === "/catalogue/departments") return json(route, qadmin("departments"));
    if (/^\/catalogue\/departments\/[a-z_0-9]+\/questions$/.test(path)) return json(route, questions());
    if (path === "/catalogue/media/jobs") return json(route, { jobs: [] });
    if (path === "/catalogue/media/providers") {
      const cap = { limit: 5000, used: 0, remaining: 5000 };
      return json(route, { reachable: true, voice: { choice: "auto", selected: "cloud", cloud: { connected: true }, on_prem: { configured: true }, cap }, video: { choice: "auto", selected: "voice_only", cloud: { connected: false, needs_vendor_details: true }, on_prem: { configured: false }, cap } });
    }
    if (path === "/catalogue/alerts") return json(route, qadmin("alerts"));
    if (path === "/catalogue/clips") return json(route, qadmin("clips"));
    if (/\/tree$/.test(path)) return json(route, qadmin("tree"));
    if (/\/structure$/.test(path)) return json(route, qadmin("structure"));
    return route.fallback();
  });
}
