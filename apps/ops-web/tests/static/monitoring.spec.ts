import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { BREAKPOINTS } from "../../src/layout/breakpoints";
import { monitoringRoutes } from "./monitoringStubs";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The admin panel's monitoring and its app shell, as plain files behind the pod's gateway rules: the
 * dashboard with its time range and auto-refresh, the grouped and collapsible navigation, the one place for
 * notifications, the connection tabs with the endpoint drill-down, and the shell from 360 px to 2560 px
 * (drawer, rail, sidebar). Monitoring answers come from tests/static/monitoringStubs.ts; accounts are made up.
 */
const OUT = process.env.ONVIZIT_STATIC_OUT ?? join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const PASSWORD = "deneme parolasi bir iki";
/** Set to a directory to keep screenshots (2x). */
const SHOTS = process.env.ONVIZIT_ADMIN_SHOTS;
const PREFIX = process.env.ONVIZIT_SHOT_PREFIX ?? "after";

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.use({ deviceScaleFactor: SHOTS ? 2 : 1, viewport: { width: 1440, height: 1000 } });

const shot = async (page: Page, name: string, fullPage = false) => {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${PREFIX}-${name}.png`), fullPage });
};
async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}
const violations = (page: Page) => page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations);
/** Nothing wider than the window: the page itself never scrolls sideways. */
const noSideScroll = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

async function signIn(page: Page, username = "yonetici-m", roles = ["platform_operator"]) {
  server.reset();
  const secret = server.addAccount(username, roles, { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  const seen = await monitoringRoutes(page);
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  // Six digits send the form by themselves (on-site spec D1): no press of "Giriş yap".
  await expect(page).toHaveURL(`${server.origin}/izleme/`);
  return seen;
}

test("the dashboard: every series, the time range, a custom range and auto-refresh", async ({ page }) => {
  const seen = await signIn(page);
  await expect(page.getByRole("heading", { level: 1, name: "Gösterge paneli" })).toBeVisible();
  for (const title of ["Ziyaretler", "Uç noktalar", "Son olaylar", "Model gecikmesi", "Hata oranları", "Tamamlama", "Cevaptan sonraki soruya", "Kırmızı", "Uç nokta sağlığı", "Medya üretim kuyruğu"]) {
    await expect(page.getByRole("heading", { level: 2, name: title, exact: true })).toBeVisible();
  }
  const metrics = new Set(seen.filter((s) => s.startsWith("series:")).map((s) => s.slice(7)));
  expect([...metrics].sort()).toEqual(["answer_next", "completion", "endpoint_health", "errors", "lane_latency", "media_queue", "red", "visits"]);
  await expect(page.getByRole("list", { name: "Özet" })).toContainText("Ziyaret");
  // No yellow or green severity anywhere (owner decision 145): the red count is the only severity shown.
  await expect(page.locator("#icerik-ana")).not.toContainText(/sarı|yeşil/i);
  await axe(page);
  await shot(page, "01-dashboard", true);

  // A wider range is read at a coarser step.
  const before = seen.length;
  await page.getByRole("radio", { name: "7 gün" }).click();
  await expect.poll(() => seen.slice(before).some((s) => s === "series:visits")).toBe(true);
  await expect(page.locator(".onp-monitor__at")).toContainText("saatte bir");

  // A custom range that ends before it starts is refused on the page, nothing is read.
  await page.getByRole("radio", { name: "Özel" }).click();
  const custom = page.getByRole("form", { name: "Özel aralık" });
  await custom.getByLabel("Başlangıç").fill("2026-12-22T10:00");
  await custom.getByLabel("Bitiş").fill("2026-12-21T10:00");
  await custom.getByRole("button", { name: "Uygula" }).click();
  await expect(custom.getByRole("alert")).toContainText("Başlangıç bitişten önce olmalı");
  await custom.getByLabel("Bitiş").fill("2026-12-22T16:00");
  await custom.getByRole("button", { name: "Uygula" }).click();
  await expect(custom.getByRole("alert")).toHaveCount(0);

  // Auto-refresh every 30 s reads the series again (the clock is fast-forwarded).
  await page.clock.install();
  await page.getByLabel("Otomatik yenile").selectOption("30s");
  const n = seen.length;
  await page.mouse.move(10, 10);
  await page.clock.runFor(31_000);
  await expect.poll(() => seen.length).toBeGreaterThan(n);

  // The latency chart switches between p50 and p95 and has a table view.
  await page.getByRole("radio", { name: "p50" }).click();
  await expect(page.getByRole("figure", { name: "Görev başına model gecikmesi, p50" })).toBeVisible();
  await axe(page);
  expect(await violations(page)).toEqual([]);
});

test("grouped navigation: five groups, collapsible, the current page highlighted and the open groups remembered", async ({ page }) => {
  test.setTimeout(240_000); // every page of the panel is opened once
  await signIn(page);
  const nav = page.getByRole("navigation", { name: "Yönetim paneli bölümleri" });
  const groups = nav.locator(".onp-nav__toggle");
  await expect(groups).toHaveText([/İzleme/, /Klinik içerik/, /Kayıtlar/, /Test ve kabul/, /Sistem/]);
  await expect(nav.getByRole("link", { name: "Gösterge paneli" })).toHaveAttribute("aria-current", "page");
  await expect(nav.locator('[data-group="test"] .onp-test-badge')).toHaveText("Test");
  // By keyboard: collapse Klinik içerik, reload, it stays collapsed.
  const clinical = nav.getByRole("button", { name: /Klinik içerik/ });
  await clinical.focus();
  await page.keyboard.press("Enter");
  await expect(clinical).toHaveAttribute("aria-expanded", "false");
  await expect(nav.getByRole("link", { name: "ICD tabloları" })).toBeHidden();
  await page.reload();
  await expect(nav.getByRole("button", { name: /Klinik içerik/ })).toHaveAttribute("aria-expanded", "false");
  // The group of the current page is always open.
  await page.goto(`${server.origin}/icd/`);
  await expect(nav.getByRole("button", { name: /Klinik içerik/ })).toHaveAttribute("aria-expanded", "true");
  await expect(nav.getByRole("link", { name: "ICD tabloları" })).toHaveAttribute("aria-current", "page");
  // A test page says so, apart from real data.
  await page.goto(`${server.origin}/test-hastalari/`);
  await expect(page.locator("#icerik-ana").getByRole("note").filter({ hasText: "yalnızca test verisi" })).toBeVisible();
  await axe(page);
  await shot(page, "02-test-group");
  // Every page of the panel is a file that loads, with its heading and its own link highlighted.
  for (const path of ["izleme", "baglantilar", "hizmet-hedefleri", "izler", "katilim", "sorular", "soru-yonetimi", "formlar", "bolum-eslemesi", "icd", "istemler", "kayitlar", "bildirimler", "arastirma", "test-hastalari", "degerlendirmeler", "ayarlar", "hesaplar", "adresler", "anahtarlar", "hesabim"]) {
    await page.goto(`${server.origin}/${path}/`);
    await expect(page).toHaveURL(`${server.origin}/${path}/`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(nav.locator('a[aria-current="page"]')).toHaveAttribute("href", `/${path}/`);
  }
  expect(await violations(page)).toEqual([]);
});

test("notifications: one bell, one list at the top of the page, never a banner over it", async ({ page }) => {
  await signIn(page);
  await expect(page.locator(".onp-warning")).toHaveCount(0);
  // The count arrives with the reminders' own requests, after the dashboard's series on a busy runner.
  const bell = page.getByRole("button", { name: /^Bildirimler: 3$/ });
  await expect(bell).toHaveAttribute("aria-expanded", "false", { timeout: 20_000 });
  await bell.click();
  const list = page.getByRole("region", { name: "Bildirimler" });
  await expect(list.locator('[data-notice="warn-plain_http"]')).toContainText("şifrelenmemiş bağlantı (HTTP)");
  await expect(list.locator('[data-notice="questions"]')).toContainText("imza bekleyen taslak");
  await expect(list.locator('[data-notice="media"]')).toContainText("Ses/video eksik: 12 satır");
  // In the flow of the page: the page's heading starts below the list, not under it.
  const listBox = (await list.boundingBox())!;
  const headBox = (await page.getByRole("heading", { level: 1 }).boundingBox())!;
  expect(headBox.y).toBeGreaterThanOrEqual(listBox.y + listBox.height);
  await axe(page);
  await shot(page, "03-notifications");
  await list.getByRole("button", { name: "Bildirimleri kapat" }).click();
  await expect(list).toHaveCount(0);
});

test("connections: tabs, and the drill-down of an endpoint's calls with filters and a timeline", async ({ page }) => {
  const seen = await signIn(page);
  await page.goto(`${server.origin}/baglantilar/`);
  const tabs = page.getByRole("tablist", { name: "Bağlantılar bölümleri" });
  await expect(tabs.getByRole("tab", { name: "Uç noktalar" })).toHaveAttribute("aria-selected", "true");
  const table = page.getByRole("table", { name: "Uç noktalar" });
  await expect(table.getByRole("row", { name: /Önvizit API/ })).toBeVisible();
  await axe(page);
  await shot(page, "04-connections");
  // A row opens its drawer; "Tüm çağrılar" opens the calls tab filtered to it.
  await table.getByRole("button", { name: "Ayrıntılar: Randevu hizmeti" }).click();
  await page.getByRole("dialog", { name: "Randevu hizmeti" }).getByRole("button", { name: "Tüm çağrılar" }).click();
  await expect(tabs.getByRole("tab", { name: "Çağrı ayrıntıları" })).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL(/sekme=cagrilar&uc=appointments/);
  const filters = page.getByRole("form", { name: "Çağrı süzgeçleri" });
  await expect(filters.getByLabel("Uç nokta")).toHaveValue("appointments");
  await expect.poll(() => seen.some((s) => s.startsWith("calls:") && s.includes("endpoint=appointments"))).toBe(true);
  const calls = page.getByRole("table", { name: "Çağrılar, yeniden eskiye" });
  const row = calls.getByRole("row").filter({ hasText: "POST /api/appointments/lookup" });
  await expect(row).toContainText("tarih=…");
  await expect(row).toContainText("503");
  await expect(row).toContainText("upstream_unavailable");
  await expect(row).toContainText("{ tc: text, date: text }");
  await expect(row).toContainText("lookup");
  await filters.getByLabel("Durum").selectOption("error");
  await expect.poll(() => seen.some((s) => s.includes("status=error"))).toBe(true);
  await filters.getByLabel("Yol içinde").fill("/lookup");
  await filters.getByRole("button", { name: "Süz" }).click();
  await expect.poll(() => seen.some((s) => s.includes("route=%2Flookup"))).toBe(true);
  await expect(page.getByRole("figure").first()).toBeVisible();
  await axe(page);
  await shot(page, "05-calls", true);
  // Arrow keys move between tabs.
  await tabs.getByRole("tab", { name: "Çağrı ayrıntıları" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(tabs.getByRole("tab", { name: "Sertifikalar" })).toHaveAttribute("aria-selected", "true");
  await expect(tabs.getByRole("tab", { name: "Sertifikalar" })).toBeFocused();
});

test("the shell from 360 px to 2560 px: a drawer, a rail of icons, the sidebar; nothing scrolls sideways", async ({ page }) => {
  await signIn(page);
  const nav = page.getByRole("navigation", { name: "Yönetim paneli bölümleri" });
  // 360 px: the sidebar is a drawer behind the menu button.
  await page.setViewportSize({ width: BREAKPOINTS.min, height: 740 });
  await expect(page.locator(".onp-app")).toHaveAttribute("data-shell", "drawer");
  await expect(nav).toBeHidden();
  const menu = page.getByRole("button", { name: "Menü" });
  await menu.click();
  await expect(nav).toBeVisible();
  await expect(nav.getByRole("link").first()).toBeFocused();
  await axe(page);
  await shot(page, "06-360-drawer");
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
  await expect(menu).toBeFocused();
  await noSideScroll(page);
  await shot(page, "07-360-dashboard");
  // 768 px: a rail of icons, each with its name.
  await page.setViewportSize({ width: BREAKPOINTS.drawer, height: 1024 });
  await expect(page.locator(".onp-app")).toHaveAttribute("data-shell", "rail");
  await expect(nav.getByRole("link", { name: "Bağlantılar" })).toBeVisible();
  expect((await page.locator(".ops-sidebar").boundingBox())!.width).toBeLessThanOrEqual(80);
  await noSideScroll(page);
  await axe(page);
  await shot(page, "08-768-rail");
  for (const width of [1280, 1920, BREAKPOINTS.max]) {
    await page.setViewportSize({ width, height: 1080 });
    await expect(page.locator(".onp-app")).toHaveAttribute("data-shell", "full");
    await noSideScroll(page);
  }
});
