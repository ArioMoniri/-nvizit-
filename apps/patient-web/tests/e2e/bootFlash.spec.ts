import { expect, test, type Page } from "@playwright/test";
import { BOOT_PAGE } from "../../src/booth/Boot";
import { FixtureApi } from "./fixtureApi";
import { captureBoot, expectNoFlash, probeBoot } from "./bootFrames";
import { expectNoAxeViolations } from "./helpers";

/**
 * The pod booth paints nothing of another screen before its first one (the owner's report: "for a fraction
 * of a second the booth loads the old UI, then the new UI"). The old UI was the chat view's frame and a
 * loading card, drawn with the default settings while `GET /booth/presentation` was on its way.
 */
const SIZES = [
  { name: "tablet", width: 768, height: 1024 },
  { name: "landscape", width: 1280, height: 800 },
] as const;

const keypad = (page: Page) => page.locator('.sg-dock[data-d="keypad"]');

for (const size of SIZES) {
  test(`pod: the T.C. screen is the first thing painted, no earlier screen for a frame (${size.width}x${size.height})`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ presentation: {} }).install(page);
    // A slow settings answer widens the window in which the defaults used to paint.
    await page.route("**/api/v1/booth/presentation", async (route) => {
      await new Promise((r) => setTimeout(r, 400));
      await route.fallback();
    });
    await probeBoot(page);
    // The first visit fills the browser cache; the capture is the next one, as after every patient.
    await page.goto("/");
    await expect(keypad(page)).toBeVisible({ timeout: 60_000 });
    // The first visit's welcome (owner decision 156) ends before the capture's reload.
    await expect(page.locator(".ob-intro")).toHaveCount(0, { timeout: 10_000 });
    const cap = await captureBoot(page, "/", keypad);
    await expectNoFlash(page, cap, BOOT_PAGE);
    await ctx.close();
  });
}

test("pod: a resumed session also opens on the stage without the chat frame first", async ({ page }) => {
  test.setTimeout(120_000);
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } }).install(page);
  await probeBoot(page);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  const seen = await page.evaluate(() => (window as unknown as { __bootSeen: string[] }).__bootSeen);
  expect(seen.filter((r) => r === "chatFrame" || r === "loadingCard")).toEqual([]);
});

test("the boot splash is accessible and in the first screen's page colour", async ({ page }) => {
  // Hold the settings: the booth stays on its splash.
  await new FixtureApi({ presentation: {} }).install(page);
  let release: () => void = () => undefined;
  const held = new Promise<void>((r) => (release = r));
  await page.route("**/api/v1/booth/presentation", async (route) => {
    await held;
    await route.fallback();
  });
  await page.goto("/");
  const splash = page.locator('[data-boot="splash"]');
  await expect(splash).toBeAttached();
  await expect(page.getByRole("status")).toHaveText("Yükleniyor");
  expect(await splash.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(245, 245, 243)");
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe("rgb(245, 245, 243)");
  await expect(page.locator(".pw-shell, .ov-skeleton")).toHaveCount(0);
  await expectNoAxeViolations(page, "boot splash");
  release();
  await expect(keypad(page)).toBeVisible({ timeout: 60_000 });
  await expect(splash).toHaveCount(0);
});

test("cloud product: no presentation endpoint, the splash gives way to the chat view", async ({ page }) => {
  await new FixtureApi({}).install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible({ timeout: 60_000 });
  await expect(page.locator('[data-boot="splash"]')).toHaveCount(0);
  await expect(page.locator(".pw-shell")).toBeVisible();
  // The chat view keeps its own canvas.
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe("rgb(242, 242, 247)");
});
