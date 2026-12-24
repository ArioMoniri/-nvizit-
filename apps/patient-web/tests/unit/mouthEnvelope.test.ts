import { afterEach, describe, expect, it, vi } from "vitest";
import { FPS, LEAD_S, RATE, envelopeFor, envelopeOf, levelAt, parseEnvelope, primeEnvelope, resetEnvelopes } from "@/lib/mouthEnvelope";
import { setVoiceLevel } from "@/lib/voiceClock";
import { MANIFEST, MOUTHS, colleagueFrame, frame, initialMascot, mascotReducer, type Manifest, type MascotSettings } from "@/stage/mascot";

/** The bundle without her rest loops and moves (findings 11-12): she then rests on her still pose with the mouth. */
const NO_REST: Manifest = { ...MANIFEST, clips: Object.fromEntries(Object.entries(MANIFEST.clips).filter(([k]) => !/^(rest_|w_|l_)/.test(k))) as Manifest["clips"] };
import { mouthShape, trackAt, voiceMouthLevel } from "@/stage/MouthLayer";

/** The reference signals of services/inference/tests/test_mouth.py: both sides of the rule must agree. */
const tone = () => [...Array(Math.round(0.2 * RATE)).fill(0), ...Array.from({ length: Math.round(0.4 * RATE) }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 220 * i) / RATE)), ...Array(Math.round(0.2 * RATE)).fill(0)];
const syllables = () => [...Array(Math.round(0.1 * RATE)).fill(0), ...Array.from({ length: Math.round(0.6 * RATE) }, (_, i) => (Math.floor(i / 1600) % 2 ? 0.05 : 0.4) * Math.sin((2 * Math.PI * 180 * i) / RATE))];
const str = (l: Uint8Array) => [...l].join("");

describe("the mouth envelope (lib/mouthEnvelope)", () => {
  afterEach(() => {
    resetEnvelopes();
    vi.restoreAllMocks();
  });

  it("is the clip build's rule: the same levels for the same samples", () => {
    expect(str(envelopeOf(tone()).levels)).toBe("0000000000999999999999999999995321100000");
    expect(str(envelopeOf(syllables()).levels)).toBe("00000999995444499999544449999954444");
    expect(str(envelopeOf(new Array(1600).fill(0)).levels)).toBe("00000");
  });

  it("is read on the voice's clock: closed before the sound and after it, open while it sounds", () => {
    const env = envelopeOf(tone());
    expect(levelAt(env, 0)).toBe(0);
    expect(levelAt(env, 0.2 - LEAD_S - 0.001)).toBe(0); // the mouth leads the sound by LEAD_S at most
    expect(levelAt(env, 0.21)).toBe(9);
    expect(levelAt(env, 0.57)).toBe(9);
    expect(levelAt(env, 0.6 + 0.12)).toBe(0); // closed within 120 ms of the end
    expect(levelAt(env, 5)).toBe(0); // beyond the clip
    expect(levelAt(env, -1)).toBe(0);
  });

  it("reads the pod's file and refuses what is not one", () => {
    expect(parseEnvelope({ schema: 1, fps: 50, levels: "0129" })?.levels).toEqual(Uint8Array.from([0, 1, 2, 9]));
    expect(parseEnvelope({ schema: 2, fps: 50, levels: "01" })).toBeNull();
    expect(parseEnvelope({ schema: 1, fps: 50, levels: "0x" })).toBeNull();
    expect(parseEnvelope(null)).toBeNull();
  });

  it("asks the pod first, once per clip, and the cloud booth's misses stop the asking", async () => {
    const key = "e".repeat(64);
    const fetcher = vi.fn(async (u: RequestInfo | URL) => {
      const url = String(u);
      if (url === `/media/mascot/mouth/${key}.json`) return new Response(JSON.stringify({ schema: 1, fps: FPS, levels: "0099" }), { status: 200 });
      return new Response("", { status: 404 });
    });
    const url = `/api/v1/clips/${key}.mp3?v=1`;
    const env = await primeEnvelope(url, fetcher as unknown as typeof fetch);
    expect(env?.levels).toEqual(Uint8Array.from([0, 0, 9, 9]));
    await primeEnvelope(url, fetcher as unknown as typeof fetch);
    expect(fetcher).toHaveBeenCalledTimes(1);
    // The player reports the absolute address: the same clip.
    expect(envelopeFor(`http://localhost${url}`)?.levels.length).toBe(4);

    resetEnvelopes();
    const asked: string[] = [];
    const none = vi.fn(async (u: RequestInfo | URL) => {
      asked.push(String(u));
      return new Response("", { status: 404 });
    });
    for (const c of "abcd") await primeEnvelope(`/api/v1/clips/${c.repeat(64)}.mp3`, none as unknown as typeof fetch);
    const sidecars = asked.filter((u) => u.startsWith("/media/mascot/mouth/")).length;
    expect(sidecars).toBe(3);
    expect(envelopeFor(`/api/v1/clips/${"a".repeat(64)}.mp3`)).toBeNull();
  });
});

/** A playing voice as the mouth reads it. */
function voice(t: number, src: string, over: Partial<HTMLAudioElement> = {}): HTMLAudioElement {
  return { paused: false, ended: false, readyState: 4, currentTime: t, currentSrc: src, src, ...over } as unknown as HTMLAudioElement;
}

describe("the mouth over her idle loop (stage/MouthLayer)", () => {
  afterEach(() => {
    resetEnvelopes();
    setVoiceLevel(null);
  });

  it("opens with the voice and only while it sounds: never paused, stalled, over or before it starts", async () => {
    const key = "f".repeat(64);
    const url = `/api/v1/clips/${key}.mp3`;
    await primeEnvelope(url, (async () => new Response(JSON.stringify({ schema: 1, fps: 50, levels: "0000099999990000" }), { status: 200 })) as unknown as typeof fetch);
    expect(voiceMouthLevel(voice(0.15, url))).toBe(9);
    expect(voiceMouthLevel(voice(0.02, url))).toBe(0);
    expect(voiceMouthLevel(voice(0.15, url, { paused: true }))).toBe(0);
    expect(voiceMouthLevel(voice(0.15, url, { readyState: 2 }))).toBe(0); // stalled: closed, not frozen open
    expect(voiceMouthLevel(voice(0.15, url, { ended: true }))).toBe(0);
    expect(voiceMouthLevel(voice(0, url))).toBe(0); // not started
    expect(voiceMouthLevel(null)).toBe(0);
  });

  it("follows the live level where the clip has no envelope (yet)", () => {
    setVoiceLevel(() => 0.3);
    expect(voiceMouthLevel(voice(0.5, "/api/v1/clips/live.mp3"))).toBeGreaterThan(4);
    setVoiceLevel(() => 0);
    expect(voiceMouthLevel(voice(0.5, "/api/v1/clips/live.mp3"))).toBe(0);
  });

  it("three shapes, two with reduced motion, closed at the lowest levels", () => {
    expect([0, 1, 2, 4, 5, 7, 8, 9].map((l) => mouthShape(l, false))).toEqual([-1, -1, 0, 0, 1, 1, 2, 2]);
    expect([0, 2, 3, 9].map((l) => mouthShape(l, true))).toEqual([-1, -1, 1, 1]);
  });

  it("follows her head over the loop", () => {
    const t = MOUTHS.idle!;
    expect(t.track).toHaveLength(154);
    expect(trackAt(t, 0)).toEqual(t.track[0]);
    expect(trackAt(t, 1)).toEqual(t.track[25]);
    expect(trackAt(t, 154 / 25)).toEqual(t.track[0]); // wraps with the loop
    expect(t.sprites).toHaveLength(3);
    expect(MOUTHS.colleague_idle?.sprites).toHaveLength(3);
  });
});

const settings: MascotSettings = { clips: true, penSound: false, penVolume: 0, rate: 1 };

describe("what she shows while she talks (stage/mascot)", () => {
  it("a line with no lip-synced video: her idle loop with the voice's mouth, never the free-running speaking loop", () => {
    const st = mascotReducer(initialMascot, { type: "turn", phase: "speaking", lip: null });
    const f = frame(st, settings);
    expect(f).toMatchObject({ mouth: "idle", talking: true, src: null, still: frame(initialMascot, settings).still });
  });

  it("a lip-synced line keeps its video; when it ends, is late or its voice stalls: the idle face, mouth by voice", () => {
    const lip = "/media/mascot/lines/" + "a".repeat(64) + ".mp4";
    const st = mascotReducer(initialMascot, { type: "turn", phase: "speaking", lip });
    expect(frame(st, settings).src).toBe(lip);
    expect(frame(st, settings).mouth).toBeUndefined();
    const held = mascotReducer(st, { type: "held", clip: lip, on: true });
    expect(frame(held, settings)).toMatchObject({ mouth: "idle", talking: true });
    expect(frame(mascotReducer(held, { type: "held", clip: lip, on: false }), settings).src).toBe(lip);
    expect(frame(mascotReducer(st, { type: "ended" }), settings).talking).toBe(true);
    expect(frame(mascotReducer(st, { type: "late", clip: lip }), settings).talking).toBe(true);
  });

  it("no talking mouth when she does not talk (her still rest pose, never the idle loop that nods), and the speaking loop where there is no mouth", () => {
    expect(frame(initialMascot, settings, NO_REST)).toMatchObject({ src: null, mouth: "idle" });
    expect(frame(initialMascot, settings, NO_REST).talking).toBeUndefined();
    expect(frame(mascotReducer(initialMascot, { type: "turn", phase: "listening" }), settings, NO_REST).src).toBeNull();
    // Findings 11-12 (C-MOTION): with her rest loops bundled she rests in them, still with no talking mouth.
    if (MANIFEST.clips.rest_wait) {
      expect(frame(initialMascot, settings)).toMatchObject({ src: MANIFEST.clips.rest_wait.file, loop: true });
      expect(frame(initialMascot, settings).talking).toBeUndefined();
    }
    const st = mascotReducer(initialMascot, { type: "turn", phase: "speaking", lip: null });
    expect(frame(st, settings, undefined, {}).src).toContain("speaking");
    expect(frame(st, { ...settings, clips: false }).src).toBeNull();
  });

  it("the colleague talks with his own mouth over his idle loop, only while he speaks", () => {
    expect(colleagueFrame(true, settings, [])).toMatchObject({ mouth: "colleague_idle", talking: true });
    expect(colleagueFrame(false, settings, []).talking).toBeUndefined();
  });
});
