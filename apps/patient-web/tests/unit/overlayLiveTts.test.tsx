import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * Question management (admin panel): a wording changed and signed in the panel has no clip of Viva yet, so the
 * api gives its question no clip URL and a new clip key. The booth then speaks exactly the new wording live
 * through the hospital's speech service, and never plays the old wording's clip. Once the clip is imported
 * ("Klip güncel"), the api gives its URL and the booth plays it with no live speech. Made-up wording.
 */
const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const NEW_TEXT = "Ağrınız kolunuza, çenenize, sırtınıza ya da omzunuza yayılıyor mu?";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function run(clip: string | null) {
  const plays: string[] = [];
  class FakeAudio {
    src = "";
    onended: (() => void) | null = null;
    onerror: (() => void) | null = null;
    addEventListener() {}
    removeEventListener() {}
    play() {
      plays.push(this.src);
      // Each clip finishes at once, so the turn's lines run through in order.
      queueMicrotask(() => this.onended?.());
      return Promise.resolve();
    }
    pause() {}
    removeAttribute() {
      this.src = "";
    }
  }
  vi.stubGlobal("Audio", FakeAudio);
  const state = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  state.consents = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
  state.question = { ...(state.question as Record<string, unknown>), text_tr: NEW_TEXT, text: NEW_TEXT, clip_url: clip, clip_sha256: "c".repeat(64) };
  const tts: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    if (url.endsWith("/tts")) {
      tts.push(body.text_tr);
      return json({ clip_url: `/live/${encodeURIComponent(body.text_tr)}`, speaker: "vela" });
    }
    if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  render(<SessionRunner booth={booth} sessionId={sid} />);
  await screen.findByText(/omzunuza/, { selector: ".pw-bubble__text" });
  return { plays, tts };
}

describe("a line changed in the admin panel", () => {
  it("plays live speech of exactly the new wording while it has no clip", async () => {
    const { plays, tts } = await run(null);
    await waitFor(() => expect(tts).toContain(NEW_TEXT));
    await waitFor(() => expect(plays).toContain(`/live/${encodeURIComponent(NEW_TEXT)}`));
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("plays its clip and no live speech once the clip is current", async () => {
    const { plays, tts } = await run("/api/v1/clips/new.mp3");
    await waitFor(() => expect(plays.some((p) => p.endsWith("/api/v1/clips/new.mp3"))).toBe(true));
    expect(tts).not.toContain(NEW_TEXT);
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
});
