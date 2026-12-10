import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * Intake recording: with voice_recording consent each spoken utterance (narrative, voice answer) is
 * recorded from the STT microphone stream and uploaded to /recordings/intake, best effort.
 */

// Raw intake audio is only kept for research, so recording needs research on as well as voice consent.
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
  static OPEN = 1;
  readyState = 0;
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
  send() {}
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

function mockApi(state: Record<string, unknown>, opts: { intakeStatus?: number; next?: Record<string, unknown> } = {}) {
  const calls: Call[] = [];
  let current = state;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ?? null });
    if (url.endsWith("/recordings/intake")) {
      const status = opts.intakeStatus ?? 201;
      const body = status === 201 ? { recording_id: "rec-1" } : { error: { code: "consent_required", message_tr: "Onay gerekli.", retryable: false } };
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }
    if (init?.method === "POST" && opts.next) current = opts.next;
    return new Response(JSON.stringify(current), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

const intakePosts = (calls: Call[]) => calls.filter((c) => c.url.endsWith("/recordings/intake"));

async function narrative(voice: boolean) {
  const s = await stateFixture("narrative");
  s.mode = voice ? "voice" : "typed";
  s.consents = voice ? ["health_data_processing", "voice_recording"] : ["health_data_processing"];
  return s;
}

describe("intake recording", () => {
  it("records nothing when research is off, even with voice consent", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={noResearch} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Konuşmaya başla" }));
    await waitFor(() => expect(sockets).toHaveLength(1));
    expect(recorders).toHaveLength(0);
    sockets[0]!.say("İki gündür göğsümde ağrı var");
    await userEvent.click(await screen.findByRole("button", { name: "Bitirdim" }));
    await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/narrative"))).toBe(true));
    expect(intakePosts(calls)).toHaveLength(0);
  });

  it("narrative by voice: records the mic stream and uploads it once the narrative is sent", async () => {
    const calls = mockApi(await narrative(true));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Konuşmaya başla" }));
    await waitFor(() => expect(sockets).toHaveLength(1));
    expect(recorders).toHaveLength(1);
    expect(recorders[0]!.state).toBe("recording");
    sockets[0]!.say("İki gündür göğsümde ağrı var");
    await userEvent.click(await screen.findByRole("button", { name: "Bitirdim" }));
    expect(intakePosts(calls)).toHaveLength(0); // not before the narrative is submitted
    expect(tracks[0]!.stop).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
    await waitFor(() => expect(intakePosts(calls)).toHaveLength(1));
    const [post] = intakePosts(calls);
    expect(post!.method).toBe("POST");
    expect(post!.body).toBeInstanceOf(Blob);
    expect(calls.some((c) => c.url.endsWith("/narrative"))).toBe(true);
  });

  it("a failed upload never blocks or shows an error", async () => {
    const calls = mockApi(await narrative(true), { intakeStatus: 403 });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Konuşmaya başla" }));
    await waitFor(() => expect(sockets).toHaveLength(1));
    sockets[0]!.say("Başım ağrıyor");
    await userEvent.click(await screen.findByRole("button", { name: "Bitirdim" }));
    await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
    await waitFor(() => expect(intakePosts(calls)).toHaveLength(1));
    expect(calls.some((c) => c.url.endsWith("/narrative"))).toBe(true);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("without voice_recording consent: typed narrative, no recorder, no upload", async () => {
    const calls = mockApi(await narrative(false));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.type(await screen.findByLabelText("Durumunuzu yazın"), "Başım ağrıyor");
    await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/narrative"))).toBe(true));
    expect(recorders).toHaveLength(0);
    expect(intakePosts(calls)).toHaveLength(0);
  });

  it("question by voice: a spoken answer is uploaded; a tapped answer with no speech is not", async () => {
    const q1 = await stateFixture("question_1");
    q1.mode = "voice";
    q1.consents = ["health_data_processing", "voice_recording"];
    delete (q1.question as Record<string, unknown>).clip_url;
    const q2 = await stateFixture("question_3");
    Object.assign(q2, { mode: "voice", consents: q1.consents });
    delete (q2.question as Record<string, unknown>).clip_url;
    const calls = mockApi(q1, { next: q2 });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /kolunuza/ });
    await waitFor(() => expect(sockets).toHaveLength(1));
    sockets[0]!.say("hayır");
    await userEvent.click(screen.getByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(intakePosts(calls)).toHaveLength(1));

    await screen.findByRole("heading", { level: 1, name: /hangileri/ });
    await userEvent.click(screen.getByRole("button", { name: "Atla" }));
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/answers"))).toHaveLength(2));
    expect(intakePosts(calls)).toHaveLength(1);
    expect(recorders.length).toBeGreaterThan(1); // it did record, but nothing was spoken
    expect(tracks[0]!.stop).toHaveBeenCalled();
  });
});
