import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang, type Scenario } from "./fixtureApi";
import { spread, wordAt, wordsOf } from "../../src/stage/readAlong";

/**
 * RB-61 and RB-62, the booth's last scenes: Viva walks to the printer and the story prints; approved, the
 * sheet folds into a paper plane (no research) or drifts onto the table for the read-aloud (research).
 * Each ends in the resting layout, is skipped by a
 * tap and is a plain fade under reduced motion. With SCENE_SHOTS set, frames of each are saved there
 * (device scale 2).
 */
const SHOTS = process.env.SCENE_SHOTS;
const BASE = ["health_data_processing", "ai_processing_cross_border"];

async function open(browser: Browser, scenario: Scenario, opts: { research?: boolean; reduced?: boolean; size?: { width: number; height: number }; scale?: number } = {}): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({
    viewport: opts.size ?? { width: 1920, height: 1080 },
    deviceScaleFactor: opts.scale ?? 1,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    reducedMotion: opts.reduced ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  // Frames hold the scene's clock still while they are taken (stage/useScene.ts runs on timers).
  if (SHOTS) await page.clock.install();
  // Every phase the stage passes through, recorded as it is set: a phase lasts 300 to 450 ms, shorter than
  // the gaps between a locator's later polls, so waiting for the attribute to be there now can miss one
  // that has come and gone (the combined run under load did, at "settle").
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __phases: string[] }).__phases = seen;
    // And when the patient last pressed or tapped, and when the finish first showed (page clock): a budget
    // is the page's own time, not a busy test runner's round trips.
    const at = { press: 0, fin: 0 };
    (window as unknown as { __at: typeof at }).__at = at;
    for (const type of ["pointerdown", "click"]) document.addEventListener(type, () => (at.press = performance.now()), true);
    new MutationObserver(() => {
      const v = document.querySelector(".stg")?.getAttribute("data-scene") ?? "";
      if (seen[seen.length - 1] !== v) seen.push(v);
      if (!at.fin && document.querySelector(".sg-fin h1")) at.fin = performance.now();
    }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-scene"] });
  });
  const api = new FixtureApi(scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), opts.research ? [...BASE, "research"] : BASE);
  await page.goto("/");
  return { page, api };
}

const story = (lang: Lang = "tr", research = false): Scenario => ({ resumeAt: "story", language: lang, research, presentation: { research: { enabled: research } } });

/**
 * A stub speech service for the read-back: every voice clip "plays" for `CLIP_S` seconds of media time at the
 * element's playback rate (the patient's voice speed), its position readable as on a real element, then ends.
 * Each sample is the clip's position and the word lit at that moment, so a test can hold the two together.
 */
const CLIP_S = 3;
const LAG_MS = 250;
async function stubVoice(page: Page) {
  await page.addInitScript((dur) => {
    const runs = new WeakMap<HTMLMediaElement, number>();
    const w = window as unknown as { __read: { t: number; rate: number; n: number; word: number; text: string }[]; __el: HTMLMediaElement | null };
    w.__read = [];
    w.__el = null;
    const own = (el: HTMLMediaElement, k: string, get: () => unknown) => Object.defineProperty(el, k, { configurable: true, get });
    const start = (el: HTMLMediaElement) => {
      w.__el = el;
      let t = 0;
      let on = true;
      let last = performance.now();
      window.clearInterval(runs.get(el));
      own(el, "duration", () => dur);
      own(el, "paused", () => !on);
      Object.defineProperty(el, "currentTime", { configurable: true, get: () => t, set: (v: number) => (t = v) });
      runs.set(
        el,
        window.setInterval(() => {
          const now = performance.now();
          t = Math.min(dur, t + ((now - last) / 1000) * el.playbackRate);
          last = now;
          const lit = document.querySelector(".sg-story li[data-on] .sg-rw.is-now");
          const li = document.querySelector(".sg-story li[data-on]");
          if (lit && li) {
            const words = [...li.querySelectorAll(".sg-rw")];
            w.__read.push({ t, rate: el.playbackRate, n: [...li.parentElement!.children].indexOf(li) + 1, word: words.indexOf(lit), text: words.map((x) => x.textContent ?? "").join(" ") });
          }
          if (t >= dur) {
            on = false;
            window.clearInterval(runs.get(el));
            el.dispatchEvent(new Event("ended"));
          }
        }, 25),
      );
      return Promise.resolve();
    };
    // Only the voice (an audio element) is stubbed; her clips (video) play as they do.
    const { play, pause } = HTMLMediaElement.prototype;
    HTMLMediaElement.prototype.play = function stubPlay(this: HTMLMediaElement) {
      return this instanceof HTMLAudioElement ? start(this) : play.call(this);
    };
    HTMLMediaElement.prototype.pause = function stubPause(this: HTMLMediaElement) {
      if (!(this instanceof HTMLAudioElement)) return pause.call(this);
      window.clearInterval(runs.get(this));
      own(this, "paused", () => true);
    };
  }, CLIP_S);
}
const readSamples = (page: Page) => page.evaluate(() => (window as unknown as { __read: { t: number; rate: number; n: number; word: number; text: string }[] }).__read);
const root = (page: Page) => page.locator(".stg");
/** The scene phases the stage has shown so far, in order ("" between scenes). */
const phases = (page: Page) => page.evaluate(() => (window as unknown as { __phases: string[] }).__phases.filter(Boolean));
/** Page-clock ms from the patient's last press or tap to the finish showing. */
const toFinish = (page: Page) => page.evaluate(() => {
  const at = (window as unknown as { __at: { press: number; fin: number } }).__at;
  return at.fin - at.press;
});
/** The stage has reached `phase` (it may already have moved on). */
const reached = (page: Page, phase: string, timeout = 5000) => expect.poll(() => phases(page), { timeout }).toContain(phase);

/**
 * A frame of the scene: its clock and animations held still for the picture, then let go. With `at`, the
 * animations running now are first set to that many ms after their start (the frame is the same on a
 * slow machine).
 */
async function frame(page: Page, name: string, at?: number) {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  const now = await page.evaluate((t) => {
    // Only what is running is held (play() on a finished animation would start it again).
    const held = document.getAnimations().filter((a) => a.playState === "running");
    held.forEach((a) => {
      a.pause();
      if (t !== null) {
        const end = a.effect?.getComputedTiming().endTime;
        a.currentTime = Math.min(t, typeof end === "number" ? end - 1 : t);
      }
    });
    (window as unknown as { __held: Animation[] }).__held = held;
    return Date.now();
  }, at ?? null);
  // The fake clock may run a little behind the page's own reading of it: step a little ahead.
  for (const ahead of [40, 120, 300, 800]) {
    try {
      await page.clock.pauseAt(now + ahead);
      break;
    } catch {
      // too close to its present: try a little further on
    }
  }
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.evaluate(() => (window as unknown as { __held: Animation[] }).__held.forEach((a) => a.play()));
  await page.clock.resume();
}

test("print (v1.0.1 receipt): the pill rises and waits, sweeps to its check, the receipt feeds out of it, is cut and settles, then the keys", async ({ browser }) => {
  const { page } = await open(browser, story(), { scale: SHOTS ? 2 : 1 });
  await expect(root(page)).toHaveAttribute("data-feed", "", { timeout: 10_000 });
  await reached(page, "print", 10_000);
  await frame(page, "print-1-sweep", 300);
  await frame(page, "print-2-feeding", 1500);
  await reached(page, "cut");
  await reached(page, "settle");
  await frame(page, "print-3-settle", 220);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 5000 });
  // Every phase, once, in order: no walk to a printer, there is none.
  expect(await phases(page)).toEqual(["gather", "print", "cut", "settle"]);
  await expect(page.getByTestId("story")).toBeVisible();
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled();
  await expect(page.locator(".sg-printer")).toHaveCount(0);
  await page.waitForTimeout(400);
  await frame(page, "print-4-rest");
  await page.context().close();
});

test("print: a tap skips to the sheet at once", async ({ browser }) => {
  const { page } = await open(browser, story());
  await expect(root(page)).toHaveAttribute("data-scene", /gather|walk|print/, { timeout: 10_000 });
  await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/);
  await expect(page.getByTestId("story-sheet")).toBeVisible();
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeVisible();
  await page.context().close();
});

for (const lang of ["tr", "ar"] as const) {
  test(`plane: approved without research, the sheet folds and flies to the doctor, then the finish (${lang})`, async ({ browser }) => {
    const { page, api } = await open(browser, story(lang), { scale: SHOTS ? 2 : 1 });
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
    await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
    await page.locator(".sg-dock .sg-key--pri").click();
    await expect(page.locator(".sg-plane")).toBeVisible();
    await frame(page, `plane-${lang}-1-lift`, 300);
    await frame(page, `plane-${lang}-2-fold`, 700);
    await frame(page, `plane-${lang}-3-fly`, 2300);
    await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 8000 });
    // v1.0.0 redo: sign, fold and flight unhurried, about 5.4 s in all (the frames above hold the motion).
    if (!SHOTS) expect(await toFinish(page)).toBeLessThan(7500);
    expect(api.posts("/story/decision")).toEqual([{ decision: "approved", story_sha256: expect.stringMatching(/^[0-9a-f]{64}$/) }]);
    await page.waitForTimeout(1600);
    await frame(page, `plane-${lang}-4-confirmation`);
    await page.context().close();
  });
}

test("plane: a tap ends the flight at once", async ({ browser }) => {
  const { page } = await open(browser, story());
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.locator(".sg-plane")).toBeVisible();
  await page.getByTestId("scene-skip").dispatchEvent("pointerdown");
  await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 3000 });
  expect(await toFinish(page)).toBeLessThan(1200);
  await page.context().close();
});

test("drift: approved with research, the sheet drifts onto the table, the read-aloud there, then the research screen", async ({ browser }) => {
  const { page, api } = await open(browser, story("tr", true), { research: true, scale: SHOTS ? 2 : 1 });
  await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 15_000 });
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
  // Before the approval there is nothing to record: the read-aloud is at the table.
  await expect(page.getByTestId("read-aloud")).toHaveCount(0);
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(root(page)).toHaveAttribute("data-table", "");
  await reached(page, "drift");
  await frame(page, "drift-1-wind", 420);
  await frame(page, "drift-2-down", 1250);
  await reached(page, "zoom", 3000);
  await frame(page, "drift-3-zoom", 1950);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 3000 });
  expect((await phases(page)).slice(-3)).toEqual(["drift", "land", "zoom"]);
  await expect(page.getByTestId("read-aloud")).toBeAttached();
  await expect(page.locator(".sg-story li[data-on]")).toHaveCount(1);
  await page.waitForTimeout(300);
  await frame(page, "drift-4-table");
  expect(api.posts("/story/decision")).toHaveLength(1);
  await page.locator(".sg-alt").click();
  // The research screen as before (its consent and withdrawal code).
  await expect(page.getByRole("checkbox").first()).toBeVisible({ timeout: 10_000 });
  await page.context().close();
});

test("reduced motion: no walk, no plane, only fades", async ({ browser }) => {
  const { page } = await open(browser, story(), { reduced: true });
  await expect(page.getByTestId("story")).toBeVisible({ timeout: 15_000 });
  await expect(page.locator(".sg-printer")).toHaveCount(0);
  await expect(root(page)).not.toHaveAttribute("data-scene", /.*/, { timeout: 3000 });
  await page.locator(".sg-dock .sg-key--pri").click();
  await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 3000 });
  await expect(page.locator(".sg-plane")).toHaveCount(0);
  await page.context().close();
});

test("read-back: the word the voice has reached is lit, in step with the clip at the patient's voice speed (RB-64b)", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await stubVoice(page);
  // The patient slowed the voice down: the clips play at 0.8.
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.speech_rate", "0.8");
    window.sessionStorage.setItem("onvizit.speech_rate_settled", "1");
  });
  const api = new FixtureApi({ ...story(), clips: true });
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
  await page.goto("/");
  await expect(page.getByTestId("story")).toBeVisible({ timeout: 15_000 });
  // The first sentence is read back: its words light one after another, never more than one at a time.
  const first = page.locator(".sg-story li").first();
  await expect(first.locator(".sg-rw.is-now")).toHaveCount(1, { timeout: 10_000 });
  await expect.poll(async () => new Set((await readSamples(page)).filter((r) => r.n === 1).map((r) => r.word)).size, { timeout: 10_000 }).toBeGreaterThanOrEqual(4);
  // Then the voice moves on to the second sentence, and the highlight with it.
  await expect.poll(async () => (await readSamples(page)).some((r) => r.n === 2), { timeout: 10_000 }).toBe(true);
  const samples = await readSamples(page);
  expect(new Set(samples.map((r) => r.rate))).toEqual(new Set([0.8]));
  for (const n of [1, 2]) {
    const of = samples.filter((r) => r.n === n);
    // The word lit only moves forward through the sentence ...
    expect(of.map((r) => r.word)).toEqual([...of.map((r) => r.word)].sort((a, b) => a - b));
    // ... is never ahead of the clip, and is the word the clip's position has reached: within `LAG_MS` of
    // the clip for nearly every sample (the booth follows the clip on its own tick; a busy test machine
    // runs a timer late now and then).
    const timed = spread(wordsOf(of[0]!.text), CLIP_S * 1000);
    for (const r of of) expect(r.word).toBeLessThanOrEqual(wordAt(timed, r.t * 1000));
    const inStep = of.filter((r) => r.word >= wordAt(timed, r.t * 1000 - LAG_MS)).length;
    expect(inStep / of.length).toBeGreaterThanOrEqual(0.9);
  }
  await ctx.close();
});

// RB-62, the notepad she shows during the visit: tests/e2e/notepad.spec.ts.
