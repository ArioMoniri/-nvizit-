import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { BOOT_PAGE } from "../../src/booth/Boot";
import { captureBoot, expectNoFlash, probeBoot } from "../e2e/bootFrames";
import { CSP_PROBE, startStaticServer, type StaticServer, type Stub } from "./staticServer";

/**
 * The pod's booth as it runs there: the static export as plain files under its hash-only policy, the
 * gateway's API reduced to the settings answer (no BFF: `/bff/context` is the 404 page). Every frame from
 * the reload to the T.C. screen is the splash or the T.C. screen itself (the "old UI for a moment" report).
 */
const OUT = join(process.cwd(), "out");
const STAGE = { version: 1, host: { intro_lines: ["Merhaba, hoş geldiniz! Ben Viva."] }, ui: { mode: "stage" }, reports: { enabled: true } };
const presentation: Stub = (_req, url) => (url.pathname === "/api/v1/booth/presentation" ? { status: 200, body: STAGE } : null);

let pod: StaticServer;
test.beforeAll(async () => {
  pod = await startStaticServer({ out: OUT, stub: presentation });
});
test.afterAll(async () => {
  await pod.close();
});

const keypad = (page: Page) => page.locator('.sg-dock[data-d="keypad"]');

test("the exported page holds the boot splash, styled inline", () => {
  const html = readFileSync(join(OUT, "index.html"), "utf8");
  expect(html).toContain('data-boot="splash"');
  expect(html).toMatch(/<style>[^<]*\.pw-boot\{[^}]*background:#f5f5f3/);
  // Nothing of the chat frame in the document itself.
  expect(html).not.toContain('class="pw-shell');
});

for (const size of [
  { width: 768, height: 1024 },
  { width: 1280, height: 800 },
]) {
  test(`pod export: no frame of another screen before the T.C. screen (${size.width}x${size.height})`, async ({ browser }) => {
    test.setTimeout(120_000);
    const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    // The settings answer takes a moment, as on a busy pod.
    await page.route("**/api/v1/booth/presentation", async (route) => {
      await new Promise((r) => setTimeout(r, 400));
      await route.continue();
    });
    await page.addInitScript(CSP_PROBE);
    await probeBoot(page);
    await page.goto(`${pod.origin}/`);
    await expect(keypad(page)).toBeVisible({ timeout: 60_000 });
    // The first visit's welcome (owner decision 156) ends before the capture's reload.
    await expect(page.locator(".ob-intro")).toHaveCount(0, { timeout: 10_000 });
    const cap = await captureBoot(page, `${pod.origin}/`, keypad);
    await expectNoFlash(page, cap, BOOT_PAGE);
    // The inline critical style is allowed by its hash: no policy violation.
    expect(await page.evaluate(() => (window as unknown as { __cspViolations: string[] }).__cspViolations)).toEqual([]);
    await ctx.close();
  });
}
