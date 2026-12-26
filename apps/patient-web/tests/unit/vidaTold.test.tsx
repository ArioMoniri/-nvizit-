/**
 * Owner decision 202: the told confirmations are said by Vida, live, in his own on-prem voice. The api answers
 * the line's speech with `speaker: "vida"`; the stage then shows him speaking (his figure on video with his
 * mouth on the live audio's envelope where the booth has it, claude/av-sync #377; his card by voice) while
 * Viva listens. Viva's own lines are unchanged.
 */
import { describe, expect, it, vi } from "vitest";
import { heardVoice } from "@/stage/turn";

describe("who is heard for a told confirmation (stage/turn heardVoice)", () => {
  it("a line the api had Vida say live is his, whoever it was planned for", () => {
    expect(heardVoice("host", null, "vida")).toBe("colleague");
    expect(heardVoice("colleague", null, "vida")).toBe("colleague");
    expect(heardVoice("host", undefined, "vida")).toBe("colleague");
  });

  it("Viva's lines are unchanged: her own clip, her live voice, and Vela for what has no clip of hers", () => {
    expect(heardVoice("host", "/api/v1/clips/a.mp3", "viva")).toBe("host");
    expect(heardVoice("host", "/api/v1/clips/a.mp3", "vida")).toBe("host"); // her own clip stays hers
    expect(heardVoice("host", null, "viva")).toBe("host");
    expect(heardVoice("host", null, undefined)).toBe("host");
    expect(heardVoice("host", null, "vela")).toBe("vela");
    expect(heardVoice("colleague", null, undefined)).toBe("vela"); // a colleague line without his clip or voice
    // Decision 202 with hotfix 1.0.0a: a told confirmation with no video of Viva's is planned for Vela (`hostLine`),
    // but the api has Vida say it live: his voice is heard, so his card, never Vela's badge.
    expect(heardVoice("vela", null, "vida")).toBe("colleague");
  });
});

describe("his figure talks only while his audio sounds (chat/useSpeech `sounding`)", () => {
  it("is the line's id from its 'playing' event until it pauses or ends; null while it loads", async () => {
    const { act, renderHook, waitFor } = await import("@testing-library/react");
    const { useSpeech } = await import("@/chat/useSpeech");
    let el: HTMLAudioElement | null = null;
    // The player is asked to play and stays playing until its events say otherwise (jsdom plays nothing);
    // its events are dispatched as the browser fires them (the train listens with addEventListener, #425).
    const spy = vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
      el = this as HTMLAudioElement;
      return new Promise<void>(() => undefined);
    });
    const { result } = renderHook(() => useSpeech(true, "tr", false));
    act(() => result.current.say({ id: 7, text: "Anlattığınıza göre: Ateş: Evet. Doğru mu?", clip: "/clips/v.mp3" }));
    await waitFor(() => expect(el).not.toBeNull());
    expect(result.current.speaking).toBe(7);
    expect(result.current.sounding).toBeNull(); // asked to play, not heard yet: no mouth
    act(() => el!.dispatchEvent(new Event("playing")));
    expect(result.current.sounding).toBe(7);
    act(() => el!.dispatchEvent(new Event("pause")));
    expect(result.current.sounding).toBeNull();
    act(() => el!.dispatchEvent(new Event("playing")));
    act(() => el!.dispatchEvent(new Event("ended")));
    await waitFor(() => expect(result.current.sounding).toBeNull());
    spy.mockRestore();
  });
});
