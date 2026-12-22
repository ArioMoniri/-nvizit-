import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EYES_RETURN_MS, eyesFrame, eyesPreload, eyesReducer, eyesSource, type EyesPhase } from "@/stage/eyes";
import { MANIFEST, frame, initialMascot, type Manifest } from "@/stage/mascot";
import { useEyes } from "@/stage/useEyes";

const on = { clips: true, penSound: false, penVolume: 0, rate: 1 };
const base = frame(initialMascot, on);
const motion = { clips: true, still: false, failed: [] as string[] };
/** The manifest once the dedicated clips are rendered and listed. */
const withClips: Manifest = {
  ...MANIFEST,
  still: { ...MANIFEST.still, covered: "/stage/viva-covered.jpg" },
  clips: {
    ...MANIFEST.clips,
    cover_eyes: { file: "/stage/clips/cover-eyes.mp4", duration: 4, loop: null, to: 1.2, paced: false },
    uncover_eyes: { file: "/stage/clips/uncover-eyes.mp4", duration: 4, loop: null, to: 1.0, paced: false },
  },
};

describe("Viva's privacy gesture on the T.C. screen: the state machine", () => {
  it("a key press turns her away; the clip's end holds; release turns her back; its end is open", () => {
    let p: EyesPhase = "open";
    p = eyesReducer(p, { type: "press", instant: false });
    expect(p).toBe("covering");
    expect(eyesReducer(p, { type: "press", instant: false })).toBe("covering");
    p = eyesReducer(p, { type: "ended" });
    expect(p).toBe("covered");
    expect(eyesReducer(p, { type: "press", instant: false })).toBe("covered");
    p = eyesReducer(p, { type: "release", instant: false });
    expect(p).toBe("uncovering");
    p = eyesReducer(p, { type: "ended" });
    expect(p).toBe("open");
    // A key during the turn back covers again.
    expect(eyesReducer("uncovering", { type: "press", instant: false })).toBe("covering");
    expect(eyesReducer("open", { type: "release", instant: false })).toBe("open");
    expect(eyesReducer("open", { type: "ended" })).toBe("open");
  });

  it("reduced motion swaps the pose without the turn", () => {
    expect(eyesReducer("open", { type: "press", instant: true })).toBe("covered");
    expect(eyesReducer("covered", { type: "release", instant: true })).toBe("open");
    expect(eyesReducer("covering", { type: "release", instant: true })).toBe("open");
  });
});

describe("Viva's privacy gesture: the hook", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("press → covered, held while typing, back after the idle timeout", () => {
    const { result } = renderHook(() => useEyes({ active: true, instant: false }));
    act(() => result.current.press(false));
    expect(result.current.phase).toBe("covering");
    act(() => result.current.ended());
    expect(result.current.phase).toBe("covered");
    // Keys keep coming: each one restarts the wait.
    act(() => vi.advanceTimersByTime(EYES_RETURN_MS - 100));
    act(() => result.current.press(false));
    act(() => vi.advanceTimersByTime(EYES_RETURN_MS - 100));
    expect(result.current.phase).toBe("covered");
    act(() => vi.advanceTimersByTime(100));
    expect(result.current.phase).toBe("uncovering");
    act(() => result.current.ended());
    expect(result.current.phase).toBe("open");
  });

  it("the number complete → she looks back at once (no wait)", () => {
    const { result } = renderHook(() => useEyes({ active: true, instant: false }));
    act(() => result.current.press(false));
    act(() => result.current.ended());
    act(() => result.current.press(true));
    expect(result.current.phase).toBe("uncovering");
    // The cancelled timer does not fire later.
    act(() => result.current.ended());
    act(() => vi.advanceTimersByTime(EYES_RETURN_MS * 2));
    expect(result.current.phase).toBe("open");
  });

  it("the screen moves on → she looks back; keys pressed while inactive do nothing", () => {
    const { result, rerender } = renderHook(({ active }) => useEyes({ active, instant: false }), { initialProps: { active: true } });
    act(() => result.current.press(false));
    rerender({ active: false });
    expect(result.current.phase).toBe("uncovering");
    act(() => result.current.ended());
    act(() => result.current.press(false));
    expect(result.current.phase).toBe("open");
  });

  it("reduced motion: covered at once, open at once after the timeout", () => {
    const { result } = renderHook(() => useEyes({ active: true, instant: true }));
    act(() => result.current.press(false));
    expect(result.current.phase).toBe("covered");
    act(() => vi.advanceTimersByTime(EYES_RETURN_MS));
    expect(result.current.phase).toBe("open");
  });
});

describe("Viva's privacy gesture: what plays", () => {
  it("until the dedicated clips are rendered, her look-away footage from the pack plays (loaded ahead)", () => {
    expect(eyesSource()).toBe("pack");
    expect(eyesPreload()).toEqual([MANIFEST.clips.lookaway.file, MANIFEST.clips.hold.file, MANIFEST.clips.lookback.file]);
    expect(eyesFrame(base, "open", motion)).toBe(base);
    const away = eyesFrame(base, "covering", motion);
    expect(away).toMatchObject({ src: MANIFEST.clips.lookaway.file, loop: false, volume: 0 });
    // The head turn reads in about a quarter of a second.
    expect(away.from).toBeGreaterThan(0);
    expect(away.rate).toBeGreaterThan(1);
    expect(eyesFrame(base, "covered", motion)).toMatchObject({ src: MANIFEST.clips.hold.file, loop: true, volume: 0 });
    const back = eyesFrame(base, "uncovering", motion);
    expect(back).toMatchObject({ src: MANIFEST.clips.lookback.file, loop: false, volume: 0 });
    expect(back.to! - back.from).toBeLessThanOrEqual(1);
  });

  it("the dedicated clips drop in from the manifest: one frame for covering and covered (held, never restarted)", () => {
    expect(eyesSource(withClips)).toBe("clips");
    expect(eyesPreload(withClips)).toEqual(["/stage/clips/cover-eyes.mp4", "/stage/clips/uncover-eyes.mp4"]);
    const a = eyesFrame(base, "covering", motion, withClips);
    const b = eyesFrame(base, "covered", motion, withClips);
    expect(a).toEqual(b);
    expect(a).toMatchObject({ state: "eyes_away", src: "/stage/clips/cover-eyes.mp4", loop: false, to: 1.2, volume: 0 });
    expect(eyesFrame(base, "uncovering", motion, withClips)).toMatchObject({ state: "eyes_back", src: "/stage/clips/uncover-eyes.mp4", loop: false });
  });

  it("reduced motion: the held pose without the turn (the dedicated still, or the pack's held loop)", () => {
    const still = { ...motion, still: true };
    expect(eyesFrame(base, "covered", still, withClips)).toMatchObject({ state: "eyes_away", src: null, still: "/stage/viva-covered.jpg" });
    expect(eyesFrame(base, "covered", still)).toMatchObject({ src: MANIFEST.clips.hold.file, loop: true });
  });

  it("clips off or a clip that would not play: never a broken video", () => {
    expect(eyesFrame(base, "covered", { ...motion, clips: false })).toBe(base);
    expect(eyesFrame(base, "covering", { ...motion, failed: ["lookaway"] })).toBe(base);
    expect(eyesFrame(base, "covered", { ...motion, failed: ["cover_eyes"] }, withClips)).toMatchObject({ src: null, still: "/stage/viva-covered.jpg" });
  });
});
