import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import { resetVoiceUnlockForTests } from "@/lib/voiceUnlock";
import ctx from "../fixtures/context_session.json";

/**
 * Hotfix 1.0.0a (owner bug, pod screenshot): with the tired offer open, what the microphone hears is only its
 * choice. "Efendim?" was held as the answer to the question behind it (the free-text field, the keyboard); now
 * a yes («Evet, bitirelim») finishes, a no («Devam edelim») stays, and anything else is never sent nor held.
 */
const mic: { say: (t: string) => void; voice: (s: boolean) => void } = { say: () => undefined, voice: () => undefined };
vi.mock("@/hooks/useStt", async (importOriginal) => {
  const React = await import("react");
  const real = await importOriginal<typeof import("@/hooks/useStt")>();
  return {
    ...real,
    useStt: () => {
      const [status, setStatus] = React.useState<"idle" | "listening">("idle");
      const [text, setText] = React.useState("");
      const [speech, setSpeech] = React.useState(false);
      const latest = React.useRef("");
      latest.current = text;
      mic.say = setText;
      mic.voice = setSpeech;
      return {
        status,
        text,
        finalText: text,
        partial: "",
        level: status === "listening" && speech ? 0.2 : 0,
        voice: { speech: status === "listening" && speech, db: -30, noiseDb: -65, heard: null, heardAt: 0, nods: 0, sustained: speech },
        hearing: null,
        start: async () => setStatus("listening"),
        stop: () => {
          setStatus("idle");
          return { text: latest.current, sttRunId: "run-1", audio: Promise.resolve(null) };
        },
        reset: () => setText(""),
        sttRunId: { current: "run-1" },
        words: { current: [] },
        analyser: { current: null },
      };
    },
  };
});

const SID = (ctx as BoothContext).session_id ?? "";
/** The fixed phrases the pod serves (none by default: 404). */
let PHRASES: Record<string, string> | null = null;
/** The texts asked for as live speech, in order. */
let SPOKEN: string[] = [];
/** While set, a line's audio does not end by itself: the test ends it (see `endLines`). */
let HOLD = false;
/** What /finish-early answers (default: the same question state). */
let FINISH_FAILS = false;
let AFTER_FINISH: ((base: Record<string, unknown>) => Record<string, unknown>) | null = null;
const playing = new Set<HTMLMediaElement>();
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true }, hearing: { prompts: false } };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const STORY_Q0 = {
  item_id: "pain_story",
  kind: "free_text",
  text_tr: "Ağrınızı biraz anlatır mısınız?",
  help_tr: null,
  options: [],
  unit: null,
  allow_skip: false,
  allow_unknown: false,
  tier: "T0",
  clip_url: null,
  group_id: null,
};

const STORY_Q = {
  ...STORY_Q0,
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı? Baskı mı, yanma mı, batma mı?",
  options: [
    { code: "pressing", text_tr: "Baskı" },
    { code: "burning", text_tr: "Yanma" },
    { code: "stabbing", text_tr: "Batma" },
  ],
};

async function open(question: Record<string, unknown> = STORY_Q, voice: Record<string, unknown> = { confirm_heard: true }, state = "question_1") {
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const fixture = (await import(`../fixtures/states/${state}.json`)).default as Record<string, unknown>;
  const base = { ...fixture, can_finish_early: true, consents: ["health_data_processing", "voice_recording"], mode: "voice", ...(question === null ? {} : { question }) };
  const stage = { ...STAGE, voice };
  const posts: { url: string; body: Record<string, unknown> }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (method === "POST" && !url.endsWith("/tts")) posts.push({ url, body });
    if (url.includes("/booth/presentation")) return json(stage);
    if (url.endsWith("/tts")) {
      if (body?.text_tr) SPOKEN.push(String(body.text_tr));
      return json({ clip_url: "/api/v1/clips/line.wav", speaker: "viva" });
    }
    if (url.includes("/booth/phrases")) return PHRASES ? json({ lang: "tr", phrases: PHRASES }) : json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (url.includes("/interpret")) return json({ item_id: "pain_story", language: "tr", candidates: [], needs_confirmation: false, intent: null, source: "none", display: body?.text ?? "" });
    if (/\/finish-early$/.test(url) && FINISH_FAILS) return json({ error: { code: "upstream_unavailable", message_tr: "Şu an yanıt alınamıyor.", retryable: true } }, 503);
    if (/\/finish-early$/.test(url) && AFTER_FINISH) return json(AFTER_FINISH(base));
    return json(base);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(stage), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  await act(() => vi.advanceTimersByTimeAsync(6000));
  const answers = () => posts.filter((p) => /\/answers$/.test(p.url)).map((p) => p.body);
  const sent = () => posts.filter((p) => /\/(answers|narrative|interpret)/.test(p.url)).map((p) => JSON.stringify(p.body)).join("\n");
  const finished = () => posts.filter((p) => /\/finish-early$/.test(p.url)).length;
  return { sent, answers, finished };
}
/** The patient speaks: the voice first (the session becomes a voice session, the turn settles), then the words. */
async function speak(text: string) {
  act(() => mic.voice(true));
  await act(() => vi.advanceTimersByTimeAsync(2500));
  act(() => mic.say(text));
  await act(() => vi.advanceTimersByTimeAsync(300));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    queueMicrotask(() => this.dispatchEvent(new Event("playing")));
    if (HOLD) playing.add(this);
    else window.setTimeout(() => this.dispatchEvent(new Event("ended")), 300);
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});
afterEach(() => {
  PHRASES = null;
  AFTER_FINISH = null;
  FINISH_FAILS = false;
  SPOKEN = [];
  HOLD = false;
  playing.clear();
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.sessionStorage.clear();
});

const c = tr.common;
const dialog = () => screen.queryByRole("dialog", { name: c.tiredConfirmTitle });
async function openTired() {
  // The owner's path: «yoruldum» said while a question is asked opens the offer (useConversation "stop"). With
  // "what we heard" on (confirm_heard) the words would stand in the field first; the offer's own handling is the
  // same either way, so the test opens it with the setting off.
  await sayThenPause("yoruldum");
  await waitFor(() => expect(dialog()).not.toBeNull(), { timeout: 9000 });
  // only its two answers: no field, no keyboard under it, nothing held
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByTestId("held-words")).toBeNull();
}
/** The words, then the pause after them. */
async function sayThenPause(text: string) {
  await speak(text);
  act(() => mic.voice(false));
  await act(() => vi.advanceTimersByTimeAsync(4000));
}

describe("the tired offer takes only its own choice by voice", () => {
  it("anything else ('Efendim?') is never sent nor held: no field, no keyboard, the choice stays", async () => {
    const { sent, finished } = await open(STORY_Q, { confirm_heard: false });
    await openTired();
    await sayThenPause("Efendim?");
    expect(sent()).not.toContain("Efendim");
    expect(screen.queryByTestId("held-words")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(dialog()).not.toBeNull();
    expect(finished()).toBe(0);
  }, 40_000);

  it("«devam» (or a no) closes it and nothing ends", async () => {
    const { sent, finished } = await open(STORY_Q, { confirm_heard: false });
    await openTired();
    await sayThenPause("devam");
    await waitFor(() => expect(dialog()).toBeNull());
    expect(finished()).toBe(0);
    expect(sent()).not.toContain("devam");
  }, 40_000);

  it.each(["evet", "evet bitirelim"])("'%s' finishes: one /finish-early, never an answer", async (word) => {
    const { sent, finished } = await open(STORY_Q, { confirm_heard: false });
    await openTired();
    await sayThenPause(word);
    await waitFor(() => expect(finished()).toBe(1));
    expect(sent()).not.toContain(`"${word}"`);
  }, 40_000);

  const OK = "Tabii, hemen bitiriyoruz. Sadece birkaç önemli soru kaldı.";
  const SAFETY_Q = { ...STORY_Q0, item_id: "chest_pain", kind: "yes_no", text_tr: "Göğsünüzde baskı ya da ağrı var mı?" };

  it("'evet' with important questions due (owner, bundles 2, 4): Viva says fatigue_ok first; the next question waits until it has ended", async () => {
    PHRASES = { fatigue_ok: OK };
    AFTER_FINISH = (base) => ({ ...base, question: SAFETY_Q });
    const { finished } = await open(STORY_Q, { confirm_heard: false });
    await openTired();
    HOLD = true;
    playing.clear();
    await sayThenPause("evet");
    await waitFor(() => expect(finished()).toBe(1), { timeout: 9000 });
    await waitFor(() => expect(SPOKEN).toContain(OK), { timeout: 9000 });
    await waitFor(() => expect(playing.size).toBeGreaterThan(0), { timeout: 9000 });
    // the line is still sounding: the safety question is not asked over it
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(SPOKEN).not.toContain(SAFETY_Q.text_tr);
    expect(screen.queryByText(SAFETY_Q.text_tr)).toBeNull();
    // the line ends: the question comes
    HOLD = false;
    await act(async () => {
      for (const a of playing) a.dispatchEvent(new Event("ended"));
      playing.clear();
    });
    await waitFor(() => expect(SPOKEN).toContain(SAFETY_Q.text_tr), { timeout: 9000 });
    expect(SPOKEN.indexOf(OK)).toBeLessThan(SPOKEN.indexOf(SAFETY_Q.text_tr));
    expect(finished()).toBe(1);
  }, 60_000);

  it("'evet' with no important question due (owner, bundle 4): fatigue_ok is not said; the visit just ends", async () => {
    PHRASES = { fatigue_ok: OK };
    const summary = (await import("../fixtures/states/summary.json")).default as Record<string, unknown>;
    AFTER_FINISH = (base) => ({ ...base, ...summary, question: null });
    const { finished } = await open(STORY_Q, { confirm_heard: false });
    await openTired();
    await sayThenPause("evet");
    await waitFor(() => expect(finished()).toBe(1), { timeout: 9000 });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(SPOKEN).not.toContain(OK);
    expect(screen.queryByText(OK)).toBeNull();
  }, 60_000);

  it("with «what we heard» on (the pod's setting, owner): a spoken «yoruldum» is never held in the field; it opens the offer", async () => {
    const { sent, finished } = await open(STORY_Q, { confirm_heard: true });
    await sayThenPause("yoruldum");
    await waitFor(() => expect(dialog()).not.toBeNull(), { timeout: 9000 });
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByTestId("held-words")).toBeNull();
    expect(sent()).not.toContain("yoruldum");
    expect(finished()).toBe(0);
  }, 40_000);

  it("a failed request's notice stands under her words (owner bug, bundle 4), never as a toast over the keys", async () => {
    FINISH_FAILS = true;
    await open(STORY_Q, { confirm_heard: false });
    await openTired();
    await sayThenPause("evet");
    const notice = await waitFor(() => {
      const n = document.querySelector(".sg-notice");
      expect(n).not.toBeNull();
      return n as HTMLElement;
    }, { timeout: 9000 });
    expect(notice.closest(".sg-say")).not.toBeNull();
    expect(notice.querySelector("[role='alert']")).not.toBeNull();
    expect(document.querySelector(".pw-toast")).toBeNull();
    expect(notice.closest(".sg-dock")).toBeNull();
  }, 40_000);
});
