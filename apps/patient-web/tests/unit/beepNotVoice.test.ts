import { describe, expect, it } from "vitest";
import { FRAME_MS, Vad } from "@/lib/vad";
import { SUSTAINED_FRAMES } from "@/hooks/useStt";
import { ANSWER_MAX_MS, COMMIT_PAUSE_MS, initialTurn, turnReducer, type TurnEvent, type TurnSettings, type TurnState } from "@/stage/turn";

/**
 * v1.0.1 (C-TRAIN 8105955905, C-MED): a beeping monitor never holds a spoken answer open. A 20 ms beep that falls
 * across two 20 ms frames can pass lib/vad.ts's voice test for both, never for three (`SUSTAINED_FRAMES`); once the
 * patient's words are in, only sustained speech is more of the answer, so the 1.8 s pause comes as usual.
 */
const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
const RATE = 16000;
const FRAME = (RATE * FRAME_MS) / 1000;

/** Chromium's fake microphone: a 20 ms 400 Hz square-wave beep twice a second, `offset` samples in, over a faint hiss. */
function beeps(seconds: number, offset: number, amp = 0.05): Float32Array {
  const x = new Float32Array(RATE * seconds);
  for (let i = 0; i < x.length; i++) {
    const t = i - offset;
    const on = t >= 0 && t % (RATE / 2) < RATE * 0.02;
    x[i] = (on ? amp * (Math.floor((t * 800) / RATE) % 2 === 0 ? 1 : -1) : 0) + (Math.sin(i * 12.9898) * 43758.5453 % 1) * 0.002;
  }
  return x;
}
/** A voice: a harmonic series on 150 Hz (its first eight harmonics, falling off), as long as `seconds`. */
function voice(seconds: number, amp = 0.1): Float32Array {
  const x = new Float32Array(RATE * seconds);
  for (let i = 0; i < x.length; i++) for (let h = 1; h <= 8; h++) x[i]! += (amp / h) * Math.sin((2 * Math.PI * 150 * h * i) / RATE);
  return x;
}
/** The microphone as hooks/useStt.ts reads it: the detector's speech, and sustained after a run of voiced frames. */
function levels(x: Float32Array, at0: number, vad = new Vad(undefined, RATE)): TurnEvent[] {
  const out: TurnEvent[] = [];
  let run = 0;
  let gap = 0;
  for (let i = 0, f = 0; i + FRAME <= x.length; i += FRAME, f++) {
    const st = vad.step(x.subarray(i, i + FRAME));
    if (st.voiced) {
      run += 1;
      gap = 0;
    } else if (++gap > 1) run = 0;
    const at = at0 + f * FRAME_MS;
    out.push({ type: "level", level: st.speech ? 0.5 : 0.01, at, settings, speech: st.speech, sustained: st.speech && run >= SUSTAINED_FRAMES });
    if (f % 5 === 0) out.push({ type: "tick", at });
  }
  return out;
}
/** The patient said «hayır» (a final reading) at t=0; she is not speaking; when does the answer go? */
function sentAt(events: TurnEvent[]): number | null {
  let st: TurnState = turnReducer({ ...initialTurn, expects: true }, { type: "heard", text: "hayır", at: 0, settings });
  for (const e of events) {
    st = turnReducer(st, e);
    if (st.outbox !== null) return e.type === "tick" || e.type === "level" ? e.at : null;
  }
  return null;
}

describe("v1.0.1: a beeping monitor never holds a spoken answer open", () => {
  it("the probe beeps do pass the detector's speech test at some frame alignments (the cause)", () => {
    const starts = [0, 50, 160, 240, 310].map((off) => levels(beeps(10, off), 0).filter((e) => e.type === "level" && e.speech).length);
    expect(Math.max(...starts)).toBeGreaterThan(0);
  });

  for (const offset of [0, 50, 160, 240, 310]) {
    it(`beeps across the frames (offset ${offset}): the answer goes at the normal pause, not at the ${ANSWER_MAX_MS / 1000} s cap`, () => {
      const t = sentAt(levels(beeps(25, offset), 0));
      expect(t).not.toBeNull();
      expect(t!).toBeLessThanOrEqual(COMMIT_PAUSE_MS + 400);
    });
  }

  it("real speech after the first words is still more of the answer: it goes at the pause after the speech ends", () => {
    const x = new Float32Array(RATE * 6);
    x.set(voice(1.5), RATE * 0.5); // 0.5–2.0 s: the patient goes on speaking
    const t = sentAt(levels(x, 0));
    expect(t).not.toBeNull();
    expect(t!).toBeGreaterThanOrEqual(2000 + COMMIT_PAUSE_MS - 100);
    expect(t!).toBeLessThanOrEqual(2000 + COMMIT_PAUSE_MS + 600);
  });

  it("real speech over the beeps is still more of the answer", () => {
    const x = beeps(8, 240);
    const v = voice(1.5);
    for (let i = 0; i < v.length; i++) x[RATE * 0.5 + i]! += v[i]!;
    const t = sentAt(levels(x, 0));
    expect(t).not.toBeNull();
    expect(t!).toBeGreaterThanOrEqual(2000 + COMMIT_PAUSE_MS - 100);
    expect(t!).toBeLessThan(ANSWER_MAX_MS);
  });
});
