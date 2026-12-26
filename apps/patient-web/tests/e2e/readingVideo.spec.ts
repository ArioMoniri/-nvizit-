import { expect, test } from "@playwright/test";
import { mkdirSync, renameSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 (owner, demo bundle 12, item 7): a video of the research reading screen at kiosk size, a reader
 * advancing: «Okumaya başla», the words lit in turn as the guide follows, «Okumayı bitirdim», the next
 * sentence, to the end. Saved as test-results/proof/<browser>-reading.webm. Not an assertion of timing:
 * a film for the owner to watch.
 */
const KIOSK = { width: 1080, height: 1920 };
// The reader's microphone: Chromium's fake device (WebKit's own mock capture device needs nothing).
test.use({
  launchOptions: async ({ browserName }, use) =>
    use(browserName === "chromium" ? { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } : {}),
});
const OUT = "test-results/proof";

test("the research reading screen, a reader advancing (video)", async ({ browser, browserName }) => {
  test.setTimeout(240_000);
  mkdirSync(`${OUT}/video-tmp`, { recursive: true });
  const ctx = await browser.newContext({
    viewport: KIOSK,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    recordVideo: { dir: `${OUT}/video-tmp`, size: { width: 540, height: 960 } },
    ...(browserName === "chromium" ? { permissions: ["microphone"] } : {}),
  });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "story", language: "tr", research: true, presentation: { research: { enabled: true } } }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), ["health_data_processing", "ai_processing_cross_border", "research"]);
  await page.goto("/");
  const pri = page.locator(".sg-dock .sg-key--pri");
  await expect(pri).toBeEnabled({ timeout: 30_000 });
  await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
  await page.waitForTimeout(1500);
  await pri.click(); // «Evet, doğru»: the sheet drifts onto the table
  await expect(page.locator(".stg")).toHaveAttribute("data-table", "", { timeout: 15_000 });
  await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${OUT}/${browserName}-reading-table.png` });
  console.log("READ-DOCK " + JSON.stringify(await page.locator(".sg-dock button").allTextContents()));
  const lit: number[] = [];
  for (let i = 0; i < 8; i++) {
    const startKey = page.locator(".sg-dock button", { hasText: "Okumaya başla" });
    if (!(await startKey.count())) break;
    await startKey.first().click();
    // the guide lights the sentence's words over the time it takes to read it
    for (let t = 0; t < 30; t++) {
      await page.waitForTimeout(500);
      const now = await page.locator(".sg-story li[data-on] .sg-rw.is-read, .sg-story li[data-on] .sg-rw.is-now").count();
      const all = await page.locator(".sg-story li[data-on] .sg-rw").count();
      if (all && now >= all) break;
    }
    lit.push(await page.locator(".sg-story li[data-on] .sg-rw.is-read, .sg-story li[data-on] .sg-rw.is-now").count());
    await page.waitForTimeout(700);
    const stopKey = page.locator(".sg-dock button", { hasText: "Okumayı bitirdim" });
    if (await stopKey.count()) await stopKey.first().click();
    await page.waitForTimeout(900);
  }
  await page.waitForTimeout(1500);
  console.log("READ " + JSON.stringify({ browser: browserName, sentences: lit.length, lit }));
  const video = page.video();
  await ctx.close();
  if (video) renameSync(await video.path(), `${OUT}/${browserName}-reading.webm`);
  expect(lit.length, "at least one sentence was read").toBeGreaterThan(0);
});
