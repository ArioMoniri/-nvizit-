import { describe, expect, it } from "vitest";
import { clipKey, loadLineIndex, loadLineVideos, textKey } from "@/stage/lineVideos";
import { plan } from "@/stage/turn";

const SHA = "f71a3ea37d1c47966eb64b56c264ed2c2d9e97c6925be7dbc9cde234581787d8";

describe("lip-synced line videos", () => {
  it("keys a line the way the clip store does (sha256 of the spoken text)", async () => {
    expect(await textKey("Merhaba, hoş geldiniz! Ben Viva.")).toBe(SHA);
  });

  it("reads the key out of a clip address", () => {
    expect(clipKey(`/api/v1/clips/${SHA}.mp3`)).toBe(SHA);
    expect(clipKey("/api/v1/clips/fixture.mp3")).toBeNull();
    expect(clipKey(null)).toBeNull();
  });

  it("lists the pod's videos, and none where the folder is missing", async () => {
    const ok = (async () => new Response(JSON.stringify({ schema: 1, lines: { [SHA]: { duration_ms: 2720 }, bad: {} } }))) as typeof fetch;
    expect([...(await loadLineVideos(ok))]).toEqual([SHA]);
    const missing = (async () => new Response("<html>", { status: 404 })) as typeof fetch;
    expect((await loadLineVideos(missing)).size).toBe(0);
  });

  it("holds back a video made from a voice since regenerated (owner decision 110)", async () => {
    const OTHER = "a".repeat(64);
    const body = { schema: 1, lines: { [SHA]: { duration_ms: 2720, audio_sha256: "b".repeat(64) } }, stale: { [OTHER]: { duration_ms: 900 }, bad: {} } };
    const index = await loadLineIndex((async () => new Response(JSON.stringify(body))) as typeof fetch);
    expect([...index.lines]).toEqual([SHA]);
    expect([...index.stale]).toEqual([OTHER]);
    // An older index without the list holds nothing back.
    const older = await loadLineIndex((async () => new Response(JSON.stringify({ schema: 1, lines: {} }))) as typeof fetch);
    expect(older.stale.size).toBe(0);
  });

  it("gives the hand-over and return lines their videos", () => {
    const settings = { colleagueMode: "voice_only" as const, handoverLine: "H", returnLine: "R", bargeIn: true, handoverVideo: "/v/h.mp4", returnVideo: "/v/r.mp4" };
    const { steps } = plan([{ id: 1, text: "Q?", source: "followup", question: true }], settings, true, -1);
    const said = steps.flatMap((s) => (s.kind === "say" ? [[s.role, s.line.video ?? null]] : []));
    expect(said).toEqual([
      ["return", "/v/r.mp4"],
      ["handover", "/v/h.mp4"],
      ["line", null],
    ]);
  });
});
