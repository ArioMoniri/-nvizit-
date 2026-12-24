import { describe, expect, it } from "vitest";
import { OPTIONS_AFTER_MS, optionsNow, optionsShown, voiceAsking } from "@/stage/optionsReveal";

/** Owner 2026-12-24: the answer options come once Viva has finished asking the question. */
describe("answer options after the question", () => {
  const base = { scriptDone: false, maySpeak: true, muted: false, typing: false };
  it("wait while she is still asking", () => {
    expect(optionsNow(base)).toBe(false);
    expect(voiceAsking("speaking")).toBe(true);
    expect(voiceAsking("colleague")).toBe(true);
    expect(optionsShown("q1", null, false)).toBe(false);
  });
  it("come when her voice and video are over, or at once on a barge-in (the script ends)", () => {
    expect(optionsNow({ ...base, scriptDone: true })).toBe(true);
  });
  it("never stall: no voice to wait for, muted, or typing", () => {
    expect(optionsNow({ ...base, maySpeak: false })).toBe(true);
    expect(optionsNow({ ...base, muted: true })).toBe(true);
    expect(optionsNow({ ...base, typing: true })).toBe(true);
    // No voice sounds (no clip, or it failed): the view shows them after this delay.
    expect(voiceAsking("hearing")).toBe(false);
    expect(OPTIONS_AFTER_MS).toBe(600);
  });
  it("stay once shown for the question (a replay does not hide them); the next question waits again", () => {
    expect(optionsShown("q1", "q1", false)).toBe(true);
    expect(optionsShown("q2", "q1", false)).toBe(false);
    expect(optionsShown(null, null, false)).toBe(true);
  });
});
