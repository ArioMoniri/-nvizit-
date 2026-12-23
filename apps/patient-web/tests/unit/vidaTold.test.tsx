/**
 * Owner decision 202: the told confirmations are said by Vida, live, in his own on-prem voice. The api answers
 * the line's speech with `speaker: "vida"`; the stage then shows him speaking (his figure on video with his
 * mouth on the live audio's envelope where the booth has it, claude/av-sync #377; his card by voice) while
 * Viva listens. Viva's own lines are unchanged.
 */
import { describe, expect, it } from "vitest";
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
    expect(heardVoice("vela", null, "vida")).toBe("vela");
  });
});
