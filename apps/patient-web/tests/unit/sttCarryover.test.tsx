import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import { resetVoiceUnlockForTests } from "@/lib/voiceUnlock";
import ctx from "../fixtures/context_session.json";

/**
 * #472 (owner report, kit 3f): words the microphone heard carry over to the keyboard, editable in place, and
 * typed words stay when the patient goes back to the microphone (the new speech follows them). A tap on the words
 * being heard opens them for editing. The stage as the pod runs it; the microphone is driven by the test.
 */
const mic = { say: (_t: string) => undefined as void, voice: (_s: boolean) => undefined as void };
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
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true }, hearing: { prompts: false } };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const STORY_Q = {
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

const PICK_Q = {
  ...STORY_Q,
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
  const base = { ...fixture, consents: ["health_data_processing", "voice_recording"], mode: "voice", ...(question === null ? {} : { question }) };
  const stage = { ...STAGE, voice };
  const posts: { url: string; body: Record<string, unknown> }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (method === "POST" && !url.endsWith("/tts")) posts.push({ url, body });
    if (url.includes("/booth/presentation")) return json(stage);
    if (url.endsWith("/tts")) return json({ clip_url: "/api/v1/clips/line.wav", speaker: "viva" });
    if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (url.includes("/interpret")) return json({ item_id: "pain_story", language: "tr", candidates: [], needs_confirmation: false, intent: null, source: "none", display: body?.text ?? "" });
    return json(base);
  });
  render(<SessionRunner booth={podContext(Presentation.parse(stage), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  await act(() => vi.advanceTimersByTimeAsync(6000));
  const answers = () => posts.filter((p) => /\/answers$/.test(p.url)).map((p) => p.body);
  const sent = () => posts.filter((p) => /\/(answers|narrative|interpret)/.test(p.url)).map((p) => JSON.stringify(p.body)).join("\n");
  return { sent, answers };
}
/** The patient speaks: the voice first (the session becomes a voice session, the turn settles), then the words. */
async function speak(text: string) {
  act(() => mic.voice(true));
  await act(() => vi.advanceTimersByTimeAsync(2500));
  act(() => mic.say(text));
  await act(() => vi.advanceTimersByTimeAsync(300));
}
const field = () => screen.findByRole("textbox", {}, { timeout: 5000 }) as Promise<HTMLTextAreaElement | HTMLInputElement>;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "performance", "Date", "requestAnimationFrame", "cancelAnimationFrame"] });
  resetVoiceUnlockForTests();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    queueMicrotask(() => this.dispatchEvent(new Event("playing")));
    window.setTimeout(() => this.dispatchEvent(new Event("ended")), 300);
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

describe("#472: what the microphone heard carries over", () => {
  it("speak, switch to the keyboard mid-answer: the words are in the field, editable, sent as edited", async () => {
    const { sent } = await open();
    await speak("iki gündür göğsümde baskı");
    fireEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    const f = await field();
    await waitFor(() => expect(f.value).toBe("iki gündür göğsümde baskı"));
    // Nothing was sent: the words wait in the field.
    expect(sent()).not.toContain("göğsümde");
    fireEvent.change(f, { target: { value: "iki gündür göğsümde baskı var, sol kolum uyuşuyor" } });
    // Edited, the words are no longer "what we heard": the field's own send key sends them.
    fireEvent.click(await screen.findByRole("button", { name: /gönder/i }));
    await waitFor(() => expect(sent()).toContain("sol kolum uyuşuyor"));
  }, 40_000);

  it("the pod's speech service: the keyboard opened mid-speech, the words that come after go into the field", async () => {
    await open();
    act(() => mic.voice(true));
    await act(() => vi.advanceTimersByTimeAsync(2500));
    // No words yet (they come once the patient stops): the keyboard now.
    fireEvent.click(await screen.findByRole("button", { name: tr.stage.typeAnswer }, { timeout: 9000 }));
    const f = await field();
    expect(f.value).toBe("");
    // The socket drains: its final arrives a moment later.
    await act(() => vi.advanceTimersByTimeAsync(800));
    act(() => mic.say("sırtıma vuruyor"));
    await waitFor(() => expect(f.value).toBe("sırtıma vuruyor"));
    // The patient edits it: a late final no longer touches the field.
    fireEvent.change(f, { target: { value: "sırtıma ve koluma vuruyor" } });
    act(() => mic.say("sırtıma vuruyor biraz"));
    await act(() => vi.advanceTimersByTimeAsync(300));
    expect(f.value).toBe("sırtıma ve koluma vuruyor");
  }, 40_000);

  it("a tap on the words being heard opens them in the field", async () => {
    await open();
    await speak("dün akşam başladı");
    // The tile is editable once the dock listens (and has the words): on a slow runner a render later.
    const tile = await waitFor(() => {
      const found = document.querySelector(".sg-heard [data-edit]") as HTMLElement | null;
      expect(found).not.toBeNull();
      return found!;
    });
    fireEvent.click(tile);
    expect((await field()).value).toBe("dün akşam başladı");
  }, 40_000);

  it("typed words stay when the patient goes back to the microphone; the new speech follows them", async () => {
    await open();
    fireEvent.click(await screen.findByRole("button", { name: tr.stage.typeAnswer }, { timeout: 9000 }));
    const f = await field();
    fireEvent.change(f, { target: { value: "dün başladı" } });
    fireEvent.click(screen.getByRole("button", { name: tr.stage.speakAnswer }));
    await act(() => vi.advanceTimersByTimeAsync(500));
    await speak("göğsüm sıkışıyor");
    act(() => mic.voice(false));
    // The pause after the last words: what was heard follows the typed words (what we heard, RB-67). Owner request
    // 2026-12-24: they are shown with «Düzenle», no keyboard; its tap opens the field with all of them.
    await act(() => vi.advanceTimersByTimeAsync(4000));
    await waitFor(() => expect(screen.getByTestId("held-words").textContent).toBe("dün başladı göğsüm sıkışıyor"), { timeout: 5000 });
    fireEvent.click(screen.getByRole("button", { name: tr.stage.heardEdit }));
    await waitFor(async () => expect((await field()).value).toBe("dün başladı göğsüm sıkışıyor"), { timeout: 5000 });
  }, 40_000);
});

describe("#472 never swallows a spoken pick (decision 208)", () => {
  it.each([1, 2, 3, 4, 5, 6])("an option said aloud is shown pressed, then sent (run %i)", async () => {
    const { answers } = await open(PICK_Q, { confirm_heard: false });
    await speak("yanma");
    act(() => mic.voice(false));
    // The pause after the words, then the pick's moment shown pressed (voice.heard_pick_ms, 1500).
    await act(() => vi.advanceTimersByTimeAsync(1500));
    await waitFor(() => expect(document.querySelector(".sg-opt[aria-pressed='true']")?.textContent).toContain("Yanma"), { timeout: 4000 });
    await act(() => vi.advanceTimersByTimeAsync(2500));
    await waitFor(() => expect(answers()).toContainEqual(expect.objectContaining({ item_id: "pain_kind", value: "burning" })), { timeout: 4000 });
    expect(screen.queryByRole("textbox")).toBeNull();
  }, 40_000);

  it("a touch on the words heard on a yes/no screen never opens the keyboard: the spoken yes still goes", async () => {
    const { answers } = await open(null as unknown as Record<string, unknown>, { confirm_heard: false });
    await speak("evet");
    const words = document.querySelector(".sg-heard p") as HTMLElement | null;
    expect(words?.hasAttribute("data-edit")).toBe(false);
    if (words) fireEvent.click(words);
    expect(screen.queryByRole("textbox")).toBeNull();
    act(() => mic.voice(false));
    await act(() => vi.advanceTimersByTimeAsync(4500));
    await waitFor(() => expect(answers().length).toBe(1), { timeout: 4000 });
    expect(answers()[0]).toMatchObject({ value: "yes" });
  }, 40_000);
});
