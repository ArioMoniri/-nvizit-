import { describe, expect, it } from "vitest";
import { glowState, glowStep, shapeLevel, smoothStep } from "@/stage/edgeGlow";

// v1.0.1 mic edge glow (C-MOTION's motion): a floor that keeps hum at nothing, and a smoother driven by time.
describe("edge glow level", () => {
  it("room hum and silence stay at nothing; the top stays at one", () => {
    for (const x of [0, 0.01, 0.03, 0.06]) expect(shapeLevel(x)).toBe(0);
    expect(shapeLevel(0.07)).toBeGreaterThan(0);
    expect(shapeLevel(0.07)).toBeLessThan(0.001);
    expect(shapeLevel(1)).toBeCloseTo(1, 6);
    let prev = 0;
    for (let x = 0; x <= 1; x += 0.01) {
      const y = shapeLevel(x);
      expect(y).toBeGreaterThanOrEqual(prev - 1e-9);
      prev = y;
    }
  });
  it("12 fps and 60 fps land at the same level after the same time (attack and release)", () => {
    const run = (fps: number, ms: number, target: number, from = 0) => {
      let s = from;
      for (let i = 0; i < Math.round((ms * fps) / 1000); i++) s = smoothStep(s, target, 1000 / fps);
      return s;
    };
    expect(Math.abs(run(12, 250, 1) - run(60, 250, 1))).toBeLessThan(0.03);
    expect(Math.abs(run(12, 500, 0, 1) - run(60, 500, 0, 1))).toBeLessThan(0.03);
    // attack ~70 ms: two thirds of the way in 70 ms; release ~300 ms
    expect(run(60, 70, 1)).toBeGreaterThan(0.55);
    expect(run(60, 300, 0, 1)).toBeGreaterThan(0.3);
    expect(run(60, 300, 0, 1)).toBeLessThan(0.45);
  });
  it("a stalled frame is clamped to 100 ms", () => {
    expect(smoothStep(0, 1, 5000)).toBeCloseTo(smoothStep(0, 1, 100), 9);
  });
});

// C-MOTION review of de8378dc5: no pops. Through a ramp, a held phrase, a stop, a cough and silence, every step of
// the written opacity stays small: at 12 fps (83 ms frames) no step over 0.11, at 60 fps (16 ms) none over 0.03.
describe("edge glow steps", () => {
  const level = (t: number) => {
    if (t < 300) return { level: 0, speech: false };
    if (t < 1300) return { level: (0.5 * (t - 300)) / 1000, speech: true };
    if (t < 2800) return { level: 0.5 + 0.2 * Math.sin(t / 40), speech: true };
    if (t < 4300) return { level: 0, speech: false };
    if (t < 4310) return { level: (0.8 * (t - 4300)) / 10, speech: true };
    if (t < 4430) return { level: 0.8, speech: true };
    if (t < 4580) return { level: 0.8 * (1 - (t - 4430) / 150), speech: true };
    return { level: 0, speech: false };
  };
  const run = (dt: number) => {
    const st = glowState();
    const ops: { t: number; op: number }[] = [];
    for (let t = 16; t < 6500; t += dt) {
      glowStep(st, { ...level(t), hush: false, sounding: false, live: true }, t, false);
      ops.push({ t, op: st.op });
    }
    return ops;
  };
  for (const [dt, max] of [[83, 0.11], [16, 0.03]] as const) {
    it(`every step at ${dt} ms frames stays at or under ${max}`, () => {
      const ops = run(dt);
      let worst = 0;
      for (let i = 1; i < ops.length; i++) worst = Math.max(worst, Math.abs(ops[i]!.op - ops[i - 1]!.op));
      expect(worst).toBeLessThanOrEqual(max);
      // it lights while they talk, and is out again after
      expect(Math.max(...ops.filter((o) => o.t > 1500 && o.t < 2800).map((o) => o.op))).toBeGreaterThan(0.6);
      expect(ops[ops.length - 1]!.op).toBe(0);
    });
  }
  it("12 and 60 fps stand at the same opacity at the same time", () => {
    const a = run(83);
    const b = run(16);
    for (const t of [1200, 2000, 2700, 3300, 4500]) {
      const near = (o: { t: number; op: number }[]) => o.reduce((p, c) => (Math.abs(c.t - t) < Math.abs(p.t - t) ? c : p));
      expect(Math.abs(near(a).op - near(b).op)).toBeLessThan(0.12);
    }
  });
  it("her line: out within 150 ms of being asked for, and nothing on any frame while she sounds", () => {
    const st = glowState();
    let t = 16;
    for (; t < 2000; t += 16) glowStep(st, { level: 0.5, speech: true, hush: false, sounding: false, live: true }, t, false);
    expect(st.op).toBeGreaterThan(0.5);
    const asked = t;
    for (; t < asked + 170; t += 16) glowStep(st, { level: 0.5, speech: true, hush: true, sounding: false, live: true }, t, false);
    expect(st.op).toBe(0);
    const st2 = glowState();
    for (t = 16; t < 2000; t += 16) glowStep(st2, { level: 0.5, speech: true, hush: false, sounding: false, live: true }, t, false);
    glowStep(st2, { level: 0.5, speech: true, hush: true, sounding: true, live: true }, t, false);
    expect(st2.op).toBe(0);
  });
  it("a hush while it is still rising only takes it down", () => {
    const st = glowState();
    let t = 16;
    // speech starts loud: the target leaps, the written opacity climbs at the rise limit
    for (; t < 300; t += 16) glowStep(st, { level: 0.9, speech: true, hush: false, sounding: false, live: true }, t, false);
    const before = st.op;
    expect(before).toBeGreaterThan(0);
    // her line is asked for mid-rise: from here on it never goes up, and is out within the cut
    let last = before;
    for (const end = t + 200; t < end; t += 16) {
      glowStep(st, { level: 0.9, speech: true, hush: true, sounding: false, live: true }, t, false);
      expect(st.op).toBeLessThanOrEqual(last + 1e-9);
      last = st.op;
    }
    expect(st.op).toBe(0);
  });
});
