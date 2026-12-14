import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { Milestone } from "@/components/Milestone";
import { StaffCall } from "@/components/StaffCall";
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

describe("StaffCall", () => {
  const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

  it("without a session: the help sign alone, with a Turkish line for staff", async () => {
    const { default: userEvent } = await import("@testing-library/user-event");
    const fetch = vi.spyOn(globalThis, "fetch");
    render(<StaffCall />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Hasta yardım istiyor");
    expect(dialog).toHaveTextContent("Lütfen elinizi kaldırın");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("with a session: alerts staff, then confirms on the sign and in the header", async () => {
    const { default: userEvent } = await import("@testing-library/user-event");
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(reply(202, { status: "accepted", called_at: "2026-12-10T09:00:00Z" }));
    render(<StaffCall sessionId="s1" />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    await userEvent.click(screen.getByRole("button", { name: "Evet, çağır" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Görevliye haber verdik, birazdan yanınızda olacak.");
    expect(dialog).toHaveTextContent("Hasta yardım istiyor");
    const [url, init] = fetch.mock.calls[0]!;
    expect(String(url)).toBe("/api/v1/sessions/s1/staff-call");
    expect(JSON.parse(String(init?.body))).toEqual({ reason: "patient_request" });
    expect(screen.getByRole("button", { name: "Görevli geliyor" })).toBeInTheDocument();
  });

  it("rate limited (429): still the sign, saying staff were already called", async () => {
    const { default: userEvent } = await import("@testing-library/user-event");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(reply(429, { error: { code: "rate_limited", message_tr: "Lütfen biraz bekleyin.", retryable: true } }));
    render(<StaffCall sessionId="s1" />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    await userEvent.click(screen.getByRole("button", { name: "Evet, çağır" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Görevliye zaten haber verdik");
  });

  it("a call already in the session state shows as called", () => {
    render(<StaffCall sessionId="s1" called={{ at: "2026-12-10T09:00:00Z", reason: "patient_request" }} />);
    expect(screen.getByRole("button", { name: "Görevli geliyor" })).toBeInTheDocument();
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
