import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * Bağlantılar, site review P0, as plain files behind the stand-in API: the model down for ~7 h is one impact
 * banner in the kiosk's terms with the owner; the objectives read in plain words; on-prem the media banner
 * has no credits and no generate button. axe on the page. Made-up data only.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const OPERATOR = "yonetici-a";
const PASSWORD = "deneme parolasi bir iki";

let server: PanelServer;
let secret: string;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS });
});
test.afterAll(() => server.close());
test.beforeEach(async ({ page }) => {
  server.reset();
  secret = server.addAccount(OPERATOR, ["platform_operator"], { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
});

const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
const NOW = Date.now();
const since = NOW - (6 * 60 + 54) * 60_000;
const base = { last_success_at: null, last_error_at: null, last_error_code: null, p50_ms: null, p95_ms: null, calls_1h: 0, calls_24h: 0, error_rate_1h: null, error_rate_24h: null, recent: [], state: "unknown" };
const win = (window: string, calls: number, bad: number) => ({ window, calls, bad, burn: 33.3, page_at: window === "1h" ? 14.4 : 6, status: "burning" });

async function open(page: Page) {
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(OPERATOR);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.goto(`${server.origin}/baglantilar/`);
  await expect(page.getByRole("table", { name: "Uç noktalar" })).toBeVisible();
}

test("the model down: the impact banner, plain objectives and no paid-media prompt on-prem", async ({ page }) => {
  server.answer("/telemetry/endpoints", {
    inference_reachable: true,
    endpoints: [
      { ...base, service: "inference", endpoint: "model", state: "down", down_since: iso(since), down_for_s: Math.round((NOW - since) / 1000), down_code: "denied", calls_24h: 400 },
      { ...base, service: "api", endpoint: "database", state: "up", calls_24h: 900 },
      { ...base, service: "inference", endpoint: "elevenlabs", availability: { mode: "off_onprem", reason: "paid_cloud" } },
    ],
  });
  server.answer("/telemetry/slo", { status: "fail", min_calls: 10, slos: [{ name: "ranker-fallback", kind: "availability", objective: 97, threshold_ms: null, status: "fail", windows: [win("1h", 15, 15), win("6h", 60, 60)] }] });
  server.answer("/catalogue/media/missing", { total: 4829, credits_per_line: 18.48, credits: 89240, lines: 4829, departments: [], cloud_generation: "off" });
  server.answer("/eval-runs", { lanes: ["extraction"], runs: [] });
  server.answer("/telemetry/certificates", { warn_days: [21, 7, 1], endpoints: [] });
  await open(page);
  const banner = page.locator("section.onp-impact");
  await expect(banner).toHaveAttribute("role", "status");
  await expect(banner).toContainText("Kiosk yedek soru sırasıyla çalışıyor. Neden: hastanenin model sunucusu ~6 sa 54 dk yanıt vermiyor (sorumlu: hastane model ekibi). Bizim hizmetlerimiz çalışıyor.");
  await expect(page.getByRole("table", { name: "Hizmet hedefleri" })).toContainText("Karşılanmıyor · Soru sıralama: son 1 saatte oturumların tamamı yedek sırada (hedef %97,0). Neden: model erişilemiyor.");
  const media = page.getByRole("note", { name: "Eksik ses ve videolar" });
  await expect(media).toHaveText("Eksik ses/video satırları kurum içi seslendirmeyle karşılanıyor; tam kit birleşik paketi getirir. Bulut üretimi bu kurulumda kapalıdır.");
  await expect(media.getByRole("button")).toHaveCount(0);
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
});
