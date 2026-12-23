import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

/**
 * #429: after `stop` the socket drains for the final of the last words. Once those words are used (sent,
 * or thrown away when the patient takes the keyboard) `reset` is called: a final that drains in after it
 * must never come back as new words (the late reading that landed in the field or the next question).
 */

vi.mock("@/hooks/audioLevel", () => ({
  openMic: async () => ({ getTracks: () => [{ stop: () => undefined }] }),
  readLevel: () => 0,
  toPcm16: () => new ArrayBuffer(2),
}));

class FakeSocket {
  static all: FakeSocket[] = [];
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;
  readyState = FakeSocket.CONNECTING;
  binaryType = "blob";
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((ev: { wasClean: boolean }) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  send(d: unknown) {
    this.sent.push(d);
  }
  close() {
    this.readyState = FakeSocket.CLOSED;
    this.onclose?.({ wasClean: true });
  }
  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }
  say(type: "partial" | "final", text: string) {
    this.onmessage?.({ data: JSON.stringify({ type, text, words: [], stt_run_id: "run-1" }) });
  }
}

class FakeAudioContext {
  state = "running";
  sampleRate = 16000;
  destination = {};
  resume = async () => undefined;
  close = async () => undefined;
  createMediaStreamSource = () => ({ connect: () => undefined });
  createAnalyser = () => ({ fftSize: 0, frequencyBinCount: 8 });
  createScriptProcessor = () => ({ connect: () => undefined, onaudioprocess: null });
  createGain = () => ({ gain: { value: 1 }, connect: () => undefined });
}

beforeEach(() => {
  FakeSocket.all = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", () => undefined);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useStt: a final that drains in after reset", () => {
  it("is dropped; words of the live socket after a restart are still heard", async () => {
    const { useStt } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt("00000000-0000-0000-0000-000000000001"));
    await act(async () => result.current.start());
    const first = FakeSocket.all[0]!;
    act(() => first.open());
    act(() => first.say("partial", "evet"));
    expect(result.current.text).toBe("evet");
    // The patient takes the keyboard: the microphone stops, what it heard is thrown away.
    act(() => {
      result.current.stop();
      result.current.reset();
    });
    expect(result.current.text).toBe("");
    // The drained final of those words arrives later: it is not heard.
    act(() => first.say("final", "evet galiba"));
    expect(result.current.text).toBe("");
    expect(result.current.finalText).toBe("");
    // Back to the microphone: a new socket, its words are heard as before.
    await act(async () => result.current.start());
    const second = FakeSocket.all[1]!;
    act(() => second.open());
    act(() => second.say("final", "hayır"));
    expect(result.current.text).toBe("hayır");
  });

  it("without a reset the drained final still completes the words (the chat composer's late final)", async () => {
    const { useStt } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt("00000000-0000-0000-0000-000000000001"));
    await act(async () => result.current.start());
    const ws = FakeSocket.all[0]!;
    act(() => ws.open());
    act(() => ws.say("partial", "üç gün"));
    act(() => void result.current.stop());
    act(() => ws.say("final", "üç gündür"));
    expect(result.current.finalText).toBe("üç gündür");
  });
});
