import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { I18nProvider } from "@/i18n/context";
import { Composer } from "@/chat/Composer";
import { replyYesNo } from "@/chat/answer";
import { hasBut, slangYesNo } from "@/lib/voiceMatch";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import ctx from "../fixtures/context_session.json";

/** Owner feedback round: slang yes/no at the end check, the optional `ai` state and its hold, barge-in. */

const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
const sid = booth.session_id ?? "";

describe("everyday yes/no for a pending check (read locally)", () => {
  it.each([
    ["he", "yes"],
    ["hee", "yes"],
    ["Heeee!", "yes"],
    ["hıhı", "yes"],
    ["hı hı", "yes"],
    ["Aynen.", "yes"],
    ["aynen aynen", "yes"],
    ["tabi", "yes"],
    ["tabii ki", "yes"],
    ["olur", "yes"],
    ["evet doğru", "yes"],
    ["yok", "no"],
    ["yoo", "no"],
    ["yooo", "no"],
    ["hayır", "no"],
    ["hayir", "no"],
    ["değil", "no"],
    ["yok yok", "no"],
  ] as const)("%s → %s", (said, want) => {
    expect(slangYesNo(said)).toBe(want);
    expect(replyYesNo(said, tr, "tr")).toBe(want);
  });

  it.each(["he ama", "aynen ancak bir şey var", "he şey yani biraz", "evet hayır", "hemen", "heyecan", "tabiat", ""])("not a plain yes/no: %j", (said) => {
    expect(slangYesNo(said)).toBeNull();
  });

  it("a 'but' always leaves a check open (even with a dictionary word)", () => {
    expect(hasBut("Evet ama bir şey var")).toBe(true);
    expect(replyYesNo("Evet ama bir şey var", tr, "tr")).toBeNull();
    expect(replyYesNo("evet var", tr, "tr")).toBe("yes");
  });

  it("other languages keep their words", () => {
    expect(replyYesNo("yes", en, "en")).toBe("yes");
    expect(replyYesNo("Нет", ru, "ru")).toBe("no");
    expect(replyYesNo("نعم", ar, "ar")).toBe("yes");
  });
});

describe("`ai` on the session state is optional", () => {
  const base = { session_id: "s", screen: "narrative", progress: { answered: 0, estimated_total: 0, fraction: 0 }, mode: "typed" };
  it("absent on an older api, read when sent, ignored when unreadable", () => {
    expect(SessionState.parse(base).ai).toBeUndefined();
    expect(SessionState.parse({ ...base, ai: { state: "warming", eta_s: 300 } }).ai).toEqual({ state: "warming", eta_s: 300 });
    expect(SessionState.parse({ ...base, ai: { state: "ready" } }).ai).toEqual({ state: "ready", eta_s: null });
    expect(SessionState.parse({ ...base, ai: { state: "booting" } }).ai).toBeUndefined();
    const late = { state: "warming", eta_s: 300, late_read: "pending" };
    expect(SessionState.parse({ ...base, ai: late }).ai).toEqual(late);
  });

  it("the estimate reads naturally in every language", () => {
    expect(tr.chatx.hold.eta(5)).toBe("Yaklaşık 5 dakika");
    expect(en.chatx.hold.eta(1)).toBe("About 1 minute");
    expect(ar.chatx.hold.eta(2)).toBe("حوالي دقيقتين");
    expect(ru.chatx.hold.eta(2)).toBe("Примерно 2 минуты");
    expect(ru.chatx.hold.eta(5)).toBe("Примерно 5 минут");
    expect(ru.chatx.hold.eta(21)).toBe("Примерно 21 минута");
    for (const d of [tr, en, ar, ru]) {
      for (const k of ["idle", "listening", "thinking", "speaking"] as const) expect(d.chatx.orb[k]).toBeTruthy();
      expect(d.chatx.hold.title).toBeTruthy();
    }
  });
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("the warming hold", () => {
  let state: Record<string, unknown>;
  let calls: { url: string; method: string; body: unknown }[];
  beforeEach(async () => {
    state = structuredClone((await import("../fixtures/states/narrative.json")).default) as Record<string, unknown>;
    state.ai = { state: "warming", eta_s: 240 };
    calls = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      calls.push({ url, method: init?.method ?? "GET", body: init?.body ?? null });
      if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      return json(state);
    });
  });

  it("shows the orb and the estimate, queues the story, polls, and goes on by itself when ready", async () => {
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("heading", { name: tr.chatx.hold.title })).toBeInTheDocument();
    expect(screen.getByText("Yaklaşık 4 dakika")).toBeInTheDocument();
    // The conversation waits behind the hold (rendered, not shown, not announced).
    await waitFor(() => expect(document.querySelector(".pw-chat__msgs")).toHaveTextContent(tr.chat.phrases.narrative_prompt));
    expect(document.querySelector(".pw-chat__msgs")).not.toBeVisible();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "Başım ağrıyor{Enter}");
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/narrative"))).toBe(true));
    expect(await screen.findByText(tr.chatx.hold.queued)).toBeInTheDocument();
    // The patient's words are never echoed by the hold.
    expect(screen.getByRole("region", { name: tr.chatx.hold.title })).not.toHaveTextContent("Başım");
    state.ai = { state: "ready", eta_s: null };
    await waitFor(() => expect(screen.queryByRole("heading", { name: tr.chatx.hold.title })).toBeNull(), { timeout: 5000 });
    expect(calls.filter((c) => c.method === "GET" && c.url.endsWith("/state")).length).toBeGreaterThanOrEqual(2);
  });

  it("'unavailable' never holds", async () => {
    state.ai = { state: "unavailable", eta_s: null };
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect((await screen.findAllByText(tr.chat.phrases.narrative_prompt))[0]).toBeVisible();
    expect(screen.queryByRole("heading", { name: tr.chatx.hold.title })).toBeNull();
  });

  it("a warming GPU after the wait ended (late read pending, sim review r7 C2) never holds again", async () => {
    state.ai = { state: "warming", eta_s: 240, late_read: "pending" };
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect((await screen.findAllByText(tr.chat.phrases.narrative_prompt))[0]).toBeVisible();
    expect(screen.queryByRole("heading", { name: tr.chatx.hold.title })).toBeNull();
  });
});

describe("barge-in from the composer", () => {
  class FakeSocket {
    readyState = 0;
    binaryType = "blob";
    onopen: (() => void) | null = null;
    onmessage: ((e: { data: unknown }) => void) | null = null;
    onerror: (() => void) | null = null;
    onclose: (() => void) | null = null;
    constructor() {
      queueMicrotask(() => {
        this.readyState = 1;
        this.onopen?.();
        // The first recognised words: the patient started speaking.
        this.onmessage?.({ data: JSON.stringify({ type: "partial", text: "başım", words: [], stt_run_id: "r" }) });
      });
    }
    send() {}
    close() {}
  }
  class FakeAudioContext {
    sampleRate = 16000;
    state = "running";
    destination = {};
    createMediaStreamSource = () => ({ connect() {} });
    createAnalyser = () => ({ fftSize: 0, frequencyBinCount: 8, connect() {}, getByteTimeDomainData() {} });
    createScriptProcessor = () => ({ connect() {}, onaudioprocess: null });
    createGain = () => ({ gain: { value: 1 }, connect() {} });
    close = async () => undefined;
  }
  beforeEach(() => {
    vi.stubGlobal("WebSocket", Object.assign(FakeSocket, { CONNECTING: 0, OPEN: 1, CLOSED: 3 }));
    vi.stubGlobal("AudioContext", FakeAudioContext);
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })) } });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("typing, the mic and the first spoken words each stop the voice", async () => {
    const barge = vi.fn();
    render(
      <I18nProvider lang="tr">
        <Composer sessionId="s" voice record={false} busy={false} speaking onSend={() => undefined} onRecording={() => undefined} onBargeIn={barge} />
      </I18nProvider>,
    );
    fireEvent.change(screen.getByRole("textbox", { name: "Mesajınız" }), { target: { value: "a" } });
    expect(barge).toHaveBeenCalledTimes(1);
    fireEvent.change(screen.getByRole("textbox", { name: "Mesajınız" }), { target: { value: "" } });
    barge.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Konuşarak cevap ver" }));
    expect(barge).toHaveBeenCalledTimes(1);
    // The socket's first partial ("başım") is the voice-activity signal.
    await waitFor(() => expect(barge).toHaveBeenCalledTimes(2));
  });
});
