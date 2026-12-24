import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { Mascot } from "@/stage/Mascot";
import { initialMascot, frame, type MascotSettings } from "@/stage/mascot";
import { loopEnd, SEAM_MS, seamStart, SWITCH_MS, UNDER_MS } from "@/stage/loopSeam";

/** Kit 3f.1: her loops wrap without a step, and a change of state is a crossfade (stage/loopSeam.ts). */
const settings: MascotSettings = { clips: true, penSound: true, penVolume: 0.15, rate: 1.2 };

describe("loop seam timing", () => {
  it("starts the twin early enough that its fade is over before the loop end, at any rate", () => {
    for (const rate of [0.8, 1, 1.2, 1.6]) {
      const at = seamStart(6.16, rate);
      // Media time left after the fade, in wall-clock ms: at least a frame (40 ms at 25 fps).
      expect(((6.16 - at) / rate) * 1000 - SEAM_MS).toBeGreaterThanOrEqual(40);
      expect(((6.16 - at) / rate) * 1000).toBeLessThanOrEqual(SEAM_MS + 100);
    }
    expect(seamStart(0.2, 1, 0)).toBe(0);
  });

  it("loops end at the loop point or the end of the file, whichever comes first", () => {
    expect(loopEnd([0, 6.16], 6.12)).toBe(6.12);
    expect(loopEnd([0, 4], 6.16)).toBe(4);
    expect(loopEnd([0, 4], Number.NaN)).toBe(4);
  });

  it("a change of state crossfades for 120-200 ms, and the clip before stays whole under it", () => {
    expect(SWITCH_MS).toBeGreaterThanOrEqual(120);
    expect(SWITCH_MS).toBeLessThanOrEqual(200);
    expect(UNDER_MS).toBeGreaterThan(SWITCH_MS);
  });
});

describe("Mascot loops", () => {
  it("her loop is looped by the seam, not by the browser: a twin of the clip waits at the loop start", () => {
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
    const st = { ...initialMascot, want: "listening_notes" as const, playing: "listening_notes" as const };
    render(<Mascot className="sg-viva" frame={frame(st, settings)} />);
    const main = document.querySelector<HTMLVideoElement>('video[data-src="/stage/clips/notes.mp4"]')!;
    expect(main.loop).toBe(false);
    const twin = document.querySelector<HTMLVideoElement>('video[data-twin="/stage/clips/notes.mp4"]');
    expect(twin).not.toBeNull();
    expect(twin!.muted).toBe(true);
    expect(twin!.style.opacity).toBe("0");
  });

  it("with reduced motion a loop holds a still frame: not played, no twin", () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) =>
        ({
          matches: query.includes("prefers-reduced-motion"),
          media: query,
          onchange: null,
          addEventListener() {},
          removeEventListener() {},
          addListener() {},
          removeListener() {},
          dispatchEvent: () => false,
        }) as MediaQueryList,
    );
    const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
    const st = { ...initialMascot, want: "look_up" as const, playing: "look_up" as const };
    render(<Mascot className="sg-viva" frame={frame(st, settings)} />);
    expect(document.querySelector("video[data-twin]")).toBeNull();
    expect(play.mock.contexts.filter((v) => (v as HTMLVideoElement).dataset.src === "/stage/clips/idle.mp4")).toEqual([]);
  });
});
