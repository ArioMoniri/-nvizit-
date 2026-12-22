import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EYES_RETURN_MS, eyesFrame, eyesPreload, eyesReducer, eyesSource, type EyesPhase } from "@/stage/eyes";
import { MANIFEST, frame, initialMascot, type Manifest } from "@/stage/mascot";
import { textKey } from "@/stage/lineVideos";
import { useEyes } from "@/stage/useEyes";
import { tcIntroSaid, useTcIntro } from "@/stage/useTcIntro";

const on = { clips: true, penSound: false, penVolume: 0, rate: 1 };
const base = frame(initialMascot, on);
const motion = { clips: true, still: false, failed: [] as string[] };
/** The manifest as bundled: the dedicated clips are rendered and listed. */
const withClips: Manifest = MANIFEST;
/** A manifest without them (a pack before they were rendered, or one that drops them): her look-away footage. */
const packOnly: Manifest = (() => {
  const clips = { ...MANIFEST.clips };
  delete clips.cover_eyes;
  delete clips.uncover_eyes;
  const still = { ...MANIFEST.still };
  delete still.covered;
  return { ...MANIFEST, still, clips };
})();
const pub = (path: string) => resolve(__dirname, "../../public", `.${path}`);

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
  it("without the dedicated clips, her look-away footage from the pack plays (loaded ahead)", () => {
    expect(eyesSource(packOnly)).toBe("pack");
    expect(eyesPreload(packOnly)).toEqual([MANIFEST.clips.lookaway.file, MANIFEST.clips.hold.file, MANIFEST.clips.lookback.file]);
    expect(eyesFrame(base, "open", motion, packOnly)).toBe(base);
    const away = eyesFrame(base, "covering", motion, packOnly);
    expect(away).toMatchObject({ src: MANIFEST.clips.lookaway.file, loop: false, volume: 0 });
    // The head turn reads in about a quarter of a second.
    expect(away.from).toBeGreaterThan(0);
    expect(away.rate).toBeGreaterThan(1);
    expect(eyesFrame(base, "covered", motion, packOnly)).toMatchObject({ src: MANIFEST.clips.hold.file, loop: true, volume: 0 });
    const back = eyesFrame(base, "uncovering", motion, packOnly);
    expect(back).toMatchObject({ src: MANIFEST.clips.lookback.file, loop: false, volume: 0 });
    expect(back.to! - back.from).toBeLessThanOrEqual(1);
  });

  it("the hand-over-eyes clips are bundled (nothing fetched at run time), short, silent, and loaded ahead", () => {
    expect(eyesSource()).toBe("clips");
    const cover = MANIFEST.clips.cover_eyes!;
    const uncover = MANIFEST.clips.uncover_eyes!;
    for (const c of [cover, uncover]) {
      expect(existsSync(pub(c.file))).toBe(true);
      expect(c.loop).toBeNull();
      expect(c.sound).toBeUndefined();
      // About a second on screen: the part played, at its rate.
      expect((c.to! - (c.from ?? 0)) / (c.rate ?? 1)).toBeLessThanOrEqual(1.25);
      expect(c.to!).toBeLessThanOrEqual(c.duration);
    }
    expect(existsSync(pub(MANIFEST.still.covered!))).toBe(true);
    expect(eyesPreload()).toEqual([cover.file, uncover.file]);
  });

  it("the dedicated clips: one frame for covering and covered (held, never restarted)", () => {
    const a = eyesFrame(base, "covering", motion, withClips);
    const b = eyesFrame(base, "covered", motion, withClips);
    expect(a).toEqual(b);
    expect(a).toMatchObject({ state: "eyes_away", src: "/stage/clips/cover-eyes.mp4", loop: false, to: 1.2, volume: 0 });
    expect(eyesFrame(base, "uncovering", motion, withClips)).toMatchObject({ state: "eyes_back", src: "/stage/clips/uncover-eyes.mp4", loop: false });
  });

  it("reduced motion: the held pose without the turn (the dedicated still, or the pack's held loop)", () => {
    const still = { ...motion, still: true };
    expect(eyesFrame(base, "covered", still, withClips)).toMatchObject({ state: "eyes_away", src: null, still: "/stage/viva-covered.jpg" });
    expect(eyesFrame(base, "covered", still, packOnly)).toMatchObject({ src: MANIFEST.clips.hold.file, loop: true });
  });

  it("clips off or a clip that would not play: never a broken video", () => {
    expect(eyesFrame(base, "covered", { ...motion, clips: false }, packOnly)).toBe(base);
    expect(eyesFrame(base, "covered", { ...motion, clips: false })).toMatchObject({ src: null, still: "/stage/viva-covered.jpg" });
    expect(eyesFrame(base, "covering", { ...motion, failed: ["lookaway"] }, packOnly)).toBe(base);
    expect(eyesFrame(base, "covered", { ...motion, failed: ["cover_eyes"] }, withClips)).toMatchObject({ src: null, still: "/stage/viva-covered.jpg" });
  });
});

describe("Viva introduces herself on the T.C. screen", () => {
  const LINE = "Merhaba, hoş geldiniz! Ben Viva.";
  /** The audio elements made, and their listeners. */
  let made: { src: string; on: Record<string, () => void>; paused: boolean }[] = [];
  beforeEach(() => {
    made = [];
    window.sessionStorage.clear();
    vi.stubGlobal(
      "Audio",
      class {
        on: Record<string, () => void> = {};
        paused = false;
        constructor(public src: string) {
          made.push(this as never);
        }
        addEventListener(k: string, f: () => void) {
          this.on[k] = f;
        }
        play() {
          return Promise.resolve();
        }
        pause() {
          this.paused = true;
        }
        removeAttribute() {}
      },
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  it("waits for the patient's first touch, then says her signed line once, in its pre-rendered clip", async () => {
    const { result } = renderHook(() => useTcIntro(LINE, true));
    expect(result.current.phase).toBe("waiting");
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(made).toHaveLength(0);
    await act(async () => {
      window.dispatchEvent(new Event("pointerdown"));
      await vi.waitFor(() => expect(made).toHaveLength(1));
    });
    expect(result.current.phase).toBe("speaking");
    expect(made[0]!.src).toMatch(/\/api\/v1\/clips\/[0-9a-f]{64}\.mp3$/);
    expect(made[0]!.src).toContain(await textKey(LINE));
    expect(tcIntroSaid()).toBe(LINE);
    act(() => made[0]!.on.playing!());
    expect(result.current.voiced).toBe(true);
    act(() => made[0]!.on.ended!());
    expect(result.current.phase).toBe("done");
    expect(result.current.voiced).toBe(false);
    // A second touch says nothing more; nor does the screen shown again for the same patient.
    act(() => void window.dispatchEvent(new Event("pointerdown")));
    expect(made).toHaveLength(1);
    expect(renderHook(() => useTcIntro(LINE, true)).result.current.phase).toBe("done");
  });

  it("a clip that is missing leaves her silent; stop() cuts her short; no line or off: nothing", async () => {
    const { result } = renderHook(() => useTcIntro(LINE, true));
    await act(async () => {
      window.dispatchEvent(new Event("keydown"));
      await vi.waitFor(() => expect(made).toHaveLength(1));
    });
    act(() => made[0]!.on.error!());
    expect(result.current.phase).toBe("done");

    window.sessionStorage.clear();
    const b = renderHook(() => useTcIntro(LINE, true));
    await act(async () => {
      window.dispatchEvent(new Event("pointerdown"));
      await vi.waitFor(() => expect(made).toHaveLength(2));
    });
    act(() => b.result.current.stop());
    expect(b.result.current.phase).toBe("done");
    expect(made[1]!.paused).toBe(true);

    expect(renderHook(() => useTcIntro(null, true)).result.current.phase).toBe("done");
    window.sessionStorage.clear();
    expect(renderHook(() => useTcIntro(LINE, false)).result.current.phase).toBe("done");
  });
});
