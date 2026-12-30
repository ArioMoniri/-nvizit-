import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * #429: on the stage, voice and the keyboard never clash. One input at a time: opening the keyboard pauses
 * the microphone and drops what was being heard; a spoken answer to a choice question keeps its options on
 * screen and shows the one it picked before it is sent; a reading that arrives late is never sent.
 */

// The microphone, driven by the test: `say` is what the speech-to-text has heard so far (whatever the
// status: a socket still draining after `stop` delivers its final too). `reset` drops it, as the real one.
const mic: { say: (text: string) => void; status: () => string; stops: number } = { say: () => undefined, status: () => "idle", stops: 0 };
vi.mock("@/hooks/useStt", async (importOriginal) => {
  const React = await import("react");
  const real = await importOriginal<typeof import("@/hooks/useStt")>();
  return {
    ...real,
    useStt: () => {
      const [status, setStatus] = React.useState<"idle" | "listening">("idle");
      const [text, setText] = React.useState("");
      const latest = React.useRef("");
      latest.current = text;
      mic.say = setText;
      mic.status = () => status;
      return {
        status,
        text,
        finalText: text,
        partial: "",
        level: 0,
        // The train's useStt also reports its voice detector and hearing (#353), as the rb67 mock does.
        voice: { speech: false, db: -100, noiseDb: -65, heard: null, heardAt: 0, nods: 0 },
        hearing: null,
        start: async () => setStatus("listening"),
        stop: () => {
          mic.stops += 1;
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
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false }, voice: { confirm_heard: true } };
const OFF = { ...STAGE, voice: { confirm_heard: false } };
type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

const SINGLE = {
  item_id: "pain_kind",
  kind: "single_choice",
  text_tr: "Ağrı nasıl bir ağrı?",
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

function mockApi(state: () => Record<string, unknown>, presentation: unknown, answered: () => void) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    if (url.includes("/booth/presentation")) return json(presentation);
    if (method === "POST" && /\/answers$/.test(url)) answered();
    if (url.includes("/interpret")) return json({ item_id: "x", language: "tr", candidates: [], needs_confirmation: true, intent: null, source: "none", display: body?.text ?? "" });
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state());
  });
  return calls;
}

const answers = (calls: Call[]) => calls.filter((c) => c.method === "POST" && c.url.includes("/answers")).map((c) => c.body as { item_id: string; value: unknown; mode: string; text?: string });
const sleep = (ms: number) => act(() => new Promise<void>((r) => setTimeout(r, ms)));

async function open(question?: Record<string, unknown> | null, presentation: unknown = STAGE) {
  window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
  const base = { ...(await stateFixture("question_1")), consents: ["health_data_processing", "voice_recording"], mode: "voice" };
  // An answer moves the session on to the next question (another item), as the api does.
  const after = { ...(await stateFixture("question_2")), consents: base.consents, mode: "voice" };
  let current: Record<string, unknown> = question ? { ...base, question } : base;
  const calls = mockApi(() => current, presentation, () => (current = after));
  render(<SessionRunner booth={podContext(Presentation.parse(presentation), SID)} sessionId={SID} />);
  await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
  // The answer control comes once the question has been said (no voice in the test: its reading time).
  await waitFor(() => expect(document.querySelector(".sg-dock[data-d='yn'], .sg-dock[data-d='opts'], .sg-dock[data-d='card'], .sg-dock[data-d='listen']")).not.toBeNull(), { timeout: 15000 });
  await waitFor(() => expect(mic.status()).toBe("listening"), { timeout: 5000 });
  return { calls };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("voice and the keyboard (#429)", () => {
  it("typing while listening: the words being heard carry into the field (#472), editable there; only the field is sent", async () => {
    const { calls } = await open();
    mic.say("evet galiba");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    const field = await screen.findByRole("textbox", { name: tr.stage.field });
    // The microphone pauses while the field is open; what it heard is in the field, nothing is sent.
    await waitFor(() => expect(mic.status()).toBe("idle"));
    expect(field).toHaveValue("evet galiba");
    await userEvent.clear(field);
    await userEvent.type(field, "hayır");
    await sleep(2600);
    expect(field).toHaveValue("hayır");
    expect(answers(calls)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: /gönder/i }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ value: "no" });
    await sleep(2600);
    expect(answers(calls).length).toBe(1);
  }, 40_000);

  it("speaking while the keyboard is open: a final that drains in later never lands in the field or the next question", async () => {
    const { calls } = await open();
    await userEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    const field = await screen.findByRole("textbox", { name: tr.stage.field });
    await waitFor(() => expect(mic.status()).toBe("idle"));
    // The patient talks to the screen while typing: the microphone is closed; a late final still arrives.
    mic.say("evet");
    await userEvent.type(field, "hayır");
    await sleep(2600);
    expect(field).toHaveValue("hayır");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.send }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    // Back to the microphone: the late words are not heard as a new answer.
    await sleep(3000);
    expect(answers(calls).map((a) => a.value)).toEqual(["no"]);
  }, 40_000);

  it("'what we heard' off: a spoken yes keeps the keys on screen, shows Evet pressed, then sends it", async () => {
    const { calls } = await open(null, OFF);
    mic.say("evet");
    // No field opens over the answer keys; the key it read is shown pressed before anything is sent.
    await waitFor(() => expect(document.querySelector(".sg-yes[aria-pressed='true']")).not.toBeNull(), { timeout: 5000 });
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    expect(document.querySelector(".sg-dock[data-d='yn']")).not.toBeNull();
    expect(answers(calls)).toEqual([]);
    await waitFor(() => expect(answers(calls).length).toBe(1), { timeout: 5000 });
    expect(answers(calls)[0]).toMatchObject({ value: "yes", mode: "voice", text: "evet" });
  }, 40_000);

  it("'what we heard' on (RB-67): the keys stay, Hayır pressed, the words in the field under them; nothing goes until sent", async () => {
    const { calls } = await open();
    mic.say("hayır");
    const field = await screen.findByRole("textbox", { name: tr.stage.field }, { timeout: 8000 });
    expect(field).toHaveValue("hayır");
    // The options are still there, the one heard pressed: the field never covers them, and no keyboard sheet.
    expect(document.querySelector(".sg-dock[data-d='yn']")).not.toBeNull();
    expect(document.querySelector(".sg-no[aria-pressed='true']")).not.toBeNull();
    expect(document.querySelector(".stg[data-kb]")).toBeNull();
    expect(screen.getByText(tr.stage.heardCheck, { selector: ".sg-heardnote" })).toBeInTheDocument();
    await sleep(2500);
    expect(answers(calls)).toEqual([]);
    // Corrected in the field: the pressed key no longer claims the words; exactly the field is sent.
    await userEvent.clear(field);
    await userEvent.type(field, "evet");
    expect(document.querySelector(".sg-dock [aria-pressed='true']")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: tr.stage.heardSend }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ value: "yes", text: "evet" });
  }, 40_000);

  it("'what we heard' on: a tap on the option it shows pressed sends it, and the field goes with it", async () => {
    const { calls } = await open(SINGLE);
    mic.say("yanma");
    await screen.findByRole("textbox", { name: tr.stage.field }, { timeout: 8000 });
    const yanma = screen.getByRole("button", { name: /Yanma/ });
    expect(yanma).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Baskı/ })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(yanma);
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ item_id: "pain_kind", value: "burning" });
    await waitFor(() => expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull());
  }, 40_000);

  it("'what we heard' off: a spoken option is highlighted on the visible tiles, then sent", async () => {
    const { calls } = await open(SINGLE, OFF);
    mic.say("yanma");
    await waitFor(() => expect(screen.getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    expect(screen.getByRole("button", { name: /Baskı/ })).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    expect(answers(calls)).toEqual([]);
    await waitFor(() => expect(answers(calls).length).toBe(1), { timeout: 5000 });
    expect(answers(calls)[0]).toMatchObject({ item_id: "pain_kind", value: "burning", mode: "voice" });
  }, 40_000);

  it("the highlight lasts voice.heard_pick_ms (decision 208): 1.5 s by default, the panel's value when set", async () => {
    const { calls } = await open(SINGLE, OFF);
    mic.say("yanma");
    await waitFor(() => expect(screen.getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    const shown = performance.now();
    await sleep(900);
    // Still shown, nothing sent before the default 1.5 s.
    expect(answers(calls)).toEqual([]);
    await waitFor(() => expect(answers(calls).length).toBe(1), { timeout: 5000 });
    expect(performance.now() - shown).toBeGreaterThanOrEqual(1000);
    cleanup();
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    const slow = await open(SINGLE, { ...OFF, voice: { confirm_heard: false, heard_pick_ms: 4000 } });
    mic.say("yanma");
    await waitFor(() => expect(screen.getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    await sleep(2500);
    expect(answers(slow.calls)).toEqual([]);
    await waitFor(() => expect(answers(slow.calls).length).toBe(1), { timeout: 6000 });
  }, 60_000);

  it("a tap during the highlight wins; the heard option never reaches the next question", async () => {
    const { calls } = await open(SINGLE, OFF);
    mic.say("yanma");
    await waitFor(() => expect(screen.getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    await userEvent.click(screen.getByRole("button", { name: /Batma/ }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    // The session moved on to the next question; past the highlight's time nothing more is sent.
    await sleep(2500);
    expect(answers(calls).map((a) => [a.item_id, a.value])).toEqual([["pain_kind", "stabbing"]]);
  }, 40_000);

  it("opening the keyboard during the highlight drops the heard option", async () => {
    const { calls } = await open(SINGLE, OFF);
    mic.say("yanma");
    await waitFor(() => expect(screen.getByRole("button", { name: /Yanma/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    await userEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    await screen.findByRole("textbox", { name: tr.stage.field });
    await sleep(2500);
    expect(answers(calls)).toEqual([]);
  }, 40_000);

  it("a multi-choice option heard is ticked on the visible tiles and waits for İleri", async () => {
    const q3 = (await stateFixture("question_3")).question as Record<string, unknown>;
    const { calls } = await open(q3);
    mic.say("terleme");
    await waitFor(() => expect(screen.getByRole("button", { name: /Terleme/ })).toHaveAttribute("aria-pressed", "true"), { timeout: 5000 });
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    await sleep(2500);
    expect(answers(calls)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: tr.stage.next }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat"] });
  }, 40_000);

  it("decision 127 on a card too: a spoken number on the 0–10 scale waits in the field under the scale", async () => {
    const scale = { ...SINGLE, item_id: "pain_score", kind: "scale", text_tr: "Ağrınız 0 ile 10 arasında kaç?", options: [], min: 0, max: 10 };
    const { calls } = await open(scale);
    mic.say("yedi");
    const field = await screen.findByRole("textbox", { name: tr.stage.field }, { timeout: 8000 });
    expect(field).toHaveValue("yedi");
    // The scale is still there, the field under it; no keyboard sheet; nothing sent.
    expect(document.querySelector(".sg-dock[data-d='card']")).not.toBeNull();
    expect(document.querySelector(".stg[data-kb]")).toBeNull();
    await sleep(2500);
    expect(answers(calls)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: tr.stage.heardSend }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ item_id: "pain_score", value: 7 });
  }, 40_000);

  it("a tap ends the listening segment: the socket is stopped, so a final still on its way is dropped with it", async () => {
    const { calls } = await open();
    const before = mic.stops;
    // The tap guard (settleGuard.ts, C-MED): a tile that has just appeared takes no tap for 500 ms. A tap at once
    // is dropped: nothing posts and the listening segment goes on.
    await userEvent.click(screen.getByRole("button", { name: tr.chat.no }));
    await sleep(150);
    expect(answers(calls)).toEqual([]);
    expect(mic.stops).toBe(before);
    // About 600 ms after the tiles came: the tap posts and ends the listening segment (the drop is the 500 ms rule,
    // nothing longer).
    await sleep(450);
    await userEvent.click(screen.getByRole("button", { name: tr.chat.no }));
    await waitFor(() => expect(answers(calls).length).toBe(1));
    expect(answers(calls)[0]).toMatchObject({ value: "no" });
    expect(mic.stops).toBeGreaterThan(before);
    // The microphone listens again on a new segment.
    await waitFor(() => expect(mic.status()).toBe("listening"));
  }, 40_000);

  it("the tap guard never holds the voice: an answer said in the first 500 ms after the keys appear posts", async () => {
    const { calls } = await open(null, OFF);
    mic.say("evet");
    await waitFor(() => expect(answers(calls).length).toBe(1), { timeout: 5000 });
    expect(answers(calls)[0]).toMatchObject({ value: "yes", mode: "voice", text: "evet" });
  }, 40_000);

  it("the end of speech and the keyboard at once: the words dropped by the keyboard never reappear in its field", async () => {
    const free = { ...SINGLE, item_id: "onset_story", kind: "free_text", text_tr: "Ne zaman başladı?", options: [] };
    await open(free);
    mic.say("üç gün önce");
    await waitFor(() => expect(screen.getByRole("button", { name: tr.stage.finished })).toBeEnabled());
    // "Bitirdim" commits the words; in the same moment the patient taps "Yazarak yanıtla".
    act(() => {
      fireEvent.click(screen.getByRole("button", { name: tr.stage.finished }));
    });
    act(() => {
      fireEvent.click(screen.getByRole("button", { name: tr.stage.typeAnswer }));
    });
    const field = await screen.findByRole("textbox", { name: tr.stage.field });
    await sleep(600);
    expect(field).toHaveValue("");
  }, 40_000);
});
