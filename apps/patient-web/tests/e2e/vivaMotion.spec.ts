import { expect, test, type Browser } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.1 (the pod's report, desktop Safari): Viva's loops jumped at the loop point and her clips snapped from
 * one state to the next. In the page, every animation frame, her figure is composited on a canvas the way the
 * page shows it (each of her clip elements and her still at its current opacity, in stacking order), over the
 * first state changes of a question and one wrap of her loop. Then: she is never blank and her still never
 * comes back once a clip has painted; the loop's twin fades in before the clip ends; and no step between two
 * samples, at the wrap or at a change of state, is larger than the steps of her ordinary motion.
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];

interface Sample {
  t: number;
  step: number;
  cover: number;
  still: number;
  twin: number;
  state: string;
  /** The view's `data-clip`: "still" where her state is her still pose (no clip). */
  clip: string;
  /** The main element's time and the clip's end, while the twin is fading in. */
  at?: [number, number];
  /** The clip of the state on show (the element on top of the clips, not its twin) and its time. */
  main?: string;
  mt?: number;
  md?: number;
  /** The layers on show (for the report of a failure). */
  ops?: string;
  /** This sample's step over the change across the 400 ms around it (1: all of that change in one step). */
  snap?: number;
  span?: number;
}

/** A finished opacity transition of one of her clips (or a loop's twin), with its own duration. */
interface Fade {
  t: number;
  clip: string;
  twin: boolean;
  /** Seconds, as the browser ran it. */
  elapsed: number;
  /** The opacity it ended at. */
  to: number;
}

async function record(browser: Browser, size: (typeof SIZES)[number], ms: number): Promise<{ s: Sample[]; fades: Fade[] }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  // A first question with a red flag, answered "Evet": she checks her notes, then waits in her serious loop
  // (6.16 s; wherever her rest pose is her still, it is the loop she rests in), so the record holds changes of
  // state and the loop's wraps.
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, redOnFirstYes: true, firstQuestion: { red_flag: true } }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-viva video").first()).toBeAttached({ timeout: 30_000 });
  await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await page.locator(".sg-dock").getByRole("button", { name: "Evet" }).click();
  const samples = await page.evaluate(async (ms) => {
    const N = 48;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = N;
    const g = canvas.getContext("2d", { willReadFrequently: true })!;
    const layer = document.createElement("canvas");
    layer.width = layer.height = N;
    const lg = layer.getContext("2d", { willReadFrequently: true })!;
    const out: Sample[] = [];
    let prev: Float32Array | null = null;
    let painted = false;
    const comps: Float32Array[] = [];
    const drawn = new WeakSet<HTMLVideoElement>();
    const t0 = performance.now();
    // Every opacity fade of her clips as it ends: its real length, however slowly the sampler below runs.
    const fades: Fade[] = [];
    document.addEventListener(
      "transitionend",
      (e) => {
        const el = e.target as HTMLElement;
        if (e.propertyName !== "opacity" || !(el instanceof HTMLVideoElement) || !el.closest(".sg-viva")) return;
        fades.push({ t: performance.now() - t0, clip: el.dataset.src ?? el.dataset.twin ?? "", twin: !!el.dataset.twin, elapsed: e.elapsedTime, to: Number(getComputedStyle(el).opacity) });
      },
      true,
    );
    await new Promise<void>((done) => {
      const tick = () => {
        const host = document.querySelector<HTMLElement>(".sg-viva");
        if (!host) return requestAnimationFrame(tick);
        const layers = [...host.querySelectorAll<HTMLVideoElement | HTMLImageElement>(":scope > video, :scope > img:not(.sg-detail)")]
          .map((el) => ({ el, op: Number(getComputedStyle(el).opacity), z: Number(getComputedStyle(el).zIndex) || 0 }))
          .sort((a, b) => a.z - b.z);
        // The composite, in grey: white page, then each layer over it at its opacity.
        const acc = new Float32Array(N * N).fill(255);
        let clear = 1;
        for (const { el, op } of layers) {
          if (op <= 0.001) continue;
          // A seeking element (readyState 1) still shows its last frame; one that never had a frame shows nothing.
          if (el instanceof HTMLVideoElement && (el.readyState === 0 || !drawn.has(el)) && el.readyState < 2) continue;
          if (el instanceof HTMLVideoElement) drawn.add(el);
          lg.clearRect(0, 0, N, N);
          lg.drawImage(el, 0, 0, N, N);
          const d = lg.getImageData(0, 0, N, N).data;
          for (let i = 0; i < N * N; i++) acc[i] = acc[i]! * (1 - op) + ((d[i * 4]! + d[i * 4 + 1]! + d[i * 4 + 2]!) / 3) * op;
          clear *= 1 - op;
        }
        let step = 0;
        if (prev) for (let i = 0; i < N * N; i++) step += Math.abs(acc[i]! - prev[i]!) / (N * N);
        prev = acc;
        // How much of her still shows: its opacity, under the clips above it.
        const still = (layers.find((l) => l.el instanceof HTMLImageElement)?.op ?? 0) * layers.filter((l) => l.el instanceof HTMLVideoElement && l.op > 0.001).reduce((k, l) => k * (1 - l.op), 1);
        const top = [...host.querySelectorAll<HTMLVideoElement>("video[data-src]")].find((el) => el.style.zIndex === "2");
        const twins = [...host.querySelectorAll<HTMLVideoElement>("video[data-twin]")].map((el) => ({ el, op: Number(getComputedStyle(el).opacity) })).sort((x, y) => y.op - x.op);
        const twin = twins[0]?.op ?? 0;
        const main = twins[0] ? host.querySelector<HTMLVideoElement>(`video[data-src="${twins[0].el.dataset.twin}"]`) : null;
        painted ||= layers.some((l) => l.el instanceof HTMLVideoElement && l.op > 0.99);
        if (painted) comps.push(acc);
        if (painted)
          out.push({
            ops: layers
              .filter((l) => l.op > 0.001)
              .map(
                (l) =>
                  `${(l.el as HTMLVideoElement).dataset?.src ?? (l.el as HTMLVideoElement).dataset?.twin ?? "img"}${l.el.dataset.twin ? "#twin" : ""}:${l.op.toFixed(2)}:z${l.z}:rs${(l.el as HTMLVideoElement).readyState}:t${((l.el as HTMLVideoElement).currentTime ?? 0).toFixed(2)}`,
              )
              .join(" "),
            main: top?.dataset.src,
            mt: top?.currentTime,
            md: top?.duration,
            t: performance.now() - t0,
            step,
            cover: 1 - clear,
            still,
            twin,
            state: host.dataset.mascot ?? "",
            clip: host.dataset.clip ?? "",
            ...(twin > 0 && twin < 0.99 && main ? { at: [main.currentTime, main.duration] as [number, number] } : {}),
          });
        g.clearRect(0, 0, N, N);
        if (performance.now() - t0 < ms) requestAnimationFrame(tick);
        else done();
      };
      requestAnimationFrame(tick);
    });
    // The step of each sample against the change between 200 ms before and 200 ms after it.
    const diff = (a: Float32Array, b: Float32Array) => {
      let d = 0;
      for (let i = 0; i < N * N; i++) d += Math.abs(a[i]! - b[i]!) / (N * N);
      return d;
    };
    for (let i = 1; i < out.length; i++) {
      let j = i - 1;
      while (j > 0 && out[i]!.t - out[j]!.t < 200) j--;
      let k = i;
      while (k < out.length - 1 && out[k]!.t - out[i]!.t < 200) k++;
      const span = diff(comps[j]!, comps[k]!);
      out[i]!.span = span;
      out[i]!.snap = span > 0 ? out[i]!.step / span : 0;
    }
    return { s: out, fades };
  }, ms);
  await ctx.close();
  return samples;
}

for (const size of SIZES) {
  test(`Viva's motion is continuous at ${size.name}: no gap at the loop point or a change of state`, async ({ browser }) => {
    test.setTimeout(90_000);
    // Long enough for the first changes of state and a whole loop with its wrap. Findings 11-12: her small moves
    // and reactions (about 3.9 s each) come between stretches of her 5.8 s rest loops, so a wrap may come later.
    const { s, fades } = await record(browser, size, 20_000);
    if (process.env.MOTION_DUMP) {
      // Around the least covered sample and the largest step: every sample, for a report.
      const at = [s.reduce((m, x) => (x.cover < m.cover ? x : m), s[0]!).t, s.reduce((m, x) => (x.step > m.step ? x : m), s[0]!).t];
      for (const [i, x] of s.entries())
        if (at.some((t) => Math.abs(x.t - t) < 260)) console.log("D", x.t.toFixed(0), (x.t - (s[i - 1]?.t ?? x.t)).toFixed(0), x.state, x.cover.toFixed(2), x.step.toFixed(2), (x.snap ?? 0).toFixed(2), x.ops);
      for (const f of fades) console.log("F", f.t.toFixed(0), f.clip, f.twin ? "twin" : "", f.elapsed.toFixed(3), f.to);
    }
    // (Headless WebKit samples a few times a second at the kiosk sizes: drawing video into a canvas is slow there.)
    expect(s.length, "samples").toBeGreaterThan(50);
    // Never blank; her still only where her state is her still pose (and while the next clip loads after it).
    expect(Math.min(...s.map((x) => x.cover)), "least coverage").toBeGreaterThan(0.98);
    const stillAsked = s.filter((x) => x.clip === "still").map((x) => x.t);
    const poster = s.filter((x) => x.still > 0.02 && !stillAsked.some((t) => x.t >= t && x.t - t < 600));
    expect(poster.length, `her still shown with no state asking for it (at ${poster[0]?.t.toFixed(0)} ms)`).toBe(0);

    // Each change of state is a crossfade of 200-350 ms: the new clip fades in over the old, or the old one out
    // over her still (her first clip over her still, then at least one change of state in this flow).
    const ins = fades.filter((f) => !f.twin && f.elapsed > 0);
    test.info().annotations.push({ type: "fades", description: ins.map((f) => `${f.clip.replace("/stage/clips/", "")} to ${f.to} ${(f.elapsed * 1000).toFixed(0)} ms`).join(", ") });
    // (A fade turned back half way, when her state flips and flips back at once, is shortened by the browser in
    // proportion: only its upper bound holds. The whole ones are 200-350 ms.)
    for (const f of ins) expect(f.elapsed * 1000, `the fade of ${f.clip} at ${f.t.toFixed(0)} ms`).toBeLessThanOrEqual(350);
    expect(ins.filter((f) => f.elapsed >= 0.2).length, "whole crossfades of 200-350 ms between her clips").toBeGreaterThanOrEqual(2);

    // The loop wrapped through its twin: it faded in over ~300 ms, starting before the clip's end.
    const seams = fades.filter((f) => f.twin && f.to > 0.99);
    expect(seams.length, "the twin's fades").toBeGreaterThan(0);
    for (const f of seams) expect(Math.abs(f.elapsed * 1000 - 300), `the seam's fade at ${f.t.toFixed(0)} ms`).toBeLessThanOrEqual(30);
    // (A twin also carries a new state in the same clip back to its start: only the fades at the clip's end are wraps.)
    const wraps = s.filter((x) => x.at && x.at[1] - x.at[0] < 1);
    expect(wraps.length, "samples of the wrap's fade").toBeGreaterThan(0);
    expect(Math.max(...wraps.map((x) => x.at![1] - x.at![0])), "the twin starts fading in before the end").toBeGreaterThan(0.05);
    expect(Math.max(...wraps.map((x) => x.at![1] - x.at![0])), "the overlap starts ~300-400 ms before the end").toBeLessThan(0.6);

    // Each wrap of her loop (the clip on top goes back from its last second to its start): around it no step
    // carries more than the change across the 400 ms around it. The browser's own loop shows the wrap as one
    // step larger than that (the pose jumps, then breathes on).
    const wrapAt = s.filter((x, i) => i > 0 && x.main && x.main === s[i - 1]!.main && (s[i - 1]!.mt ?? 0) > (s[i - 1]!.md ?? 99) - 1 && (x.mt ?? 0) < 1).map((x) => x.t);
    expect(wrapAt.length, "wraps seen").toBeGreaterThan(0);
    for (const at of wrapAt) {
      // (Steps under 0.3 are her breathing and the sampler's noise; the old wrap was a step of 0.7-0.9.)
      const near = s.filter((x) => x.t > at - 500 && x.t < at + 300 && x.step > 0.3);
      const worst = near.reduce((m, x) => ((x.snap ?? 0) > (m?.snap ?? 0) ? x : m), near[0]);
      test.info().annotations.push({ type: "wrap", description: `at ${at.toFixed(0)} ms: step ${(worst?.step ?? 0).toFixed(2)} of a change ${(worst?.span ?? 0).toFixed(2)} (snap ${(worst?.snap ?? 0).toFixed(2)})` });
      expect(worst?.snap ?? 0, `the wrap at ${at.toFixed(0)} ms in one step`).toBeLessThan(1);
    }

    // No cut: where the figure changes visibly (more than her breathing), no single sample carries most of the
    // change around it. A cut (a jump at the wrap, a clip swapped in) is one step; a 280 ms crossfade puts about
    // dt/280 of its change in a sample dt long. Only samples close enough together to tell the two apart count.
    const over = s
      .map((x, i) => ({ x, dt: x.t - (s[i - 1]?.t ?? x.t) }))
      .filter(({ x, dt }) => (x.span ?? 0) > 2 && dt > 0 && dt <= 90)
      .map(({ x, dt }) => ({ x, dt, excess: (x.snap ?? 0) - (0.35 + dt / 280) }))
      .sort((a, b) => b.excess - a.excess);
    const worst = over[0];
    test.info().annotations.push({ type: "snap", description: `worst ${(worst?.x.snap ?? 0).toFixed(2)} (dt ${worst?.dt.toFixed(0)} ms) over ${over.length} changing samples of ${s.length}` });
    expect(worst?.excess ?? -1, `a cut (at ${worst?.x.t.toFixed(0)} ms, ${worst?.x.ops})`).toBeLessThan(0);
  });
}
