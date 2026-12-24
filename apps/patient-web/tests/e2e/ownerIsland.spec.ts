import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.2 (owner finding 7, #271 8016143320): the island (the top row: the progress pill, the tools, the flag)
 * never lies over Viva's video. Her frame starts below the row wherever the row crosses her; while her notepad
 * is up the row steps back.
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "landscape", width: 1280, height: 800 },
  { name: "1920x960", width: 1920, height: 960 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "phone", width: 390, height: 844 },
] as const;

for (const size of SIZES) {
  test(`the island is never over her video (${size.name})`, async ({ browser }) => {
    test.setTimeout(90_000);
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } }).install(page);
    await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
    await page.goto("/");
    await expect(page.locator(".sg-dock")).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1500);
    const over = await page.evaluate(() => {
      const top = document.querySelector(".sg-top")!.getBoundingClientRect();
      const video = [...document.querySelectorAll<HTMLVideoElement>(".sg-viva video, .sg-actor video")].find((v) => !v.hidden && getComputedStyle(v).visibility !== "hidden")!;
      const v = video.getBoundingClientRect();
      const crosses = top.left < v.right && top.right > v.left;
      return crosses && v.top < top.bottom ? `video top ${Math.round(v.top)} under the island (bottom ${Math.round(top.bottom)})` : null;
    });
    expect(over).toBeNull();
    // Her notepad up: the row steps back.
    await page.locator(".sg-bar button").first().click();
    await expect(page.locator(".sg-top")).toBeHidden({ timeout: 5000 });
    await ctx.close();
  });
}
