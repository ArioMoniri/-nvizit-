import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { podContext } from "@/booth/BoothApp";
import { sceneClip } from "@/stage/scene";
import { MANIFEST } from "@/stage/mascot";

/**
 * Owner decision (v1.0.1): the print scene always shows the drawn printer. No rendered printer plays, even
 * when the media pack ships printer clips with a fresh sha256.
 */
vi.mock("@/chat/useSpeech", () => ({
  useSpeech: () => ({ say: () => undefined, stop: () => undefined, speaking: null, progress: () => null, speakerOf: () => undefined }),
}));

const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e";
const STORY = { story_sha256: "e".repeat(64), text: "x", decision: null, can_decide: true, sentences: [{ n: 1, text: "Üç gündür başım ağrıyor.", fact_ids: ["onset"] }] };

async function printScene() {
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(STORY), { status: 200, headers: { "content-type": "application/json" } }));
  const st = { ...(await import("../fixtures/states/question_1.json")).default, screen: "story", question: null };
  const pres = Presentation.parse({ ui: { mode: "stage" }, mascot: { enabled: false, clips_enabled: true }, research: { enabled: false } });
  const { default: StageStory } = await import("@/stage/StageStory");
  const { container } = render(
    <I18nProvider lang="tr">
      <StageStory sessionId={SID} booth={podContext(pres, SID)} state={st as never} act={async () => true} refresh={async () => undefined} busy={false} mode="typed" voiceAllowed={false} consents={["health_data_processing", "ai_processing_cross_border"]} phrases={null} presentation={pres} />
    </I18nProvider>,
  );
  const stage = () => container.querySelector(".stg");
  await waitFor(() => expect(stage()?.getAttribute("data-scene")).toMatch(/gather|walk|print/));
  return stage;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("the print scene's printer", () => {
  it("is the drawn printer, with clips on and the shipped pack", async () => {
    const stage = await printScene();
    expect(screen.getByTestId("printer")).toBeInTheDocument();
    expect(document.querySelector(".sg-printer.is-clip")).toBeNull();
    expect(stage()?.hasAttribute("data-walkclip")).toBe(false);
    expect(stage()?.hasAttribute("data-atclip")).toBe(false);
  });
});

describe("no rendered printer ever plays", () => {
  const entry = { file: "/stage/clips/walk-to-printer.mp4", duration: 6.16, loop: null, paced: false };
  const fresh = (sha?: string) => ({
    ...MANIFEST,
    scenes: { ...MANIFEST.scenes, printer: { ...entry, sha256: sha }, walk_to_printer: { ...entry, sha256: sha }, at_printer: { ...entry, sha256: sha } },
  });

  for (const key of ["printer", "walk_to_printer", "at_printer"] as const) {
    it(`${key}: none from the shipped pack, none with a fresh sha256, none with no sha256`, () => {
      expect(sceneClip(key)).toBeNull();
      expect(sceneClip(key, fresh("f".repeat(64)))).toBeNull();
      expect(sceneClip(key, fresh())).toBeNull();
    });
  }

  it("leaves the other scene clips alone", () => {
    expect(sceneClip("notepad_show")).toEqual(MANIFEST.scenes?.notepad_show ?? null);
  });
});
