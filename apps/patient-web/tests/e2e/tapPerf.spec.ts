import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * PROOF ONLY (C-MED, v1.0.0 tap fix, never merged): the frame cost of the shift tracker (one
 * getBoundingClientRect per answer tile per frame), tracker on vs off, at 4x CPU throttling, during the
 * hand-over slide (the colleague's video playing) and while the host speaks a lip-synced line; and that it
 * measures nothing with no tiles on screen or with the page hidden.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const COLLEAGUE = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };
type PW = { __noShiftTracker?: boolean; __shiftMeasures?: number; __frames?: number[] };

async function open(browser: Browser, scenario: Scenario, off: boolean): Promise<Page> {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.addInitScript((o) => {
    const w = window as unknown as PW;
    w.__noShiftTracker = o;
    w.__shiftMeasures = 0;
  }, off);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  return page;
}

/** rAF intervals over `ms`: mean, p95, frames over 50 ms; and whether a video was playing. */
async function frames(page: Page, ms: number) {
  return page.evaluate(
    (dur) =>
      new Promise<{ n: number; mean: number; p95: number; long: number; video: boolean; tiles: number }>((done) => {
        const d: number[] = [];
        let last = performance.now();
        const end = last + dur;
        let video = false;
        const f = (t: number) => {
          d.push(t - last);
          last = t;
          video ||= Array.from(document.querySelectorAll("video")).some((v) => !v.paused && v.readyState >= 2);
          if (t < end) requestAnimationFrame(f);
          else {
            const s = [...d].sort((a, b) => a - b);
            done({ n: d.length, mean: d.reduce((a, b) => a + b, 0) / d.length, p95: s[Math.floor(s.length * 0.95)] ?? 0, long: d.filter((x) => x > 50).length, video, tiles: document.querySelectorAll(".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no").length });
          }
        };
        requestAnimationFrame(f);
      }),
    ms,
  );
}

const log = (label: string, v: unknown) => console.log(`PERF ${label} ${JSON.stringify(v)}`);

for (let round = 1; round <= 3; round++) {
  for (const off of [true, false]) {
    const mode = off ? "off" : "on";
    test(`frame cost during the hand-over slide, tracker ${mode}, round ${round}`, async ({ browser }) => {
      test.setTimeout(150_000);
      const page = await open(browser, { resumeAt: "question_1", followupAt: "question_1", presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true }, off);
      await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
      await expect(page.locator(".sg-dock .sg-opt, .sg-dock .sg-yes").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForFunction(() => document.querySelector<HTMLElement>(".stg")?.dataset.stage !== "hv", null, { timeout: 60_000, polling: "raf" });
      log(`slide ${mode} r${round}`, { ...(await frames(page, 2000)), measures: await page.evaluate(() => (window as unknown as PW).__shiftMeasures) });
      await page.context().close();
    });
    test(`frame cost while the host speaks a lip-synced line, tracker ${mode}, round ${round}`, async ({ browser }) => {
      test.setTimeout(150_000);
      const page = await open(browser, { resumeAt: "question_1", clips: true, alignment: true, collected: true } as Scenario, off);
      await page.waitForTimeout(1500);
      log(`lipsync ${mode} r${round}`, { ...(await frames(page, 4000)), measures: await page.evaluate(() => (window as unknown as PW).__shiftMeasures) });
      await page.context().close();
    });
  }
}

test("no measuring with no tiles on screen, nor with the page hidden", async ({ browser }) => {
  test.setTimeout(150_000);
  // No tiles: the consent / opening before any question (no resume).
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "narrative", presentation: { host: { intro_lines: [] } }, collected: true } as Scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3000);
  const none = await page.evaluate(() => ({ measures: (window as unknown as PW).__shiftMeasures ?? 0, tiles: document.querySelectorAll(".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no").length }));
  log("no-tiles", none);
  if (none.tiles === 0) expect(none.measures).toBe(0);
  await ctx.close();
  // Hidden: tiles on screen, then another tab in front.
  const ctx2 = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: "tr-TR", serviceWorkers: "block" });
  const p2 = await ctx2.newPage();
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true }).install(p2);
  await p2.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await p2.goto("/");
  await expect(p2.locator(".sg-dock .sg-opt, .sg-dock .sg-yes").first()).toBeVisible({ timeout: 60_000 });
  const other = await ctx2.newPage();
  await other.bringToFront();
  await p2.waitForTimeout(500);
  const a = await p2.evaluate(() => ({ hidden: document.hidden, measures: (window as unknown as PW).__shiftMeasures ?? 0 }));
  await p2.waitForTimeout(3000);
  const b = await p2.evaluate(() => ({ hidden: document.hidden, measures: (window as unknown as PW).__shiftMeasures ?? 0 }));
  log("hidden", { a, b });
  if (a.hidden && b.hidden) expect(b.measures).toBe(a.measures);
  await ctx2.close();
});
