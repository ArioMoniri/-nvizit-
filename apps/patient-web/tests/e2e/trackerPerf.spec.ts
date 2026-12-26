import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * H1.1 proof (C-MED; tests only, the tracker code is H1's, untouched): the shift tracker's cost and its quiet
 * moments, measured from outside.
 * - Its one tile query per frame (stage/settleGuard.ts sample(): the tray's `.sg-opt, .sg-yes, .sg-no`) is counted;
 *   "tracker off" answers that one query with no tiles (so it measures nothing), everything else as it is.
 * - Frame cost, tracker on vs off, at 4x CPU throttling: during the hand-over slide (the colleague's video playing)
 *   and while the host speaks a lip-synced line. Three rounds each.
 * - Nothing measured with no tiles on screen (the empty tray).
 * - The page hidden (another tab in front): no samples, and no frame callbacks run at all (the browser runs none
 *   for a hidden page, so the tracker's loop asks for no further frame). Visible again: it resumes, and a tap on a
 *   settled tile posts its answer.
 */
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const COLLEAGUE = { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." };
const TILES = ".sg-opt, .sg-yes, .sg-no";
type PW = { __trackerOff?: boolean; __samples?: number; __tilesMeasured?: number; __rafRuns?: number; __rafAsks?: number };

/** Counts the tracker's tile query (and, with `off`, answers it with nothing) and every frame callback asked and run. */
async function instrument(page: Page, off: boolean) {
  await page.addInitScript(
    ({ o, sel }) => {
      const w = window as unknown as PW;
      w.__trackerOff = o;
      w.__samples = 0;
      w.__tilesMeasured = 0;
      w.__rafRuns = 0;
      w.__rafAsks = 0;
      const qsa = Element.prototype.querySelectorAll;
      const none = document.createElement("div");
      Element.prototype.querySelectorAll = function (this: Element, s: string) {
        if (s === sel) {
          w.__samples = (w.__samples ?? 0) + 1;
          if (w.__trackerOff) return qsa.call(none, "x");
          const found = qsa.call(this, s);
          w.__tilesMeasured = (w.__tilesMeasured ?? 0) + found.length;
          return found;
        }
        return qsa.call(this, s);
      } as typeof Element.prototype.querySelectorAll;
      const raf = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = (cb: FrameRequestCallback) => {
        w.__rafAsks = (w.__rafAsks ?? 0) + 1;
        return raf((t) => {
          w.__rafRuns = (w.__rafRuns ?? 0) + 1;
          cb(t);
        });
      };
    },
    { o: off, sel: TILES },
  );
}

async function open(browser: Browser, scenario: Scenario, off: boolean, throttle = true): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await instrument(page, off);
  if (throttle) {
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  }
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
  return { page, api };
}

/** Frame intervals over `ms`: mean, p95, frames over 50 ms, and the tracker's samples in that time. */
async function frames(page: Page, ms: number) {
  return page.evaluate(
    (dur) =>
      new Promise<{ n: number; mean: number; p95: number; long: number; video: boolean; tiles: number; samples: number; tilesMeasured: number }>((done) => {
        const w = window as unknown as PW;
        const s0 = w.__samples ?? 0;
        const m0 = w.__tilesMeasured ?? 0;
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
            done({
              n: d.length,
              mean: Math.round((d.reduce((a, b) => a + b, 0) / d.length) * 100) / 100,
              p95: Math.round((s[Math.floor(s.length * 0.95)] ?? 0) * 100) / 100,
              long: d.filter((x) => x > 50).length,
              video,
              tiles: document.querySelectorAll(".sg-dock .sg-opt, .sg-dock .sg-yes, .sg-dock .sg-no").length,
              samples: (w.__samples ?? 0) - s0,
              tilesMeasured: (w.__tilesMeasured ?? 0) - m0,
            });
          }
        };
        requestAnimationFrame(f);
      }),
    ms,
  );
}

const log = (label: string, v: unknown) => console.log(`PERF ${label} ${JSON.stringify(v)}`);
const counts = (page: Page) =>
  page.evaluate(() => {
    const w = window as unknown as PW;
    return { hidden: document.hidden, state: document.visibilityState, samples: w.__samples ?? 0, rafRuns: w.__rafRuns ?? 0, rafAsks: w.__rafAsks ?? 0 };
  });
const answers = (api: FixtureApi) => api.calls.filter((x) => x.method === "POST" && /answers$/.test(x.path)).length;

for (let round = 1; round <= 3; round++) {
  for (const off of [true, false]) {
    const mode = off ? "off" : "on";
    test(`frame cost during the hand-over slide, tracker ${mode}, round ${round}`, async ({ browser }) => {
      test.setTimeout(150_000);
      const { page } = await open(browser, { resumeAt: "question_1", followupAt: "question_1", presentation: { host: { intro_lines: [] }, colleague: COLLEAGUE }, collected: true } as Scenario, off);
      await expect(page.locator('.stg[data-stage="hv"]')).toBeVisible({ timeout: 60_000 });
      await expect(page.locator(".sg-dock .sg-opt, .sg-dock .sg-yes").first()).toBeVisible({ timeout: 60_000 });
      const r = await frames(page, 2000);
      log(`slide ${mode} r${round}`, r);
      if (off) expect(r.tilesMeasured).toBe(0);
      await page.context().close();
    });
    test(`frame cost while the host speaks a lip-synced line, tracker ${mode}, round ${round}`, async ({ browser }) => {
      test.setTimeout(150_000);
      const { page } = await open(browser, { resumeAt: "question_1", clips: true, collected: true } as Scenario, off);
      await page.waitForTimeout(1500);
      const r = await frames(page, 4000);
      log(`lipsync ${mode} r${round}`, r);
      if (off) expect(r.tilesMeasured).toBe(0);
      await page.context().close();
    });
  }
}

test("the empty tray: no tiles on screen, nothing measured", async ({ browser }) => {
  test.setTimeout(120_000);
  const { page } = await open(browser, { resumeAt: "narrative", presentation: { host: { intro_lines: [] } }, collected: true } as Scenario, false, false);
  await page.waitForTimeout(3000);
  const r = await frames(page, 2000);
  log("empty-tray", r);
  expect(r.tiles).toBe(0);
  expect(r.tilesMeasured).toBe(0);
  await page.context().close();
});

test("the page hidden: no samples, no frames; visible again: it resumes and a settled tap posts", async ({ browser }) => {
  test.setTimeout(150_000);
  const { page, api } = await open(browser, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true } as Scenario, false, false);
  await expect(page.locator(".sg-dock .sg-yes").first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(2500); // the tiles settle
  const before = await counts(page);
  // another tab in front: the booth's page is hidden
  const other = await page.context().newPage();
  await other.goto("about:blank");
  await other.bringToFront();
  await page.waitForTimeout(500);
  const a = await counts(page);
  await page.waitForTimeout(3000);
  const b = await counts(page);
  log("hidden", { before, a, b, samplesWhileHidden: b.samples - a.samples, framesRunWhileHidden: b.rafRuns - a.rafRuns, framesAskedWhileHidden: b.rafAsks - a.rafAsks });
  expect(a.hidden, "the page did not become hidden behind another tab").toBe(true);
  expect(b.samples - a.samples, "samples while hidden").toBe(0);
  expect(b.rafRuns - a.rafRuns, "frame callbacks run while hidden").toBe(0);
  expect(b.rafAsks - a.rafAsks, "frames asked for while hidden").toBe(0);
  // visible again
  await page.bringToFront();
  await expect.poll(() => page.evaluate(() => document.visibilityState), { timeout: 10_000 }).toBe("visible");
  await page.waitForTimeout(1500);
  const c = await counts(page);
  log("visible-again", { c, samplesSinceVisible: c.samples - b.samples });
  expect(c.samples - b.samples, "the tracker resumed sampling").toBeGreaterThan(0);
  const from = answers(api);
  const yes = await page.locator(".sg-dock .sg-yes").first().boundingBox();
  await page.touchscreen.tap(yes!.x + yes!.width / 2, yes!.y + yes!.height / 2);
  await expect.poll(() => answers(api) - from, { timeout: 15_000, message: "a settled tap after the page came back posts" }).toBe(1);
  log("tap-after-visible", "posted");
  await page.context().close();
});
