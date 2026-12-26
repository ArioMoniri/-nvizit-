import { afterEach, describe, expect, it, vi } from "vitest";
import { NO_NARRATIVE_MS, reportVoiceFailure, reportVoiceStall, resetVoiceReportsForTests } from "@/lib/voiceReport";

const settle = () => new Promise((r) => setTimeout(r, 0));

describe("#425: a voice that could not be heard is on the admin's kiosk-error page", () => {
  afterEach(() => {
    resetVoiceReportsForTests();
    vi.restoreAllMocks();
  });

  it("a stored clip that did not play: reported with the status the pod answered, once per half minute", async () => {
    const sent: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/booth/errors")) {
        sent.push(JSON.parse(String(init?.body)));
        return new Response(JSON.stringify({ reference: "B-7K2M" }), { status: 201 });
      }
      return new Response("", { status: 503 });
    });
    reportVoiceFailure("clip_unplayable", `/api/v1/clips/${"a".repeat(64)}.mp3?v=1`, "GET", null, true);
    reportVoiceFailure("clip_unplayable", `/api/v1/clips/${"b".repeat(64)}.mp3`, "GET", null, true);
    for (let i = 0; i < 5; i++) await settle();
    expect(sent).toEqual([{ error_class: "client", endpoint: `/api/v1/clips/${"a".repeat(64)}.mp3`, method: "GET", code: "clip_unplayable", status: 503 }]);
  });

  it("each cause is reported on its own", async () => {
    const codes: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      codes.push((JSON.parse(String(init?.body)) as { code: string }).code);
      return new Response("{}", { status: 201 });
    });
    reportVoiceFailure("audio_blocked", "/api/v1/tts", "POST", null);
    reportVoiceFailure("audio_silent", "/api/v1/tts", "POST", null);
    reportVoiceFailure("audio_blocked", "/api/v1/tts", "POST", null);
    for (let i = 0; i < 5; i++) await settle();
    expect(codes).toEqual(["audio_blocked", "audio_silent"]);
  });
});

describe("12-24 item D1: a voice that stalled on the way in is reported once per visit and code", () => {
  afterEach(() => {
    resetVoiceReportsForTests();
    vi.restoreAllMocks();
  });

  it("the contract: the stt path, GET, status 0, each code once per visit, again for the next visit", async () => {
    const sent: { endpoint: string; code: string; method: string; status: number; error_class: string }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      sent.push(JSON.parse(String(init?.body)));
      return new Response(JSON.stringify({ reference: "B-1" }), { status: 201 });
    });
    reportVoiceStall("voice_mic_unavailable", "s1");
    reportVoiceStall("voice_mic_unavailable", "s1");
    reportVoiceStall("voice_socket_failed", "s1");
    reportVoiceStall("voice_no_narrative", "s1");
    reportVoiceStall("voice_socket_failed", "s1");
    reportVoiceStall("voice_mic_unavailable", "s2");
    reportVoiceStall("voice_mic_unavailable", "");
    for (let i = 0; i < 5; i++) await settle();
    expect(sent.map((b) => `${b.code}@${b.endpoint}`)).toEqual([
      "voice_mic_unavailable@/api/v1/sessions/s1/stt",
      "voice_socket_failed@/api/v1/sessions/s1/stt",
      "voice_no_narrative@/api/v1/sessions/s1/stt",
      "voice_mic_unavailable@/api/v1/sessions/s2/stt",
    ]);
    expect(sent.every((b) => b.error_class === "client" && b.method === "GET" && b.status === 0)).toBe(true);
    expect(NO_NARRATIVE_MS).toBe(45_000);
  });

  it("a failed report never throws into the booth", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    expect(() => reportVoiceStall("voice_socket_failed", "s9")).not.toThrow();
    for (let i = 0; i < 5; i++) await settle();
  });
});
