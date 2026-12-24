import { afterEach, describe, expect, it, vi } from "vitest";
import { CLOSE_AFTER_MS, HOLD_SHAPE_MS, MouthEase } from "@/stage/MouthLayer";
import { lipsFallback } from "@/stage/lineVideos";

/** Owner 2026-12-24: "the lips just oscillate" (the voice-driven mouth of a line with no video). */
describe("the eased fallback mouth", () => {
  it("opens on the first sound at once, no wider than half", () => {
    const e = new MouthEase();
    expect(e.step(2, 0)).toBe(1);
  });

  it("does not flap: one shape at a time, at most every HOLD_SHAPE_MS", () => {
    const e = new MouthEase();
    e.step(0, 0);
    const shapes: number[] = [];
    // The raw shape flips every 20 ms (50 levels a second) between wide and slightly open.
    for (let t = 20; t <= 400; t += 20) shapes.push(e.step(t % 40 ? 2 : 0, t));
    let changes = 0;
    for (let i = 1; i < shapes.length; i++) if (shapes[i] !== shapes[i - 1]) changes++;
    expect(changes).toBeLessThanOrEqual(Math.ceil(400 / HOLD_SHAPE_MS));
    for (let i = 1; i < shapes.length; i++) expect(Math.abs(shapes[i]! - shapes[i - 1]!)).toBeLessThanOrEqual(1);
  });

  it("stays open over a short gap and closes once the voice is quiet", () => {
    const e = new MouthEase();
    e.step(1, 0);
    expect(e.step(-1, 100)).toBe(1);
    expect(e.step(-1, 100 + CLOSE_AFTER_MS - 1)).toBe(1);
    expect(e.step(1, 100 + CLOSE_AFTER_MS + 5)).toBe(1);
    expect(e.step(-1, 300)).toBe(1);
    expect(e.step(-1, 300 + CLOSE_AFTER_MS)).toBe(-1);
  });
});

describe("[viva-lips] fallback log", () => {
  afterEach(() => vi.restoreAllMocks());
  it("names the reason, once per reason and line", () => {
    const info = vi.spyOn(console, "info").mockImplementation(() => undefined);
    lipsFallback("no line video for this clip key", "abc");
    lipsFallback("no line video for this clip key", "abc");
    lipsFallback("video failed to load or decode", "abc");
    expect(info.mock.calls.map((c) => c[0])).toEqual([
      "[viva-lips] fallback: no line video for this clip key (abc)",
      "[viva-lips] fallback: video failed to load or decode (abc)",
    ]);
  });
});
