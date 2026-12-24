import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { podContext } from "@/booth/BoothApp";

/**
 * The print scene's printer: the rendered printer scene (walk_to_printer / at_printer clips) when the media
 * pack has them, the drawn printer when it does not; never both at once.
 */
const pack: { clips: boolean } = { clips: false };
vi.mock("@/stage/scene", async (orig) => {
  const real = await orig<typeof import("@/stage/scene")>();
  return {
    ...real,
    sceneClip: (key: string) => (key === "walk_to_printer" || key === "at_printer" ? (pack.clips ? { file: `/media/${key}.mp4` } : null) : key === "printer" ? null : real.sceneClip(key as never)),
  };
});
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
  pack.clips = false;
  vi.restoreAllMocks();
});

describe("the print scene's printer", () => {
  it("is the drawn printer when the media pack has no printer scene", async () => {
    const stage = await printScene();
    expect(screen.getByTestId("printer")).toBeInTheDocument();
    expect(stage()?.hasAttribute("data-walkclip")).toBe(false);
  });

  it("is the rendered printer scene when the pack has its clips, and the drawn one stands down", async () => {
    pack.clips = true;
    const stage = await printScene();
    expect(stage()?.hasAttribute("data-walkclip")).toBe(true);
    expect(screen.queryByTestId("printer")).toBeNull();
    expect(document.querySelector(".sg-printer")).toBeNull();
  });
});

describe("which printer scene render may play", () => {
  it("never plays the first, turned-down render: the shipped pack's printer scenes give way to the drawn printer", async () => {
    const real = await vi.importActual<typeof import("@/stage/scene")>("@/stage/scene");
    expect(real.sceneClip("walk_to_printer")).toBeNull();
    expect(real.sceneClip("at_printer")).toBeNull();
  });

  it("plays a new render only when its entry names a sha256 that is not a retired one", async () => {
    const real = await vi.importActual<typeof import("@/stage/scene")>("@/stage/scene");
    const { MANIFEST } = await vi.importActual<typeof import("@/stage/mascot")>("@/stage/mascot");
    const entry = { file: "/stage/clips/walk-to-printer.mp4", duration: 6.16, loop: null, paced: false };
    const withSha = (sha?: string) => ({ ...MANIFEST, scenes: { ...MANIFEST.scenes, walk_to_printer: { ...entry, sha256: sha } } });
    expect(real.sceneClip("walk_to_printer", withSha())).toBeNull();
    expect(real.sceneClip("walk_to_printer", withSha([...real.RETIRED_PRINTER_SHAS][0]))).toBeNull();
    expect(real.sceneClip("walk_to_printer", withSha("f".repeat(64)))?.file).toBe(entry.file);
    // Other scenes are untouched.
    expect(real.sceneClip("notepad_show")).toEqual(MANIFEST.scenes?.notepad_show ?? null);
  });

  it("never plays a rendered printer object (the drawn printer only, owner v1.0.1), even with a fresh sha256", async () => {
    const real = await vi.importActual<typeof import("@/stage/scene")>("@/stage/scene");
    const { MANIFEST } = await vi.importActual<typeof import("@/stage/mascot")>("@/stage/mascot");
    const entry = { file: "/stage/clips/printer.mp4", duration: 4, loop: null, paced: false };
    expect(real.sceneClip("printer")).toBeNull();
    expect(real.sceneClip("printer", { ...MANIFEST, scenes: { ...MANIFEST.scenes, printer: { ...entry, sha256: "f".repeat(64) } } })).toBeNull();
    expect(real.sceneClip("printer", { ...MANIFEST, scenes: { ...MANIFEST.scenes, printer: entry } })).toBeNull();
  });
});
