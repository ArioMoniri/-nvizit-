import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Owner approval 2026-12-26 (C-MED gate, ships with 218 reading A): the kiosk onset strip has the item's own
 * «Bilmiyorum» under it, a quiet key like yes/no's, label only, centred in the dock. At each kiosk size it is on
 * screen without scrolling, the five time cells keep the pack's order, and a touch tap posts onset = "unknown";
 * a time cell still posts its own code. Stills go to onset-shots/ for the owner.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const ONSET = {
  item_id: "onset",
  kind: "single_choice",
  label_tr: "Başlangıç zamanı",
  text_tr: "Şikâyetiniz ne zamandır var?",
  tier: "T0",
  red_flag: false,
  allow_unknown: true,
  options: [
    { code: "today", text_tr: "Bugün" },
    { code: "yesterday", text_tr: "Dün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
  ],
};
const posts = (api: FixtureApi) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown });

async function open(browser: Browser, size: { width: number; height: number }): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: ONSET, presentation: { host: { intro_lines: [] } }, collected: true } as unknown as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .chatx-onset__cell").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500); // the dock eases its height for about a second after a question comes
  const look = () => page.evaluate(() => JSON.stringify(Array.from(document.querySelectorAll(".sg-dock button")).map((b) => b.getBoundingClientRect().top | 0)));
  await expect(async () => {
    const a = await look();
    await page.waitForTimeout(400);
    expect(await look()).toBe(a);
  }).toPass({ timeout: 20_000 });
  return { page, api };
}

const unknownKey = (page: Page) => page.locator(".sg-dock button:not(.chatx-onset__cell)", { hasText: /^Bilmiyorum$/ });

async function tap(page: Page, loc: ReturnType<Page["locator"]>) {
  const b = (await loc.boundingBox())!;
  await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
}

for (const size of SIZES) {
  test(`onset: «Bilmiyorum» under the strip, on screen, centred, and a touch tap posts unknown: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page, api } = await open(browser, size);
    expect(await page.locator(".sg-dock .chatx-onset__cell").evaluateAll((els) => els.map((e) => e.getAttribute("data-code")))).toEqual(["today", "yesterday", "few_days", "weeks", "months"]);
    await expect(unknownKey(page)).toHaveCount(1);
    const geo = await page.evaluate(() => {
      const dock = document.querySelector(".sg-dock")!.getBoundingClientRect();
      const key = Array.from(document.querySelectorAll<HTMLElement>(".sg-dock button")).find((b) => !b.classList.contains("chatx-onset__cell") && (b.textContent ?? "").trim() === "Bilmiyorum")!.getBoundingClientRect();
      const strip = document.querySelector(".sg-dock .chatx-onset")!.getBoundingClientRect();
      const cells = Array.from(document.querySelectorAll(".sg-dock .chatx-onset__cell")).map((c) => c.getBoundingClientRect());
      const on = (r: DOMRect) => r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
      return { keyOn: on(key), cellsOn: cells.every(on), below: key.top >= strip.bottom - 1, dockMid: dock.left + dock.width / 2, keyMid: key.left + key.width / 2, keyH: key.height };
    });
    expect(geo.cellsOn, "the five time cells on screen").toBe(true);
    expect(geo.keyOn, "«Bilmiyorum» on screen without scrolling").toBe(true);
    expect(geo.below, "«Bilmiyorum» under the strip").toBe(true);
    expect(Math.abs(geo.keyMid - geo.dockMid), "centred in the dock").toBeLessThanOrEqual(2);
    expect(geo.keyH, "a full touch target").toBeGreaterThanOrEqual(44);
    mkdirSync("onset-shots", { recursive: true });
    await page.screenshot({ path: `onset-shots/onset-unknown-${size.width}x${size.height}.png` });
    await page.waitForTimeout(700);
    await tap(page, unknownKey(page));
    await expect.poll(() => posts(api).length, { timeout: 8_000, message: "«Bilmiyorum» posted" }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: "unknown" });
    await page.context().close();
  });

  test(`onset: a time cell still posts its own code with «Bilmiyorum» there: ${size.name}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const { page, api } = await open(browser, size);
    await page.waitForTimeout(700);
    await tap(page, page.locator('.sg-dock .chatx-onset__cell[data-code="weeks"]'));
    await expect.poll(() => posts(api).length, { timeout: 8_000, message: "«Birkaç hafta önce» posted" }).toBeGreaterThanOrEqual(1);
    expect(posts(api)[0]).toMatchObject({ item_id: "onset", value: "weeks" });
    await page.context().close();
  });
}
