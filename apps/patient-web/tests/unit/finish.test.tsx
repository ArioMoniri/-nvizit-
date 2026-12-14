import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import { DICTS } from "@/i18n";
import ctx from "../fixtures/context_session.json";
import summary from "../fixtures/summary.json";

vi.mock("@/lib/reset", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/lib/reset")>();
  return { ...mod, resetBooth: vi.fn(async () => undefined) };
});

const { resetBooth } = await import("@/lib/reset");
const { SessionRunner } = await import("@/booth/BoothApp");
const { StaffCall } = await import("@/components/StaffCall");

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown> | (() => Record<string, unknown>), extra: Record<string, unknown> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(extra).find((k) => url.endsWith(k));
    const body = key ? extra[key] : typeof state === "function" ? state() : state;
    return new Response(JSON.stringify(body), { status: key === "/staff-call" ? 202 : 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

beforeEach(() => {
  vi.mocked(resetBooth).mockClear();
});

describe("finish i18n group", () => {
  it("exists in every patient language with the same keys", () => {
    const keys = Object.keys(tr.finish).sort();
    for (const d of Object.values(DICTS)) expect(Object.keys(d.finish).sort()).toEqual(keys);
  });
});

describe("StaffCall: confirm sheet, then a status pill", () => {
  const accepted = { "/staff-call": { status: "accepted", called_at: "2026-12-10T09:00:00Z" } };

  it("asks first; 'Vazgeç' calls nobody", async () => {
    const calls = mockApi({}, accepted);
    render(<StaffCall sessionId="s1" />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    const sheet = screen.getByRole("dialog", { name: tr.finish.staffConfirmTitle });
    expect(calls).toHaveLength(0);
    await userEvent.click(within(sheet).getByRole("button", { name: tr.common.cancel }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Görevli çağır" })).toBeInTheDocument();
  });

  it("'Evet, çağır' alerts staff once and leaves a 'Görevli geliyor' pill", async () => {
    const calls = mockApi({}, accepted);
    render(<StaffCall sessionId="s1" />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    await userEvent.click(screen.getByRole("button", { name: tr.finish.staffConfirmYes }));
    expect(calls.map((c) => c.url)).toEqual(["/api/v1/sessions/s1/staff-call"]);
    expect(await screen.findByRole("dialog", { name: tr.common.callStaffTitle })).toHaveTextContent(tr.common.callStaffSent);
    await userEvent.click(screen.getByRole("button", { name: tr.common.callStaffBack }));
    const pill = screen.getByRole("button", { name: tr.finish.staffComing });
    expect(pill).toHaveClass("fin-staffpill--coming");
    // Tapping the pill again shows that staff already know; it does not call again by itself.
    await userEvent.click(pill);
    expect(screen.getByRole("dialog")).toHaveTextContent(tr.common.callStaffAlready);
    expect(calls).toHaveLength(1);
  });

  it("the pill stays while the screen stays, and clears when the session moves on", () => {
    const called = { at: "2026-12-10T09:00:00Z", reason: "patient_request" };
    const { rerender } = render(<StaffCall sessionId="s1" called={called} screen="summary" />);
    expect(screen.getByRole("button", { name: tr.finish.staffComing })).toBeInTheDocument();
    rerender(<StaffCall sessionId="s1" called={called} screen="summary" />);
    expect(screen.getByRole("button", { name: tr.finish.staffComing })).toBeInTheDocument();
    rerender(<StaffCall sessionId="s1" called={called} screen="readback" />);
    expect(screen.getByRole("button", { name: "Görevli çağır" })).toBeInTheDocument();
  });
});

describe("Readback: checklist, confirm, then sign", () => {
  it("'Dinle' reads the summary aloud to a typed session too (TTS only, nothing recorded); 'Durdur' stops it", async () => {
    const play = vi.fn().mockResolvedValue(undefined);
    const pause = vi.fn();
    vi.stubGlobal("Audio", function FakeAudio(this: Record<string, unknown>) {
      Object.assign(this, { play, pause, onended: null });
    });
    const state = { ...(await stateFixture("readback")), consents: ["health_data_processing", "ai_processing_cross_border"] };
    const calls = mockApi(state, { "/summary": summary, "/summary/tts": { clip_url: "/clips/x.mp3" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(screen.getByText(tr.readback.listenHint)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.readback.listen }));
    await waitFor(() => expect(play).toHaveBeenCalled());
    // The api reads its own copy of the summary: the booth sends no text, only asks for this session.
    const tts = calls.filter((c) => c.url.endsWith("/tts"));
    expect(tts.map((c) => c.url)).toEqual([`/api/v1/sessions/${sid}/summary/tts`]);
    expect(JSON.stringify(tts[0]?.body ?? {})).not.toContain(summary.readback_text_tr);
    expect(calls.some((c) => c.url.endsWith("/readback"))).toBe(false);
    await userEvent.click(await screen.findByRole("button", { name: tr.readback.listenStop }));
    expect(pause).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: tr.readback.listen })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("offers no 'Dinle' without the AI / abroad consent, and asks for no speech", async () => {
    const state = { ...(await stateFixture("readback")), consents: ["health_data_processing", "voice_recording"] };
    const calls = mockApi(state, { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(document.querySelector(".pw-readback-text")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: tr.readback.listen })).toBeNull();
    expect(screen.queryByText(tr.readback.listenHint)).toBeNull();
    expect(calls.some((c) => c.url.endsWith("/tts"))).toBe(false);
  });

  it("lists every answer, shows skipped ones as 'Atlandı', and keeps the pad off until 'Evet, doğru'", async () => {
    mockApi(await stateFixture("readback"), { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    const list = screen.getByRole("list", { name: tr.finish.answersTitle });
    expect(within(list).getByText("Göğüs ağrısı")).toBeInTheDocument();
    expect(within(list).getByText("Var, 2 gündür")).toBeInTheDocument();
    const smoking = within(list).getByText("Sigara").closest("li")!;
    expect(smoking).toHaveTextContent(tr.finish.skipped);

    const pad = screen.getByRole("img", { name: tr.readback.signLabel });
    expect(pad).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText(tr.finish.signHint)).toBeInTheDocument();
    expect(screen.getByText(tr.finish.legal)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.finish.undo })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: tr.finish.confirmYes }));
    expect(pad).not.toHaveAttribute("aria-disabled");
    // "Evet, doğru" is the patient saying the content is right.
    expect(screen.getByRole("checkbox", { name: tr.readback.attestContent })).toBeChecked();
  });

  it("'Düzeltmek istiyorum' offers a staff member (the summary is already approved) and edits nothing", async () => {
    const st = await stateFixture("readback");
    const calls = mockApi(() => st, { "/summary": summary, "/staff-call": { status: "accepted", called_at: "2026-12-10T09:00:00Z" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    await userEvent.click(screen.getByRole("button", { name: tr.finish.confirmFix }));
    expect(screen.getByText(tr.finish.fixBody)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: tr.readback.signLabel })).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(screen.getByRole("button", { name: tr.finish.fixCall }));
    await userEvent.click(screen.getByRole("button", { name: tr.finish.staffConfirmYes }));
    expect(calls.filter((c) => c.url.endsWith("/staff-call"))).toHaveLength(1);
    expect(calls.some((c) => c.url.includes("/summary/edits"))).toBe(false);
  });
});

describe("Summary", () => {
  it("shows skipped answers as 'Atlandı'", async () => {
    mockApi(await stateFixture("summary"), { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Ön görüşme özetiniz/ });
    expect(screen.getByRole("button", { name: /^Sigara/ })).toHaveTextContent(tr.finish.skipped);
  });
});

describe("Done: all set", () => {
  it("says what happens next, names the department, never a person, and rings the countdown around Kapat", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mockApi(await stateFixture("done"), { "/summary": summary, "/done": { visit_time: null, location_tr: "Kardiyoloji Polikliniği" } });
      render(<SessionRunner booth={booth} sessionId={sid} />);
      await screen.findByRole("heading", { level: 1, name: /Teşekkür/ });
      expect(screen.getByText(tr.finish.doneEyebrow)).toBeInTheDocument();
      expect(screen.getByText(tr.finish.doneLead("Kardiyoloji"))).toBeInTheDocument();
      await screen.findByText("Kardiyoloji Polikliniği");
      expect(screen.getByRole("region", { name: tr.finish.nextTitle })).toHaveTextContent("Kardiyoloji Polikliniği");
      const close = screen.getByRole("button", { name: "Kapat" });
      const ring = close.querySelector(".fin-ring");
      expect(ring).toHaveAttribute("aria-hidden", "true");
      expect(ring).toHaveTextContent("45");
      await act(async () => {
        // The countdown starts after the arrival sequence (DONE_LEAD_MS = 900).
        await vi.advanceTimersByTimeAsync(3_900);
      });
      expect(ring).toHaveTextContent("42");
      expect(Number(ring!.getAttribute("data-left"))).toBe(42);
      fireEvent.click(close);
      expect(resetBooth).toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });
});
