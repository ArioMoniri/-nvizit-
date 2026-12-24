import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { catalogueRoutes, monitoringRoutes } from "./monitoringStubs";
import { startPanelServer, totp, type PanelServer } from "./panelServer";
import { CSP_PROBE } from "./staticServer";

/**
 * The side menu's width (owner report, v1.0.0): a toggle at the menu's foot opens the rail of icons to icons
 * with their labels and closes it again; closed, a link's label shows beside it on hover and on keyboard
 * focus; the choice is remembered in this browser (localStorage) across page loads; aria-expanded tells it;
 * it works right to left. Checked opened and closed at 768, 1280 and 1920 px wide (axe, no sideways scroll,
 * nothing drawn over the menu's own links). With ONVIZIT_NAV_SHOTS set, screenshots are kept there.
 */
const OUT = process.env.ONVIZIT_STATIC_OUT ?? join(process.cwd(), "out");
const SETTINGS = join(process.cwd(), "tests/fixtures/onprem/settings.json");
const PREVISIT = join(process.cwd(), "tests/fixtures/onprem/previsit.json");
const PASSWORD = "deneme parolasi bir iki";
const SHOTS = process.env.ONVIZIT_NAV_SHOTS;
const ROLES = ["platform_operator", "content_author", "clinical_approver", "records_viewer", "auditor"];
const WIDTHS = [
  { width: 768, height: 1024, rail: true },
  { width: 1280, height: 800, rail: false },
  { width: 1920, height: 1080, rail: false },
] as const;

let server: PanelServer;
test.beforeAll(async () => {
  server = await startPanelServer({ out: OUT, settingsFixture: SETTINGS, previsitFixture: PREVISIT });
  if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
test.afterAll(() => server.close());
test.describe.configure({ timeout: 300_000 });

async function signIn(page: Page, username = "yonetici-a") {
  server.reset();
  const secret = server.addAccount(username, ROLES, { password: PASSWORD }).secret!;
  await page.addInitScript(CSP_PROBE);
  await monitoringRoutes(page);
  await catalogueRoutes(page);
  await page.goto(`${server.origin}/giris/`);
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Şifre", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Devam" }).click();
  await page.getByLabel("6 haneli kod").fill(totp(secret));
  await expect(page).toHaveURL(`${server.origin}/`);
  await page.goto(`${server.origin}/izleme/`);
}

const nav = (page: Page) => page.getByRole("navigation", { name: "Önvizit Yönetim bölümleri" });
const toggle = (page: Page) => page.getByTestId("nav-expand");
/** Whether the menu's labels are drawn (not only kept as accessible names), and the menu's width. */
const drawn = (page: Page) =>
  page.evaluate(() => {
    const label = document.querySelector<HTMLElement>(".onp-nav .ops-sidebar__label")!;
    const r = label.getBoundingClientRect();
    return { labels: r.width > 20 && r.height > 8, width: Math.round(document.querySelector(".ops-sidebar")!.getBoundingClientRect().width) };
  });

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).include(".ops-sidebar").analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}
async function noSideways(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
}

for (const w of WIDTHS) {
  test(`the menu opens and closes, remembered, at ${w.width} px`, async ({ page }) => {
    await page.setViewportSize({ width: w.width, height: w.height });
    await signIn(page);
    await expect(nav(page)).toBeVisible();
    // By default the screen decides: the rail at 768 px, the labels from 1280 px.
    let now = await drawn(page);
    expect(now.labels).toBe(!w.rail);
    await expect(toggle(page)).toHaveAttribute("aria-expanded", String(!w.rail));
    await expect(toggle(page)).toHaveAccessibleName("Menü");
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `nav-${w.width}-${w.rail ? "rail" : "open"}-default.png`) });

    // The other state, by the keyboard: focus the toggle, press Enter.
    await toggle(page).focus();
    await page.keyboard.press("Enter");
    await expect(toggle(page)).toHaveAttribute("aria-expanded", String(w.rail));
    now = await drawn(page);
    expect(now.labels).toBe(w.rail);
    expect(now.width).toBe(w.rail ? 240 : 72);
    await expect(toggle(page)).toBeFocused();
    await axe(page);
    await noSideways(page);
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `nav-${w.width}-${w.rail ? "open" : "rail"}-chosen.png`) });

    // Remembered in this browser: the next page load keeps it.
    expect(await page.evaluate(() => window.localStorage.getItem("onvizit.admin.nav"))).toBe(w.rail ? "open" : "rail");
    await page.reload();
    await expect(nav(page)).toBeVisible();
    await expect(toggle(page)).toHaveAttribute("aria-expanded", String(w.rail));
    expect((await drawn(page)).labels).toBe(w.rail);

    // Closed (the rail): a link's label beside it on hover and on keyboard focus, never over another link.
    if (w.rail) await toggle(page).click();
    await expect(toggle(page)).toHaveAttribute("aria-expanded", "false");
    const link = nav(page).locator(".onp-nav__list .ops-sidebar__link").nth(1);
    // the visible label (the count and the test mark are for screen readers only)
    const name = await link.locator(".ops-sidebar__label").evaluate((el) => {
      const c = el.cloneNode(true) as HTMLElement;
      c.querySelectorAll(".ov-sr-only").forEach((n) => n.remove());
      return (c.textContent ?? "").trim();
    });
    await link.hover();
    const tip = page.getByTestId("nav-tip");
    await expect(tip).toHaveText(name);
    const tb = (await tip.boundingBox())!;
    const sb = (await page.locator(".ops-sidebar").boundingBox())!;
    expect(tb.x).toBeGreaterThanOrEqual(sb.x + sb.width);
    await page.mouse.move(w.width - 10, w.height - 10);
    await expect(tip).toHaveCount(0);
    await link.focus();
    await expect(tip).toHaveText(name);
    if (SHOTS) await page.screenshot({ path: join(SHOTS, `nav-${w.width}-rail-tooltip.png`) });
    await axe(page);
    await noSideways(page);
  });
}

test("right to left: the open menu, the rail and its tooltip on the inline start side", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await signIn(page);
  await page.evaluate(() => document.documentElement.setAttribute("dir", "rtl"));
  const sb = (await page.locator(".ops-sidebar").boundingBox())!;
  // the menu stands at the right
  expect(sb.x + sb.width).toBeGreaterThan(1000);
  const link = nav(page).locator(".onp-nav__list .ops-sidebar__link").nth(0);
  await link.hover();
  const tb = (await page.getByTestId("nav-tip").boundingBox())!;
  expect(tb.x + tb.width).toBeLessThanOrEqual(sb.x);
  // the chevron points into the page
  expect(await toggle(page).locator("svg").evaluate((el) => getComputedStyle(el).transform)).not.toBe("none");
  await toggle(page).click();
  expect((await drawn(page)).labels).toBe(true);
  if (SHOTS) await page.screenshot({ path: join(SHOTS, "nav-1024-rtl-open.png") });
});
