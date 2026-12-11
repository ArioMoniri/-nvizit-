import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * The composer's microphone: tap to talk, the live words fill the composer, typing and speaking mix in one
 * message. With voice_recording consent and research on, each spoken message's audio is uploaded to
 * /recordings/intake, best effort.
 */

const booth = { ...(ctx as BoothContext), features: { research_enabled: true } };
const noResearch = { ...booth, features: { research_enabled: false } };
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

// --- browser audio stand-ins (jsdom has none) -------------------------------------------------

const tracks: { stop: ReturnType<typeof vi.fn> }[] = [];
const recorders: FakeRecorder[] = [];
const sockets: FakeSocket[] = [];

class FakeRecorder {
  static isTypeSupported = () => true;
  state: "inactive" | "recording" = "inactive";
  mimeType = "audio/webm;codecs=opus";
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  constructor(public stream: unknown) {
    recorders.push(this);
  }
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob([new Uint8Array([1, 2, 3])], { type: this.mimeType }) });
    queueMicrotask(() => this.onstop?.());
  }
}

class FakeSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  readyState = 0;
  sent: unknown[] = [];
  binaryType = "";
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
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
  tracks.length = 0;
  recorders.length = 0;
  sockets.length = 0;
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getUserMedia: vi.fn(async () => {
        const t = { stop: vi.fn() };
        tracks.push(t);
        return { getTracks: () => [t] };
      }),
    },
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
});

type Call = { url: string; method: string; body: unknown };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockApi(state: Record<string, unknown>, opts: { intakeStatus?: number; next?: Record<string, unknown> } = {}) {
  const calls: Call[] = [];
  let current = state;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ?? null });
    if (url.endsWith("/recordings/intake")) {
      const status = opts.intakeStatus ?? 201;
      return json(status === 201 ? { recording_id: "rec-1" } : { error: { code: "consent_required", message_tr: "Onay gerekli.", retryable: false } }, status);
    }
    if (url.endsWith("/interpret") || url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (init?.method === "POST" && opts.next && /\/(answers|narrative)$/.test(url)) current = opts.next;
    return json(current);
  });
  return calls;
}

const intakePosts = (calls: Call[]) => calls.filter((c) => c.url.endsWith("/recordings/intake"));
const posted = (calls: Call[], path: string) => calls.filter((c) => c.url.endsWith(path)).map((c) => JSON.parse(c.body as string));

async function narrative(voice: boolean) {
  const s = await stateFixture("narrative");
  s.consents = voice ? ["health_data_processing", "voice_recording"] : ["health_data_processing"];
  return s;
}

const mic = () => screen.findByRole("button", { name: "Konuşarak cevap ver" });
const stopMic = () => screen.findByRole("button", { name: "Konuşmayı bitir" });
const send = () => screen.getByRole("button", { name: "Gönder" });

async function speak(text: string) {
  await userEvent.click(await mic());
  await waitFor(() => expect(sockets.at(-1)?.readyState).toBe(1));
  await stopMic();
  act(() => sockets.at(-1)!.say(text));
  await userEvent.click(await stopMic());
}

describe("intake recording", () => {
  it("records nothing when research is off, even with voice consent", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await speak("İki gündür göğsümde ağrı var");
    expect(recorders).toHaveLength(0);
    await userEvent.click(send());
    await waitFor(() => expect(posted(calls, "/narrative")).toHaveLength(1));
    expect(intakePosts(calls)).toHaveLength(0);
  });

  it("narrative by voice: records the mic stream and uploads it once the message is sent", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await mic());
    await waitFor(() => expect(sockets).toHaveLength(1));
    expect(recorders).toHaveLength(1);
    expect(recorders[0]!.state).toBe("recording");
    act(() => sockets[0]!.say("İki gündür göğsümde ağrı var"));
    await userEvent.click(await stopMic());
    expect(intakePosts(calls)).toHaveLength(0); // not before the message is sent
    expect(tracks[0]!.stop).toHaveBeenCalled();
    await userEvent.click(send());
    await waitFor(() => expect(intakePosts(calls)).toHaveLength(1));
    const [post] = intakePosts(calls);
    expect(post!.method).toBe("POST");
    expect(post!.body).toBeInstanceOf(Blob);
    expect(posted(calls, "/narrative")[0]).toEqual({ text: "İki gündür göğsümde ağrı var", source: "voice", stt_run_id: "run-1" });
  });

  it("a failed upload never blocks or shows an error", async () => {
    const calls = mockApi(await narrative(true), { intakeStatus: 403 });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await speak("Başım ağrıyor");
    await userEvent.click(send());
    await waitFor(() => expect(intakePosts(calls)).toHaveLength(1));
    expect(posted(calls, "/narrative")).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("without voice_recording consent: no microphone, typed narrative, no upload", async () => {
    const calls = mockApi(await narrative(false));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Başım ağrıyor");
    expect(screen.queryByRole("button", { name: "Konuşarak cevap ver" })).toBeNull();
    await userEvent.click(send());
    await waitFor(() => expect(posted(calls, "/narrative")).toEqual([{ text: "Başım ağrıyor", source: "typed", stt_run_id: null }]));
    expect(recorders).toHaveLength(0);
    expect(intakePosts(calls)).toHaveLength(0);
  });

  it("question by voice: a spoken answer is uploaded; a tapped chip is not", async () => {
    const q1 = await stateFixture("question_1");
    q1.consents = ["health_data_processing", "voice_recording"];
    delete (q1.question as Record<string, unknown>).clip_url;
    const q3 = await stateFixture("question_3");
    Object.assign(q3, { consents: q1.consents });
    const calls = mockApi(q1, { next: q3 });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza, çenenize/, { selector: ".pw-bubble__text" });
    await speak("hayır");
    await userEvent.click(send());
    // "hayır" said exactly is a direct answer: posted at once (no read-back).
    await waitFor(() => expect(posted(calls, "/answers")).toHaveLength(1));
    expect(posted(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice" });
    expect(intakePosts(calls)).toHaveLength(1);

    await screen.findByText(/hangileri/, { selector: ".pw-bubble__text" });
    await userEvent.click(screen.getByRole("button", { name: "Diğer seçenekler" }));
    await userEvent.click(await screen.findByRole("button", { name: "Bu soruyu geçeyim" }));
    await waitFor(() => expect(posted(calls, "/answers")).toHaveLength(2));
    expect(intakePosts(calls)).toHaveLength(1);
  });
});

describe("the composer: voice and typing together", () => {
  it("typed words and dictated words make one message, sent as mixed voice", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Başım");
    await speak("iki gündür ağrıyor");
    const box = screen.getByRole("textbox", { name: "Mesajınız" });
    expect(box).toHaveValue("Başım iki gündür ağrıyor");
    expect(screen.getByText("Söylediklerinizi kontrol edin, sonra gönderin.")).toBeInTheDocument();
    await userEvent.type(box, " ve midem bulanıyor");
    await userEvent.click(send());
    await waitFor(() => expect(posted(calls, "/narrative")).toHaveLength(1));
    expect(posted(calls, "/narrative")[0]).toEqual({ text: "Başım iki gündür ağrıyor ve midem bulanıyor", source: "voice", stt_run_id: "run-1" });
  });

  it("“Sil” throws the dictated words away", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await speak("yanlış kelimeler");
    await userEvent.click(screen.getByRole("button", { name: "Sil" }));
    expect(screen.getByRole("textbox", { name: "Mesajınız" })).toHaveValue("");
    expect(posted(calls, "/narrative")).toHaveLength(0);
  });

  it("shows the live words while recording, partial words soft", async () => {
    mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.click(await mic());
    await waitFor(() => expect(sockets).toHaveLength(1));
    act(() => sockets[0]!.say("Başım"));
    act(() => sockets[0]!.onmessage?.({ data: JSON.stringify({ type: "partial", text: "ağrıyor", words: [], stt_run_id: "r" }) }));
    const live = await screen.findByRole("textbox", { name: "Mesajınız" });
    expect(live).toHaveAttribute("aria-readonly", "true");
    expect(live.querySelector(".is-final")).toHaveTextContent("Başım");
    expect(live.querySelector(".is-partial")).toHaveTextContent("ağrıyor");
  });

  it("stop asks the server to commit the last words, and their late final still reaches the text box", async () => {
    mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.click(await mic());
    await waitFor(() => expect(sockets).toHaveLength(1));
    act(() => sockets[0]!.say("Başım"));
    await userEvent.click(await stopMic());
    expect(sockets[0]!.sent).toContainEqual(JSON.stringify({ type: "end" }));
    act(() => sockets[0]!.say("ağrıyor"));
    expect(await screen.findByRole("textbox", { name: "Mesajınız" })).toHaveValue("Başım ağrıyor");
  });

  it("a partial pending at stop is replaced by its late final, not repeated", async () => {
    mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.click(await mic());
    await waitFor(() => expect(sockets).toHaveLength(1));
    act(() => sockets[0]!.onmessage?.({ data: JSON.stringify({ type: "partial", text: "Başım ağrıyor", words: [], stt_run_id: "r" }) }));
    await userEvent.click(await stopMic());
    act(() => sockets[0]!.say("Başım ağrıyor iki gündür"));
    expect(await screen.findByRole("textbox", { name: "Mesajınız" })).toHaveValue("Başım ağrıyor iki gündür");
  });

  it("an STT error ends listening, says so gently, and typing still works", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.click(await mic());
    await waitFor(() => expect(sockets).toHaveLength(1));
    await stopMic();
    act(() => sockets[0]!.onmessage?.({ data: JSON.stringify({ type: "error", code: "no_api_key", stt_run_id: "r" }) }));
    expect(await screen.findByText("Sesinizi şu an yazıya çeviremiyorum. Yazarak devam edebilirsiniz.")).toBeInTheDocument();
    expect(tracks[0]!.stop).toHaveBeenCalled();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "Başım ağrıyor");
    await userEvent.click(send());
    await waitFor(() => expect(posted(calls, "/narrative")).toHaveLength(1));
  });
});
