import { afterEach, describe, expect, it, vi } from "vitest";
import { reportVoiceFailure, resetVoiceReportsForTests } from "@/lib/voiceReport";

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
