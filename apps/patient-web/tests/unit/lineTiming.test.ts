import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { bindLineTiming, clipIdOf, lastLine, lineStarted, recordTiming, reportLine, resetLineTiming, setLineItem, wordingId } from "@/lib/lineTiming";

/** RB-57: the booth's line timings and line reports: ids and milliseconds only, never the words. */
const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c";
const SHA = "a".repeat(64);
let posts: Array<{ url: string; body: Record<string, unknown> }> = [];

beforeEach(() => {
  posts = [];
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      posts.push({ url, body: JSON.parse(String(init.body ?? "{}")) as Record<string, unknown> });
      const reported = url.endsWith("/line-reports");
      return new Response(JSON.stringify(reported ? { reported: true } : { accepted: 1 }), { status: reported ? 201 : 202, headers: { "Content-Type": "application/json" } });
    }),
  );
  resetLineTiming();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("line timings (RB-57)", () => {
  it("reads a clip id from its address and none from a live line", () => {
    expect(clipIdOf(`/api/v1/clips/${SHA}.mp3`)).toBe(SHA);
    expect(clipIdOf("blob:https://booth/1")).toBeNull();
    expect(clipIdOf(null)).toBeNull();
  });

  it("computes the same wording id as the traces (first 16 hex of the sha256 of the words)", async () => {
    expect(await wordingId("abc")).toBe("ba7816bf8f01cfea");
  });

  it("sends nothing without a session, and batches samples with the question on screen", async () => {
    recordTiming({ route: "stt", ms: 300 });
    await vi.advanceTimersByTimeAsync(5000);
    expect(posts).toEqual([]);
    bindLineTiming(SID);
    setLineItem("chest_pain_present");
    recordTiming({ route: "stt", ms: 300.4 });
    recordTiming({ route: "stt", ms: 999_999 });
    await vi.advanceTimersByTimeAsync(5000);
    expect(posts).toHaveLength(1);
    expect(posts[0]!.url).toContain(`/sessions/${SID}/timings`);
    expect(posts[0]!.body).toEqual({ samples: [{ route: "stt", ms: 300, item_id: "chest_pain_present" }] });
  });

  it("times a line to its first audio and remembers it for a report", async () => {
    bindLineTiming(SID);
    setLineItem("fever_present");
    const heard = lineStarted("Ateşiniz var mı?", `/api/v1/clips/${SHA}.mp3`);
    heard("viva");
    heard("viva"); // a second "playing" of the same line is not counted again
    // The wording id is a digest (async), then the batch waits for its timer.
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(5000);
      expect(posts.length).toBeGreaterThan(0);
    });
    const samples = posts.flatMap((p) => (p.body.samples as Array<Record<string, unknown>>) ?? []);
    expect(samples).toHaveLength(1);
    expect(samples[0]).toMatchObject({ route: "clip", cached: true, clip_id: SHA, speaker: "viva", item_id: "fever_present" });
    expect(samples[0]!.wording_id).toMatch(/^[a-f0-9]{16}$/);
    expect(JSON.stringify(samples)).not.toContain("Ateş");
    expect(lastLine()).toMatchObject({ clip: SHA, live: false, speaker: "viva", item_id: "fever_present" });
  });

  it("reports the last line with a short note, and the question's speaker when the line had none", async () => {
    bindLineTiming(SID);
    setLineItem("onset");
    lineStarted("Ne zamandır var?", null);
    expect(await reportLine("pronunciation", "  biraz bozuk  ", "vela")).toBe(true);
    const sent = posts.find((p) => p.url.endsWith("/line-reports"))!.body;
    expect(sent).toMatchObject({ category: "pronunciation", item_id: "onset", clip_id: null, live: true, speaker: "vela", note: "biraz bozuk" });
    bindLineTiming(null);
    expect(await reportLine("other", "")).toBe(false);
  });
});
