import { afterEach, describe, expect, it, vi } from "vitest";
import { lipsFallback } from "@/stage/lineVideos";

/** Owner 2026-12-24: "the lips just oscillate" (the voice-driven mouth of a line with no video). */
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
