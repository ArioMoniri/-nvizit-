import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { I18nProvider } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { DEFAULT_PRESENTATION, Presentation } from "@/lib/presentation";
import type { BoothContext } from "@/lib/schemas";
import StageDone from "@/stage/StageDone";
import { sentFromField } from "@/stage/heardDraft";
import ctx from "../fixtures/context_session.json";

/**
 * RB-67: the booth's timers and switches come from the admin panel's settings (`GET /booth/presentation`),
 * and "what we heard" (`voice.confirm_heard`): a spoken reply stands in the field for the patient to correct
 * or send, and the text sent (which the text-only model reads) is exactly the field's content.
 */

// The microphone, driven by the test: `say` is what the speech-to-text has heard so far.
const mic: { say: (text: string) => void } = { say: () => undefined };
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
      return {
        status,
        text,
        finalText: text,
        partial: "",
        level: 0,
        voice: { speech: false, db: -100, noiseDb: -65, heard: null, heardAt: 0, nods: 0 },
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
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false } };
type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown>, presentation: unknown) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    if (url.includes("/booth/presentation")) return json(presentation);
    if (url.includes("/interpret")) return json({ item_id: "x", language: "tr", candidates: [], needs_confirmation: true, intent: null, source: "none", display: body?.text ?? "" });
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("the booth's settings from the panel", () => {
  it("defaults are what the booth has always used; values outside the bounds fall back", () => {
    expect(DEFAULT_PRESENTATION.booth).toEqual({ idle_s: 120, idle_warn_s: 30, done_reset_s: 45 });
    expect(DEFAULT_PRESENTATION.voice.confirm_heard).toBe(true);
    expect(DEFAULT_PRESENTATION.readback).toEqual({ lean_confirm: false });
    expect(DEFAULT_PRESENTATION.options).toEqual({ icons: true });
    const p = Presentation.parse({ booth: { idle_s: 300, idle_warn_s: 5, done_reset_s: 20 }, readback: { lean_confirm: true }, options: { icons: false }, voice: { confirm_heard: false } });
    expect(p.booth).toEqual({ idle_s: 300, idle_warn_s: 30, done_reset_s: 20 });
    expect(p.voice.confirm_heard).toBe(false);
    // The pod's read-back takes its fewer taps from the panel.
    expect(podContext(p, SID).features).toEqual({ research_enabled: false, lean_confirm: true });
    expect(podContext(DEFAULT_PRESENTATION, SID).features.lean_confirm).toBe(false);
  });

  it("the done screen counts down from booth.done_reset_s", () => {
    mockApi({}, STAGE);
    const props = { sessionId: SID, booth: ctx as BoothContext, act: async () => true, refresh: async () => undefined, busy: false, mode: "typed" as const, voiceAllowed: false, phrases: null };
    render(
      <I18nProvider lang="tr">
        <StageDone {...props} consents={[]} state={{} as never} presentation={{ ...DEFAULT_PRESENTATION, booth: { ...DEFAULT_PRESENTATION.booth, done_reset_s: 12 } }} />
      </I18nProvider>,
    );
    expect(screen.getAllByText(tr.done.reset(12)).length).toBeGreaterThan(0);
  });

  it("options.icons off hides the tiles' icons; on by default", async () => {
    window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
    mockApi(await stateFixture("question_1"), { ...STAGE, options: { icons: false } });
    render(<SessionRunner booth={podContext(Presentation.parse(STAGE), SID)} sessionId={SID} />);
    await waitFor(() => expect(document.querySelector(".stg")).toHaveAttribute("data-icons", "off"), { timeout: 9000 });
    cleanup();
    mockApi(await stateFixture("question_1"), STAGE);
    render(<SessionRunner booth={podContext(Presentation.parse(STAGE), SID)} sessionId={SID} />);
    await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
    expect(document.querySelector(".stg")).not.toHaveAttribute("data-icons");
  });
});

describe("what we heard", () => {
  const draft = { text: "üç gündür", sttRunId: "run-1", audio: Promise.resolve(null), words: [{ w: "üç", start_ms: 0, end_ms: 200, p: 0.4 }] };

  it("sends exactly the field: unchanged as the spoken reply, corrected as the patient's own text", () => {
    expect(sentFromField(" üç gündür ", draft)).toMatchObject({ text: "üç gündür", via: "voice", sttRunId: "run-1", words: draft.words });
    const fixed = sentFromField("beş gündür", draft);
    expect(fixed).toMatchObject({ text: "beş gündür", via: "mixed", sttRunId: "run-1" });
    expect(fixed.words).toBeUndefined();
    expect(sentFromField("beş", null)).toEqual({ text: "beş", via: "typed", sttRunId: null, audio: [] });
  });

  async function speakAndPause(presentation: unknown) {
    window.sessionStorage.setItem(`onvizit.stage.intro.${SID}`, "1");
    const base = await stateFixture("question_1");
    // An answer in the patient's own words: «Düzenle» stands on the typed tray. Under option keys the heard words
    // stay in their field (RB-67 #429, voiceKeys), with no keyboard either.
    const question = { ...(base.question as Record<string, unknown>), kind: "free_text", options: [] };
    const state = { ...base, question, consents: ["health_data_processing", "voice_recording"], mode: "voice" };
    const calls = mockApi(state, presentation);
    render(<SessionRunner booth={podContext(Presentation.parse(STAGE), SID)} sessionId={SID} />);
    await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
    // The microphone opens with the stage; the patient speaks, then pauses (the reply goes once the question
    // has been read).
    await new Promise((r) => setTimeout(r, 300));
    mic.say("sanırım üç gündür");
    return calls;
  }

  it("with the setting on, the transcript waits in the field; the corrected text is what is sent", async () => {
    const calls = await speakAndPause({ ...STAGE, voice: { confirm_heard: true } });
    // Owner request 2026-12-24: the words are shown, not opened for editing: no field, no keyboard, the focus
    // on «Düzenle»; only its tap opens the field.
    const edit = await screen.findByRole("button", { name: tr.stage.heardEdit }, { timeout: 15000 });
    expect(screen.getByTestId("held-words")).toHaveTextContent("sanırım üç gündür");
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    expect(edit).toHaveFocus();
    expect(screen.getByText(tr.stage.heardCheck, { selector: ".sg-heardnote" })).toBeInTheDocument();
    await userEvent.click(edit);
    const field = await screen.findByRole("textbox", { name: tr.stage.field });
    expect(field).toHaveValue("sanırım üç gündür");
    await waitFor(() => expect(field).toHaveFocus());
    // While the field holds what was heard, the keys say what they do with it (signed, decision 127).
    expect(screen.getByRole("button", { name: tr.stage.heardAgain })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST" && c.url.includes("/answers"))).toEqual([]);
    await userEvent.clear(field);
    await userEvent.type(field, "sanırım beş gündür");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.heardSend }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/answers"))).toBe(true));
    const sent = calls.filter((c) => c.method === "POST" && c.url.includes("/answers")).map((c) => (c.body as { text?: string }).text);
    expect(sent).toContain("sanırım beş gündür");
    expect(sent).not.toContain("sanırım üç gündür");
  }, 30_000);

  it("what was heard is sent as it is with «Böyle gönderin», the keyboard never opened", async () => {
    const calls = await speakAndPause({ ...STAGE, voice: { confirm_heard: true } });
    await screen.findByRole("button", { name: tr.stage.heardEdit }, { timeout: 15000 });
    await userEvent.click(screen.getByRole("button", { name: tr.stage.heardSend }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/answers"))).toBe(true));
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    const sent = calls.filter((c) => c.method === "POST" && c.url.includes("/answers")).map((c) => (c.body as { text?: string }).text);
    expect(sent).toContain("sanırım üç gündür");
  }, 30_000);

  it("with the setting off, the spoken reply is sent after the pause, as before", async () => {
    const calls = await speakAndPause({ ...STAGE, voice: { confirm_heard: false } });
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/answers"))).toBe(true), { timeout: 15000 });
    expect(screen.queryByRole("textbox", { name: tr.stage.field })).toBeNull();
    const sent = calls.filter((c) => c.method === "POST" && c.url.includes("/answers")).map((c) => (c.body as { text?: string }).text);
    expect(sent).toContain("sanırım üç gündür");
  }, 30_000);
});
