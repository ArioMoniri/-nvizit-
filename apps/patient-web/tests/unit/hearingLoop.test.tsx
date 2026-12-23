import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import { resetVoiceUnlockForTests } from "@/lib/voiceUnlock";
import { resetHearingCount } from "@/stage/hearingCount";
import ctx from "../fixtures/context_session.json";

/**
 * Voice P0 (kit 3f, on the pod): «Sizi tam duyamadım…» was said on every turn and kept coming back. Her hearing
 * line is said at most once per screen and at most 3 times a visit, never while a line of hers plays or on what
 * was heard just after it (her own voice back from the speaker), and never when the level cannot be measured.
 * The stage as the pod runs it; the microphone and the hearing service's verdicts are driven by the test.
 */
const mic = {
  level: (_l: number) => undefined as void,
  verdict: (_v: { quality: "good" | "poor"; distance: "far" | "good" | "close"; reason?: string }) => undefined as void,
};
vi.mock("@/hooks/useStt", async (importOriginal) => {
  const React = await import("react");
  const real = await importOriginal<typeof import("@/hooks/useStt")>();
  return {
    ...real,
    useStt: () => {
      const [status, setStatus] = React.useState<"idle" | "listening">("idle");
      const [level, setLevel] = React.useState(0);
      const [hearing, setHearing] = React.useState<{ verdict: unknown; at: number } | null>(null);
      mic.level = setLevel;
      mic.verdict = (v) => setHearing({ verdict: { reason: "far", ...v }, at: performance.now() });
      return {
        status,
        text: "",
        finalText: "",
        partial: "",
        level: status === "listening" ? level : 0,
        voice: { speech: false, db: -50, noiseDb: -65, heard: null, heardAt: 0, nods: 0, sustained: false },
        hearing,
        start: async () => setStatus("listening"),
        stop: () => {
          setStatus("idle");
          return { text: "", sttRunId: "run-1", audio: Promise.resolve(null) };
        },
        reset: () => undefined,
        sttRunId: { current: "run-1" },
        words: { current: [] },
        analyser: { current: null },
      };
    },
  };
});

const SID = (ctx as BoothContext).session_id ?? "";
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true }, hearing: { prompts: true } };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const FAR = tr.chat.phrases.hearing_far;

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

/** Her voice: a line sounds for `lineMs` after play(), then ends. */
let lineMs = 300;
async function open(state = "question_1") {
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const base = { ...(await stateFixture(state)), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
  const tts: string[] = [];
  const counted: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (url.includes("/booth/presentation")) return json(STAGE);
    if (url.endsWith("/tts")) {
      tts.push(body?.text_tr ?? "");
      return json({ clip_url: "/api/v1/clips/line.wav", speaker: "viva" });
    }
    if (url.endsWith("/hearing")) {
      counted.push(body?.kind);
      return json({ counted: true }, 202);
    }
    if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(base);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(STAGE), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  return { tts, counted, said: () => tts.filter((t) => t === FAR).length };
}

/** Lets her finish whatever she is saying and the floor settle. */
const settle = (ms = 4000) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  resetHearingCount();
  lineMs = 300;
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    queueMicrotask(() => this.dispatchEvent(new Event("playing")));
    window.setTimeout(() => this.dispatchEvent(new Event("ended")), lineMs);
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.sessionStorage.clear();
});

describe("voice P0: her hearing line never loops", () => {
  it("a far verdict after every utterance on one question: said once, never again on that screen", async () => {
    const { said, counted } = await open();
    await settle();
    act(() => mic.level(0.2));
    for (let i = 0; i < 6; i++) {
      act(() => mic.verdict({ quality: "poor", distance: "far" }));
      await settle(20_000);
    }
    expect(said()).toBe(1);
    expect(counted).toEqual(["far"]);
  }, 60_000);

  it("never on what was heard while, or just after, her own voice sounded (her echo from the speaker)", async () => {
    lineMs = 6000;
    const { said } = await open();
    act(() => mic.level(0.2));
    // Her question is still sounding: a far verdict now is her own voice, not the patient.
    await act(() => vi.advanceTimersByTimeAsync(1500));
    act(() => mic.verdict({ quality: "poor", distance: "far" }));
    await act(() => vi.advanceTimersByTimeAsync(5000));
    // Just after it ended.
    act(() => mic.verdict({ quality: "poor", distance: "far" }));
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(said()).toBe(0);
  }, 60_000);

  it("on a screen with no question (the story), a far reading after each of her lines: said once, not every 15 s", async () => {
    const { said } = await open("narrative");
    await settle();
    act(() => mic.level(0.2));
    // The pod: her own voice comes back from the speaker after each line and reads as far, for a minute.
    for (let i = 0; i < 8; i++) {
      act(() => mic.verdict({ quality: "poor", distance: "far" }));
      await settle(16_000);
    }
    expect(said()).toBe(1);
  }, 90_000);

  it("never when the microphone's level was never measured", async () => {
    const { said } = await open();
    await settle();
    act(() => mic.verdict({ quality: "poor", distance: "far" }));
    await settle(20_000);
    expect(said()).toBe(0);
  }, 60_000);
});
