import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { StoryView } from "@/lib/schemas";
import { podContext } from "@/booth/BoothApp";

/** The end summary as a printed report: its department, its sections and (owner decision) the patient's own questions. */
vi.mock("@/chat/useSpeech", () => ({
  useSpeech: () => ({ say: () => undefined, stop: () => undefined, speaking: null, progress: () => null, speakerOf: () => undefined }),
}));

const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e";
const BASE = { story_sha256: "d".repeat(64), text: "x", decision: null, can_decide: true, sentences: [{ n: 1, text: "Üç gündür başım ağrıyor.", fact_ids: ["onset"] }] };
const DEPT = { code: "NEU", name_tr: "Nöroloji", names: { en: "Neurology" } };

async function show(story: object, lang: "tr" | "en" = "tr", extra: object = {}) {
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(story), { status: 200, headers: { "content-type": "application/json" } }));
  const st = { ...(await import("../fixtures/states/question_1.json")).default, screen: "story", question: null, booked_department: DEPT, ...extra };
  const pres = Presentation.parse({ ui: { mode: "stage" }, mascot: { enabled: false }, research: { enabled: false } });
  const { default: StageStory } = await import("@/stage/StageStory");
  render(
    <I18nProvider lang={lang}>
      <StageStory sessionId={SID} booth={podContext(pres, SID)} state={st as never} act={async () => true} refresh={async () => undefined} busy={false} mode="typed" voiceAllowed={false} consents={["health_data_processing", "ai_processing_cross_border"]} phrases={null} presentation={pres} />
    </I18nProvider>,
  );
  await screen.findByText(BASE.sentences[0]!.text);
}

afterEach(() => vi.restoreAllMocks());

describe("the end summary report", () => {
  it("shows the patient's questions for the doctor under their own heading, word for word as stored", async () => {
    const asks = ["bu ciddi mi", "İlacımı bırakmalı mıyım?"];
    await show({ ...BASE, patient_questions: asks });
    const box = screen.getByTestId("story-questions");
    expect(within(box).getByRole("heading").textContent).toBe("Doktorunuza sorularınız");
    expect(within(box).getAllByRole("listitem").map((li) => li.textContent)).toEqual(asks);
  });

  it("heads the questions in the visit's language", async () => {
    await show({ ...BASE, patient_questions: ["Is it serious?"] }, "en");
    expect(within(screen.getByTestId("story-questions")).getByRole("heading").textContent).toBe("Your questions for the doctor");
    expect(screen.getByTestId("story-department").textContent).toContain("Neurology");
  });

  it("heads them for a relative typing for the patient with the owner's proxy form", async () => {
    await show({ ...BASE, patient_questions: ["Ameliyat gerekir mi"] }, "tr", { informant: "proxy" });
    expect(within(screen.getByTestId("story-questions")).getByRole("heading").textContent).toBe("Doktora sorularınız");
  });

  it("has no questions section when there are none, and reads an older api without the field", async () => {
    await show(BASE);
    expect(screen.queryByTestId("story-questions")).toBeNull();
    expect(screen.getByTestId("story-department").textContent).toContain("Nöroloji");
    expect(screen.getByText("Anlattıklarınız")).toBeInTheDocument();
    expect(StoryView.parse(BASE).patient_questions).toEqual([]);
  });
});
