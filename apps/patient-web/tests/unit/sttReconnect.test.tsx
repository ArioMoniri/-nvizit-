import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

/**
 * Hotfix 1.0.0a (owner: "mic seems not working"): the relay closing the socket while the booth listens no longer
 * leaves the microphone "listening" into a closed socket. A fresh socket is dialled on the same microphone after
 * a growing wait, a bounded number of times; then the fault is shown. A refusal is never dialled again, and
 * nothing is dialled after the booth stops listening.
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
  onclose: ((ev: { wasClean: boolean; code?: number }) => void) | null = null;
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
  /** The relay closes it (its upstream ended, or the line dropped). */
  drop(code = 1000) {
    this.readyState = FakeSocket.CLOSED;
    this.onclose?.({ wasClean: code === 1000 || code >= 4000, code });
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

const SID = "00000000-0000-0000-0000-000000000001";

describe("useStt: the relay closes the socket while listening", () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] }));
  afterEach(() => vi.useRealTimers());

  it("a fresh socket is dialled on the same microphone after a wait, and its words are heard", async () => {
    const { useStt, STT_RECONNECT_MS } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt(SID));
    await act(async () => result.current.start());
    act(() => FakeSocket.all[0]!.open());
    expect(result.current.status).toBe("listening");
    act(() => FakeSocket.all[0]!.drop(1000));
    // not "listening" into a closed socket, and no fault yet
    expect(result.current.status).toBe("connecting");
    expect(result.current.fault).toBeNull();
    expect(FakeSocket.all).toHaveLength(1);
    act(() => void vi.advanceTimersByTime(STT_RECONNECT_MS[0]));
    expect(FakeSocket.all).toHaveLength(2);
    act(() => FakeSocket.all[1]!.open());
    expect(result.current.status).toBe("listening");
    act(() => FakeSocket.all[1]!.say("final", "evet"));
    expect(result.current.text).toBe("evet");
  });

  it("backs off and gives up after the last try: the fault is shown, nothing is dialled in a loop", async () => {
    const { useStt, STT_RECONNECT_MS, STT_RECONNECT_MAX } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt(SID));
    await act(async () => result.current.start());
    for (let i = 0; i < STT_RECONNECT_MAX; i += 1) {
      act(() => FakeSocket.all.at(-1)!.drop(4502));
      const wait = STT_RECONNECT_MS[i]!;
      // one wait shorter than its step dials nothing
      act(() => void vi.advanceTimersByTime(wait - 1));
      expect(FakeSocket.all).toHaveLength(i + 1);
      act(() => void vi.advanceTimersByTime(1));
      expect(FakeSocket.all).toHaveLength(i + 2);
    }
    expect([...STT_RECONNECT_MS]).toEqual([...STT_RECONNECT_MS].sort((a, b) => a - b));
    act(() => FakeSocket.all.at(-1)!.drop(4502));
    act(() => void vi.advanceTimersByTime(60_000));
    expect(FakeSocket.all).toHaveLength(STT_RECONNECT_MAX + 1);
    expect(result.current.status).toBe("error");
    expect(result.current.fault?.fault).toBe("relay");
  });

  it("a socket that brought words starts the count again", async () => {
    const { useStt, STT_RECONNECT_MS, STT_RECONNECT_MAX } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt(SID));
    await act(async () => result.current.start());
    for (let i = 0; i < STT_RECONNECT_MAX + 3; i += 1) {
      const s = FakeSocket.all.at(-1)!;
      act(() => s.open());
      act(() => s.say("final", `söz ${i}`));
      act(() => s.drop(1000));
      act(() => void vi.advanceTimersByTime(STT_RECONNECT_MS[0]));
    }
    expect(FakeSocket.all).toHaveLength(STT_RECONNECT_MAX + 4);
    expect(result.current.fault).toBeNull();
  });

  it("a refusal (no consent) is never dialled again: its fault is shown at once", async () => {
    const { useStt } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt(SID));
    await act(async () => result.current.start());
    act(() => FakeSocket.all[0]!.drop(4403));
    act(() => void vi.advanceTimersByTime(60_000));
    expect(FakeSocket.all).toHaveLength(1);
    expect(result.current.status).toBe("error");
    expect(result.current.fault?.fault).toBe("consent");
  });

  it("after stop nothing is dialled (the drain's close is the booth's own)", async () => {
    const { useStt } = await import("@/hooks/useStt");
    const { result } = renderHook(() => useStt(SID));
    await act(async () => result.current.start());
    act(() => FakeSocket.all[0]!.drop(1000));
    act(() => void result.current.stop());
    act(() => void vi.advanceTimersByTime(60_000));
    expect(FakeSocket.all).toHaveLength(1);
    expect(result.current.status).toBe("idle");
  });
});
