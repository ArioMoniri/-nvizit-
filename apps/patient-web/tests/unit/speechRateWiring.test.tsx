import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { ListenButton } from "@/screens/ReadbackScreen";
import { tr } from "@/i18n/tr";
import type { BoothContext } from "@/lib/schemas";
import { SPEECH_RATE, getSpeechRate, setSpeechRate, stepSpeechRate } from "@/lib/speechRate";
import ctx from "../fixtures/context_session.json";

/**
 * RB-31: where the speaking rate is wired into the screens (the store itself is in speechRate.test.tsx).
 * "Say it again" / "I did not understand" in the conversation slow the voice one stop, once; the summary
 * read aloud ("Dinle") starts at the session's rate with the pitch kept.
 */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

async function conversation() {
  const state = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  const posted: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") posted.push(url);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (url.includes("/interpret")) return json({ error: { code: "unavailable", message_tr: "Yok", retryable: true } }, 503);
    return json(state);
  });
  render(<SessionRunner booth={booth} sessionId={sid} />);
  await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
  return { posted, bubbles: () => document.querySelectorAll(".pw-bubble__text").length };
}

const say = async (words: string) => {
  const before = document.querySelectorAll(".pw-bubble__text").length;
  await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), `${words}{Enter}`);
  // The patient's own bubble and the booth's reply: the request was handled.
  await waitFor(() => expect(document.querySelectorAll(".pw-bubble__text").length).toBeGreaterThan(before + 1));
};

describe("the conversation slows the voice once when the patient asks", () => {
  it("'tekrar' (say it again): one stop slower, and not again on the next request", async () => {
    const { posted } = await conversation();
    expect(getSpeechRate()).toBe(SPEECH_RATE);
    await say("tekrar");
    expect(getSpeechRate()).toBe(1.0);
    await say("tekrar");
    await say("Ne demek?");
    expect(getSpeechRate()).toBe(1.0);
    expect(posted.filter((u) => u.endsWith("/answers"))).toHaveLength(0);
  });

  it("'Ne demek?' (I did not understand): one stop slower, once", async () => {
    await conversation();
    await say("Ne demek?");
    expect(getSpeechRate()).toBe(1.0);
    await say("Ne demek?");
    expect(getSpeechRate()).toBe(1.0);
  });

  it("never after the patient picked a speed themselves", async () => {
    await conversation();
    stepSpeechRate(1);
    expect(getSpeechRate()).toBe(1.4);
    await say("tekrar");
    await say("Ne demek?");
    expect(getSpeechRate()).toBe(1.4);
  });

  it("a request that is not about hearing (why do you ask) leaves the speed alone", async () => {
    await conversation();
    await say("ne alakası var");
    expect(getSpeechRate()).toBe(SPEECH_RATE);
  });
});

describe("'Dinle' reads the summary at the session's speaking rate", () => {
  /** What each clip started with: the rate resets when a source loads, so it is read at `play()`. */
  function started() {
    const clips: { rate: number; pitchKept: boolean }[] = [];
    const original = HTMLMediaElement.prototype.play;
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
      clips.push({ rate: this.playbackRate, pitchKept: this.preservesPitch === true });
      return original.call(this);
    });
    return clips;
  }
  const ttsOk = () => vi.spyOn(globalThis, "fetch").mockImplementation(async () => json({ clip_url: "/clips/x.mp3" }));

  it("starts at 1.2x by default, pitch kept", async () => {
    const clips = started();
    ttsOk();
    render(<ListenButton sessionId={sid} text="Bir cümle. İkinci cümle." />);
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(clips).toHaveLength(1));
    expect(clips[0]).toEqual({ rate: 1.2, pitchKept: true });
  });

  it("starts at the stop the patient picked (1.4x), pitch kept", async () => {
    setSpeechRate(1.4);
    const clips = started();
    ttsOk();
    render(<ListenButton sessionId={sid} text="Bir cümle. İkinci cümle." />);
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(clips).toHaveLength(1));
    expect(clips[0]).toEqual({ rate: 1.4, pitchKept: true });
  });
});
