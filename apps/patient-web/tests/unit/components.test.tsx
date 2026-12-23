import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Milestone } from "@/components/Milestone";
import { ChatProgress } from "@/chat/ChatHeader";
import { SessionState } from "@/lib/schemas";
import q1 from "../fixtures/states/question_1.json";

describe("Milestone", () => {
  it("announces a completed section once when the id advances", () => {
    const { rerender } = render(<Milestone kind={null} id={0} />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    rerender(<Milestone kind="questions" id={1} />);
    expect(screen.getByRole("status")).toHaveTextContent("Sorular bitti");
  });
});

describe("ChatProgress", () => {
  it("shows sections, never a percent and never a question total (Sim review r14 m14)", () => {
    const state = SessionState.parse(q1);
    render(<ChatProgress state={state} />);
    const list = screen.getByRole("list", { name: "İlerleme" });
    expect(list).toHaveTextContent("Sorular");
    expect(list).not.toHaveTextContent("4/12");
    expect(list).not.toHaveTextContent("%");
    expect(list.querySelector('[data-section="story"]')).toHaveClass("is-done");
    expect(screen.queryByText("Birkaç soru kaldı")).toBeNull();
  });

  it("says a few questions are left near the end", () => {
    const state = SessionState.parse({ ...q1, progress: { answered: 10, estimated_total: 12, fraction: 0.83 } });
    render(<ChatProgress state={state} />);
    expect(screen.getByText("Birkaç soru kaldı")).toBeInTheDocument();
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
