import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * Mic fix (pod, 24 Dec): the booth opened `WS /sessions/{id}/stt` over and over and never streamed long enough
 * to hear words. One socket per listening turn, kept open while listening: re-renders (each partial, the
 * hearing hint, the level) never open another; a close the booth did not ask for is reopened after a growing
 * wait, keeping the microphone; a refused microphone is a visible fault, not a retry loop.
 */

const mic = vi.hoisted(() => ({ calls: 0, fail: null as null | { name: string }, gate: null as null | Promise<void> }));
vi.mock("@/hooks/audioLevel", () => ({
  openMic: async () => {
    mic.calls += 1;
    if (mic.gate) await mic.gate;
    if (mic.fail) throw mic.fail;
    return { getTracks: () => [{ stop: () => undefined }] };
  },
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
  onclose: ((ev: { wasClean: boolean; code: number }) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  send(d: unknown) {
    this.sent.push(d);
  }
  close(code = 1000) {
    if (this.readyState === FakeSocket.CLOSED) return;
    this.readyState = FakeSocket.CLOSED;
    this.onclose?.({ wasClean: true, code });
  }
  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }
  /** The server ends the socket (the api's clean 1000 when its relay stream ends). */
  serverClose(code = 1000) {
    this.close(code);
  }
  say(type: "partial" | "final", text: string) {
    this.onmessage?.({ data: JSON.stringify({ type, text, words: [], stt_run_id: "run-1" }) });
  }
  hearing() {
    this.onmessage?.({ data: JSON.stringify({ type: "hearing", verdict: "quiet", stt_run_id: "run-1" }) });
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

const SID = "00000000-0000-0000-0000-000000000001";
type Stt = ReturnType<typeof import("@/hooks/useStt").useStt>;

/** The stage's own pattern (StageScreen.tsx): the microphone opens while wanted, its status decides. */
async function booth(opts: { hearing?: boolean } = {}) {
  const { useStt } = await import("@/hooks/useStt");
  const box: { stt: Stt | null; setWanted: (w: boolean) => void; bump: () => void } = { stt: null, setWanted: () => undefined, bump: () => undefined };
  function Booth() {
    const [wanted, setWanted] = useState(true);
    const [, setTick] = useState(0);
    const stt = useStt(SID, { hearing: opts.hearing });
    box.stt = stt;
    box.setWanted = setWanted;
    box.bump = () => setTick((n) => n + 1);
    const { start, stop, reset, status } = stt;
    useEffect(() => {
      if (wanted && status === "idle") {
        reset();
        void start();
      } else if (!wanted && (status === "listening" || status === "connecting")) {
        stop();
        reset();
      }
    }, [wanted, status, start, stop, reset]);
    return <p data-testid="said">{stt.text}</p>;
  }
  render(<Booth />);
  await act(async () => undefined);
  return box;
}

beforeEach(() => {
  FakeSocket.all = [];
  mic.calls = 0;
  mic.fail = null;
  mic.gate = null;
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  vi.stubGlobal("requestAnimationFrame", () => 0);
  vi.stubGlobal("cancelAnimationFrame", () => undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useStt: one socket per listening turn", () => {
  it("re-renders, partials and the hearing hint never open another socket", async () => {
    const b = await booth({ hearing: true });
    expect(FakeSocket.all).toHaveLength(1);
    const ws = FakeSocket.all[0]!;
    act(() => ws.open());
    expect(b.stt!.status).toBe("listening");
    expect(ws.sent[0]).toBe(JSON.stringify({ type: "hearing", on: true }));
    const stopBefore = b.stt!.stop;
    for (let i = 0; i < 30; i++) {
      act(() => ws.say("partial", `bir ${i}`));
      act(() => b.bump());
      if (i % 10 === 0) act(() => ws.hearing());
    }
    act(() => ws.say("final", "bir iki üç"));
    // `stop` keeps one identity across partials: a caller's effect that lists it does not run again.
    expect(b.stt!.stop).toBe(stopBefore);
    expect(FakeSocket.all).toHaveLength(1);
    expect(mic.calls).toBe(1);
    expect(b.stt!.text).toBe("bir iki üç");
  });

  it("a socket the server ends while listening is reopened after a growing wait, the microphone kept", async () => {
    vi.useFakeTimers();
    const b = await booth();
    act(() => FakeSocket.all[0]!.open());
    act(() => FakeSocket.all[0]!.serverClose(1000));
    expect(b.stt!.status).toBe("connecting");
    // No reconnect storm: nothing until the first wait is over.
    expect(FakeSocket.all).toHaveLength(1);
    act(() => vi.advanceTimersByTime(299));
    expect(FakeSocket.all).toHaveLength(1);
    act(() => vi.advanceTimersByTime(1));
    expect(FakeSocket.all).toHaveLength(2);
    act(() => FakeSocket.all[1]!.open());
    expect(b.stt!.status).toBe("listening");
    act(() => FakeSocket.all[1]!.say("final", "başım ağrıyor"));
    expect(b.stt!.text).toBe("başım ağrıyor");
    // The microphone was opened once for all of it.
    expect(mic.calls).toBe(1);
  });

  it("a server that keeps closing gets fewer and fewer sockets, then a visible fault", async () => {
    vi.useFakeTimers();
    const { STT_RECONNECT_MAX, STT_RECONNECT_MS } = await import("@/hooks/useStt");
    const b = await booth();
    for (let i = 0; i < 20; i++) {
      const last = FakeSocket.all.at(-1)!;
      act(() => last.serverClose(1000));
      // Exactly to the next dial (if any): each fresh socket closes at once, before it could count as stable.
      act(() => vi.advanceTimersByTime(STT_RECONNECT_MS[Math.min(i, STT_RECONNECT_MS.length - 1)]!));
    }
    expect(FakeSocket.all).toHaveLength(1 + STT_RECONNECT_MAX);
    expect(b.stt!.status).toBe("error");
    expect(b.stt!.fault?.fault).toBe("relay");
  });

  it("a refused socket (consent, 4403) is a fault, never reopened", async () => {
    vi.useFakeTimers();
    const b = await booth();
    act(() => FakeSocket.all[0]!.serverClose(4403));
    act(() => vi.advanceTimersByTime(30_000));
    expect(FakeSocket.all).toHaveLength(1);
    expect(b.stt!.fault?.fault).toBe("consent");
  });

  it("a refused microphone shows the denied fault and opens no socket", async () => {
    mic.fail = { name: "NotAllowedError" };
    const b = await booth();
    for (let i = 0; i < 5; i++) act(() => b.bump());
    expect(b.stt!.status).toBe("denied");
    expect(b.stt!.fault?.fault).toBe("denied");
    expect(FakeSocket.all).toHaveLength(0);
    expect(mic.calls).toBe(1);
  });

  it("closing and reopening the microphone while it is still opening ends with it listening", async () => {
    let release = () => undefined as void;
    mic.gate = new Promise<void>((r) => (release = r));
    const b = await booth();
    expect(b.stt!.status).toBe("connecting");
    // The keyboard opens and closes again before the microphone is granted.
    act(() => b.setWanted(false));
    act(() => b.setWanted(true));
    mic.gate = null;
    await act(async () => release());
    await act(async () => undefined);
    expect(FakeSocket.all).toHaveLength(1);
    act(() => FakeSocket.all[0]!.open());
    expect(b.stt!.status).toBe("listening");
  });

  it("closed, reopened and closed again while the microphone is still opening: it stays closed (no socket)", async () => {
    let release = () => undefined as void;
    mic.gate = new Promise<void>((r) => (release = r));
    const b = await booth();
    act(() => b.setWanted(false));
    act(() => b.setWanted(true));
    act(() => b.setWanted(false));
    mic.gate = null;
    await act(async () => release());
    await act(async () => undefined);
    expect(FakeSocket.all).toHaveLength(0);
    expect(b.stt!.status).toBe("idle");
  });

  it("stopping the turn ends its socket; the next turn has exactly one new one", async () => {
    const b = await booth();
    act(() => FakeSocket.all[0]!.open());
    act(() => b.setWanted(false));
    act(() => b.setWanted(true));
    await act(async () => undefined);
    expect(FakeSocket.all).toHaveLength(2);
  });
});
