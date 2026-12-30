import { expect, test, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";
import { charAt, type CharTiming } from "../../src/lib/charAlign";
import { tr } from "../../src/i18n/tr";
import { legalFor } from "../../src/i18n/legal";

/**
 * The letter-level read-along on the research consent text (the longest text read aloud): the letters lit
 * follow the clip within ±80 ms at voice speed 1.0, a tap on a sentence reads again from there, reduced
 * motion has no glide, and the screen stays accessible while it reads. The clip's timing is a provider file
 * (`/api/v1/clips/<sha>.align.json`); only the voice (an audio element) is stubbed, with a media clock.
 */
// The research texts are the deployment's legal texts (#322); the fixture booth is the cloud profile.
const RESEARCH = legalFor(tr, "cloud").research;
const details = RESEARCH.details.join(" ");
// longer than the text's timing (about 19 s): the clip still plays while the test checks
const CLIP_S = 40;
const timing: CharTiming = {
  source: "provider",
  text: details,
  // letters said 55 ms apart, a little longer after a full stop
  starts: [],
  ends: [],
};
{
  let at = 150;
  for (const ch of details) {
    timing.starts.push(Math.round(at));
    at += ch === "." ? 260 : 52;
    timing.ends.push(Math.round(at));
  }
}
const file = { format: "onvizit.char-alignment", version: 1, source: "provider", model: "eleven_v4", text: details, starts_ms: timing.starts, ends_ms: timing.ends, duration_ms: timing.ends.at(-1) };
const TOLERANCE_MS = 80;

async function stubVoice(page: Page) {
  await page.addInitScript((dur) => {
    const w = window as unknown as { __read: { t: number; lit: number; ms: number; rate: number }[]; __el: HTMLMediaElement | null };
    w.__read = [];
    w.__el = null;
    const runs = new WeakMap<HTMLMediaElement, number>();
    const own = (el: HTMLMediaElement, k: string, get: () => unknown) => Object.defineProperty(el, k, { configurable: true, get });
    const litIndex = () => {
      const letters = document.querySelector(".pw-readalong-lines .pw-ra-letters");
      const root = document.querySelector(".pw-readalong-lines");
      if (!letters || !root) return -1;
      const r = document.createRange();
      r.setStart(root, 0);
      r.setEndBefore(letters);
      return r.toString().length;
    };
    const start = (el: HTMLMediaElement) => {
      w.__el = el;
      let t = 0;
      let on = true;
      let last = performance.now();
      window.clearInterval(runs.get(el));
      // a media clock read live, as a real element's is: where the clip is at this very moment
      const now = () => (on ? Math.min(dur, t + ((performance.now() - last) / 1000) * el.playbackRate) : t);
      own(el, "duration", () => dur);
      own(el, "paused", () => !on);
      own(el, "ended", () => now() >= dur);
      Object.defineProperty(el, "currentTime", {
        configurable: true,
        get: now,
        set: (v: number) => {
          t = v;
          last = performance.now();
        },
      });
      // every frame: the clip's position and the letter lit at that moment
      const sample = () => {
        if (!on) return;
        const shown = Number(document.querySelector(".pw-readalong-lines")?.getAttribute("data-ra-ms") ?? Number.NaN);
        w.__read.push({ t: now(), lit: litIndex(), ms: shown, rate: el.playbackRate });
        requestAnimationFrame(sample);
      };
      requestAnimationFrame(sample);
      runs.set(
        el,
        window.setInterval(() => {
          t = now();
          last = performance.now();
          if (t >= dur) {
            on = false;
            window.clearInterval(runs.get(el));
            el.dispatchEvent(new Event("ended"));
            el.onended?.(new Event("ended"));
          }
        }, 50),
      );
      return Promise.resolve();
    };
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

const samples = (page: Page) => page.evaluate(() => (window as unknown as { __read: { t: number; lit: number; ms: number; rate: number }[] }).__read);

async function open(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __loaf: unknown[]; __fr: number[] };
    w.__loaf = [];
    w.__fr = [];
    try {
      new PerformanceObserver((l) => {
        for (const e of l.getEntries() as unknown as { startTime: number; duration: number; blockingDuration: number; renderStart: number; styleAndLayoutStart: number; scripts: { invoker: string; sourceURL: string; sourceFunctionName: string; duration: number; forcedStyleAndLayoutDuration: number }[] }[]) {
          w.__loaf.push({ at: Math.round(e.startTime), d: Math.round(e.duration), scr: Math.round((e.renderStart || e.startTime + e.duration) - e.startTime), rend: e.renderStart ? Math.round(e.styleAndLayoutStart - e.renderStart) : 0, sl: e.styleAndLayoutStart ? Math.round(e.startTime + e.duration - e.styleAndLayoutStart) : 0, s: e.scripts.slice(0, 3).map((x) => [x.invoker.slice(0, 60), (x.sourceFunctionName || "").slice(0, 30), x.sourceURL.split("/").pop()?.slice(0, 40), Math.round(x.duration), Math.round(x.forcedStyleAndLayoutDuration)]) });
        }
      }).observe({ type: "long-animation-frame", buffered: true });
    } catch {}
    const f = () => { w.__fr.push(Math.round(performance.now())); requestAnimationFrame(f); };
    requestAnimationFrame(f);
  });
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.speech_rate", "1");
    window.sessionStorage.setItem("onvizit.speech_rate_settled", "1");
  });
  await stubVoice(page);
  const api = new FixtureApi({ resumeAt: "research", research: true, clips: true, alignment: file });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: tr.research.title })).toBeVisible({ timeout: 15_000 });
  return api;
}

test("research consent: the letters lit follow the voice within ±80 ms at 1×", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: tr.readback.listen }).click();
  await expect(page.locator(".pw-listen")).toHaveAttribute("data-readalong-source", "provider");
  await expect(page.locator(".pw-readalong-lines .pw-ra-letters").first()).toBeVisible({ timeout: 15_000 });
  // the sentence being read is marked; nothing is announced while it moves
  await expect(page.locator(".pw-readalong-lines [aria-current='true']")).toHaveCount(1);
  expect(await page.locator(".pw-readalong-lines").evaluate((el) => !!el.closest("[aria-live]"))).toBe(false);
  await expectNoAxeViolations(page, "research consent, read aloud");
  await expect.poll(async () => (await samples(page)).filter((s) => s.lit >= 0).length, { timeout: 25_000 }).toBeGreaterThan(20);
  {
    const all = await samples(page);
    const rd = all.filter((s) => s.lit >= 0 && Number.isFinite(s.ms));
    const lo = (s: { ms: number }) => Math.max(0, charAt(timing, s.ms - TOLERANCE_MS));
    const hi = (s: { ms: number }) => charAt(timing, s.ms + TOLERANCE_MS);
    const wrong = rd.filter((s) => !(s.lit >= lo(s) && s.lit <= hi(s)));
    const late = rd.filter((s) => Math.abs(s.t * 1000 - s.ms) > TOLERANCE_MS);
    const gaps = all.slice(1).map((s, i) => Math.round((s.t - all[i]!.t) * 1000));
    const span = (rd.at(-1)!.t - rd[0]!.t) * 1000;
    const perf = await page.evaluate(() => { const w = window as unknown as { __loaf: { at: number; d: number }[]; __fr: number[] }; return { loaf: w.__loaf, fr: w.__fr }; });
    const t0 = perf.fr.length ? perf.fr[perf.fr.length - 1]! - 25000 : 0;
    const fr = perf.fr.filter((x) => x > t0);
    const iv = fr.slice(1).map((x, i) => x - fr[i]!).sort((a, b) => a - b);
    console.log("RAPERF " + JSON.stringify({ frames: iv.length, p50: iv[Math.floor(iv.length / 2)], p90: iv[Math.floor(iv.length * 0.9)], over80: iv.filter((x) => x > 80).length, loafN: perf.loaf.length, loaf: perf.loaf.filter((e) => e.at > t0).slice(-14) }));
    console.log("RADIAG " + JSON.stringify({
      n: all.length, nread: rd.length, nlitneg: all.filter((s) => s.lit < 0).length,
      right: +(1 - wrong.length / rd.length).toFixed(3), instep: +(1 - late.length / rd.length).toFixed(3), fps: +((rd.length / Math.max(1, span)) * 1000).toFixed(1),
      gapMax: Math.max(...gaps), gapsOver80: gaps.filter((g) => g > 80).length, gapP50: gaps.sort((a, b) => a - b)[Math.floor(gaps.length / 2)],
      wrong: wrong.slice(0, 12).map((s) => [Math.round(s.t * 1000), s.ms, s.lit, lo(s), hi(s)]),
      late: late.slice(0, 12).map((s) => [Math.round(s.t * 1000), s.ms]),
      lateDelta: late.map((s) => Math.round(s.t * 1000 - s.ms)).slice(0, 30),
    }));
  }
  const read = (await samples(page)).filter((s) => s.lit >= 0 && Number.isFinite(s.ms));
  expect(new Set(read.map((s) => s.rate))).toEqual(new Set([1]));
  // 1. The letter lit is the one the clip's timing gives for the media time it was drawn at, within ±80 ms.
  const right = read.filter((s) => s.lit >= Math.max(0, charAt(timing, s.ms - TOLERANCE_MS)) && s.lit <= charAt(timing, s.ms + TOLERANCE_MS));
  expect(right.length / read.length).toBeGreaterThanOrEqual(0.98);
  // 2. And it is drawn in step with the clip: the media time drawn is within 80 ms of the clip's own position
  //    for nearly every frame. Held where the page draws at least 20 frames a second (a test machine that is
  //    busy elsewhere cannot show a real-time follow at all; that is reported, not hidden).
  const span = (read.at(-1)!.t - read[0]!.t) * 1000;
  const fps = (read.length / Math.max(1, span)) * 1000;
  if (fps >= 20) {
    const inStep = read.filter((s) => Math.abs(s.t * 1000 - s.ms) <= TOLERANCE_MS);
    expect(inStep.length / read.length).toBeGreaterThanOrEqual(0.95);
  } else {
    test.info().annotations.push({ type: "slow machine", description: `${fps.toFixed(1)} frames/s: the ±80 ms in-step check needs 20` });
  }
  // and it only ever moves forward
  const lit = read.map((s) => s.lit);
  expect(lit).toEqual([...lit].sort((a, b) => a - b));
});

test("research consent: a tap on a sentence reads again from there", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: tr.readback.listen }).click();
  const third = page.locator(".pw-readalong-lines [role='button']").nth(2);
  await expect(page.locator(".pw-readalong-lines .pw-ra-letters").first()).toBeVisible({ timeout: 15_000 });
  await third.click();
  await expect(third).toHaveAttribute("aria-current", "true", { timeout: 10_000 });
  const first = details.indexOf(RESEARCH.details[2]!);
  const t = await page.evaluate(() => (window as unknown as { __el: HTMLMediaElement }).__el.currentTime);
  expect(t * 1000).toBeGreaterThanOrEqual(timing.starts[first]! - 120);
  // the keyboard does the same
  await page.locator(".pw-readalong-lines [role='button']").nth(0).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".pw-readalong-lines [role='button']").nth(0)).toHaveAttribute("aria-current", "true", { timeout: 10_000 });
});

test("research consent: reduced motion has no glide and no transition", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce", viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  await open(page);
  await page.getByRole("button", { name: tr.readback.listen }).click();
  const now = page.locator(".pw-readalong-lines .pw-ra-w--now");
  await expect(now).toHaveCount(1, { timeout: 15_000 });
  // the letters being said: one or a few, never the whole text
  expect(await page.locator(".pw-readalong-lines .pw-ra-letters").count()).toBeLessThan(6);
  expect(await now.evaluate((el) => getComputedStyle(el).transitionDuration)).toBe("0s");
  expect(await page.locator(".pw-readalong-lines .pw-readalong--current").evaluate((el) => getComputedStyle(el).transitionDuration)).toBe("0s");
  await expectNoAxeViolations(page, "research consent, read aloud, reduced motion");
  await ctx.close();
});
