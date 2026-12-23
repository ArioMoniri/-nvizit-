import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * "Bağlantılar" by patient impact (the owner's redesign after the on-site review), as plain files behind the
 * stand-in API: the model down for ~7 h (the impact banner, the owner, the detail panel), a healthy pod
 * (one green line), at 1280×800 and at 360×640 (the table scrolls in its box, the panel stacks), with axe
 * on each. `ONVIZIT_CONNECTIONS_SHOTS` keeps the screenshots. Made-up data only.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const OPERATOR = "yonetici-a";
const PASSWORD = "deneme parolasi bir iki";
const SHOTS = process.env.ONVIZIT_CONNECTIONS_SHOTS;

let server: PanelServer;
let secret: string;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  secret = server.addAccount(OPERATOR, ["platform_operator"], { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
});

const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
const NOW = Date.now();
const HOUR = 3600_000;
const firstHour = Math.floor(NOW / HOUR) * HOUR - 23 * HOUR;
/** 24 hourly buckets: ok calls, then failed ones for the last `failing` hours; `quiet` hours have no call. */
const hours = (ok: number, failing = 0, quiet: number[] = []) =>
  Array.from({ length: 24 }, (_, i) => {
    const none = quiet.includes(i);
    const down = i >= 24 - failing;
    return { hour: iso(firstHour + i * HOUR), ok: none || down ? 0 : ok, bad: none ? 0 : down ? 30 : 0, client_error: 0, disabled: 0 };
  });
const base = { last_success_at: null, last_error_at: null, last_error_code: null, p50_ms: null, p95_ms: null, calls_1h: 0, calls_24h: 0, error_rate_1h: null, error_rate_24h: null, recent: [], state: "unknown" };
const marked = (service: string, endpoint: string, mode: string, reason: string) => ({ ...base, service, endpoint, availability: { mode, reason } });
const since = NOW - (6 * 60 + 54) * 60_000;
const calls = (status: string, ms: number) => Array.from({ length: 6 }, (_, i) => ({ at: iso(NOW - i * 60_000), route: "POST /x", status, ms }));
const up = (service: string, endpoint: string, p95: number) => ({ ...base, service, endpoint, state: "up", p95_ms: p95, calls_24h: 480, error_rate_24h: 0, last_success_at: iso(NOW - 60_000), hours: hours(20, 0, [1, 2, 3, 4]), recent: calls("200", p95) });
const OFF = [
  marked("inference", "elevenlabs", "off_onprem", "paid_cloud"),
  marked("inference", "higgsfield", "off_onprem", "paid_cloud"),
  marked("api", "who_map", "off", "icd_disabled"),
  marked("api", "tsa", "not_configured", "tsa_not_set"),
  marked("api", "deid", "off", "deid_off"),
  marked("inference", "object_store", "not_configured", "store_not_set"),
  marked("inference", "openbao", "not_configured", "vault_not_set"),
  marked("inference", "mascot_generator", "not_configured", "video_not_set"),
];
const OURS = [up("api", "database", 4), up("api", "inference", 12), up("inference", "stt", 131), up("inference", "tts", 141), { ...up("api", "appointments", 70), recent: calls("404", 70) }];
const MODEL_DOWN = {
  ...base,
  service: "inference",
  endpoint: "model",
  state: "down",
  down_since: iso(since),
  down_for_s: Math.round((NOW - since) / 1000),
  down_code: "denied",
  last_success_at: iso(since - 60_000),
  last_error_at: iso(NOW - 30_000),
  last_error_code: "denied",
  calls_24h: 900,
  error_rate_24h: 0.29,
  hours: hours(20, 7),
  recent: calls("denied", 2),
};
const MODEL_UP = up("inference", "model", 5900);
const win = (window: string, calls: number, bad: number, failing: boolean) => ({ window, calls, bad, burn: failing ? 33.3 : 0, page_at: window === "1h" ? 14.4 : 6, status: failing ? "burning" : "ok" });
const slo = (failing: boolean) => ({
  status: failing ? "fail" : "pass",
  min_calls: 10,
  slos: [
    { name: "ranker-fallback", kind: "availability", objective: 97, threshold_ms: null, status: failing ? "fail" : "pass", windows: [win("1h", 15, failing ? 15 : 0, failing), win("6h", 60, failing ? 60 : 0, failing)] },
    { name: "model-availability", kind: "availability", objective: 99, threshold_ms: null, status: failing ? "fail" : "pass", windows: [win("1h", 327, failing ? 327 : 0, failing), win("6h", 1900, failing ? 1900 : 0, failing)] },
    { name: "stt-availability", kind: "availability", objective: 98, threshold_ms: null, status: "no_data", windows: [{ window: "1h", calls: 4, bad: 0, burn: 0, page_at: 14.4, status: "no_data" }, { window: "6h", calls: 4, bad: 0, burn: 0, page_at: 6, status: "no_data" }] },
  ],
});
const CERTS = { warn_days: [21, 7, 1], endpoints: [{ endpoint: "stt", status: "warn", code: "expires_21d", pinned: false, days_left: 18, not_after: iso(NOW + 18 * 24 * HOUR) }, { endpoint: "model", status: "ok", code: "valid", pinned: false, days_left: 300, not_after: iso(NOW + 300 * 24 * HOUR) }] };
const MEDIA_OFF = { total: 4829, credits_per_line: 18.48, credits: 89240, lines: 4829, voice: { lines: 900, characters: 60000, booth_lines: 3 }, balance: { voice_characters: null, video_credits: null }, affordable: { voice: null, video: null }, departments: [], cloud_generation: "off" };

function serve(modelDown: boolean) {
  const endpoints = [modelDown ? MODEL_DOWN : MODEL_UP, ...OURS, { ...base, service: "inference", endpoint: "tts_secondary", availability: { mode: "standby", reason: "secondary_fallback" } }, ...OFF];
  server.answer("/telemetry/endpoints", { inference_reachable: true, endpoints });
  server.answer("/telemetry/slo", slo(modelDown));
  server.answer("/telemetry/certificates", CERTS);
  server.answer("/catalogue/media/missing", MEDIA_OFF);
  server.answer("/eval-runs", { lanes: ["extraction"], runs: [] });
  server.answer("/telemetry/backfill", { pending: 0, skipped: 0, done: 0, last_round_at: null, last_outcome: "none" });
  server.answer("/telemetry/incidents", { incidents: modelDown ? [{ service: "inference", endpoint: "model", started_at: iso(since), ended_at: null, code: "denied" }] : [] });
  server.answer("/telemetry/alerts", { outages: [] });
}

async function open(page: Page) {
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(OPERATOR);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  // Six digits send the form by themselves (on-site spec D1).
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await page.waitForURL((u) => !u.pathname.startsWith("/giris"), { timeout: 20_000 });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.goto(`${server.origin}/baglantilar/`);
  await expect(page.getByRole("heading", { level: 1, name: "Bağlantılar" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Uç noktalar" })).toBeVisible();
}

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
};
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);

for (const [w, h] of [
  [1280, 800],
  [360, 640],
] as const) {
  test.describe(`${w}×${h}`, () => {
    test.use({ viewport: { width: w, height: h } });

    test("the model down: the impact banner in kiosk terms, the counts, the table and the detail panel", async ({ page }) => {
      serve(true);
      await open(page);
      const banner = page.locator("section.cx-impact");
      await expect(banner.getByRole("heading", { name: "Kiosk yedek soru sırasıyla çalışıyor" })).toBeVisible();
      await expect(banner).toHaveAttribute("role", "status");
      await expect(banner).toContainText("Neden: hastanenin model sunucusu ~6 sa 54 dk yanıt vermiyor (sorumlu: hastane model ekibi). Bizim hizmetlerimiz çalışıyor.");
      await expect(banner).toContainText("Sorumlu: Hastane model ekibi · Bizim hizmetlerimiz çalışıyor · yeniden kurulum gerekmez");
      await expect(page.getByRole("list", { name: "Özet" })).toContainText("Hata1Model sunucusu");
      const table = page.getByRole("table", { name: "Uç noktalar" });
      await expect(table.getByRole("row").nth(1)).toContainText("Model sunucusu");
      await expect(table.getByRole("button", { name: "8 hizmet bilerek kapalı" })).toHaveAttribute("aria-expanded", "false");
      await expect(page.getByRole("list", { name: "Hizmet hedefleri" })).toContainText("Karşılanmıyor · Soru sıralama: son 1 saatte oturumların tamamı yedek sırada");
      await expect(page.getByText("Bulut üretimi bu kurulumda kapalıdır.").first()).toBeVisible();
      await expect(page.getByText(/kredi olduğunda/)).toHaveCount(0);
      await banner.getByRole("button", { name: "Ayrıntıyı aç" }).click();
      const detail = page.getByRole("complementary", { name: "Model sunucusu" });
      await expect(detail.getByRole("note", { name: "Ne yapmalı" })).toContainText("Hastane model ekibine haber verin");
      if (w < 400) {
        // The table scrolls inside its box; the page itself does not scroll sideways.
        const wider = await page.evaluate(() =>
          [...document.querySelectorAll("body *")]
            .filter((el) => {
              if (el.getBoundingClientRect().right <= window.innerWidth + 1) return false;
              for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) if (getComputedStyle(a).overflowX !== "visible") return false;
              return true;
            })
            .slice(0, 8)
            .map((el) => `${el.tagName}.${el.className} ${Math.round(el.getBoundingClientRect().right)}`),
        );
        expect(wider).toEqual([]);
        expect(await page.locator(".cx-tablewrap").first().evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true);
      }
      await axe(page);
      await shot(page, `down-${w}x${h}`);
      // Rows are reachable by keyboard: one button per row.
      await table.getByRole("button", { name: /Randevu hizmeti/ }).focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("complementary", { name: "Randevu hizmeti" })).toContainText("Hastane BT · randevu");
      expect(await violations(page)).toEqual([]);
    });

    test("a healthy pod: one green line, no impact banner", async ({ page }) => {
      serve(false);
      await open(page);
      await expect(page.getByText("Tüm hizmetler çalışıyor")).toBeVisible();
      await expect(page.locator("section.cx-impact")).toHaveCount(0);
      await expect(page.getByRole("list", { name: "Özet" })).toContainText("Hata0");
      await axe(page);
      await shot(page, `healthy-${w}x${h}`);
    });
  });
}
