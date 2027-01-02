import { mkdirSync, writeFileSync } from "node:fs";
import { expect, test, webkit, type Browser, type Page, type WebSocketRoute } from "@playwright/test";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";

// PROOF ONLY (C-UI): the voice mound option (v1.0.1) with the mic edge glow. Built on the glow's films. A synthetic voice (a harmonic 140 Hz "voice" with syllable-rate
// modulation, from the page's own audio graph in place of the microphone, so Chromium and WebKit hear the same):
// silence, a 2 s ramp up, 1.5 s held, a stop; then the patient's answer is relayed and Viva's next line plays (the
// hand-back), with a burst of fast syllables and a cough-like spike. Every frame (JSONL): the layer's opacity and
// --mic-lv as edgeGlow.ts wrote them, --lv, the frame time, whether a voice of hers plays. Films and stills.
// Demo fixture only. Asserts nothing but that the stage opened.
const OUT = process.env.EG_OUT ?? "vm-out";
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


const VARIANT = (process.env.VM_VARIANT ?? "glyph") as "glyph" | "dots" | "off";
const LANGS = (process.env.VM_LANGS ?? "tr,ar").split(",") as ("tr" | "ar")[];
const REDUCED = process.env.EG_REDUCED === "1";
const ENGINE = process.env.EG_ENGINE || "chromium";
const Q = {
  tr: { text: "Sizi bugün buraya ne getirdi?", said: "Üç gündür başım ağrıyor ve sabahları midem bulanıyor, ilaç aldım ama geçmedi" },
  ar: { text: "ما الذي أتى بكم اليوم؟", said: "أشعر بصداع منذ ثلاثة أيام وغثيان في الصباح، أخذت دواء 500 ملغ لكنه لم يساعد" },
};
type F = { t: number; alpha: number; h: number; slow: boolean; flying: number; particles: number; landed: number; parts: { x: number; y: number; a: number }[]; hush: boolean; sounding: boolean; live: boolean; glow: number; play: number; dt: number };

async function probe(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __vm: F[]; __vm0: number; __vmProbe: (p: Omit<F, "glow" | "play" | "dt">) => void; __cls: number; __clsSrc: [number, number, string][] };
    w.__vm = [];
    w.__vm0 = performance.now();
    w.__cls = 0;
    w.__clsSrc = [];
    // every layout shift while the scene runs, with what moved (the mound's own tile or something else)
    try {
      new PerformanceObserver((l) => {
        for (const e of l.getEntries() as unknown as { value: number; hadRecentInput: boolean; startTime: number; sources?: { node?: Node | null }[] }[]) {
          if (e.hadRecentInput) continue;
          w.__cls += e.value;
          const who = (e.sources ?? []).map((x) => { const n = x.node as HTMLElement | null | undefined; return !n ? "?" : (n.className?.toString?.().split(" ")[0] || n.tagName || "#text").slice(0, 18); }).join("+");
          w.__clsSrc.push([Math.round(e.startTime - w.__vm0), +e.value.toFixed(4), who]);
        }
      }).observe({ type: "layout-shift", buffered: false });
    } catch {}
    const edge = document.querySelector<HTMLElement>(".sg-edge");
    let last = 0;
    w.__vmProbe = (p) => {
      const on = [...document.querySelectorAll<HTMLMediaElement>("audio, video")].filter((m) => !m.paused && !m.muted && m.currentTime > 0 && !(m.tagName === "VIDEO" && m.loop) && !/notes\.mp4/.test(m.currentSrc || ""));
      const t = Math.round(p.t - w.__vm0);
      w.__vm.push({ ...p, t, parts: p.parts.slice(0, 8), glow: edge ? Number(edge.style.opacity || 0) : -1, play: on.length, dt: last ? t - last : 0 });
      last = t;
    };
  });
}
const FLIGHT_WAIT = 700;
const sched = (page: Page, steps: [number, number, string][], rate: number) =>
  page.evaluate(({ steps, rate }) => (window as unknown as { __sched: (s: [number, number, string][], r: number) => void }).__sched(steps, rate), { steps, rate });
const SIZES = (process.env.VM_SIZES ?? "1280x800,1080x1920,1440x900").split(",").map((s) => s.split("x").map(Number) as [number, number]);
for (const [w, h] of SIZES) for (const lang of LANGS) {
  if (lang === "ar" && w === 1440) continue;
  test(`voice mound ${VARIANT} ${w}x${h} ${lang}`, async ({ browser: chromium, baseURL }) => {
    test.setTimeout(240_000);
    const browser: Browser = ENGINE === "webkit" ? await webkit.launch() : chromium;
    mkdirSync(OUT, { recursive: true });
    const name = `${TAG}-${VARIANT}-${ENGINE}-${w}x${h}-${lang}`;
    const ctx = await browser.newContext({ baseURL, viewport: { width: w, height: h }, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block", reducedMotion: REDUCED ? "reduce" : "no-preference", ...(process.env.EG_NOVIDEO === "1" ? {} : { recordVideo: { dir: `${OUT}/v-${name}`, size: { width: Math.round(w / 2), height: Math.round(h / 2) } } }) });
    const page = await ctx.newPage();
    if (FROST) await page.addInitScript((f) => ((window as unknown as { __ONVIZIT_KEYFROST__: string }).__ONVIZIT_KEYFROST__ = f), FROST);
    if (THROTTLE > 1 && ENGINE === "chromium") {
      const cdp = await ctx.newCDPSession(page);
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: THROTTLE });
    }
    await synthMic(page);
    let socket: WebSocketRoute | null = null;
    await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws: WebSocketRoute) => {
      socket = ws;
      ws.onMessage(() => {});
    });
    const FREE = { item_id: "main_complaint", kind: "free_text", text_tr: Q[lang].text, label_tr: "Ana şikayet", help_tr: null, options: [], unit: null, allow_skip: true, allow_unknown: true, tier: "T2", clip_url: null, group_id: null };
    const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: FREE, presentation: { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false, mound: VARIANT } } } as never);
    await api.install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
    await page.goto("/");
    await expect(page.locator(".stg")).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".sg-line")).toContainText(Q[lang].text.slice(0, 8), { timeout: 30_000 });
    await expect.poll(() => socket !== null, { timeout: 60_000 }).toBe(true);
    await page.waitForTimeout(1200);
    await probe(page);
    const now = () => page.evaluate(() => Math.round(performance.now() - (window as unknown as { __vm0: number }).__vm0));
    const marks = { speak: 0, lastWord: 0, final: 0, overHer: 0 };
    await page.screenshot({ path: `${OUT}/${name}-1-quiet.png` });
    // they speak for about 5 s; the words come as the speech service would send them: partials, one more word each time
    marks.speak = await now();
    await sched(page, [[0, 0, "set"], [0.5, 0.25, "ramp"], [5.2, 0.25, "set"], [5.26, 0, "ramp"]], 4);
    const words = Q[lang].said.split(" ");
    const sock = () => socket as WebSocketRoute | null;
    let shotSpeak = false, shotFlight = false;
    for (let i = 1; i <= words.length; i++) {
      await page.waitForTimeout(i === 1 ? 900 : 330);
      sock()?.send(JSON.stringify({ type: "partial", text: words.slice(0, i).join(" "), words: [], stt_run_id: RUN }));
      if (!shotSpeak && i === 2) { await page.waitForTimeout(120); await page.screenshot({ path: `${OUT}/${name}-2-speaking.png` }); shotSpeak = true; }
      if (!shotFlight && i === 6) { await page.waitForTimeout(200); await page.screenshot({ path: `${OUT}/${name}-3-flight.png` }); shotFlight = true; }
    }
    marks.lastWord = await now();
    await page.waitForTimeout(FLIGHT_WAIT);
    const textAtLast = await textOf();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${OUT}/${name}-4-landed.png` });
    const boxesSpeaking = await page.evaluate(() => [".sg-heard", ".sg-dock", ".sg-say", ".sg-line", ".vx-corner", ".sg-top", ".sg-edge"].map((s) => { const r = document.querySelector(s)?.getBoundingClientRect(); return `${s}:${r ? [r.left, r.top, r.width, r.height].map(Math.round).join(",") : "-"}`; }));
    const textOf = () => page.evaluate(() => (document.querySelector(".sg-heard .vm-t") ?? document.querySelector(".sg-heard .t"))?.textContent?.replace(/\s+/g, " ").trim() ?? "(tile gone)");
    const landedText = await textOf();
    // the final at the stop; with "what we heard" off the answer goes at once and her next line is asked for
    await page.waitForTimeout(400);
    marks.final = await now();
    sock()?.send(JSON.stringify({ type: "final", text: Q[lang].said, words: [], stt_run_id: RUN }));
    sock()?.send(JSON.stringify({ type: "hearing", stt_run_id: RUN, utterance: 0, rms_dbfs: -24, noise_dbfs: -50, snr_db: 26, clipping_pct: 0, speech_ratio: 0.9, speech_ms: 4500, confidence: null, quality: "good", distance: "good", reason: "ok" }));
    await page.waitForTimeout(1800);
    await page.screenshot({ path: `${OUT}/${name}-5-her.png` });
    marks.overHer = await now();
    await sched(page, [[0, 0, "set"], [0.3, 0.25, "ramp"], [1.5, 0.25, "set"], [1.56, 0, "ramp"]], 4);
    await page.waitForTimeout(3000);
    const tl = await page.evaluate(() => (window as unknown as { __vm: F[] }).__vm);
    const cls = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
    const clsSrc = await page.evaluate(() => (window as unknown as { __clsSrc: [number, number, string][] }).__clsSrc);
    writeFileSync(`${OUT}/${name}.jsonl`, tl.map((r) => JSON.stringify(r)).join("\n") + "\n");
    const fonts: Record<string, string> = {};
    if (ENGINE === "chromium") {
      const cdp = await ctx.newCDPSession(page);
      await cdp.send("DOM.enable");
      await cdp.send("CSS.enable");
      const { root } = await cdp.send("DOM.getDocument", { depth: -1 });
      for (const [k, sel] of [["question", ".sg-line"], ["words", ".sg-heard .vm-w"], ["dock", ".sg-dock button"]] as const) {
        const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: sel }).catch(() => ({ nodeId: 0 }));
        if (!nodeId) continue;
        const f = await cdp.send("CSS.getPlatformFontsForNode", { nodeId }).catch(() => null);
        fonts[k] = f ? f.fonts.map((x) => `${x.familyName}x${x.glyphCount}`).join(",") : "?";
      }
    }
    const power = await page.evaluate(() => document.querySelector<HTMLElement>(".stg")?.dataset.power ?? "");
    await ctx.close();
    if (ENGINE === "webkit") await browser.close();
    const dts = tl.map((x) => x.dt).filter((x) => x > 0).sort((a, b) => a - b);
    const fps = dts.length ? Math.round(1000 / dts[Math.floor(dts.length / 2)]!) : 0;
    const after = (a: number) => tl.filter((x) => x.t >= a);
    // the hand-back: from the first frame her line is asked for (hush) or her voice sounds, to nothing
    const hushAt = tl.find((x) => x.t >= marks.final && (x.hush || x.sounding));
    const firstH = hushAt ? after(hushAt.t).find((x) => x.h === 0 && x.alpha < 0.002) : undefined;
    let upAfterHush = 0;
    if (hushAt) { const r = after(hushAt.t).filter((x) => x.hush || x.sounding); for (let i = 1; i < r.length; i++) upAfterHush = Math.max(upAfterHush, r[i]!.h - r[i - 1]!.h, r[i]!.alpha - r[i - 1]!.alpha); }
    let hStepUp = 0, hMax = 0;
    for (let i = 1; i < tl.length; i++) {
      const dt = Math.min(100, tl[i]!.t - tl[i - 1]!.t);
      hStepUp = Math.max(hStepUp, tl[i]!.h - tl[i - 1]!.h - (1.6 / 1000) * dt);
      hMax = Math.max(hMax, tl[i]!.h);
    }
    console.log(
      "VMOUND " +
        JSON.stringify({
          tag: TAG, variant: VARIANT, engine: ENGINE, size: `${w}x${h}`, lang, throttle: THROTTLE, frost: FROST || "on", power, reduced: REDUCED, fps, frames: tl.length, marks,
          mound: { hMax: +hMax.toFixed(2), alphaMax: +Math.max(0, ...tl.map((x) => x.alpha)).toFixed(2), hOverSlew: +hStepUp.toFixed(4), slowFrames: tl.filter((x) => x.slow).length },
          withGlow: { maxGap: +Math.max(0, ...tl.filter((x) => x.glow >= 0).map((x) => Math.abs(x.alpha - Math.min(1, x.glow / 0.9)))).toFixed(2), bothLit: tl.filter((x) => x.alpha > 0.05 && x.glow > 0.05).length, moundOnly: tl.filter((x) => x.alpha > 0.05 && x.glow <= 0.01).length },
          words: { sent: words.length, landedAtLast: Math.max(0, ...tl.filter((x) => x.t <= marks.final).map((x) => x.landed)), maxFlying: Math.max(0, ...tl.map((x) => x.flying)), maxParticles: Math.max(0, ...tl.map((x) => x.particles)), textMatches: landedText === Q[lang].said, textAtLast: textAtLast === Q[lang].said ? "match" : textAtLast.slice(0, 80), landedText: landedText === Q[lang].said ? "match" : landedText.slice(0, 80) },
          handBack: { hushAfterFinalMs: hushAt ? hushAt.t - marks.final : null, outMs: firstH && hushAt ? firstH.t - hushAt.t : null, upAfterHush: +upAfterHush.toFixed(4), stoppedBeforeHush: !hushAt && tl.length > 0 && tl.at(-1)!.h === 0, flyingAfter150: after(marks.final + 150).filter((x) => x.t < marks.final + 1000 && x.flying > 0).length, litWhileSounding: tl.filter((x) => x.play > 0 && (x.alpha > 0.002 || x.particles > 0)).length, herPlayed: tl.some((x) => x.play > 0) },
          cls: +cls.toFixed(4), clsTop: [...clsSrc].sort((a, b) => b[1] - a[1]).slice(0, 6), boxes: boxesSpeaking, fonts,
        }),
    );
  });
}
