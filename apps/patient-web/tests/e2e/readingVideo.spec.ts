import { expect, test } from "@playwright/test";
import { mkdirSync, renameSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 (owner, demo bundle 12, item 7): a video of the research reading screen at kiosk size, a reader
 * advancing: «Başla», the sentence being read marked, «Durdur», the next sentence, to the end. Saved as test-results/proof/<browser>-reading.webm. Not an assertion of timing:
 * a film for the owner to watch.
 */
const KIOSK = { width: 1080, height: 1920 };
// The reader's microphone: Chromium's fake device (WebKit's own mock capture device needs nothing).
test.use({
  launchOptions: async ({ browserName }, provide) =>
    provide(browserName === "chromium" ? { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } : {}),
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
  // The reading: «Başla», the reader reads, «Durdur»; the sentence being read carries the marker (data-on) and
  // each one read is marked (data-read). Word by word only where a word-timing source is wired (none in v1.0.1:
  // StageScreen passes StageStory no `words`, so no word is lit at the table; the film shows the sentence marker).
  const dock = page.locator(".sg-dock");
  const lit: number[] = [];
  const rows: number[] = [];
  const on: number[] = [];
  for (let i = 0; i < 8; i++) {
    const start = dock.getByRole("button", { name: "Başla", exact: true });
    if (!(await start.count())) break;
    await start.first().click();
    on.push(await page.locator(".sg-story > li").evaluateAll((ls) => ls.findIndex((l) => l.hasAttribute("data-on"))));
    await page.waitForTimeout(2600);
    lit.push(await page.locator(".sg-story .sg-rw.is-read, .sg-story .sg-rw.is-now").count());
    const stop = dock.getByRole("button", { name: "Durdur", exact: true });
    if (await stop.count()) await stop.first().click();
    await page.waitForTimeout(1200);
    rows.push(await page.locator(".sg-story li[data-read]").count());
  }
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/${browserName}-reading-end.png` });
  await page.waitForTimeout(1500);
  console.log("READ " + JSON.stringify({ browser: browserName, takes: rows.length, read: Math.max(0, ...rows), on, lit }));
  const video = page.video();
  await ctx.close();
  if (video) renameSync(await video.path(), `${OUT}/${browserName}-reading.webm`);
  expect(Math.max(0, ...rows), "the sentences read are marked as the reader goes").toBeGreaterThan(0);
});
