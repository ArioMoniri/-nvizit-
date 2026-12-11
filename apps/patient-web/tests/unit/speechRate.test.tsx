import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSpeech } from "@/chat/useSpeech";
import { useClip } from "@/hooks/useClip";
import { SPEECH_RATE, applySpeechRate } from "@/lib/speechRate";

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
