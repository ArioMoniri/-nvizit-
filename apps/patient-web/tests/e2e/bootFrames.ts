import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, type Locator, type Page } from "@playwright/test";

/**
 * The booth's first paint, frame by frame (the "old screen for a moment, then the new one" report).
 *
 * `captureBoot` reloads a booth that is already up (what the kiosk does after every patient), records every
 * frame the compositor paints from just before the reload until the first screen is ready (the DevTools
 * screencast sends one per painted frame, about every 16 ms while something changes), and notes which
 * roots the page mounted, from the first byte of the document on. `expectNoFlash` then requires:
 *
 * - DOM: only the boot splash and the stage were ever mounted; never the chat frame or a loading card;
 * - pixels: every frame is either the splash (one flat page colour) or shows the first screen's own page
 *   (its top band, where the final screen is bare page, has the final screen's colour), the last frame
 *   included. The stage's own entrance motion is allowed; another screen's colours are not. Frames from
 *   before the reload are the same first screen, so they pass as well. The welcome over the first screen
 *   (owner decision 156, OrbIntro: the Ö-orb lockup on its wash) is that entrance: frames painted while it
 *   is up are the first screen's own.
 */

/** Roots the probe watches: the boot splash, the stage, and the two screens that used to flash first. */
const ROOTS = { splash: ".pw-boot", stage: ".stg", chatFrame: ".pw-shell", loadingCard: ".ov-skeleton" } as const;
type Root = keyof typeof ROOTS;

const PROBE = `(() => {
  const roots = ${JSON.stringify(ROOTS)};
  const seen = [];
  window.__bootSeen = seen;
  const note = () => {
    for (const [name, sel] of Object.entries(roots)) if (!seen.includes(name) && document.querySelector(sel)) seen.push(name);
  };
  // The welcome's time on screen (ms since the epoch), for the frames painted under it.
  const intro = [];
  window.__bootIntro = intro;
  const watch = () => {
    const up = !!document.querySelector(".ob-intro");
    const last = intro[intro.length - 1];
    if (up && (!last || last[1] !== null)) intro.push([Date.now(), null]);
    if (!up && last && last[1] === null) last[1] = Date.now();
  };
  new MutationObserver(() => { note(); watch(); }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] });
})();`;

export interface BootCapture {
  /** Root names in the order they first appeared. */
  seen: Root[];
  /** PNG frames, base64, in paint order. */
  frames: string[];
  /** Each frame's paint time, ms since the epoch (the screencast's own timestamp). */
  times: number[];
  /** The spans the welcome (decision 156) was up, ms since the epoch; an open end is still up. */
  intro: [number, number | null][];
  /** The ready first screen, PNG base64. */
  final: string;
  width: number;
  height: number;
}

/** Installs the DOM probe; call once per page, before the first `goto`. */
export async function probeBoot(page: Page): Promise<void> {
  await page.addInitScript(PROBE);
}

/** Reloads the booth at `url` and records its boot until `ready` is visible and settled. */
export async function captureBoot(page: Page, url: string, ready: (page: Page) => Locator): Promise<BootCapture> {
  const size = page.viewportSize();
  if (!size) throw new Error("captureBoot needs a fixed viewport");
  const cdp = await page.context().newCDPSession(page);
  const frames: string[] = [];
  const times: number[] = [];
  cdp.on("Page.screencastFrame", (f) => {
    frames.push(f.data);
    times.push((f.metadata.timestamp ?? 0) * 1000);
    void cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => undefined);
  });
  await cdp.send("Page.startScreencast", { format: "png", everyNthFrame: 1, maxWidth: size.width, maxHeight: size.height });
  const response = await page.goto(url);
  // The document is fetched again on every visit: never a copy from an earlier build.
  expect(response?.fromServiceWorker() ?? false, "document from a service worker").toBe(false);
  expect(response?.headers()["cache-control"] ?? "", "document cache policy").toContain("no-store");
  await expect(ready(page)).toBeVisible({ timeout: 60_000 });
  // Let the first screen's entrance finish, then take it as the reference.
  await page.waitForTimeout(2_500);
  await cdp.send("Page.stopScreencast");
  await cdp.detach();
  const final = (await page.screenshot({ animations: "disabled" })).toString("base64");
  const seen = (await page.evaluate(() => (window as unknown as { __bootSeen: string[] }).__bootSeen)) as Root[];
  const intro = (await page.evaluate(() => (window as unknown as { __bootIntro?: [number, number | null][] }).__bootIntro ?? [])) as [number, number | null][];
  // For a look at the frames themselves: BOOT_FRAMES_DIR=/some/dir pnpm e2e … writes them as PNG files.
  const dir = process.env.BOOT_FRAMES_DIR;
  if (dir) {
    const into = join(dir, `${size.width}x${size.height}`);
    mkdirSync(into, { recursive: true });
    frames.forEach((f, i) => writeFileSync(join(into, `frame-${String(i).padStart(3, "0")}.png`), Buffer.from(f, "base64")));
    writeFileSync(join(into, "final.png"), Buffer.from(final, "base64"));
  }
  return { seen, frames, times, intro, width: size.width, height: size.height, final };
}

interface FrameVerdict {
  index: number;
  /** Share of pixels that are the splash colour. */
  flat: number;
  /** Top-band points (bare page on the final screen) whose colour differs from the final screen's. */
  offBand: number;
  /** Share of pixels that differ from the final screen. */
  diff: number;
}

/**
 * Decodes the frames in a scratch page (canvas) and measures each against the final screen. One frame per
 * call: all of a 1280x800 capture at once is some 70 MB of base64 in one message, and a scratch renderer that
 * follows other tests in the worker was killed under it ("Target page, context or browser has been closed").
 */
async function measure(page: Page, cap: BootCapture, splash: string): Promise<FrameVerdict[]> {
  const scratch = await page.context().newPage();
  try {
    const bandSize = await scratch.evaluate(
      async ({ final, splash }) => {
        const pixels = async (b64: string) => {
          const img = new Image();
          img.src = `data:image/png;base64,${b64}`;
          await img.decode();
          const c = document.createElement("canvas");
          c.width = img.width;
          c.height = img.height;
          const g = c.getContext("2d", { willReadFrequently: true })!;
          g.drawImage(img, 0, 0);
          return { w: img.width, h: img.height, d: g.getImageData(0, 0, img.width, img.height).data };
        };
        const hex = (s: string) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
        const [sr, sg, sb] = hex(splash);
        // Within a few levels per channel: PNG frames are exact, a compositor may round by one or two.
        const near = (a: Uint8ClampedArray, i: number, r: number, g: number, b: number) => Math.abs(a[i]! - r) + Math.abs(a[i + 1]! - g) + Math.abs(a[i + 2]! - b) <= 6;
        const F = await pixels(final);
        // The band: points along the top edge where the final screen is bare page (no logo, no character).
        const band: number[] = [];
        for (let y = 4; y < 40; y += 12) for (let x = 4; x < F.w; x += 16) {
          const i = (y * F.w + x) * 4;
          if (near(F.d, i, sr!, sg!, sb!)) band.push(i);
        }
        const one = async (b64: string) => {
          const P = await pixels(b64);
          if (P.w !== F.w || P.h !== F.h) return { flat: 0, offBand: band.length, diff: 1 };
          let flat = 0;
          let diff = 0;
          for (let i = 0; i < P.d.length; i += 4) {
            if (near(P.d, i, sr!, sg!, sb!)) flat++;
            if (!near(P.d, i, F.d[i]!, F.d[i + 1]!, F.d[i + 2]!)) diff++;
          }
          const offBand = band.filter((i) => !near(P.d, i, F.d[i]!, F.d[i + 1]!, F.d[i + 2]!)).length;
          const n = P.d.length / 4;
          return { flat: flat / n, offBand, diff: diff / n };
        };
        (window as unknown as { __measure: typeof one }).__measure = one;
        return band.length;
      },
      { final: cap.final, splash },
    );
    if (bandSize < 20) throw new Error(`the final screen has too little bare page along its top edge (${bandSize} points)`);
    const out: FrameVerdict[] = [];
    for (let k = 0; k < cap.frames.length; k++) {
      const v = await scratch.evaluate((b64) => (window as unknown as { __measure: (b: string) => Promise<Omit<FrameVerdict, "index">> }).__measure(b64), cap.frames[k]!);
      out.push({ index: k, ...v });
    }
    return out;
  } finally {
    await scratch.close();
  }
}

/** Fails when any frame of the boot shows something other than the splash or the first screen itself. */
export async function expectNoFlash(page: Page, cap: BootCapture, splash: string): Promise<void> {
  expect(cap.seen.filter((r) => r === "chatFrame" || r === "loadingCard"), "screens mounted before the first screen").toEqual([]);
  expect(cap.seen).toContain("stage");
  if (cap.seen.includes("splash")) expect(cap.seen.indexOf("splash"), "the splash comes before the stage").toBeLessThan(cap.seen.indexOf("stage"));
  expect(cap.frames.length, "painted frames captured").toBeGreaterThan(1);
  const verdicts = await measure(page, cap, splash);
  // A frame is the splash (one flat colour, the first screen's page) or carries the first screen's page.
  // A frame painted while the welcome was up (or the next 100 ms, the frame of its removal) is the first screen's.
  const welcome = (t: number) => cap.intro.some(([a, b]) => t >= a && t <= (b ?? Infinity) + 100);
  const foreign = verdicts.filter((v) => v.flat < 0.999 && v.offBand > 0 && !welcome(cap.times[v.index] ?? 0));
  expect(foreign.map((v) => `frame ${v.index}: ${v.offBand} top-band points off, ${(v.diff * 100).toFixed(1)}% differ`), "frames of another screen").toEqual([]);
  // The capture ends on the first screen itself.
  expect(verdicts.at(-1)!.offBand, "last frame").toBe(0);
}
