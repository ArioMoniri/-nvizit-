import { describe, expect, it, vi } from "vitest";
import { act, configure, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import { sentenceAt, sentenceBounds, splitSentences } from "@/lib/readAlong";
import { charAt, estimate, sentenceStartMs } from "@/lib/charAlign";
import ctx from "../fixtures/context_session.json";
import summary from "../fixtures/summary.json";

const { SessionRunner } = await import("@/booth/BoothApp");
// The highlight follows a frame loop: give it time on a busy test machine.
configure({ asyncUtilTimeout: 4000 });
const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const text = summary.readback_text_tr;

describe("readAlong: sentences and their estimated times", () => {
  it("splits at sentence ends and keeps every character (the text on screen is unchanged)", () => {
    const parts = splitSentences(text);
    expect(parts).toHaveLength(5);
    expect(parts.join("")).toBe(text);
    expect(parts[0]).toBe("İki gündür göğsümde baskı gibi bir ağrı var. ");
    expect(parts[3]!.trim()).toBe("Bugün 100 miligram aspirin aldım.");
  });

  it("does not split inside numbers, and keeps a last sentence without a full stop", () => {
    expect(splitSentences("Ateşim 38.5 derece. Öksürük var")).toEqual(["Ateşim 38.5 derece. ", "Öksürük var"]);
    expect(splitSentences("Ne zaman? Dün! Sonra… bugün.")).toEqual(["Ne zaman? ", "Dün! ", "Sonra… ", "bugün."]);
    expect(splitSentences("")).toEqual([]);
    expect(splitSentences("Tek cümle")).toEqual(["Tek cümle"]);
  });

  it("gives each sentence a share of the clip by its length, in order, covering the whole clip", () => {
    const parts = ["Kısa. ", "Bu cümle öncekinden çok daha uzun bir cümledir. "];
    const b = sentenceBounds(parts);
    expect(b[0]).toBe(0);
    expect(b[b.length - 1]).toBe(1);
    expect(b[2]! - b[1]!).toBeGreaterThan(b[1]! - b[0]!);
  });

  it("finds the sentence being spoken from the playback time", () => {
    const parts = splitSentences(text);
    expect(sentenceAt(0, 20, parts)).toBe(0);
    expect(sentenceAt(19.9, 20, parts)).toBe(4);
    expect(sentenceAt(25, 20, parts)).toBe(4);
    const mid = [0, 4, 8, 12, 16].map((t) => sentenceAt(t, 20, parts));
    expect(mid).toEqual([...mid].sort((a, b) => a - b)); // never goes back
    expect(sentenceAt(3, Number.NaN, parts)).toBe(0); // duration unknown yet: the first sentence
  });
});

/** A clip the test drives by hand: duration, currentTime, and the media events the booth listens to. */
class FakeClip {
  static last: FakeClip | null = null;
  duration = 20;
  currentTime = 0;
  paused = true;
  ended = false;
  playbackRate = 1;
  onended: (() => void) | null = null;
  onpause: (() => void) | null = null;
  constructor(public src: string) {
    FakeClip.last = this;
  }
  addEventListener() {}
  play = vi.fn(async () => {
    this.paused = false;
  });
  pause = vi.fn(() => {
    this.paused = true;
    this.onpause?.();
  });
  at(t: number) {
    this.currentTime = t;
  }
  end() {
    this.ended = true;
    this.paused = true;
    this.onended?.();
  }
}

function mockApi() {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const body = url.endsWith("/summary")
      ? summary
      : url.endsWith("/tts")
        ? { clip_url: "/clips/x.mp3" }
        : { ...(await import("../fixtures/states/readback.json")).default, consents: ["health_data_processing", "ai_processing_cross_border"] };
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
}

const current = () => document.querySelectorAll('.pw-readback-text [aria-current="true"]');
/** The sentence a letter of the read-back is in. */
const sentenceOf = (char: number) => {
  let at = 0;
  return splitSentences(text).findIndex((x) => (at += x.length) > char);
};

async function listen() {
  vi.stubGlobal("Audio", FakeClip);
  mockApi();
  render(<SessionRunner booth={booth} sessionId={sid} />);
  await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
  expect(current()).toHaveLength(0); // nothing highlighted before "Dinle"
  await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
  await waitFor(() => expect(FakeClip.last?.play).toHaveBeenCalled());
  return FakeClip.last!;
}

describe("Readback 'Dinle': the letters being read are lit and followed", () => {
  it("marks the sentence and the word being said, and moves with the playback time", async () => {
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    const clip = await listen();
    await waitFor(() => expect(current()).toHaveLength(1));
    expect(current()[0]).toHaveTextContent("İki gündür göğsümde baskı gibi bir ağrı var.");
    expect(current()[0]).toHaveClass("pw-readalong--current");
    act(() => clip.at(19.5));
    await waitFor(() => expect(current()[0]).toHaveTextContent("Ağrıyla birlikte terleme oluyor."));
    expect(current()).toHaveLength(1);
    // The guide keeps the line in view (centred, smoothly when motion is allowed).
    expect(scroll).toHaveBeenLastCalledWith({ block: "center", behavior: "smooth" });
    // The text itself is unchanged, and nothing is announced while it moves.
    expect(document.querySelector(".pw-readback-text")).toHaveTextContent(text);
    expect(document.querySelector(".pw-readback-text")?.closest("[aria-live]")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("lights the letters the voice has reached (estimated from the clip's length without a timing file)", async () => {
    const clip = await listen();
    const timing = estimate(text, 20_000);
    act(() => clip.at(3.3));
    const want = charAt(timing, 3300);
    await waitFor(() => expect(document.querySelector(".pw-ra-letters")?.textContent?.[0]).toBe(text[want]));
    const word = document.querySelector("[data-ra-cur]")!;
    expect(text.slice(0, want + 1)).toContain(word.textContent!.slice(0, 1));
    expect(document.querySelector(".pw-listen")).toHaveAttribute("data-readalong-source", "estimated");
    vi.unstubAllGlobals();
  });

  it("'Durdur' pauses where the voice is; 'Dinle' goes on from there", async () => {
    const clip = await listen();
    act(() => clip.at(8));
    const at8 = splitSentences(text)[sentenceOf(charAt(estimate(text, 20_000), 8000))]!;
    await waitFor(() => expect(current()[0]).toHaveTextContent(at8.trim()));
    const was = current()[0]!.textContent;
    await userEvent.click(await screen.findByRole("button", { name: tr.readback.listenStop }));
    expect(clip.pause).toHaveBeenCalled();
    expect(current()[0]).toHaveTextContent(was!.trim());
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    expect(clip.play).toHaveBeenCalledTimes(2);
    expect(clip.currentTime).toBe(8);
    vi.unstubAllGlobals();
  });

  it("a tap on a sentence reads again from there", async () => {
    const clip = await listen();
    act(() => clip.at(15));
    await waitFor(() => expect(current()).toHaveLength(1));
    const sentences = document.querySelectorAll('.pw-readback-text [role="button"]');
    expect(sentences).toHaveLength(5);
    await userEvent.click(sentences[1]!);
    const timing = estimate(text, 20_000);
    const first = splitSentences(text)[0]!.length;
    expect(clip.currentTime).toBeCloseTo((sentenceStartMs(timing, first) - 60) / 1000, 3);
    // the voice goes on from just before the sentence: it is lit as soon as its first letter is said
    act(() => clip.at(clip.currentTime + 0.1));
    await waitFor(() => expect(current()[0]).toHaveTextContent(splitSentences(text)[1]!.trim()));
    expect(screen.getByText(tr.readback.fromHereHint)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("ends the highlight when the clip ends", async () => {
    const clip = await listen();
    await waitFor(() => expect(current()).toHaveLength(1));
    act(() => clip.end());
    await waitFor(() => expect(current()).toHaveLength(0));
    expect(screen.getByRole("button", { name: tr.readback.listen })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("under reduced motion the view jumps instead of gliding", async () => {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) =>
        ({ matches: query.includes("prefers-reduced-motion"), media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false }) as MediaQueryList,
    );
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    const clip = await listen();
    act(() => clip.at(10));
    await waitFor(() => expect(scroll).toHaveBeenCalled());
    expect(scroll).toHaveBeenLastCalledWith({ block: "center", behavior: "auto" });
    vi.unstubAllGlobals();
  });
});
