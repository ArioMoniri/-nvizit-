import { describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { podContext } from "@/booth/BoothApp";
import type { WordTiming, WordTimingSource } from "@/stage/scene";

/** RB-61 with RB-64: while a sentence is read aloud at the table, word timings light the words read so far. */
vi.mock("@/hooks/usePcmRecorder", () => ({
  usePcmRecorder: () => ({ status: "recording", level: 0, start: async () => undefined, stop: () => null }),
}));
/** RB-64b: the voice as the read-back plays it: the sentence spoken and how far its clip has played. */
const voice: { speaking: number | null; at: number | null } = { speaking: null, at: null };
const quiet = () => undefined;
const position = () => voice.at;
vi.mock("@/chat/useSpeech", () => ({
  // `speakerOf` (owner decision 178): her read-back is her own voice, so her mouth moves with it.
  useSpeech: () => ({ say: quiet, stop: quiet, speaking: voice.speaking, progress: position, speakerOf: () => undefined }),
}));

const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e";
const STORY = { story_sha256: "c".repeat(64), text: "x", decision: null, can_decide: true, sentences: [{ n: 1, text: "Üç gündür başım ağrıyor.", fact_ids: ["onset"] }] };
const lit = () => screen.queryByTestId("story-words")?.querySelector(".is-now")?.textContent?.trim() ?? null;

describe("the read-aloud's word highlight", () => {
  it("follows the timings of the sentence being read, and shows the sentence whole without them", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(STORY), { status: 200, headers: { "content-type": "application/json" } }));
    let send: ((e: WordTiming) => void) | null = null;
    const takes: number[] = [];
    const words: WordTimingSource = {
      subscribe: (take, on) => {
        takes.push(take.n);
        send = on;
        return () => (send = null);
      },
    };
    const st = { ...(await import("../fixtures/states/question_1.json")).default, screen: "research", question: null };
    const pres = Presentation.parse({ ui: { mode: "stage" }, mascot: { enabled: false }, research: { enabled: true } });
    const { default: StageStory } = await import("@/stage/StageStory");
    render(
      <I18nProvider lang="tr">
        <StageStory sessionId={SID} booth={podContext(pres, SID)} state={st as never} act={async () => true} refresh={async () => undefined} busy={false} mode="typed" voiceAllowed={false} consents={["health_data_processing", "research"]} phrases={null} presentation={pres} words={words} />
      </I18nProvider>,
    );
    expect(await screen.findByText(STORY.sentences[0]!.text)).toBeInTheDocument();
    // The take subscribes in an effect after the story renders: waited for, not read at once (it raced in CI).
    await waitFor(() => expect(takes).toEqual([1]));
    expect(screen.queryByTestId("story-words")).toBeNull();
    act(() => {
      send?.({ word_index: 0, start_ms: 0, end_ms: 300 });
      send?.({ word_index: 1, start_ms: 320, end_ms: 700 });
    });
    const lit = screen.getByTestId("story-words");
    expect([...lit.querySelectorAll(".is-read")].map((n) => n.textContent?.trim())).toEqual(["Üç"]);
    expect(lit.querySelector(".is-now")?.textContent?.trim()).toBe("gündür");
  });

  it("on the story screen, lights the word the voice has reached, and the sentence whole while there is no clip position", async () => {
    try {
      vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(STORY), { status: 200, headers: { "content-type": "application/json" } }));
      voice.speaking = 1;
      voice.at = null;
      const st = { ...(await import("../fixtures/states/question_1.json")).default, screen: "story", question: null };
      const pres = Presentation.parse({ ui: { mode: "stage" }, mascot: { enabled: false }, research: { enabled: false } });
      const { default: StageStory } = await import("@/stage/StageStory");
      render(
        <I18nProvider lang="tr">
          <StageStory sessionId={SID} booth={podContext(pres, SID)} state={st as never} act={async () => true} refresh={async () => undefined} busy={false} mode="typed" voiceAllowed={false} consents={["health_data_processing", "ai_processing_cross_border"]} phrases={null} presentation={pres} />
        </I18nProvider>,
      );
      expect(await screen.findByText(STORY.sentences[0]!.text)).toBeInTheDocument();
      // Not playing yet: the sentence is marked whole, no word lit.
      await new Promise((r) => setTimeout(r, 150));
      expect(lit()).toBeNull();
      // Weights 1, 2, 2, 5 (10): the clip a quarter through is in "gündür", at 0.9 in "ağrıyor.".
      voice.at = 0.25;
      await waitFor(() => expect(lit()).toBe("gündür"));
      expect([...screen.getByTestId("story-words").querySelectorAll(".is-read")].map((n) => n.textContent?.trim())).toEqual(["Üç"]);
      voice.at = 0.9;
      await waitFor(() => expect(lit()).toBe("ağrıyor."));
    } finally {
      voice.speaking = null;
      voice.at = null;
    }
  });
});
