import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";

/**
 * Owner decision 156 in the admin panel: the Ö-orb logo on the sign-in card and in the side bar (the orb
 * alone in the rail), the halo around the sign-in card (an organic, morphing edge with a shifting tint;
 * still under reduced motion), and the orb favicon. With ORB_SHOTS_DIR set, screenshots at
 * deviceScaleFactor 2 are saved there.
 */
const UPSTREAM = `http://localhost:${process.env.E2E_UPSTREAM_PORT ?? 3391}`;
const DIR = process.env.ORB_SHOTS_DIR;

async function upstream(control: Record<string, unknown>) {
  const r = await fetch(`${UPSTREAM}/__control`, { method: "POST", body: JSON.stringify(control) });
  expect(r.ok).toBe(true);
}

async function open(browser: Browser, o: { width?: number; height?: number; reduced?: boolean } = {}): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: o.width ?? 1440, height: o.height ?? 1000 }, deviceScaleFactor: DIR ? 2 : 1, locale: "tr-TR", reducedMotion: o.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  // This container draws without a GPU, so the real frame guard would always choose still: force the mode.
  await page.addInitScript(() => (window.__ONVIZIT_ORB__ = "full"));
  return page;
}

async function save(page: Page, name: string) {
  if (!DIR) return;
  mkdirSync(DIR, { recursive: true });
  await page.screenshot({ path: `${DIR}/${name}.png` });
}

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

test.beforeEach(async () => {
  await upstream({ variant: "ops" });
});

test("sign-in: the Ö-orb logo and a living halo around the card", async ({ browser }) => {
  const page = await open(browser);
  await page.goto("/giris");
  const card = page.locator(".ops-login__card");
  await expect(card).toBeVisible();
  await expect(card.getByRole("img", { name: "Önvizit" })).toBeVisible();
  await expect(card.locator(".ob-wm .ob-o .ob-orb")).toHaveCount(3);
  const halo = card.locator("> .ops-login__halo");
  await expect(halo).toHaveAttribute("data-hollow", "");
  await expect(halo.locator('animate[attributeName="d"]')).toHaveCount(3);
  await expect(halo.locator('animate[attributeName="stop-color"]')).toHaveCount(3);
  // Around the card: wider than it on every side, behind it, and only the band shows (a hollow mask).
  const [h, c] = [(await halo.boundingBox())!, (await card.boundingBox())!];
  expect(h.x).toBeLessThan(c.x);
  expect(h.y).toBeLessThan(c.y);
  expect(h.x + h.width).toBeGreaterThan(c.x + c.width);
  expect(await halo.evaluate((el) => getComputedStyle(el).zIndex)).toBe("-1");
  // The rim is drawn in the band around the card.
  const rim = await halo.locator(".ob-halo__rim").evaluate((p) => (p as SVGPathElement).getBBox().width);
  expect(rim).toBeGreaterThan(0);
  await axe(page);
  await page.waitForTimeout(600);
  await save(page, "admin-login-halo");
  await page.context().close();
});

test("sign-in under reduced motion: a still halo and a still orb", async ({ browser }) => {
  const page = await open(browser, { reduced: true });
  await page.goto("/giris");
  const halo = page.locator(".ops-login__card > .ops-login__halo");
  await expect(halo).toHaveAttribute("data-still", "");
  await expect(halo.locator("animate, animateTransform")).toHaveCount(0);
  const turning = await page.evaluate(() => [...document.querySelectorAll(".ob-orb > i")].filter((i) => getComputedStyle(i).getPropertyValue("animation-name") !== "none").length);
  expect(turning).toBe(0);
  await save(page, "admin-login-reduced-motion");
  await page.context().close();
});

test("the favicon and the apple icon are the orb", async ({ browser }) => {
  const page = await open(browser);
  await page.goto("/giris");
  await expect(page.locator('link[rel="icon"][href^="/favicon.svg"]')).toHaveCount(1);
  await expect(page.locator('link[rel="apple-touch-icon"][href^="/apple-touch-icon.png"]')).toHaveCount(1);
  for (const path of ["/favicon.svg", "/favicon.ico", "/apple-touch-icon.png"]) expect((await page.request.get(path)).status(), path).toBe(200);
  await page.context().close();
});

test("side bar: the wordmark where there is room, the orb alone in the rail", async ({ browser }) => {
  for (const [width, mode] of [
    [1440, "wide"],
    [1280, "rail"],
  ] as const) {
    const page = await open(browser, { width });
    await page.goto("/giris?geri=%2F");
    await page.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" }).click();
    await page.waitForURL((u) => u.pathname === "/");
    const brand = page.locator(".ops-brand");
    await expect(brand).toHaveAccessibleName(/Önvizit/);
    const wm = brand.locator(".ops-brand__name .ob-wm");
    const icon = brand.locator(".ops-brand__mark .ob-icon");
    if (mode === "wide") {
      await expect(wm).toBeVisible();
      await expect(icon).toBeHidden();
    } else {
      await expect(icon).toBeVisible();
    }
    await save(page, `admin-sidebar-${mode}`);
    await page.context().close();
  }
});
