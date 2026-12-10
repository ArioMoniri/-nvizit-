import { describe, expect, it } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { ProgressRing } from "@/components/ProgressRing";
import { LiveTranscript } from "@/components/LiveTranscript";
import { Milestone } from "@/components/Milestone";
import { CallBar } from "@/components/CallBar";
import { createPresenceStore } from "@/components/presence";
import { SessionState } from "@/lib/schemas";
import q1 from "../fixtures/states/question_1.json";

describe("ProgressRing", () => {
  it("is one accessible progressbar with section segments", () => {
    const { container } = render(
      <ProgressRing fill={{ story: 1, questions: 0.25, summary: 0 }} value={0.42} label="İlerleme" valueText="3 / yaklaşık 12 soru" />,
    );
    const bar = screen.getByRole("progressbar", { name: "İlerleme" });
    expect(bar).toHaveAttribute("aria-valuenow", "42");
    expect(bar).toHaveAttribute("aria-valuetext", "3 / yaklaşık 12 soru");
    expect(container.querySelectorAll(".pw-ring__seg")).toHaveLength(3);
    expect(container.querySelector('[data-section="story"]')).toHaveClass("is-done");
  });
});

describe("LiveTranscript", () => {
  it("styles final and partial words differently and lifts the newest word", () => {
    const { container } = render(<LiveTranscript finalText="İki gündür göğsümde" partial="ağrı var" live />);
    expect(container.querySelectorAll(".is-final")).toHaveLength(3);
    expect(container.querySelectorAll(".is-partial")).toHaveLength(2);
    expect(container.querySelector(".is-last")).toHaveTextContent("var");
    expect(container.querySelector("p")).toHaveTextContent("İki gündür göğsümde ağrı var");
  });

  it("no highlight once speaking stops", () => {
    const { container } = render(<LiveTranscript finalText="Tamam" partial="" live={false} />);
    expect(container.querySelector(".is-last")).toBeNull();
    expect(container.querySelector(".pw-live__caret")).toBeNull();
  });
});

describe("Milestone", () => {
  it("announces a completed section once when the id advances", () => {
    const { rerender } = render(<Milestone kind={null} id={0} />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    rerender(<Milestone kind="story" id={1} />);
    expect(screen.getByRole("status")).toHaveTextContent("Şikâyet kısmı tamam");
  });
});

describe("CallBar", () => {
  it("shows the assistant state, honest progress and gentle encouragement", () => {
    const state = SessionState.parse(q1);
    const store = createPresenceStore();
    render(<CallBar screen="question" state={state} store={store} busy={false} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuetext", "3 / yaklaşık 12 soru");
    expect(screen.getByText("Yaklaşık 6 dakika kaldı")).toBeInTheDocument();
    expect(screen.getByText("Güzel gidiyorsunuz.")).toBeInTheDocument();
    act(() => store.set({ state: "listening", level: 0.4 }));
    expect(screen.getByText("Sizi dinliyorum")).toBeInTheDocument();
  });

  it("thinks while an answer is in flight", () => {
    const state = SessionState.parse(q1);
    render(<CallBar screen="question" state={state} store={createPresenceStore()} busy />);
    expect(screen.getByRole("complementary")).toHaveAttribute("data-state", "thinking");
  });
});

describe("LanguageSelect", () => {
  it("shows the only language as a label, not a control that does nothing", async () => {
    const { LanguageSelect } = await import("@/components/Shell");
    render(<LanguageSelect languages={[{ code: "tr", name: "Türkçe" }]} value="tr" onChange={() => undefined} label="Hastanın dili" />);
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("radio")).toBeNull();
    expect(screen.getByText("Türkçe")).toBeInTheDocument();
  });
});
