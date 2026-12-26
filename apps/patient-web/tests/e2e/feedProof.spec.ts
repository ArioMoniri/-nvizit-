import { mkdirSync, appendFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * v1.0.1, the owner's reference for the printer moment (C-PAPER): no drawn printer. A dark glass pill is the
 * slot: it rises and waits, a fill sweeps across it to its check, a dashed tear line shows on its top edge, the
 * sheet feeds up out of it in steps with a torn top, settles with a small tilt and a soft overshoot, and the pill
 * gives way to the keys. Proof videos at laptop and kiosk sizes in Chromium and WebKit, and under reduced
 * motion (no feed: the sheet only fades in). A second pass without the recorder traces every frame of the
 * moment (requestAnimationFrame) and keeps the dropped frames under 1%.
 */
const SIZES = {
  laptop: { width: 1440, height: 900 },
  "kiosk-portrait": { width: 1080, height: 1920 },
} as const;
const OUT = "proof-results/feed"; // outside test-results, which each run clears
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const story: Scenario = { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } };
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/feed.jsonl`, JSON.stringify(row) + "\n");
  console.log("FEED " + JSON.stringify(row));
};

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const reduced of [false, true]) {
    test(`the sheet feeds out of the glass pill (${size}${reduced ? ", reduced motion" : ""})`, async ({ browser, browserName }) => {
      test.setTimeout(90_000);
      const tag = `${browserName}-${size}${reduced ? "-reduced" : ""}`;
      const ctx = await browser.newContext({
        viewport,
        hasTouch: true,
        locale: "tr-TR",
        serviceWorkers: "block",
        reducedMotion: reduced ? "reduce" : "no-preference",
        recordVideo: { dir: `${OUT}/${tag}`, size: viewport.width > 1100 ? { width: 1440, height: 900 } : { width: 540, height: 960 } },
      });
      const page = await ctx.newPage();
      // The phases as the stage passes them, with when (ms since the first).
      await page.addInitScript(() => {
        const w = window as unknown as { __feed: { phase: string; at: number }[] };
        w.__feed = [];
        const t0 = performance.now();
        new MutationObserver(() => {
          const p = document.querySelector(".stg")?.getAttribute("data-scene") ?? "";
          const last = w.__feed[w.__feed.length - 1]?.phase;
          if (p !== last) w.__feed.push({ phase: p, at: Math.round(performance.now() - t0) });
        }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-scene"] });
      });
      await new FixtureApi(story).install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
      await page.goto("/");
      const root = page.locator(".stg");
      if (!reduced) {
        await expect(root).toHaveAttribute("data-feed", "", { timeout: 20_000 });
        await expect(root).toHaveAttribute("data-scene", "print", { timeout: 20_000 });
        await expect(page.getByTestId("printer")).toBeVisible();
        // the pill is the slot
        const pill = await page.evaluate(() => {
          const el = document.querySelector<HTMLElement>(".sg-slot__pill");
          if (!el) return null;
          const cs = getComputedStyle(el);
          return { h: Math.round(el.getBoundingClientRect().height), radius: cs.borderRadius, gm: el.classList.contains("gm"), frost: (cs.backdropFilter || cs.getPropertyValue("-webkit-backdrop-filter")).includes("blur") };
        });
        log({ tag, pill });
        expect(pill?.h ?? 0).toBeGreaterThanOrEqual(56);
        // the shared Glisse control material (C-UI): frost on the pill itself
        expect(pill?.gm).toBe(true);
        expect(pill?.frost).toBe(true);
        await page.waitForTimeout(350);
        await page.screenshot({ path: `${OUT}/${tag}-1-sweep.png` });
        await page.waitForTimeout(1100);
        await page.screenshot({ path: `${OUT}/${tag}-2-feeding.png` });
        await expect.poll(() => page.evaluate(() => (window as unknown as { __feed: { phase: string }[] }).__feed.map((p) => p.phase)), { timeout: 5000 }).toContain("cut");
        await page.screenshot({ path: `${OUT}/${tag}-2b-cut.png` });
        // (a big screen's screenshots are slow: the settle may already be under way or past)
        await expect.poll(() => page.evaluate(() => (window as unknown as { __feed: { phase: string }[] }).__feed.map((p) => p.phase)), { timeout: 5000 }).toContain("settle");
        await page.screenshot({ path: `${OUT}/${tag}-3-settle.png` });
      }
      await expect(root).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeVisible();
      await expect(page.locator(".sg-printer")).toHaveCount(0);
      await page.waitForTimeout(600);
      await page.screenshot({ path: `${OUT}/${tag}-4-rest.png` });
      const phases = await page.evaluate(() => (window as unknown as { __feed: { phase: string; at: number }[] }).__feed);
      log({ tag, phases });
      if (!reduced) {
        expect(phases.map((p) => p.phase).filter((p) => p)).toEqual(["gather", "print", "cut", "settle"]);
        // the moment itself (from the sweep to the rest), about 1.8 to 2.4 s: print + settle, plus the rise
        const at = (p: string) => phases.find((x) => x.phase === p)?.at ?? 0;
        const end = phases.find((x, i) => i > 0 && x.phase === "")?.at ?? 0;
        log({ tag, ms: { rise: at("print") - at("gather"), print: at("cut") - at("print"), cut: at("settle") - at("cut"), settle: end - at("settle") } });
      } else {
        expect(phases.map((p) => p.phase)).not.toContain("print");
      }
      await ctx.close();
    });
  }
}

// Smoothness: the moment's frame times, with nothing else recording (the video recorder costs frames itself).
// Logged per phase, with the main thread's long tasks and an idle baseline after the rest on the same machine;
// a second pass without any frost (backdrop-filter) shows what the glass costs there.
for (const [size, viewport] of Object.entries(SIZES)) {
  for (const mode of ["as-is", "no-video", "no-video-solo", "no-video-solo-plain"] as const) {
    test(`the receipt moment holds its frame rate (${size}, ${mode})`, async ({ browser, browserName }) => {
      test.setTimeout(60_000);
      const tag = `${browserName}-${size}-${mode}`;
      const ctx = await browser.newContext({ viewport, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "no-preference" });
      const page = await ctx.newPage();
      await page.addInitScript((mode) => {
        type W = { __ft: { t: number; p: string }[]; __on: boolean; __idle: number[]; __lt: { at: number; ms: number }[] };
        const w = window as unknown as W;
        w.__ft = [];
        w.__on = false;
        w.__idle = [];
        w.__lt = [];
        const css = (
          {
            "as-is": "",
            "plain-paper": ".stg[data-feed] .sg-paper{-webkit-mask:none!important;mask:none!important;background:#fbf9f4!important}",
            "no-tilt": ".stg[data-feed]:not([data-scene]) .sg-press>.sg-paperwrap{transform:none!important}",
            "no-viva": ".sg-viva{display:none!important}",
            "no-shadow": ".sg-paperwrap::after{display:none!important}",
            "no-narrow": ".stg[data-feed] .sg-press>.sg-paperwrap{inline-size:auto!important;margin-inline:0!important}",
            // her rest pose breathes (a scale on the image inside her masked, filtered clip): stilled
            "no-video-breath": ".sg-actor>img{animation:none!important}",
            // the moment alone: the receipt and its pill painted, nothing else of the booth (none of its glass, her,
            // the keys, the wash): whether the moment itself holds 60 fps on this runner
            "no-video-solo": "body *{visibility:hidden!important}.sg-press,.sg-press *,.sg-printer,.sg-printer *{visibility:visible!important}",
            // the same, and the pill without its frost
            "no-video-solo-plain": "body *{visibility:hidden!important}.sg-press,.sg-press *,.sg-printer,.sg-printer *{visibility:visible!important}*{-webkit-backdrop-filter:none!important;backdrop-filter:none!important}",
            // the keys come in by opacity alone (their tray's bent glass not moved while it fades in)
            "no-video-keys-fade": "@keyframes sg-keys-after{0%,45%{opacity:0}}",
            // the keys come in only at the rest (not during the settle)
            "no-video-keys-late": ".stg[data-feed][data-scene=settle] :is(.sg-dock,.sg-alt){animation:none!important;opacity:0!important}",
            // the tray's bent lens (the material layer under the keys) left out
            "no-video-no-tray-lens": ".sg-glass--tray>.mt-layer,.sg-glass--tray .lg-glass{display:none!important}",
            // the receipt frame's glass, which comes in at the rest, left out
            "no-video-no-frame-glass": ".sg-paperwrap>.mt-layer{display:none!important}",
            // her clip without its filter (brightness) and its feathered mask
            "no-video-filter": ".sg-actor{filter:none!important;-webkit-mask:none!important;mask:none!important}",
            // the settle and the rest without any turn: the cost of rotating the receipt
            "no-loop-video-flat": ".stg[data-feed] .sg-press>.sg-paperwrap{rotate:none!important;--tilt:0deg!important;animation-name:none!important}",
            // everything but the moment itself stands still: what the rest of the page costs meanwhile
            "no-anim": "body *:not(.sg-paper):not(.sg-paperwrap):not(.sg-printer):not(.sg-printer *):not(.sg-dock):not(.sg-alt){animation-play-state:paused!important}",
          } as Record<string, string>
        )[mode];
        // EXCLUDED (bundle12 blocker, reported to C-UI/C-VIVA): her placement loop (useStageLayout wordsFirst flips
        // clear/gone every ~270 ms on the kiosk). Once the receipt is held, layout observers stop delivering, so the
        // stage keeps the placement it had: the moment is measured without that loop.
        if (mode.startsWith("no-loop")) {
          const RO = window.ResizeObserver;
          const frozen = () => document.querySelector(".stg[data-feed][data-scene]") !== null || (window as unknown as { __frz?: boolean }).__frz === true;
          window.ResizeObserver = class extends RO {
            constructor(cb: ResizeObserverCallback) {
              super((entries, ro) => {
                if (frozen()) {
                  (window as unknown as { __frz?: boolean }).__frz = true;
                  return;
                }
                cb(entries, ro);
              });
            }
          };
        }
        // her idle loop is a video: on a CI runner with no GPU its decode competes with every frame
        if (mode.startsWith("no-video")) {
          const stop = () => document.querySelectorAll("video").forEach((v) => {
            v.pause();
            v.autoplay = false;
          });
          new MutationObserver(stop).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });
          document.addEventListener("play", (e) => (e.target as HTMLMediaElement).pause?.(), true);
        }
        if (css) {
          const put = () => {
            const st = document.createElement("style");
            st.textContent = css;
            (document.head ?? document.documentElement).appendChild(st);
          };
          if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", put);
          else put();
        }
        try {
          new PerformanceObserver((l) => l.getEntries().forEach((e) => w.__lt.push({ at: Math.round(e.startTime), ms: Math.round(e.duration) }))).observe({ type: "longtask", buffered: true });
        } catch {
          // no long-task timing in this engine
        }
        let done = 0;
        const tick = (t: number) => {
          const root = document.querySelector(".stg");
          const sc = root?.getAttribute("data-scene") ?? "";
          const hold = root?.hasAttribute("data-hold");
          // from the release (the sweep) to the rest: the part that moves
          if (sc && sc !== "gather" && !hold) w.__on = true;
          if (w.__on && sc) w.__ft.push({ t, p: sc });
          if (w.__on && !sc) {
            if (!done) done = t;
            // the idle baseline: 0.6 s after the rest, for 2 s
            if (t > done + 600 && t < done + 2600) w.__idle.push(t);
          }
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }, mode);
      await new FixtureApi(story).install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
      await page.goto("/");
      const root = page.locator(".stg");
      const cdp = browserName === "chromium" ? await ctx.newCDPSession(page) : null;
      await cdp?.send("Performance.enable");
      const metrics = async () => {
        const m = (await cdp?.send("Performance.getMetrics"))?.metrics ?? [];
        return Object.fromEntries(m.filter((x) => /^(LayoutCount|RecalcStyleCount|LayoutDuration|RecalcStyleDuration|ScriptDuration|TaskDuration)$/.test(x.name)).map((x) => [x.name, x.value]));
      };
      await expect(root).toHaveAttribute("data-scene", "print", { timeout: 20_000 });
      const m0 = await metrics();
      await expect(root).not.toHaveAttribute("data-scene", /.*/, { timeout: 10_000 });
      const m1 = await metrics();
      await page.waitForTimeout(1200);
      // what still moves at rest: running animations and transitions, and playing media
      const moving = await page.evaluate(() => ({
        anims: document.getAnimations().filter((a) => a.playState === "running").map((a) => {
          const t = (a.effect as KeyframeEffect | null)?.target as Element | null;
          const name = (a as CSSAnimation).animationName ?? (a as CSSTransition).transitionProperty ?? "js";
          return `${name}@${t?.tagName.toLowerCase() ?? "?"}.${(t?.getAttribute("class") ?? "").split(" ").slice(0, 2).join(".")}`;
        }),
        media: [...document.querySelectorAll("video,audio")].filter((v) => !(v as HTMLMediaElement).paused).map((v) => (v as HTMLMediaElement).currentSrc.split("/").pop()),
      }));
      // her placement at rest, sampled: does anything keep moving her (transitions restarting)?
      const viva = await page.evaluate(
        () =>
          new Promise<{ runs: number; samples: string[] }>((res) => {
            const el = document.querySelector<HTMLElement>(".sg-viva");
            let runs = 0;
            const on = () => runs++;
            el?.addEventListener("transitionrun", on);
            const samples: string[] = [];
            const t = setInterval(() => {
              if (!el) return;
              const cs = getComputedStyle(el);
              const b = el.getBoundingClientRect();
              samples.push(`${cs.opacity}/${cs.visibility}/${Math.round(b.x)},${Math.round(b.y)},${Math.round(b.width)}/peek=${document.querySelector<HTMLElement>(".stg")?.dataset.peek}`);
            }, 150);
            setTimeout(() => {
              clearInterval(t);
              el?.removeEventListener("transitionrun", on);
              res({ runs, samples: [...new Set(samples)] });
            }, 1500);
          }),
      );
      log({ tag, viva });
      await page.waitForTimeout(300);
      const m2 = await metrics();
      const diff = (a: Record<string, number>, b: Record<string, number>) => Object.fromEntries(Object.keys(b).map((k) => [k, Math.round(((b[k] ?? 0) - (a[k] ?? 0)) * 1000) / 1000]));
      if (cdp) log({ tag, cost: { moment: diff(m0, m1), rest3s: diff(m1, m2) } });
      log({ tag, moving });
      const r = await page.evaluate(() => {
        const w = window as unknown as { __ft: { t: number; p: string }[]; __idle: number[]; __lt: { at: number; ms: number }[] };
        return { ft: w.__ft, idle: w.__idle, lt: w.__lt, start: w.__ft[0]?.t ?? 0 };
      });
      const stats = (ts: number[]) => {
        const dts = ts.slice(1).map((t, i) => t - (ts[i] ?? t));
        const period: number = [...dts].sort((a, b) => a - b)[Math.floor(dts.length / 2)] ?? 16.7;
        const dropped = dts.reduce((n, d) => n + Math.max(0, Math.round(d / 16.67) - 1), 0);
        const expected = dts.length + dropped;
        return { frames: dts.length, period: Math.round(period * 10) / 10, dropped, pct: expected ? Math.round((10000 * dropped) / expected) / 100 : 0, worst: Math.round(Math.max(0, ...dts)) };
      };
      const all = stats(r.ft.map((x) => x.t));
      const phases: Record<string, ReturnType<typeof stats>> = {};
      for (const p of ["print", "cut", "settle"]) phases[p] = stats(r.ft.filter((x) => x.p === p).map((x) => x.t));
      const idle = stats(r.idle);
      const long = r.lt.filter((x) => x.at >= r.start - 50).map((x) => ({ at: Math.round(x.at - r.start), ms: x.ms }));
      log({ tag, trace: { all, phases, idle, long } });
      expect(all.frames).toBeGreaterThan(100);
      if (mode === "as-is") expect.soft(all.pct).toBeLessThan(1);
      await ctx.close();
    });
  }
}

// The machine itself: a plain full-screen transform animation on an empty page, traced the same way. What this
// drops is what the runner drops (no GPU on CI), not the booth.
for (const [size, viewport] of Object.entries(SIZES)) {
  for (const kind of ["plain", "paper"] as const)
  test(`calibration: the runner's own frame rate (${size}, ${kind})`, async ({ browser, browserName }) => {
    const ctx = await browser.newContext({ viewport });
    const page = await ctx.newPage();
    const paper =
      kind === "paper"
        ? "background:radial-gradient(circle at 30% 20%,#0000000a 0 1px,transparent 1px) 0 0/5px 5px,linear-gradient(#fcfaf5,#f8f5ee);-webkit-mask:linear-gradient(#000 0 0) 0 .5rem/100% calc(100% - 1rem) no-repeat,conic-gradient(from 135deg at 50% 0,#000 90deg,#0000 0) 0 0/.9rem .5rem repeat-x,conic-gradient(from -45deg at 50% 100%,#000 90deg,#0000 0) 0 100%/.9rem .5rem repeat-x;will-change:transform;"
        : "background:#fff;";
    await page.setContent(
      `<style>body{margin:0;background:#f5f5f2}div{position:fixed;inset:10%;${paper}box-shadow:0 10px 30px #0003;animation:m 1.2s ease-in-out infinite alternate}@keyframes m{to{transform:translateY(-20%) rotate(3deg)}}</style><div></div>`,
    );
    const ts: number[] = await page.evaluate(
      () =>
        new Promise<number[]>((res) => {
          const out: number[] = [];
          const t0 = performance.now();
          const tick = (t: number) => {
            out.push(t);
            if (t - t0 < 3000) requestAnimationFrame(tick);
            else res(out);
          };
          requestAnimationFrame(tick);
        }),
    );
    const dts = ts.slice(1).map((t, i) => t - (ts[i] ?? t));
    const dropped = dts.reduce((n, d) => n + Math.max(0, Math.round(d / 16.67) - 1), 0);
    log({ tag: `${browserName}-${size}-calibration-${kind}`, trace: { all: { frames: dts.length, dropped, pct: Math.round((10000 * dropped) / (dts.length + dropped)) / 100, worst: Math.round(Math.max(0, ...dts)) } } });
    await ctx.close();
  });
}

// Chromium's own timeline during the moment (her video paused): where each phase's time goes (style, layout, paint,
// raster, compositing) and how much of the screen is painted again, so the costly part of a phase is named.
for (const [size, viewport] of Object.entries(SIZES)) {
  test(`profile: where the moment's time goes (${size})`, async ({ browser, browserName }) => {
    test.skip(browserName !== "chromium", "Chromium's tracing only");
    test.setTimeout(60_000);
    const ctx = await browser.newContext({ viewport, hasTouch: true, locale: "tr-TR", serviceWorkers: "block", reducedMotion: "no-preference" });
    const page = await ctx.newPage();
    await page.addInitScript(() => {
      const stop = () => document.querySelectorAll("video").forEach((v) => {
        v.pause();
        v.autoplay = false;
      });
      new MutationObserver(stop).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });
      document.addEventListener("play", (e) => (e.target as HTMLMediaElement).pause?.(), true);
      let last = "";
      const mark = () => {
        const sc = document.querySelector(".stg")?.getAttribute("data-scene") ?? "rest";
        if (sc !== last) {
          last = sc;
          performance.mark(`phase:${sc}`);
        }
      };
      new MutationObserver(mark).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-scene"], childList: true });
    });
    await new FixtureApi(story).install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
    await page.goto("/");
    const root = page.locator(".stg");
    await expect(root).toHaveAttribute("data-feed", /.*/, { timeout: 20_000 });
    await browser.startTracing(page, { categories: ["devtools.timeline", "disabled-by-default-devtools.timeline", "blink.user_timing"] });
    await expect(root).toHaveAttribute("data-scene", "print", { timeout: 20_000 });
    await expect(root).not.toHaveAttribute("data-scene", /.*/, { timeout: 10_000 });
    await page.waitForTimeout(800);
    const buf = await browser.stopTracing();
    type Ev = { name: string; ph: string; ts: number; dur?: number; args?: { data?: { clip?: number[]; layerId?: number; nodeId?: number; nodeName?: string } } };
    const evs = (JSON.parse(buf.toString()) as { traceEvents: Ev[] }).traceEvents;
    const marks = evs.filter((e) => e.name.startsWith("phase:")).sort((a, b) => a.ts - b.ts);
    const phaseAt = (ts: number) => {
      let p = "before";
      for (const m of marks) if (m.ts <= ts) p = m.name.slice(6);
      return p;
    };
    const NAMES = /^(UpdateLayoutTree|Layout|PrePaint|Paint|PaintImage|Layerize|UpdateLayer|Commit|RasterTask|CompositeLayers|Decode Image|ImageDecodeTask|Animation|FunctionCall|EventDispatch|ParseHTML|ScrollLayer)$/;
    const out: Record<string, Record<string, number>> = {};
    const paints: Record<string, { n: number; px: number; layers: Set<number> }> = {};
    // what is painted again, by node, per phase (the node's name and id as the trace gives them)
    const byNode: Record<string, Record<string, number>> = {};
    for (const e of evs) {
      if (e.ph !== "X" || !NAMES.test(e.name)) continue;
      const p = phaseAt(e.ts);
      out[p] ??= {};
      out[p]![e.name] = (out[p]![e.name] ?? 0) + (e.dur ?? 0) / 1000;
      if (e.name === "Paint") {
        paints[p] ??= { n: 0, px: 0, layers: new Set() };
        const c = e.args?.data?.clip;
        if (c && c.length >= 8) paints[p]!.px += Math.abs((c[2]! - c[0]!) * (c[5]! - c[1]!));
        paints[p]!.n++;
        if (e.args?.data?.layerId !== undefined) paints[p]!.layers.add(e.args.data.layerId);
        const k = `${e.args?.data?.nodeName ?? "?"}#${e.args?.data?.nodeId ?? "?"}`;
        byNode[p] ??= {};
        byNode[p]![k] = (byNode[p]![k] ?? 0) + 1;
      }
    }
    const phases = Object.fromEntries(
      Object.entries(out).map(([p, m]) => [
        p,
        {
          ms: Object.fromEntries(Object.entries(m).map(([k, v]) => [k, Math.round(v)]).sort((a, b) => (b[1] as number) - (a[1] as number))),
          paints: paints[p]?.n ?? 0,
          paintedMpx: Math.round((paints[p]?.px ?? 0) / 1e5) / 10,
          layers: paints[p]?.layers.size ?? 0,
        },
      ]),
    );
    const span = Object.fromEntries(marks.map((m, i) => [m.name.slice(6), Math.round(((marks[i + 1]?.ts ?? m.ts) - m.ts) / 1000)]));
    // the painted nodes named: their ids resolved in the page (the trace's DOM node ids are the backend's)
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("DOM.getDocument", { depth: -1 });
    const ids = [...new Set(Object.values(byNode).flatMap((m) => Object.keys(m).map((k) => Number(k.split("#")[1]))).filter((n) => Number.isFinite(n)))];
    const names: Record<string, string> = {};
    if (ids.length) {
      const pushed = await cdp.send("DOM.pushNodesByBackendIdsToFrontend", { backendNodeIds: ids }).catch(() => ({ nodeIds: [] as number[] }));
      for (let i = 0; i < ids.length; i++) {
        const nid = pushed.nodeIds[i];
        if (!nid) continue;
        const d = await cdp.send("DOM.describeNode", { nodeId: nid }).catch(() => null);
        const attrs = d?.node.attributes ?? [];
        const cls = attrs[attrs.indexOf("class") + 1] ?? "";
        names[String(ids[i])] = `${d?.node.localName ?? d?.node.nodeName ?? "?"}.${attrs.includes("class") ? cls.split(" ").slice(0, 3).join(".") : ""}`;
      }
    }
    const painted = Object.fromEntries(Object.entries(byNode).map(([p, m]) => [p, Object.entries(m).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, n]) => `${n}× ${names[k.split("#")[1] ?? ""] ?? k}`)]));
    log({ tag: `${browserName}-${size}-profile`, profile: { span, phases, painted } });
    await ctx.close();
  });
}
