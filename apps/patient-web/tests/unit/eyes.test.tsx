import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EYES_RETURN_MS, eyesFrame, eyesPreload, eyesReducer, eyesSource, type EyesPhase } from "@/stage/eyes";
import { MANIFEST, frame, initialMascot, type Manifest } from "@/stage/mascot";
import { textKey } from "@/stage/lineVideos";
import { useEyes } from "@/stage/useEyes";
import { introClipKey, tcIntroSaid, useTcIntro } from "@/stage/useTcIntro";
import { Presentation, hostLines } from "@/lib/presentation";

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
  /** What `POST /api/v1/tts` was asked to say (the live voice), and in which language. */
  let spoken: { text: string; language: string }[] = [];
  beforeEach(() => {
    made = [];
    spoken = [];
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
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as { text_tr: string; language: string };
      if (!String(input).endsWith("/api/v1/tts")) return new Response("{}", { status: 404 });
      spoken.push({ text: body.text_tr, language: body.language });
      return new Response(JSON.stringify({ clip_url: "/api/v1/clips/live.mp3" }), { status: 200, headers: { "content-type": "application/json" } });
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
  const touch = async (n: number, kind = "pointerdown") => {
    await act(async () => {
      window.dispatchEvent(new Event(kind));
      await vi.waitFor(() => expect(made).toHaveLength(n));
    });
  };

  it("waits for the patient's first touch, then says her signed line once, in its pre-rendered clip", async () => {
    const { result } = renderHook(() => useTcIntro(LINE, "tr", true));
    expect(result.current.phase).toBe("waiting");
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(made).toHaveLength(0);
    await touch(1);
    expect(result.current.phase).toBe("speaking");
    expect(made[0]!.src).toMatch(new RegExp(`/api/v1/clips/${await textKey(LINE)}\\.mp3$`));
    expect(tcIntroSaid()).toBe(LINE);
    act(() => made[0]!.on.playing!());
    expect(result.current.voiced).toBe(true);
    expect(result.current.clip).toBe(made[0]!.src);
    act(() => made[0]!.on.ended!());
    expect(result.current.phase).toBe("done");
    expect(result.current.voiced).toBe(false);
    // A second touch says nothing more; nor does the screen shown again for the same patient.
    act(() => void window.dispatchEvent(new Event("pointerdown")));
    expect(made).toHaveLength(1);
    expect(spoken).toEqual([]);
    expect(renderHook(() => useTcIntro(LINE, "tr", true)).result.current.phase).toBe("done");
  });

  it("stop() cuts her short; no line or off: nothing", async () => {
    const b = renderHook(() => useTcIntro(LINE, "tr", true));
    await touch(1, "keydown");
    act(() => b.result.current.stop());
    expect(b.result.current.phase).toBe("done");
    expect(made[0]!.paused).toBe(true);
    expect(renderHook(() => useTcIntro(null, "tr", true)).result.current.phase).toBe("done");
    window.sessionStorage.clear();
    expect(renderHook(() => useTcIntro(LINE, "tr", false)).result.current.phase).toBe("done");
  });

  /** The settings as the api sends them: Turkish lines, and the signed translations of each other language. */
  const P = Presentation.parse({
    host: { intro_lines: [LINE, "Doktorunuz sizi çağırana kadar…"] },
    languages: {
      en: { intro_lines: ["Hello, welcome! I'm Viva."] },
      ar: { intro_lines: ["مرحباً، أهلاً وسهلاً! أنا فيفا."] },
      ru: { intro_lines: ["Здравствуйте, добро пожаловать! Я Вива."] },
    },
  });

  for (const lang of ["tr", "en", "ar", "ru"] as const) {
    it(`${lang}: her line in the patient's language, its own clip (keyed as the clip store keys it), else the live voice; never the Turkish line to another language`, async () => {
      const text = hostLines(P, lang).intro_lines[0]!;
      if (lang === "tr") expect(text).toBe(LINE);
      else expect(text).not.toBe(LINE);
      const { result } = renderHook(() => useTcIntro(text, lang, true));
      await touch(1);
      const key = await textKey(lang === "tr" ? text : `${lang}:${text}`);
      expect(key).toBe(await introClipKey(`  ${text.replace(" ", "   ")} `, lang));
      expect(made[0]!.src).toMatch(new RegExp(`/api/v1/clips/${key}\\.mp3$`));
      // Not rendered here: spoken live, in the patient's language.
      act(() => made[0]!.on.error!());
      await vi.waitFor(() => expect(made).toHaveLength(2));
      expect(spoken).toEqual([{ text, language: lang }]);
      expect(made[1]!.src).toMatch(/\/api\/v1\/clips\/live\.mp3$/);
      act(() => made[1]!.on.ended!());
      expect(result.current.phase).toBe("done");
      if (lang !== "tr") expect(spoken.map((s) => s.text)).not.toContain(LINE);
    });
  }

  it("a language with no signed intro line: no intro at all (the Turkish line is never the fallback)", () => {
    const none = Presentation.parse({ host: { intro_lines: [LINE] }, languages: { en: { intro_lines: ["Hello, welcome! I'm Viva."] } } });
    expect(hostLines(none, "ru").intro_lines).toEqual([]);
    expect(hostLines(none, "ar").intro_lines).toEqual([]);
    expect(renderHook(() => useTcIntro(hostLines(none, "ru").intro_lines[0] ?? null, "ru", true)).result.current.phase).toBe("done");
  });

  it("neither a clip nor the live voice: she stays silent and the gesture goes on", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status: 503 }));
    const { result } = renderHook(() => useTcIntro("Hello, welcome! I'm Viva.", "en", true));
    await touch(1);
    act(() => made[0]!.on.error!());
    await vi.waitFor(() => expect(result.current.phase).toBe("done"));
    expect(made).toHaveLength(1);
  });
});
