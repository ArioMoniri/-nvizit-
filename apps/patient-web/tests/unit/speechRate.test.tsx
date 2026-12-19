import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSpeech } from "@/chat/useSpeech";
import { useClip } from "@/hooks/useClip";
import { RATE_STEPS, SPEECH_RATE, SPEECH_RATE_KEY, applySpeechRate, getSpeechRate, setSpeechRate, slowDownOnce, stepSpeechRate, useSpeechRate } from "@/lib/speechRate";

/** Records the rate each clip actually starts at (the rate resets when `src` changes). */
function spyRates(): number[] {
  const rates: number[] = [];
  const original = HTMLMediaElement.prototype.play;
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    rates.push(this.playbackRate);
    return original.call(this);
  });
  return rates;
}

afterEach(() => vi.restoreAllMocks());

describe("speech rate", () => {
  it("is a brisk but calm pace, pitch kept", () => {
    expect(SPEECH_RATE).toBeGreaterThanOrEqual(1);
    expect(SPEECH_RATE).toBeLessThanOrEqual(1.25);
    const a = new Audio();
    applySpeechRate(a);
    expect(a.playbackRate).toBe(SPEECH_RATE);
    expect(a.defaultPlaybackRate).toBe(SPEECH_RATE);
    expect(a.preservesPitch).toBe(true);
  });

  it("question and summary clips play at the speech rate", async () => {
    const rates = spyRates();
    const { result } = renderHook(() => useClip());
    act(() => result.current.play(["/clips/a.mp3", "/clips/b.mp3"]));
    await waitFor(() => expect(rates.length).toBe(2));
    expect(rates).toEqual([SPEECH_RATE, SPEECH_RATE]);
  });

  it("the assistant's voice plays at the speech rate", async () => {
    const rates = spyRates();
    const { result } = renderHook(() => useSpeech(true, "tr", false));
    act(() => result.current.say({ id: 1, text: "Merhaba", clip: "/clips/c.mp3" }));
    await waitFor(() => expect(rates.length).toBe(1));
    expect(rates).toEqual([SPEECH_RATE]);
  });
});

describe("speech rate: 1.2x by default, slower or faster for this session (RB-31)", () => {
  it("defaults to 1.2x and offers stops from 0.8x to 1.6x", () => {
    expect(SPEECH_RATE).toBe(1.2);
    expect(getSpeechRate()).toBe(1.2);
    expect([...RATE_STEPS]).toEqual([0.8, 1.0, 1.2, 1.4, 1.6]);
  });

  it("a chosen rate is clamped to the stops, kept in sessionStorage and gone after the booth reset wipes it", () => {
    setSpeechRate(1.4);
    expect(getSpeechRate()).toBe(1.4);
    expect(window.sessionStorage.getItem(SPEECH_RATE_KEY)).toBe("1.4");
    setSpeechRate(9);
    expect(getSpeechRate()).toBe(1.6);
    setSpeechRate(0.1);
    expect(getSpeechRate()).toBe(0.8);
    setSpeechRate(Number.NaN);
    expect(getSpeechRate()).toBe(1.2);
    // A value somebody else wrote is never trusted as is.
    window.sessionStorage.setItem(SPEECH_RATE_KEY, "fast");
    expect(getSpeechRate()).toBe(1.2);
    window.sessionStorage.setItem(SPEECH_RATE_KEY, "1.4");
    window.sessionStorage.clear(); // what resetBooth() does between patients
    expect(getSpeechRate()).toBe(1.2);
  });

  it("stepping moves one stop and stays inside the range", () => {
    expect(stepSpeechRate(1)).toBe(1.4);
    expect(stepSpeechRate(1)).toBe(1.6);
    expect(stepSpeechRate(1)).toBe(1.6);
    for (let i = 0; i < 6; i++) stepSpeechRate(-1);
    expect(getSpeechRate()).toBe(0.8);
  });

  it("playbackRate is rate / baseRate with the pitch kept, on every engine's spelling of it", () => {
    const a = new Audio() as HTMLAudioElement & { webkitPreservesPitch?: boolean; mozPreservesPitch?: boolean };
    setSpeechRate(1.4);
    applySpeechRate(a);
    expect(a.playbackRate).toBeCloseTo(1.4);
    expect(a.defaultPlaybackRate).toBeCloseTo(1.4);
    expect(a.preservesPitch).toBe(true);
    expect(a.webkitPreservesPitch).toBe(true);
    expect(a.mozPreservesPitch).toBe(true);
    // A clip already rendered at 1.2x plays unstretched at the default.
    setSpeechRate(1.2);
    applySpeechRate(a, 1.2);
    expect(a.playbackRate).toBeCloseTo(1);
  });

  it("a change reaches the clip that is playing, without a restart", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
    const { result } = renderHook(() => useClip());
    act(() => result.current.play("/clips/a.mp3"));
    await waitFor(() => expect(play).toHaveBeenCalledTimes(1));
    const a = play.mock.contexts[0] as HTMLMediaElement;
    expect(a.playbackRate).toBeCloseTo(1.2);
    act(() => setSpeechRate(0.8));
    expect(a.playbackRate).toBeCloseTo(0.8);
    expect(a.preservesPitch).toBe(true);
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("the assistant's voice (stored clip or synthesised speech) follows the chosen rate", async () => {
    setSpeechRate(1.6);
    const rates = spyRates();
    const { result } = renderHook(() => useSpeech(true, "tr", false));
    act(() => result.current.say({ id: 1, text: "Merhaba", clip: "/clips/c.mp3" }));
    await waitFor(() => expect(rates.length).toBe(1));
    expect(rates[0]).toBeCloseTo(1.6);
  });

  it("useSpeechRate re-renders on a change", () => {
    const { result } = renderHook(() => useSpeechRate());
    expect(result.current).toBe(1.2);
    act(() => setSpeechRate(1.0));
    expect(result.current).toBe(1.0);
  });

  it("slows down one stop, once, when the patient asks to hear it again or did not understand", () => {
    expect(slowDownOnce()).toBe(true);
    expect(getSpeechRate()).toBe(1.0);
    expect(slowDownOnce()).toBe(false);
    expect(getSpeechRate()).toBe(1.0);
  });

  it("never slows down by itself after the patient chose a speed", () => {
    setSpeechRate(1.4, { chosen: true });
    expect(slowDownOnce()).toBe(false);
    expect(getSpeechRate()).toBe(1.4);
  });
});
