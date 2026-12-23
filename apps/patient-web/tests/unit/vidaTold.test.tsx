/**
 * Owner decision 202: the told confirmations are said by Vida, live, in his own on-prem voice. The api answers
 * the line's speech with `speaker: "vida"`; the stage then shows him speaking (his figure on video with his
 * mouth on the live audio's envelope, or his card by voice) while Viva listens. Viva's own lines are unchanged.
 */
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { envelopeFor, primeEnvelope, resetEnvelopes } from "@/lib/mouthEnvelope";
import { setVoiceLevel } from "@/lib/voiceClock";
import { Mascot } from "@/stage/Mascot";
import { MANIFEST, MOUTHS, colleagueFrame, type MascotSettings } from "@/stage/mascot";
import { mouthShape, trackAt, voiceMouthLevel } from "@/stage/MouthLayer";
import { heardVoice } from "@/stage/turn";

const settings: MascotSettings = { clips: true, penSound: false, penVolume: 0, rate: 1 };

/** A playing voice as the mouth reads it. */
function voice(t: number, src: string, over: Partial<HTMLAudioElement> = {}): HTMLAudioElement {
  return { paused: false, ended: false, readyState: 4, currentTime: t, currentSrc: src, src, ...over } as unknown as HTMLAudioElement;
}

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
    expect(heardVoice("vela", null, "vida")).toBe("vela");
  });
});

describe("Vida speaking a live line (stage/mascot colleagueFrame, stage/MouthLayer)", () => {
  afterEach(() => {
    resetEnvelopes();
    setVoiceLevel(null);
  });

  it("his still with his mouth over it while he says it live, his loops otherwise", () => {
    expect(colleagueFrame(true, settings, [], MANIFEST, true)).toMatchObject({ src: null, mouth: "colleague_idle", talking: true, still: MANIFEST.still.colleague });
    expect(colleagueFrame(false, settings, [], MANIFEST, true).talking).toBeUndefined();
    // His own pre-rendered lines keep his speaking loop, as before.
    expect(colleagueFrame(true, settings, [])).toMatchObject({ clip: "colleague_speaking", src: MANIFEST.clips.colleague_speaking.file });
    expect(colleagueFrame(true, settings, [], MANIFEST, false).mouth).toBeUndefined();
    expect(colleagueFrame(true, { ...settings, clips: false }, [], MANIFEST, true).mouth).toBeUndefined();
  });

  it("his mouth follows the live clip's envelope, and only while the voice sounds", async () => {
    const url = `/api/v1/clips/${"b".repeat(64)}.mp3?v=fp`;
    await primeEnvelope(url, (async () => new Response(JSON.stringify({ schema: 1, fps: 50, levels: "0000099999990000" }), { status: 200 })) as unknown as typeof fetch);
    expect(envelopeFor(url)).not.toBeNull();
    expect(voiceMouthLevel(voice(0.15, url))).toBe(9);
    expect(mouthShape(voiceMouthLevel(voice(0.15, url)), false)).toBe(2);
    expect(voiceMouthLevel(voice(0.02, url))).toBe(0);
    expect(voiceMouthLevel(voice(0.15, url, { paused: true }))).toBe(0);
    expect(voiceMouthLevel(voice(0.15, url, { readyState: 2 }))).toBe(0); // stalled: closed, never frozen open
    expect(voiceMouthLevel(voice(0.15, url, { ended: true }))).toBe(0);
  });

  it("before the envelope is decoded his mouth follows the live playback level", () => {
    setVoiceLevel(() => 0.3);
    expect(voiceMouthLevel(voice(0.5, "/api/v1/clips/live.mp3"))).toBeGreaterThan(4);
    setVoiceLevel(() => 0);
    expect(voiceMouthLevel(voice(0.5, "/api/v1/clips/live.mp3"))).toBe(0);
  });

  it("his mouth is drawn over his still and follows his head's track", () => {
    const t = MOUTHS.colleague_idle!;
    expect(t.sprites).toHaveLength(3);
    expect(trackAt(t, 0)).toEqual(t.track[0]);
    const { container } = render(<Mascot className="sg-col" frame={colleagueFrame(true, settings, [], MANIFEST, true)} />);
    const mouth = container.querySelector(".sg-mouth");
    expect(mouth).not.toBeNull();
    expect(mouth!.querySelectorAll("img")).toHaveLength(3);
    const loops = render(<Mascot className="sg-col" frame={colleagueFrame(true, settings, [])} />);
    expect(loops.container.querySelector(".sg-mouth")).toBeNull();
  });
});
