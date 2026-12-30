import { describe, expect, it } from "vitest";
import { envelope, timeline, tokens, voiced, weightsAt } from "@/stage/avatar3d/visemes";

describe("3D Viva demo: visemes from a Turkish line", () => {
  it("reads each letter as its mouth shape", () => {
    expect(tokens("Ben Viva.").map((t) => t.v)).toEqual(["PP", "E", "nn", "FF", "I", "FF", "aa"]);
    // ğ lengthens the vowel before it; a doubled letter is one longer sound; a comma is a pause.
    const t = tokens("dağ, anne");
    expect(t.map((x) => x.v)).toEqual(["DD", "aa", "pause", "aa", "nn", "E"]);
    expect(t[1]!.w).toBeGreaterThan(1);
    expect(t[4]!.w).toBeGreaterThan(0.7);
  });

  it("puts each phrase on its own stretch of sound when the clip's envelope shows them", () => {
    const step = 0.01;
    const env = new Float32Array(300);
    for (let i = 20; i < 120; i++) env[i] = 0.5;
    for (let i = 170; i < 280; i++) env[i] = 0.5;
    const runs = voiced(env, step);
    expect(runs).toHaveLength(2);
    [0.2, 1.2, 1.7, 2.8].forEach((x, i) => expect(runs[i >> 1]![i & 1]).toBeCloseTo(x, 5));
    const segs = timeline("Merhaba, hoş geldiniz!", 3, { data: env, step });
    expect(segs[0]!.t0).toBeCloseTo(0.2, 5);
    const comma = segs.findIndex((s) => s.t0 >= 1.7 - 1e-9);
    expect(segs[comma - 1]!.t1).toBeCloseTo(1.2, 5);
    expect(segs[segs.length - 1]!.t1).toBeCloseTo(2.8, 5);
  });

  it("blends shapes, closes in gaps, and sums to one", () => {
    const segs = timeline("ama", 1);
    for (const t of [0, 0.03, 0.2, 0.5, 0.97, 1.2]) {
      const w = weightsAt(segs, t);
      const sum = Object.values(w).reduce((a, b) => a + (b ?? 0), 0);
      expect(sum).toBeCloseTo(1, 5);
    }
    expect(weightsAt(segs, 5)).toEqual({ sil: 1 });
    expect(weightsAt(segs, -1)).toEqual({ sil: 1 });
  });

  it("measures loudness in 10 ms steps", () => {
    const rate = 1000;
    const s = new Float32Array(100);
    s.fill(0.5, 50);
    const e = envelope(s, rate, 0.01);
    expect(e.length).toBe(10);
    expect(e[0]).toBe(0);
    expect(e[9]).toBeCloseTo(0.5, 5);
  });
});
