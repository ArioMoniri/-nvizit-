import { describe, expect, it } from "vitest";
import { glowState, glowStep } from "@/stage/edgeGlow";
import { FLIGHT_MS, H_FALL, H_RISE, HUSH_MS, MAX_PARTICLES, moundState, moundStep, moundText, particle, STILL_H, WORD_GAP_MS, wordOpacity } from "@/stage/moundMotion";

// v1.0.1 option, the voice mound (C-MOTION's bar): the glow's own gate and smoother, time-based, gone before her voice.
const speaking = { level: 0.9, speech: true, hush: false, sounding: false, live: true };
const run = (fps: number, ms: number, inp = speaking, st = moundState(), t0 = 0) => {
  const dt = 1000 / fps;
  const out: { t: number; alpha: number; h: number }[] = [];
  for (let t = t0 + dt; t <= t0 + ms + 1e-6; t += dt) out.push({ t, ...moundStep(st, inp, t, false) });
  return { st, out };
};

describe("voice mound: with the glow", () => {
  it("rises and falls with the edge glow's own gate (the same inputs, the same fade)", () => {
    const st = moundState();
    const g = glowState();
    for (let t = 16; t < 1200; t += 16) {
      const inp = t < 700 ? speaking : { ...speaking, level: 0, speech: false };
      moundStep(st, inp, t, false);
      glowStep(g, inp, t, false);
      expect(st.glow.g).toBeCloseTo(g.g, 9);
      expect(st.glow.op).toBeCloseTo(g.op, 9);
    }
  });
  it("its height is slew-limited by time: no step over the bound at 12 or 60 fps", () => {
    for (const fps of [12, 60]) {
      const { out } = run(fps, 1500);
      const dt = Math.min(100, 1000 / fps);
      for (let i = 1; i < out.length; i++) {
        const d = out[i]!.h - out[i - 1]!.h;
        expect(d).toBeLessThanOrEqual(H_RISE * dt + 1e-9);
        expect(-d).toBeLessThanOrEqual(H_FALL * dt + 1e-9);
      }
      expect(out.at(-1)!.h).toBeGreaterThan(0.5);
    }
  });
  it("12 and 60 fps reach about the same height after the same time", () => {
    // the loop is already running (quiet) when they start to speak, as on the stage: its first frame is not a step
    const quiet = { ...speaking, level: 0, speech: false };
    const at = (fps: number) => run(fps, 500, speaking, run(fps, 300, quiet).st, 300).out.at(-1)!.h;
    expect(Math.abs(at(12) - at(60))).toBeLessThan(0.08);
  });
});

describe("voice mound: gone before her voice", () => {
  it("a hush while it is still rising only takes it down, to nothing within 150 ms, and lands every word", () => {
    const { st } = run(60, 300);
    moundText(st, "başım çok ağrıyor", 300, false);
    moundStep(st, speaking, 316, false);
    const hush = { ...speaking, hush: true };
    let h = st.h;
    let a = st.glow.g;
    let t = 316;
    for (; t <= 316 + HUSH_MS + 20; t += 16) {
      const m = moundStep(st, hush, t, false);
      expect(m.h).toBeLessThanOrEqual(h + 1e-9);
      expect(m.alpha).toBeLessThanOrEqual(a + 1e-9);
      h = m.h;
      a = m.alpha;
      expect(st.words.every((w) => w.phase >= 2)).toBe(true);
    }
    expect(h).toBe(0);
    expect(a).toBeLessThan(0.002);
  });
  it("while her voice sounds nothing shows on any frame: no mound, no particle", () => {
    const { st } = run(60, 400);
    moundText(st, "dün akşam başladı", 400, false);
    const sounding = { ...speaking, sounding: true };
    for (let t = 416; t < 900; t += 16) {
      const m = moundStep(st, sounding, t, false);
      expect(m.alpha).toBe(0);
      expect(m.h).toBe(0);
      for (const w of st.words) for (let j = 0; j < 20; j++) expect(particle(w, j, t, { x: 0, y: 0 }, { x: 100, y: 0 })).toBeNull();
    }
  });
});

describe("voice mound: words", () => {
  it("a word flies for a fixed time, then lands; one word every 0.3 s while they speak", () => {
    const { st } = run(60, 200);
    moundText(st, "bir iki üç", 200, false);
    const starts: number[] = [];
    for (let t = 216; t < 1600; t += 16) {
      moundStep(st, speaking, t, false);
      st.words.forEach((w, i) => {
        if (w.phase === 1 && starts[i] === undefined) starts[i] = w.at;
      });
    }
    expect(starts).toHaveLength(3);
    expect(starts[1]! - starts[0]!).toBeGreaterThanOrEqual(WORD_GAP_MS);
    expect(st.words.every((w) => w.phase === 2)).toBe(true);
  });
  it("a particle's place depends on the time since the flight began, not on frames", () => {
    const w = { text: "ağrı", phase: 1 as const, at: 1000, n: 10 };
    const a = particle(w, 3, 1000 + 300, { x: 50, y: 80 }, { x: 160, y: 10 });
    const b = particle({ ...w }, 3, 1000 + 300, { x: 50, y: 80 }, { x: 160, y: 10 });
    expect(a).toEqual(b);
    // it fades in at birth and out as it lands
    const early = particle(w, 0, 1000 + 5, { x: 0, y: 0 }, { x: 100, y: 0 })!;
    const late = particle(w, 0, 1000 + FLIGHT_MS * (2 / 3) - 5, { x: 0, y: 0 }, { x: 100, y: 0 })!;
    expect(early.a).toBeLessThan(0.2);
    expect(late.a).toBeLessThan(0.2);
  });
  it("never more particles in flight than the cap", () => {
    const { st } = run(60, 200);
    moundText(st, Array.from({ length: 40 }, (_, i) => `w${i}`).join(" "), 200, false);
    for (let t = 216; t < 3000; t += 16) {
      moundStep(st, speaking, t, false);
      expect(st.words.reduce((n, w) => n + (w.phase === 1 ? w.n : 0), 0)).toBeLessThanOrEqual(MAX_PARTICLES);
    }
  });
  it("a word the speech service revises changes in place; words it took back go", () => {
    const st = moundState();
    moundText(st, "başım ağrıyo", 0, false);
    st.words[0]!.phase = 2;
    moundText(st, "başım ağrıyor", 10, false);
    expect(st.words.map((w) => w.text)).toEqual(["başım", "ağrıyor"]);
    expect(st.words[0]!.phase).toBe(2);
    moundText(st, "başım", 20, false);
    expect(st.words).toHaveLength(1);
  });
  it("their stop: the words still waiting go out in a quick burst", () => {
    const { st } = run(60, 200);
    moundText(st, "bir iki üç dört beş", 200, false);
    const stop = { ...speaking, live: false, speech: false, level: 0 };
    let t = 216;
    for (; t < 216 + 5 * 80 + FLIGHT_MS + 50; t += 16) moundStep(st, stop, t, false);
    expect(st.words.every((w) => w.phase === 2)).toBe(true);
  });
  it("a word is invisible before it lands and whole after it resolves", () => {
    expect(wordOpacity({ text: "a", phase: 0, at: 0, n: 0 }, 100)).toBe(0);
    expect(wordOpacity({ text: "a", phase: 1, at: 0, n: 5 }, 100)).toBe(0);
    expect(wordOpacity({ text: "a", phase: 2, at: 0, n: 5 }, 1000)).toBe(1);
  });
});

describe("voice mound: reduced motion or low power", () => {
  it("a still mound at a fixed low height, no flights; words fade in place", () => {
    const st = moundState();
    moundText(st, "iki gündür", 0, true);
    let m = { alpha: 0, h: 0 };
    for (let t = 16; t < 600; t += 16) m = moundStep(st, speaking, t, true);
    expect(m.h).toBeCloseTo(STILL_H, 6);
    expect(st.words.every((w) => w.phase === 3 && w.n === 0)).toBe(true);
    expect(wordOpacity(st.words[0]!, 600)).toBe(1);
  });
});
