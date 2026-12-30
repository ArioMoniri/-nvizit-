import { describe, expect, it } from "vitest";
import { shapeLevel, smoothStep } from "@/stage/edgeGlow";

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
