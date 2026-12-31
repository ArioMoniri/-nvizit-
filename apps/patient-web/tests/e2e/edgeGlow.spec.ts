import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, webkit, type Browser, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

// PROOF ONLY (C-UI): the mic edge glow (v1.0.1). A synthetic voice (a harmonic 140 Hz "voice" with syllable-rate
// modulation, from the page's own audio graph in place of the microphone, so Chromium and WebKit hear the same):
// silence, a 2 s ramp up, 1.5 s held, a stop; then the patient's answer is relayed and Viva's next line plays (the
// hand-back), with a burst of fast syllables and a cough-like spike. Every frame (JSONL): the layer's opacity and
// --mic-lv as edgeGlow.ts wrote them, --lv, the frame time, whether a voice of hers plays. Films and stills.
// Demo fixture only. Asserts nothing but that the stage opened.
const OUT = process.env.EG_OUT ?? "eg-out";
const RUN = "0193a1b2-0004-7000-8000-000000000001";
const CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
const THROTTLE = Number(process.env.EG_THROTTLE ?? "0");
const FROST = process.env.EG_FROST ?? "";
const TAG = process.env.EG_TAG ?? "x";

async function synthMic(page: Page) {
  await page.addInitScript(() => {
    const md = navigator.mediaDevices;
    if (!md) return;
    const orig = md.getUserMedia?.bind(md);
    let built: { ctx: AudioContext; master: GainNode; dest: MediaStreamAudioDestinationNode } | null = null;
    let lfoRef: OscillatorNode | null = null;
    let lfoDepth: GainNode | null = null;
    const build = () => {
      if (built) return built;
      const ctx = new AudioContext({ sampleRate: 48_000 });
      const real = new Float32Array(7);
      const imag = new Float32Array(7);
      for (let h = 1; h <= 6; h++) imag[h] = 1 / h;
      const osc = ctx.createOscillator();
      osc.setPeriodicWave(ctx.createPeriodicWave(real, imag));
      osc.frequency.value = 140;
      const am = ctx.createGain();
      am.gain.value = 0.7;
      const lfo = ctx.createOscillator();
      lfo.frequency.value = 4;
      const lfoGain = ctx.createGain();
      lfoGain.gain.value = 0.3;
      lfo.connect(lfoGain).connect(am.gain);
      lfoRef = lfo;
      lfoDepth = lfoGain;
      const master = ctx.createGain();
      master.gain.value = 0;
      const dest = ctx.createMediaStreamDestination();
      osc.connect(am).connect(master).connect(dest);
      osc.start();
      lfo.start();
      built = { ctx, master, dest };
      return built;
    };
    md.getUserMedia = async (c?: MediaStreamConstraints) => {
      if (!c?.audio) return orig!(c);
      const b = build();
      await b.ctx.resume().catch(() => {});
      return b.dest.stream;
    };
    (window as unknown as { __sched: (steps: [number, number, string][], rate: number) => void }).__sched = (steps, rate) => {
      const b = build();
      void b.ctx.resume();
      const g = b.master.gain;
      const t = b.ctx.currentTime;
      lfoRef!.frequency.setValueAtTime(rate, t);
      lfoDepth!.gain.setValueAtTime(rate > 6 ? 0.7 : 0.3, t);
      g.cancelScheduledValues(t);
      g.setValueAtTime(g.value, t);
      for (const [at, v, kind] of steps) {
        if (kind === "ramp") g.linearRampToValueAtTime(v, t + at);
        else g.setValueAtTime(v, t + at);
      }
    };
  });
}

async function sampler(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __tl: { t: number; op: number; mic: number; lv: number; dt: number; play: number }[]; __tl0: number };
    w.__tl = [];
    (w as unknown as { __pk: [number, string][] }).__pk = [];
    w.__tl0 = performance.now();
    const edge = document.querySelector<HTMLElement>(".sg-edge");
    const stg = document.querySelector<HTMLElement>(".stg")!;
    // the frame's own clock (the glow loop steps by the same rAF timestamp), so a late callback is not read as a fast step
    let last = performance.now();
    let pk = "";
    const step = (ts: number) => {
      const now = ts;
      // her voice: an unmuted <audio>, or an unmuted line video that does not loop (her idle loops are not her voice)
      const on = [...document.querySelectorAll<HTMLMediaElement>("audio, video")].filter((m) => !m.paused && !m.muted && m.currentTime > 0 && !(m.tagName === "VIDEO" && m.loop));
      const media = on.length;
      const k = on.map((m) => `${m.tagName[0]}${m.loop ? "L" : ""}:${(m.currentSrc || "").startsWith("blob:") ? "blob" : (m.currentSrc || "").split("/").pop()!.slice(0, 24)}`).join(",");
      if (k !== pk) { (w as unknown as { __pk: [number, string][] }).__pk.push([Math.round(now - w.__tl0), k]); pk = k; }
      w.__tl.push({
        t: Math.round(now - w.__tl0),
        op: edge ? Number(edge.style.opacity || getComputedStyle(edge).opacity) : -1,
        mic: edge ? Number(edge.style.getPropertyValue("--mic-lv")) || 0 : -1,
        lv: Number(stg.style.getPropertyValue("--lv")) || 0,
        dt: Math.round(now - last),
        play: media,
      });
      last = now;
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

const boxes = (page: Page) =>
  page.evaluate(() =>
    [".sg-top", ".sg-say", ".sg-line", ".sg-dock", ".sg-chip", ".vx-corner", ".sg-viva:not(.sg-rest)"].map((s) => {
      const r = document.querySelector(s)?.getBoundingClientRect();
      return `${s}:${r ? [r.left, r.top, r.width, r.height].map(Math.round).join(",") : "-"}`;
    }),
  );

type Row = { t: number; op: number; mic: number; lv: number; dt: number; play: number };
const REDUCED = process.env.EG_REDUCED === "1";
const ENGINE = process.env.EG_ENGINE || "chromium";
const sched = (page: Page, steps: [number, number, string][], rate: number) =>
  page.evaluate(({ steps, rate }) => (window as unknown as { __sched: (s: [number, number, string][], r: number) => void }).__sched(steps, rate), { steps, rate });
const SIZES = [
  [1280, 800],
  [1080, 1920],
  [1440, 900],
] as const;
for (const [w, h] of SIZES) {
  test(`edge glow ${w}x${h}`, async ({ browser: chromium, baseURL }) => {
    test.setTimeout(240_000);
    // WebKit is launched here (the config has one Chromium project); it opens the same page
    const browser: Browser = ENGINE === "webkit" ? await webkit.launch() : chromium;
    const browserName = ENGINE;
    mkdirSync(OUT, { recursive: true });
    const name = `${TAG}-${browserName}-${w}x${h}`;
    const ctx = await browser.newContext({ baseURL, viewport: { width: w, height: h }, locale: "tr-TR", serviceWorkers: "block", reducedMotion: REDUCED ? "reduce" : "no-preference", ...(process.env.EG_NOVIDEO === "1" ? {} : { recordVideo: { dir: `${OUT}/v-${name}`, size: { width: Math.round(w / 2), height: Math.round(h / 2) } } }) });
    const page = await ctx.newPage();
    if (FROST) await page.addInitScript((f) => ((window as unknown as { __ONVIZIT_KEYFROST__: string }).__ONVIZIT_KEYFROST__ = f), FROST);
    if (THROTTLE > 1 && browserName === "chromium") {
      const cdp = await ctx.newCDPSession(page);
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: THROTTLE });
    }
    await synthMic(page);
    let socket: WebSocketRoute | null = null;
    await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws: WebSocketRoute) => {
      socket = ws;
      ws.onMessage(() => {});
    });
    // the answer heard is sent at once (no "is this right?" step), so her next line is asked for at the hand-back
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } } });
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
    await page.goto("/");
    await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".sg-line")).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    // the microphone listens once her line is done: the speech socket opens then
    await expect.poll(() => socket !== null, { timeout: 60_000 }).toBe(true);
    await page.waitForTimeout(1200);
    await sampler(page);
    const now = () => page.evaluate(() => Math.round(performance.now() - (window as unknown as { __tl0: number }).__tl0));
    const marks = { ramp: 0, burst: 0, cough: 0, final: 0, overHer: 0 };
    await page.waitForTimeout(700);
    const quiet = await boxes(page);
    await page.screenshot({ path: `${OUT}/${name}-1-quiet.png` });
    // 1. a ramp: 2 s up to the peak, 1.5 s held, a stop
    marks.ramp = await now();
    await sched(page, [[0, 0, "set"], [2, 0.25, "ramp"], [3.5, 0.25, "set"], [3.56, 0, "ramp"]], 4);
    await page.waitForTimeout(1000);
    await page.screenshot({ path: `${OUT}/${name}-2-ramp.png` });
    await page.waitForTimeout(1700);
    const held = await boxes(page);
    await page.screenshot({ path: `${OUT}/${name}-3-held.png` });
    await page.waitForTimeout(1300);
    await page.screenshot({ path: `${OUT}/${name}-4-stopped.png` });
    await page.waitForTimeout(1200);
    // 2. a burst of fast syllables (9 per second, deep modulation), 1.5 s
    marks.burst = await now();
    await sched(page, [[0, 0.22, "set"], [1.5, 0.22, "set"], [1.53, 0, "ramp"]], 9);
    await page.waitForTimeout(2900);
    // 3. a cough-like spike: up in 10 ms, 120 ms held, down over 150 ms
    marks.cough = await now();
    await sched(page, [[0, 0, "set"], [0.01, 0.35, "ramp"], [0.13, 0.35, "set"], [0.28, 0, "ramp"]], 4);
    await page.waitForTimeout(1800);
    // 4. the hand-back (C-MOTION): they talk, stop, and the answer comes back within 300 ms of the stop, so her line
    // is asked for while the glow is still lit (the 150 ms cut shows)
    await sched(page, [[0, 0, "set"], [0.2, 0.25, "ramp"], [1.5, 0.25, "set"], [1.53, 0, "ramp"]], 4);
    await page.waitForTimeout(1530 + 200);
    marks.final = await now();
    const s = socket as WebSocketRoute | null;
    s?.send(JSON.stringify({ type: "final", text: "evet", words: [], stt_run_id: RUN }));
    s?.send(JSON.stringify({ type: "hearing", stt_run_id: RUN, utterance: 0, rms_dbfs: -24, noise_dbfs: -50, snr_db: 26, clipping_pct: 0, speech_ratio: 0.9, speech_ms: 1500, confidence: null, quality: "good", distance: "good", reason: "ok" }));
    await page.waitForTimeout(2500);
    await page.screenshot({ path: `${OUT}/${name}-5-viva.png` });
    // 5. a voice while her line plays: no glow while she sounds
    marks.overHer = await now();
    await sched(page, [[0, 0, "set"], [0.3, 0.25, "ramp"], [1.5, 0.25, "set"], [1.56, 0, "ramp"]], 4);
    await page.waitForTimeout(3500);
    const tl = await page.evaluate(() => (window as unknown as { __tl: Row[] }).__tl);
    const pkLog = await page.evaluate(() => (window as unknown as { __pk: [number, string][] }).__pk);
    writeFileSync(`${OUT}/${name}-media.json`, JSON.stringify(pkLog));
    writeFileSync(`${OUT}/${name}.jsonl`, tl.map((r) => JSON.stringify(r)).join("\n") + "\n");
    const fonts: Record<string, string> = {};
    if (browserName === "chromium") {
      const cdp = await ctx.newCDPSession(page);
      await cdp.send("DOM.enable");
      await cdp.send("CSS.enable");
      const { root } = await cdp.send("DOM.getDocument", { depth: -1 });
      for (const [k, sel] of [["question", ".sg-line .sg-w"], ["pill", ".rp-entry__label"], ["dock", ".sg-dock button"], ["chip", ".sg-chip span"]] as const) {
        const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel }).catch(() => ({ nodeId: 0 }));
        if (!nodeId) continue;
        const f = await cdp.send("CSS.getPlatformFontsForNode", { nodeId }).catch(() => null);
        fonts[k] = f ? f.fonts.map((x) => `${x.familyName}x${x.glyphCount}`).join(",") : "?";
      }
    }
    const frost = await page.evaluate(() => document.documentElement.dataset.keyFrost ?? "on");
    const power = await page.evaluate(() => document.querySelector<HTMLElement>(".stg")?.dataset.power ?? "");
    await ctx.close();
    if (ENGINE === "webkit") await browser.close();
    const dts = tl.map((x) => x.dt).filter((x) => x > 0).sort((a, b) => a - b);
    const fps = dts.length ? Math.round(1000 / dts[Math.floor(dts.length / 2)]!) : 0;
    const win = (a: number, b: number) => tl.filter((x) => x.t >= a && x.t < b);
    const firstOn = (a: number) => tl.find((x) => x.t >= a && x.op > 0.01);
    const lastOn = (a: number, b: number) => [...win(a, b)].reverse().find((x) => x.op > 0.01);
    const reversals = (rows: Row[]) => {
      let n = 0;
      for (let i = 2; i < rows.length; i++) {
        const a = rows[i - 1]!.op - rows[i - 2]!.op;
        const b = rows[i]!.op - rows[i - 1]!.op;
        if (Math.abs(a) > 0.005 && Math.abs(b) > 0.005 && Math.sign(a) !== Math.sign(b)) n++;
      }
      return n;
    };
    const maxStep = (rows: Row[]) => rows.reduce((m, x, i) => (i ? Math.max(m, Math.abs(x.op - rows[i - 1]!.op)) : m), 0);
    const peak = (rows: Row[]) => (rows.length ? Math.max(...rows.map((x) => x.op)) : 0);
    const held2 = win(marks.ramp + 2300, marks.ramp + 3400);
    const burst = win(marks.burst + 300, marks.burst + 1500);
    const cough = win(marks.cough, marks.cough + 1500);
    const her = win(marks.overHer, marks.overHer + 2000);
    const rampOn = firstOn(marks.ramp);
    const rampOff = lastOn(marks.ramp, marks.burst);
    console.log(
      "EGLOW " +
        JSON.stringify({
          tag: TAG, browser: browserName, size: `${w}x${h}`, throttle: THROTTLE, frost, power, reduced: REDUCED, fps, frames: tl.length, marks,
          ramp: { firstLitMs: rampOn ? rampOn.t - marks.ramp : null, outByMsAfterStop: rampOff ? rampOff.t - (marks.ramp + 3560) : null, heldOp: [Math.min(...held2.map((x) => x.op)).toFixed(2), peak(held2).toFixed(2)], heldReversals: reversals(held2), heldMaxStep: maxStep(held2).toFixed(3) },
          burst: { peak: peak(burst).toFixed(2), min: burst.length ? Math.min(...burst.map((x) => x.op)).toFixed(2) : null, reversals: reversals(burst), maxStep: maxStep(burst).toFixed(3) },
          cough: { peak: peak(cough).toFixed(2), litFrames: cough.filter((x) => x.op > 0.01).length },
          overHer: { litFrames: her.filter((x) => x.op > 0.01).length, peak: peak(her).toFixed(2), herPlaying: her.some((x) => x.play) },
          steps: (() => {
            // the written opacity against the slew bound (rise 1.2/s, fall 1.3/s, each frame's dt clamped to 100 ms),
            // over every stretch of up to 11 sampled frames, with one sampled frame of slack: the sampler and the glow
            // loop are two rAF callbacks whose order in a frame can swap, so a step can show one frame late. A fall to
            // 0 (her voice's 150 ms cut) is exempt.
            let worst = 0, over = 0;
            const cl = (k: number) => Math.min(100, tl[k]!.t - tl[k - 1]!.t);
            for (let i = 1; i < tl.length; i++) {
              worst = Math.max(worst, Math.abs(tl[i]!.op - tl[i - 1]!.op));
              let span = cl(i);
              for (let j = i + 1; j < Math.min(tl.length, i + 12); j++) {
                span += cl(j);
                const d = tl[j]!.op - tl[i]!.op;
                if (Math.abs(d) > ((d > 0 ? 1.2 : 1.3) * span) / 1000 + 0.004 && !(d < 0 && tl[j]!.op === 0) && !REDUCED) over++;
              }
            }
            return { worst: worst.toFixed(3), overSlew: over };
          })(),
          handBackCut: (() => { const at = tl.filter((x) => x.t >= marks.final - 50 && x.t <= marks.final + 600); const lit = at.find((x) => x.op > 0.01); const out = at.find((x) => x.t > (lit?.t ?? marks.final) && x.op === 0); return { opAtAsk: at[0]?.op ?? null, outMs: out ? out.t - marks.final : null }; })(),
          litWhilePlaying: tl.filter((x) => x.play > 0 && x.op > 0.01 && x.t >= marks.final).length,
          handBack: (() => { const f = tl.find((x) => x.t >= marks.final && x.play); const lit = f ? win(f.t, f.t + 5000).filter((x) => x.op > 0.01).length : null; return { herFirstFrameMs: f ? f.t - marks.final : null, litFramesWhileShePlays: lit }; })(),
          answersSent: api.posts("/answers").length, mediaChanges: pkLog.slice(0, 12),
          layoutSameTalking: JSON.stringify(quiet) === JSON.stringify(held), quiet, held, fonts,
        }),
    );
  });
}
