import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

/** Her voice: a line sounds for `lineMs` after play(), then ends. Each source played, in order. */
let lineMs = 300;
const played: string[] = [];
async function open(state = "question_1", next?: Record<string, unknown>) {
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const base = { ...(await stateFixture(state)), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
  const tts: string[] = [];
  let current: Record<string, unknown> = base;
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
    if (next && (init?.method ?? "GET") === "POST" && /\/answers$/.test(url)) current = next;
    return json(current);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(STAGE), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  return { tts, counted, said: () => tts.filter((t) => t === FAR).length };
}

/** Lets her finish whatever she is saying and the floor settle. */
async function settle(ms = 4000) {
  // In steps, so the stage renders and its effects run between them (as the page does).
  for (let t = 0; t < ms; t += 250) await act(() => vi.advanceTimersByTimeAsync(250));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  resetHearingCount();
  lineMs = 300;
  played.length = 0;
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    if (!this.src.startsWith("blob:")) played.push(this.src.split("/").pop() ?? "");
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
    // Her opening and the question are said first.
    await settle(12_000);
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
    await settle(12_000);
    act(() => mic.level(0.2));
    // The pod: her own voice comes back from the speaker after each line and reads as far, for a minute.
    for (let i = 0; i < 8; i++) {
      act(() => mic.verdict({ quality: "poor", distance: "far" }));
      await settle(16_000);
    }
    expect(said()).toBe(1);
  }, 90_000);

  it("a verdict with no final before the patient answers: the next question plays its own clip, never her hearing line in its place", async () => {
    const q2: Record<string, unknown> = { ...(await stateFixture("question_2")), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
    (q2.question as Record<string, unknown>).clip_url = "/api/v1/clips/" + "2".repeat(64) + ".mp3";
    const { tts } = await open("question_1", q2);
    act(() => mic.level(0.2));
    // The pod: the speech service's verdict on what was heard, and no final with it, while her opening and
    // question are still to be said: it never goes ahead of them.
    act(() => mic.verdict({ quality: "poor", distance: "far" }));
    await settle(12_000);
    expect(tts.indexOf(FAR)).toBe(-1);
    // The patient answers by tap at once: the next question comes.
    fireEvent.click(await screen.findByRole("button", { name: /^Hayır$/ }, { timeout: 9000 }));
    await settle(8000);
    expect(played).toContain("2".repeat(64) + ".mp3");
    const q2At = played.indexOf("2".repeat(64) + ".mp3");
    // Her hearing line was never said ahead of (or instead of) the next question's clip.
    expect(tts.slice(0, q2At)).not.toContain(FAR);
    expect(tts.filter((t) => t === FAR)).toEqual([]);
  }, 60_000);

  it("never when the microphone's level was never measured", async () => {
    const { said } = await open();
    await settle();
    act(() => mic.verdict({ quality: "poor", distance: "far" }));
    await settle(20_000);
    expect(said()).toBe(0);
  }, 60_000);
});
