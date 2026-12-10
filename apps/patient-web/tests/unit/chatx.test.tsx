import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SPLIT_AT, askParts, sentences, splitTurn } from "@/chat/turns";
import ctx from "../fixtures/context_session.json";

/**
 * Chat interview enhancements (`chatx`): recording capsule with a live waveform, one morphing mic⇄send
 * button, dashed example chips ending in "Başka bir şey", short assistant bubbles with the question in
 * bold, a "thinking" orb and a section eyebrow in the header.
 */

const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

// --- browser audio stand-ins (jsdom has none) -------------------------------------------------

const sockets: FakeSocket[] = [];
class FakeSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  readyState = 0;
  binaryType = "blob";
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((e: { wasClean: boolean }) => void) | null = null;
  constructor(public url: string) {
    sockets.push(this);
    queueMicrotask(() => {
      this.readyState = 1;
      this.onopen?.();
    });
  }
  send(data: unknown) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  say(text: string) {
    this.onmessage?.({ data: JSON.stringify({ type: "final", text, words: [], stt_run_id: "run-1" }) });
  }
}
class FakeAudioContext {
  sampleRate = 16000;
  destination = {};
  createMediaStreamSource = () => ({ connect() {} });
  createAnalyser = () => ({ fftSize: 0, frequencyBinCount: 8, connect() {}, getByteTimeDomainData() {} });
  createScriptProcessor = () => ({ connect() {}, onaudioprocess: null });
  createGain = () => ({ gain: { value: 1 }, connect() {} });
  close = async () => undefined;
}

beforeEach(() => {
  sockets.length = 0;
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })) },
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(state: Record<string, unknown>) {
  const calls: { url: string; method: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ?? null });
    if (url.endsWith("/interpret") || url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
async function withVoice(name: string) {
  const s = await stateFixture(name);
  s.consents = ["health_data_processing", "voice_recording"];
  return s;
}
const box = () => screen.getByRole("textbox", { name: "Mesajınız" });

describe("turns: short bubbles, the question in bold", () => {
  it("splits sentences after . ! ? ؟ but not inside quotes or numbers", () => {
    expect(sentences("Merhaba. Ben Önvizit! Nasılsınız?")).toEqual(["Merhaba.", "Ben Önvizit!", "Nasılsınız?"]);
    expect(sentences("Örneğin: “Üç gündür başım ağrıyor.” ya da 1.5 gün.")).toHaveLength(1);
    expect(sentences("مرحبًا. كيف حالك؟ شكرًا.")).toEqual(["مرحبًا.", "كيف حالك؟", "شكرًا."]);
  });

  it("finds the asked sentence: lead, the run of questions, and what follows", () => {
    expect(askParts("Randevunuz Kardiyoloji bölümüne görünüyor. Bugün buraya mı geldiniz?")).toEqual({
      lead: "Randevunuz Kardiyoloji bölümüne görünüyor.",
      ask: "Bugün buraya mı geldiniz?",
      tail: "",
    });
    expect(askParts(tr.chat.phrases.narrative_prompt)).toEqual({ lead: "", ask: tr.chat.phrases.narrative_prompt, tail: "" });
    expect(askParts(tr.chat.phrases.clarify)).toEqual({
      lead: "Kusura bakmayın, tam anlayamadım.",
      ask: "Biraz daha anlatır mısınız?",
      tail: "İsterseniz aşağıdakilerden birine de dokunabilirsiniz.",
    });
    expect(askParts("Teşekkür ederim, not aldım.")).toEqual({ lead: "Teşekkür ederim, not aldım.", ask: "", tail: "" });
  });

  it("splits only genuinely long text (over 320 characters), never short acknowledgements or a run of questions", () => {
    expect(SPLIT_AT).toBeGreaterThanOrEqual(320);
    expect(splitTurn(tr.chat.phrases.greeting)).toEqual([tr.chat.phrases.greeting]);
    expect(splitTurn(tr.chat.phrases.how_it_works)).toEqual([tr.chat.phrases.how_it_works]);
    expect(splitTurn(tr.chat.phrases.ack_short_2)).toEqual([tr.chat.phrases.ack_short_2]);
    const long = `${tr.chat.phrases.how_it_works} ${tr.chat.phrases.voice_or_type} ${tr.chat.notEmergency}`;
    const parts = splitTurn(long);
    expect(parts.length).toBeGreaterThan(1);
    expect(parts.join(" ")).toBe(long);
    for (const d of [tr, en, ar, ru]) expect(splitTurn(d.chat.phrases.narrative_prompt)).toEqual([d.chat.phrases.narrative_prompt]);
  });
});

describe("assistant bubbles", () => {
  it("bolds the asked sentence inside a longer turn", async () => {
    mockApi(await stateFixture("department"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const lead = await screen.findByText(/Randevunuz Kardiyoloji bölümüne görünüyor/, { selector: ".pw-bubble__text" });
    expect(within(lead).getByText("Bugün buraya mı geldiniz?").tagName).toBe("STRONG");
  });

  it("one assistant turn is one card: its messages as lines, one replay control", async () => {
    mockApi(await stateFixture("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Bugün sizi buraya ne getirdi/, { selector: ".pw-bubble__text" });
    const first = screen.getByText(/sizi buraya neyin getirdiğini/, { selector: ".pw-bubble__text" }).closest(".ov-bubble");
    const second = screen.getByText(/özetine birlikte bakacağız/, { selector: ".pw-bubble__text" }).closest(".ov-bubble");
    const prompt = screen.getByText(/Bugün sizi buraya ne getirdi/, { selector: ".pw-bubble__text" }).closest(".ov-bubble");
    expect(first).toBe(second);
    expect(first).toBe(prompt);
    expect(document.querySelectorAll(".pw-chat__item--assistant .ov-bubble")).toHaveLength(1);
    expect(within(first as HTMLElement).getAllByRole("button", { name: tr.chat.replay })).toHaveLength(1);
  });

  it("“Neden soruyoruz?” appears only when the question carries a reason", async () => {
    const q = await stateFixture("question_1");
    mockApi(q);
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
    expect(screen.queryByText("Neden soruyoruz?")).toBeNull();
    unmount();
    (q.question as Record<string, unknown>).why_tr = "Kalple ilgili bir ağrıyı ayırt etmek için.";
    mockApi(q);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const why = await screen.findByText("Neden soruyoruz?");
    expect(why.closest("details")).not.toBeNull();
    expect(screen.getByText("Kalple ilgili bir ağrıyı ayırt etmek için.")).toBeInTheDocument();
  });
});

describe("example chips", () => {
  it("are tray options with a stagger index, ending in “Başka bir şey” that focuses the composer", async () => {
    mockApi(await stateFixture("question_2"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const unknown = await screen.findByRole("button", { name: "Bilmiyorum" });
    expect(unknown).toHaveClass("chatx-chip");
    expect(unknown.style.getPropertyValue("--i")).toBe("0");
    const group = unknown.closest(".chatx-answers") as HTMLElement;
    const chips = within(group).getAllByRole("button");
    const other = chips.at(-1)!;
    expect(other).toHaveAccessibleName(tr.chatx.somethingElse);
    await userEvent.click(other);
    expect(box()).toHaveFocus();
  });

  it("stay visible while the patient is speaking; a tap ends the recording and answers", async () => {
    mockApi(await withVoice("question_2"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    await userEvent.click(await screen.findByRole("button", { name: "Konuşarak cevap ver" }));
    await waitFor(() => expect(sockets.at(-1)?.readyState).toBe(1));
    const chip = await screen.findByRole("button", { name: "Bilmiyorum" });
    await userEvent.click(chip);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Konuşmayı bitir" })).toBeNull());
    // Echoed on the patient's side (as their bubble, then its fact card).
    expect((await screen.findAllByText("Bilmiyorum", { selector: ".pw-chat__item--patient *" })).length).toBeGreaterThan(0);
  });
});

describe("composer", () => {
  it("one button morphs: microphone while empty, send once there is text", async () => {
    mockApi(await withVoice("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const mic = await screen.findByRole("button", { name: "Konuşarak cevap ver" });
    expect(mic).toHaveAttribute("data-mode", "mic");
    expect(screen.queryByRole("button", { name: "Gönder" })).toBeNull();
    await userEvent.type(box(), "Başım");
    const send = screen.getByRole("button", { name: "Gönder" });
    expect(send).toBe(mic);
    expect(send).toHaveAttribute("data-mode", "send");
    // Speaking can still be added to typed words.
    expect(screen.getByRole("button", { name: "Konuşarak cevap ver" })).toBeInTheDocument();
  });

  it("Enter does not send while an IME is composing", async () => {
    const calls = mockApi(await stateFixture("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "مرحبا");
    fireEvent.keyDown(box(), { key: "Enter", isComposing: true });
    fireEvent.keyDown(box(), { key: "Enter", keyCode: 229 });
    expect(calls.filter((c) => c.url.endsWith("/narrative"))).toHaveLength(0);
    fireEvent.keyDown(box(), { key: "Enter" });
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/narrative"))).toHaveLength(1));
  });

  it("recording: a capsule with cancel, a visible “Dinliyorum…”, a timer and a waveform", async () => {
    mockApi(await withVoice("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Merhaba.");
    await userEvent.click(screen.getByRole("button", { name: "Konuşarak cevap ver" }));
    await waitFor(() => expect(sockets.at(-1)?.readyState).toBe(1));
    const capsule = await screen.findByRole("group", { name: tr.chatx.recording });
    expect(within(capsule).getByText(`${tr.chat.composer.listening}…`)).toBeVisible();
    expect(within(capsule).getByRole("timer")).toHaveTextContent("0:00");
    expect(capsule.querySelectorAll(".chatx-wave__bar").length).toBeGreaterThan(20);
    expect(within(capsule).getByRole("button", { name: "Konuşmayı bitir" })).toHaveAttribute("aria-pressed", "true");
    // The live words are shown, but not announced word by word.
    act(() => sockets.at(-1)!.onmessage?.({ data: JSON.stringify({ type: "partial", text: "başım", words: [], stt_run_id: "r" }) }));
    const live = screen.getByRole("textbox", { name: "Mesajınız" });
    expect(live).toHaveTextContent("başım");
    expect(live).not.toHaveAttribute("aria-live");
    // Cancel throws this recording away and keeps what was typed before.
    await userEvent.click(within(capsule).getByRole("button", { name: tr.chatx.cancelRecording }));
    expect(box()).toHaveValue("Merhaba.");
    act(() => sockets.at(-1)!.say("başım ağrıyor"));
    expect(box()).toHaveValue("Merhaba.");
  });
});

describe("thinking and progress", () => {
  it("the typing indicator is an AI orb with a status role; the words are for screen readers only", async () => {
    const state = await stateFixture("narrative");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/narrative")) return new Promise<Response>(() => undefined);
      if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      return json(state);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Başım ağrıyor{Enter}");
    const thinking = await screen.findByRole("status", { name: tr.chat.typing });
    expect(thinking).toHaveClass("chatx-thinking");
    // The orb graphic is decorative; the localized label is visually hidden (no visible text).
    const orb = thinking.querySelector(".ov-orb--mini");
    expect(orb).toHaveAttribute("aria-hidden", "true");
    expect(thinking.querySelector(".pw-sr-only")).toHaveTextContent(tr.chat.typing);
    expect([...thinking.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE && n.textContent!.trim())).toHaveLength(0);
  });

  it("the header shows the section as an eyebrow with n / N during the questions", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
    const eyebrow = document.querySelector(".chatx-eyebrow");
    expect(eyebrow).toHaveTextContent(`Sorular · ${tr.chatx.count(4, 12)}`);
  });

  it("no count is invented before the questions", async () => {
    mockApi(await stateFixture("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/sizi buraya neyin getirdiğini/, { selector: ".pw-bubble__text" });
    expect(document.querySelector(".chatx-eyebrow")).toHaveTextContent(/^Anlatım$/);
  });
});

describe("chat-enhance.css", () => {
  const css = readFileSync(resolve(process.cwd(), "src/app/chat-enhance.css"), "utf8");
  it("is imported once and uses logical sides only", () => {
    const layout = readFileSync(resolve(process.cwd(), "src/app/layout.tsx"), "utf8");
    expect(layout.match(/chat-enhance\.css/g)).toHaveLength(1);
    expect(css).not.toMatch(/(margin|padding|border)-(left|right)\b|\b(left|right):|text-align:\s*(left|right)/);
  });
  it("animates only when motion is welcome", () => {
    const outside = css.replace(/@media \(prefers-reduced-motion: no-preference\) \{[\s\S]*?\n\}/g, "");
    expect(outside).not.toMatch(/animation:\s*(?!none)[a-z]/);
  });
});
