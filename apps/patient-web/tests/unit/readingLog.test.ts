import { describe, expect, it, vi } from "vitest";
import { dropReadings, heldReadings, joinReadings, startReading, type Reading } from "@/lib/readingLog";

/** The text's hash is made off the main path (Web Crypto): wait for what is held. */
const held = (sid: string, n: number) => vi.waitFor(() => expect(heldReadings(sid)).toHaveLength(n));

describe("readingLog: research reading data, held until the patient joins", () => {
  it("holds a reading in memory, then sends it with the withdrawal code once the patient joins", async () => {
    const sid = "s-join";
    const r = startReading(sid, { screen: "question", wordingId: "line", text: "Ateşiniz var mı?", sentences: 1 }, "provider");
    r.pause(0);
    r.resume(0);
    r.fromHere(0);
    r.end({ completed: true, playedMs: 2100, durationMs: 2000, rate: 1.2 });
    await held(sid, 1);
    const kept = heldReadings(sid)[0]!;
    expect(kept).toMatchObject({ screen: "question", alignment_source: "provider", completed: true, pauses: 1, from_here: [0], rate: 1.2, duration_ms: 2000 });
    expect(kept.text_sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(kept.events.map((e) => e[0])).toEqual(["play", "pause", "resume", "from_here", "end"]);
    const send = vi.fn<(code: string, r: Reading[]) => Promise<{ stored: number }>>(async () => ({ stored: 1 }));
    expect(await joinReadings(sid, "K7QM-2XRP-9DTA", send)).toBe(1);
    expect(send).toHaveBeenCalledWith("K7QM-2XRP-9DTA", [kept]);
    expect(heldReadings(sid)).toHaveLength(0);
    // after joining, a reading goes as it ends
    startReading(sid, { screen: "passage", wordingId: "passage:everyday-1", text: "Bir.", sentences: 1 }, "estimated").end({ completed: false, playedMs: 10, durationMs: null, rate: null });
    await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  });

  it("drops everything when the patient declines, and keeps nothing after", async () => {
    const sid = "s-decline";
    startReading(sid, { screen: "consent", wordingId: "consent:research", text: "Metin.", sentences: 1 }, "estimated").end({ completed: true, playedMs: 1, durationMs: 1, rate: 1 });
    await held(sid, 1);
    dropReadings(sid);
    expect(heldReadings(sid)).toHaveLength(0);
    startReading(sid, { screen: "consent", wordingId: "consent:research", text: "Metin.", sentences: 1 }, "estimated").end({ completed: true, playedMs: 1, durationMs: 1, rate: 1 });
    await new Promise((r) => setTimeout(r, 50));
    expect(heldReadings(sid)).toHaveLength(0);
  });

  it("never hashes the patient's own words or a line spoken live", async () => {
    const sid = "s-own";
    startReading(sid, { screen: "readback", wordingId: "readback", text: "Göğsümde baskı var.", sentences: 1 }, "provider").end({ completed: true, playedMs: 1, durationMs: 1, rate: 1 });
    startReading(sid, { screen: "question", wordingId: "line", text: "Göğsünüzdeki baskı ne zaman başladı?", sentences: 1, hash: false }, "none").end({ completed: true, playedMs: 1, durationMs: 1, rate: 1 });
    await held(sid, 2);
    const own = heldReadings(sid);
    expect(own.every((r) => r.text_sha256 === null)).toBe(true);
    // and nothing but ids, hashes and counts leaves the page
    expect(JSON.stringify(own)).not.toContain("baskı");
    dropReadings(sid);
  });
});
