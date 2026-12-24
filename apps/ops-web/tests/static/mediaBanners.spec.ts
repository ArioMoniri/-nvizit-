import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The Medya tab's media banners (owner decision of 2026-12-25, v1.0.0; ONVIZIT_MEDIA_BANNERS): the en/ar/ru
 * lines without a lip-sync video of their own, and the videos made below the quality set in the panel. The
 * buttons only download a request file (POST clips/request); the pod calls no provider. The question routes
 * answer from tests/fixtures/qadmin; the gaps are made up (ids and counts only). Accounts are made up.
 */
const OUT = join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const FIXTURES = join(process.cwd(), "tests/fixtures/qadmin");
const PASSWORD = "deneme parolasi bir iki";
/** Set to a directory to keep screenshots (2x). */
const SHOTS = process.env.ONVIZIT_ADMIN_SHOTS;

const fixture = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8")) as unknown;
type Sent = { method: string; path: string; body: unknown; csrf: string | null };

const line = (n: number, language: string, extra: Record<string, unknown>) => ({
  department: "dahiliye",
  language,
  key: `item:q${n}:text`,
  line_id: String(n).padStart(64, "0"),
  label: `Soru ${n}`,
  red_flag: false,
  ...extra,
});
const GAPS = {
  enabled: true,
  lipsync: {
    languages: [
      { language: "en", missing: 12, fallback: 10 },
      { language: "ar", missing: 7, fallback: 7 },
      { language: "ru", missing: 0, fallback: 0 },
    ],
    count: 19,
    lines: [line(1, "en", { fallback: true }), line(2, "ar", { fallback: true })],
  },
  upgrade: {
    quality: "1080",
    count: 8,
    lines: [1, 2, 3, 4, 5, 6].map((n) => line(n, "tr", { quality: n % 2 ? null : "720" })),
  },
};
const REQUEST = { format: "onvizit.clip-request", version: 1, request_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d", lines: [{ line_id: "a".repeat(64) }, { line_id: "b".repeat(64) }] };

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.use({ deviceScaleFactor: SHOTS ? 2 : 1, viewport: { width: 1360, height: 1000 } });

const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

async function signIn(page: Page, username: string, roles: string[]) {
  server.reset();
  const secret = server.addAccount(username, roles, { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await expect(page.getByRole("heading", { level: 1, name: "Genel bakış" })).toBeVisible({ timeout: 20_000 });
}

async function routes(page: Page, gaps: unknown): Promise<Sent[]> {
  const sent: Sent[] = [];
  await page.route("**/admin/v1/catalogue/**", async (route: Route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace("/admin/v1/catalogue/", "");
    if (path === "media/missing") return route.continue();
    sent.push({ method: req.method(), path, body: req.postDataJSON?.() ?? null, csrf: req.headers()["x-csrf"] ?? null });
    const body =
      req.method() === "POST" && path === "clips/request"
        ? REQUEST
        : path === "clips/gaps"
          ? gaps
          : path === "media/jobs"
            ? { jobs: [] }
            : path === "departments"
            ? fixture("departments")
            : path === "alerts"
              ? fixture("alerts")
              : path === "clips"
                ? fixture("clips")
                : null;
    if (body === null) return route.fulfill({ status: 404, json: { error: { code: "not_found", message_tr: "Yok.", retryable: false } } });
    return route.fulfill({ status: 200, json: body, headers: { "Cache-Control": "no-store" } });
  });
  return sent;
}

const openMedia = async (page: Page) => {
  await page.goto(`${server.origin}/sorular/?sekme=medya`);
  await expect(page.getByRole("region", { name: "Klibi güncel olmayan satırlar" })).toBeVisible();
};

test("flag off: no banner, the clip card as before", async ({ page }) => {
  await signIn(page, "yazar-m0", ["content_author"]);
  const sent = await routes(page, { enabled: false });
  await openMedia(page);
  await expect.poll(() => sent.some((s) => s.path === "clips/gaps")).toBe(true);
  await expect(page.locator(".onp-mbanner")).toHaveCount(0);
  expect(sent.filter((s) => s.method === "POST")).toEqual([]);
});

test("flag on: the lip-sync banner per language and the quality banner; each button downloads a request", async ({ page }) => {
  await signIn(page, "yazar-m1", ["content_author"]);
  const sent = await routes(page, GAPS);
  await openMedia(page);
  const lipsync = page.getByRole("region", { name: "Kendi dudak eşlemeli videosu olmayan satırlar" });
  await expect(lipsync.locator("li")).toHaveText(["İngilizce: 12 satırın videosu yok, 10 satırda Türkçe video oynatılıyor", "Arapça: 7 satırın videosu yok, 7 satırda Türkçe video oynatılıyor"]);
  const upgrade = page.getByRole("region", { name: "Video kalitesini yükseltin" });
  await expect(upgrade).toContainText("(1080 piksel)");
  await expect(upgrade.locator("li")).toHaveCount(6); // five named, "and 3 more"
  await expect(upgrade.locator("li").last()).toHaveText("ve 3 satır daha");
  await expect(upgrade.locator("li").first()).toContainText("kalitesi kayıtlı değil (eski video)");
  await expect(upgrade.locator("li").nth(1)).toContainText("720 piksel (yalnızca kiosk kopyası) kalitesinde");
  await axe(page);
  await shot(page, "media-banners-tr");

  let download = page.waitForEvent("download");
  await lipsync.getByRole("button", { name: "Videoları talep et" }).click();
  expect((await download).suggestedFilename()).toBe("video-talebi-0193d2c4.json");
  await expect(page.getByRole("status").filter({ hasText: "Video talebi indirildi (2 satır)" }).first()).toBeVisible();
  download = page.waitForEvent("download");
  await lipsync.getByRole("button", { name: "Yalnızca Arapça" }).click();
  await download;
  download = page.waitForEvent("download");
  await upgrade.getByRole("button", { name: "Yeniden üretim talep et" }).click();
  expect((await download).suggestedFilename()).toBe("video-kalite-talebi-0193d2c4.json");
  const posts = sent.filter((s) => s.method === "POST");
  expect(posts.map((s) => [s.path, s.body])).toEqual([
    ["clips/request", { purpose: "lipsync" }],
    ["clips/request", { purpose: "lipsync", languages: ["ar"] }],
    ["clips/request", { purpose: "video_upgrade" }],
  ]);
  expect(posts.every((s) => s.csrf)).toBe(true);
  expect(await page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations)).toEqual([]);

  // The same banners in English, the administrator's own choice.
  await page.evaluate(() => localStorage.setItem("onvizit.admin.lang", "en"));
  await page.goto(`${server.origin}/sorular/?sekme=medya`);
  await expect(page.getByRole("region", { name: "Lines without a lip-sync video of their own" }).locator("li").first()).toHaveText("English: 12 lines have no video, 10 play the Turkish video");
  await expect(page.getByRole("region", { name: "Raise the video quality" }).getByRole("button", { name: "Request a new render" })).toBeVisible();
  await axe(page);
  await shot(page, "media-banners-en");
});

test("an auditor reads the banners without the request buttons; a single language has no per-language button", async ({ page }) => {
  await signIn(page, "denetci-m2", ["auditor"]);
  const one = { ...GAPS, lipsync: { ...GAPS.lipsync, languages: [{ language: "ru", missing: 3, fallback: 1 }], count: 3 } };
  await routes(page, one);
  await page.goto(`${server.origin}/sorular/?sekme=medya`);
  const lipsync = page.getByRole("region", { name: "Kendi dudak eşlemeli videosu olmayan satırlar" });
  await expect(lipsync.locator("li")).toHaveText(["Rusça: 3 satırın videosu yok, 1 satırda Türkçe video oynatılıyor"]);
  await expect(page.locator(".onp-mbanner").getByRole("button")).toHaveCount(0);
});
