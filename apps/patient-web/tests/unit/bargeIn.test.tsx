import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import { resetVoiceUnlockForTests } from "@/lib/voiceUnlock";
import { BARGE_LEVEL, BARGE_SPEECH_LEVEL, RESUME_MAX_MS, RESUME_MS, initialTurn, overHer, phaseOf, turnReducer, type TurnSettings, type TurnState } from "@/stage/turn";
import { SHIFT_WINDOW_MS } from "@/stage/settleGuard";
import ctx from "../fixtures/context_session.json";

/**
 * #443 (owner decision 210): Viva's voice stops at once when the patient starts speaking, taps an option,
 * types or skips; her options are on screen with the question, not after her voice. The stage as the pod runs
 * it (SessionRunner, pod context), her voice a fake audio element that plays until it is paused, the
 * microphone driven by the test. Fake timers: every stop is measured on the test's clock (300 ms is the bar).
 */

const mic = {
  say: (_text: string) => undefined as void,
  voice: (_speech: boolean, _level: number, _sustained?: boolean) => undefined as void,
  status: () => "idle",
};
vi.mock("@/hooks/useStt", async (importOriginal) => {
  const React = await import("react");
  const real = await importOriginal<typeof import("@/hooks/useStt")>();
  return {
    ...real,
    useStt: () => {
      const [status, setStatus] = React.useState<"idle" | "listening">("idle");
      const [text, setText] = React.useState("");
      const [v, setV] = React.useState({ speech: false, level: 0, sustained: false });
      const latest = React.useRef("");
      latest.current = text;
      mic.say = setText;
      mic.voice = (speech, level, sustained = speech) => setV({ speech, level, sustained });
      mic.status = () => status;
      return {
        status,
        text,
        finalText: text,
        partial: "",
        level: status === "listening" ? v.level : 0,
        voice: { speech: status === "listening" && v.speech, db: -30, noiseDb: -65, heard: null, heardAt: 0, nods: 0, sustained: status === "listening" && v.sustained },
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

/** Her voice: one element that sounds from play() until pause(), as a long line does. */
/** `stops`: every pause, on the test clock (a later line may start again before the check: the answer was sent). */
const voice = { sounding: false, pausedAt: null as number | null, plays: 0, dockAtPlay: [] as boolean[], stops: [] as number[] };
const OPTIONS_DOCK = ".sg-dock:is([data-d='opts'], [data-d='yn']):not(.is-gone)";

const SID = (ctx as BoothContext).session_id ?? "";
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true } };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

const SINGLE = {
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı? Baskı mı, yanma mı, batma mı?",
  help_tr: null,
  options: [
    { code: "pressing", text_tr: "Baskı" },
    { code: "burning", text_tr: "Yanma" },
    { code: "stabbing", text_tr: "Batma" },
  ],
  unit: null,
  allow_skip: false,
  allow_unknown: true,
  tier: "T0",
  clip_url: null,
  group_id: null,
};
const MULTI = {
  ...SINGLE,
  item_id: "assoc_symptoms",
  kind: "multi_choice",
  text_tr: "Ağrıyla birlikte bunlardan hangileri oluyor?",
  options: [
    { code: "sweating", text_tr: "Terleme" },
    { code: "nausea", text_tr: "Bulantı" },
    { code: "palpitations", text_tr: "Çarpıntı" },
  ],
};
/** "Geç" sits in the quiet row of a question answered in the patient's own words (a choice question has none). */
const SKIPPABLE = { ...SINGLE, item_id: "pain_story_skip", kind: "free_text", text_tr: "Ağrınızı biraz anlatır mısınız?", options: [], allow_skip: true, allow_unknown: false };

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

async function open(question: Record<string, unknown>, presentation: unknown = STAGE) {
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const base = { ...(await stateFixture("question_1")), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
  const after = { ...(await stateFixture("question_2")), consents: base.consents, mode: "voice" };
  let current: Record<string, unknown> = { ...base, question };
  const posts: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (method === "POST") posts.push({ url, body });
    if (url.includes("/booth/presentation")) return json(presentation);
    if (url.endsWith("/tts")) return json({ clip_url: "/api/v1/clips/line.wav", speaker: "viva" });
    if (method === "POST" && /\/answers$/.test(url)) current = after;
    if (url.includes("/interpret")) return json({ item_id: "x", language: "tr", candidates: [], needs_confirmation: true, intent: null, source: "none", display: body?.text ?? "" });
    if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(current);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(presentation), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  await waitFor(() => expect(voice.sounding).toBe(true), { timeout: 15000 });
  await waitFor(() => expect(mic.status()).toBe("listening"), { timeout: 5000 });
  const answers = () => posts.filter((p) => /\/answers$/.test(p.url)).map((p) => p.body as { item_id: string; value: unknown; mode: string });
  return { answers };
}

/** The trigger at the test clock's now; her voice must be quiet within `ms` of it on the same clock. */
async function stopsWithin(ms: number, trigger: () => void | Promise<void>, sends = false) {
  expect(voice.sounding).toBe(true);
  const t0 = performance.now();
  await act(async () => {
    await trigger();
  });
  // Nothing more than the bar's own time passes on the clock before she must be quiet.
  const stopped = () => voice.stops.find((at) => at >= t0);
  if (stopped() === undefined) await act(() => vi.advanceTimersByTimeAsync(ms));
  // The line she was saying stopped within the bar. A trigger that sends the answer (a tap, «Geç») may bring the
  // next question, whose own line can already be playing by now on a slow machine (CI): that is not her voice
  // going on over the patient (`sends`: the Linux CI flake since 1c8309bc, the answer now sent sooner).
  const at = stopped();
  expect(at).toBeDefined();
  expect(at! - t0).toBeLessThanOrEqual(ms);
  // A trigger that sends nothing leaves her quiet: her line never comes back over the patient.
  if (!sends) expect(voice.sounding).toBe(false);
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  Object.assign(voice, { sounding: false, pausedAt: null, plays: 0, dockAtPlay: [], stops: [] });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    voice.plays += 1;
    voice.sounding = true;
    voice.pausedAt = null;
    voice.dockAtPlay.push(!!document.querySelector(OPTIONS_DOCK));
    queueMicrotask(() => this.dispatchEvent(new Event("playing")));
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(function (this: HTMLMediaElement) {
    if (!voice.sounding) return;
    voice.sounding = false;
    voice.pausedAt = performance.now();
    voice.stops.push(voice.pausedAt);
    this.dispatchEvent(new Event("pause"));
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.sessionStorage.clear();
});

describe("#443: her options come with the question", () => {
  it("the options are on screen when her voice starts, and stay while she speaks", async () => {
    await open(SINGLE);
    expect(voice.dockAtPlay[0]).toBe(true);
    expect(document.querySelector(OPTIONS_DOCK)).not.toBeNull();
    expect(screen.getByRole("button", { name: /Yanma/ })).toBeEnabled();
  }, 40_000);
});

describe("#443: her voice stops within 300 ms", () => {
  it("when the patient starts speaking at a normal level (the booth's voice activity), not at her echo's", async () => {
    await open(SINGLE);
    // Below the barge-in level: what is left of her own voice in the microphone never cuts her off.
    act(() => mic.voice(true, BARGE_SPEECH_LEVEL - 0.04));
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(voice.sounding).toBe(true);
    act(() => mic.voice(false, 0));
    // The patient speaks normally: well under the old level-only bar, and she stops.
    await stopsWithin(300, () => mic.voice(true, (BARGE_SPEECH_LEVEL + BARGE_LEVEL) / 2));
  }, 40_000);

  it("never at a beep or a click the detector takes for speech for a frame or two (not sustained)", async () => {
    await open(SINGLE);
    for (let i = 0; i < 4; i++) {
      act(() => mic.voice(true, 0.5, false));
      await act(() => vi.advanceTimersByTimeAsync(200));
      act(() => mic.voice(false, 0, false));
      await act(() => vi.advanceTimersByTimeAsync(300));
    }
    expect(voice.sounding).toBe(true);
  }, 40_000);

  it("when the patient taps an option (the answer is sent)", async () => {
    const { answers } = await open(SINGLE);
    // The tap settle guard voids a tap on tiles that have just appeared, and such a press does not cut her line.
    await act(() => vi.advanceTimersByTimeAsync(SHIFT_WINDOW_MS + 100));
    await stopsWithin(300, () => {
      const yanma = screen.getByRole("button", { name: /Yanma/ });
      fireEvent.pointerDown(yanma);
      fireEvent.click(yanma);
    }, true);
    await waitFor(() => expect(answers()[0]).toMatchObject({ item_id: "pain_kind", value: "burning" }));
  }, 40_000);

  it("on the touch itself, before a tick of a multi-choice answer (nothing is sent yet)", async () => {
    const { answers } = await open(MULTI);
    await act(() => vi.advanceTimersByTimeAsync(SHIFT_WINDOW_MS + 100));
    await stopsWithin(300, () => {
      fireEvent.pointerDown(screen.getByRole("button", { name: /Terleme/ }));
    });
    fireEvent.click(screen.getByRole("button", { name: /Terleme/ }));
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(answers()).toEqual([]);
  }, 40_000);

  it("when the patient types: a key in the answer dock", async () => {
    await open(SINGLE);
    await stopsWithin(300, () => {
      fireEvent.keyDown(screen.getByRole("button", { name: /Baskı/ }), { key: "Enter" });
    });
  }, 40_000);

  it("when the patient opens the keyboard to type", async () => {
    await open(SINGLE);
    await stopsWithin(300, () => {
      fireEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    });
  }, 40_000);

  it("when the patient skips the question", async () => {
    const { answers } = await open(SKIPPABLE);
    await stopsWithin(300, () => {
      const skip = screen.getByRole("button", { name: tr.chat.skip });
      fireEvent.pointerDown(skip);
      fireEvent.click(skip);
    }, true);
    await waitFor(() => expect(answers()[0]).toMatchObject({ item_id: "pain_story_skip" }));
  }, 40_000);

  it("when the speech service hears words that are not her own", async () => {
    await open(SINGLE);
    // Her own words back from the speech service are not the patient: she goes on.
    // (The fixture's session resumes: her first line is "Kaldığımız yerden devam edelim.")
    act(() => mic.say("kaldığımız yerden devam"));
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(voice.sounding).toBe(true);
    await stopsWithin(300, () => mic.say("galiba yanıyor"));
  }, 40_000);

  it("with barge-in switched off in the admin panel, a touch or a voice does not cut her line", async () => {
    await open(SINGLE, { ...STAGE, voice: { confirm_heard: true, barge_in: false } });
    act(() => mic.voice(true, 0.5));
    fireEvent.pointerDown(screen.getByRole("button", { name: /Baskı/ }));
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(voice.sounding).toBe(true);
  }, 40_000);
});

describe("#443: the turn — the patient's detected speech over her voice", () => {
  const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
  const asking = (): TurnState =>
    [
      { type: "expect" as const, on: true },
      { type: "lines" as const, lines: [{ id: 1, text: "Ağrı nasıl bir ağrı?", question: true, source: "signed" as const }], settings },
      { type: "stepDone" as const, at: 0 },
    ].reduce(turnReducer, initialTurn);

  it("speech at the barge-in level cuts her line, and her speaking pose goes with it", () => {
    const st = asking();
    expect(phaseOf(st)).toBe("speaking");
    const cut = turnReducer(st, { type: "level", level: BARGE_SPEECH_LEVEL + 0.01, speech: true, at: 0, settings });
    expect(cut.interrupted).toBe(true);
    expect(cut.at).toBe(cut.steps.length);
    expect(phaseOf(cut)).toBe("hearing");
  });

  it("while she speaks, speech that is not sustained (a beep) never cuts her; sustained speech does and keeps the cut step", () => {
    const st = asking();
    const beep = turnReducer(st, { type: "level", level: 0.5, speech: true, sustained: false, at: 0, settings });
    expect(beep.interrupted).toBe(false);
    expect(phaseOf(beep)).toBe("speaking");
    const cut = turnReducer(st, { type: "level", level: 0.5, speech: true, sustained: true, at: 0, settings });
    expect(cut.interrupted).toBe(true);
    expect(cut.cutAt).toBe(st.at);
  });

  it("a voice that cut her and brought no words: after RESUME_MS her question is said again; words cancel it", () => {
    const st = asking();
    const cut = turnReducer(st, { type: "level", level: 0.5, speech: true, sustained: true, at: 1000, settings });
    const quiet = turnReducer(cut, { type: "level", level: 0, speech: false, sustained: false, at: 1300, settings });
    expect(turnReducer(quiet, { type: "tick", at: 1000 + RESUME_MS - 100 }).at).toBe(quiet.steps.length);
    const again = turnReducer(quiet, { type: "tick", at: 1000 + RESUME_MS + 10 });
    expect(again.at).toBe(st.at);
    expect(phaseOf(again)).toBe("speaking");
    expect(again.cutAt).toBeNull();
    // The patient's words came: the floor is theirs, nothing is said again.
    const words = turnReducer(quiet, { type: "heard", text: "galiba yanıyor", at: 2000, settings });
    expect(turnReducer(words, { type: "tick", at: 1000 + RESUME_MS + 10 }).at).toBe(words.steps.length);
    // A touch is the patient acting: nothing is said again either.
    const tapped = turnReducer(cut, { type: "tap", settings });
    expect(tapped.cutAt).toBeNull();
  });

  // C-VERIFY-3F (kit 3f.1): after a tapped «Bilmiyorum» a steady noise cut «Teşekkürler.» and the next
  // question was never said: the replay waited for a sound that never ends.
  const noise = (st: TurnState, at: number) => turnReducer(st, { type: "level", level: 0.5, speech: true, sustained: true, at, settings });
  const thanksThenAsk = (st: TurnState): TurnState =>
    turnReducer(st, {
      type: "lines",
      lines: [
        { id: 2, text: "Teşekkürler.", source: "signed" as const },
        { id: 3, text: "Ağrı ne zaman başladı?", question: true, source: "signed" as const },
      ],
      settings,
    });

  it("a steady noise that never ends: her question is said RESUME_MAX_MS after the cut, and the noise cannot cut it again", () => {
    let st = asking();
    st = turnReducer(st, { type: "sent" }); // a spoken answer: a sound may cut the reply
    st = turnReducer(st, { type: "settled" });
    st = thanksThenAsk(st);
    st = noise(st, 1000);
    expect(st.interrupted).toBe(true);
    for (let at = 1060; at < 1000 + RESUME_MAX_MS; at += 60) st = turnReducer(noise(st, at), { type: "tick", at });
    expect(st.at).toBe(st.steps.length);
    st = turnReducer(noise(st, 1000 + RESUME_MAX_MS), { type: "tick", at: 1000 + RESUME_MAX_MS + 10 });
    const q = st.steps.findIndex((x) => x.kind === "say" && x.line.question);
    expect(st.at).toBe(q);
    expect(phaseOf(st)).toBe("speaking");
    // The same noise goes on: the question is not cut again; words or a tap still stop it.
    for (let at = 5100; at < 9000; at += 60) st = noise(st, at);
    expect(st.at).toBe(q);
    expect(st.interrupted).toBe(false);
    expect(turnReducer(st, { type: "heard", text: "dün akşam", at: 9100, settings }).interrupted).toBe(true);
    expect(turnReducer(st, { type: "tap", settings }).interrupted).toBe(true);
  });

  it("after a tapped answer only words or a tap stop the lines that answer it (a beep or noise never does)", () => {
    let st = turnReducer(asking(), { type: "sent", tapped: true });
    st = thanksThenAsk(turnReducer(st, { type: "settled" }));
    expect(st.wordsOnly).toBe(true);
    for (let at = 0; at < 3000; at += 60) st = noise(st, at);
    expect(st.interrupted).toBe(false);
    const q = st.steps.findIndex((x) => x.kind === "say" && x.line.question);
    while (st.at < q) st = turnReducer(st, { type: "stepDone", at: st.at });
    expect(phaseOf(st)).toBe("speaking"); // the next question is said
    expect(turnReducer(st, { type: "heard", text: "iki gün önce", at: 3100, settings }).interrupted).toBe(true);
    // The next spoken answer gives the floor back to the voice.
    const spoken = thanksThenAsk(turnReducer(turnReducer(st, { type: "sent" }), { type: "settled" }));
    expect(spoken.wordsOnly).toBe(false);
    expect(noise(spoken, 0).interrupted).toBe(true);
  });

  it("speech under it, or a loud sound that is not speech, does not", () => {
    const st = asking();
    expect(turnReducer(st, { type: "level", level: BARGE_SPEECH_LEVEL - 0.01, speech: true, at: 0, settings }).interrupted).toBe(false);
    expect(turnReducer(st, { type: "level", level: 0.9, speech: false, at: 0, settings }).interrupted).toBe(false);
  });

  it("`voice.barge_level` from the admin panel moves the bar", () => {
    const st = asking();
    const high = { ...settings, bargeLevel: 0.4 };
    expect(turnReducer(st, { type: "level", level: 0.3, speech: true, at: 0, settings: high }).interrupted).toBe(false);
    expect(turnReducer(st, { type: "level", level: 0.45, speech: true, at: 0, settings: high }).interrupted).toBe(true);
    expect(overHer(0.2, true, { bargeLevel: 0.1 })).toBe(true);
    // Without the detector the level alone keeps its higher bar.
    expect(overHer(0.2, undefined, {})).toBe(false);
    expect(overHer(BARGE_LEVEL + 0.01, undefined, {})).toBe(true);
  });

  it("the setting's default and bounds", () => {
    expect(Presentation.parse({}).voice.barge_level).toBe(BARGE_SPEECH_LEVEL);
    expect(Presentation.parse({ voice: { barge_level: 0.2 } }).voice.barge_level).toBe(0.2);
    expect(Presentation.parse({ voice: { barge_level: 0.9 } }).voice.barge_level).toBe(BARGE_SPEECH_LEVEL);
  });
});
