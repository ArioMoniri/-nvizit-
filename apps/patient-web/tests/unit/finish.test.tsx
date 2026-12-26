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
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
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

describe("Readback: checklist, confirm, then sign", () => {
  it("'Dinle' reads the summary aloud to a typed session too (TTS only, nothing recorded); 'Durdur' stops it", async () => {
    const play = vi.fn().mockResolvedValue(undefined);
    const pause = vi.fn();
    vi.stubGlobal("Audio", function FakeAudio(this: Record<string, unknown>) {
      // An element's listeners, as every Audio has (the read-along waits for its metadata).
      Object.assign(this, { play, pause, onended: null, addEventListener: () => undefined, removeEventListener: () => undefined });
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

  it("'Düzeltmek istiyorum' says it cannot change here (the summary is already approved), calls nobody and edits nothing", async () => {
    const st = await stateFixture("readback");
    const calls = mockApi(() => st, { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    await userEvent.click(screen.getByRole("button", { name: tr.finish.confirmFix }));
    expect(screen.getByText(tr.finish.fixBody)).toBeInTheDocument();
    // The line signed in owner decision 162 (byte for byte): a correction goes to the doctor, nobody is called.
    expect(screen.getByText("Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz.")).toBeInTheDocument();
    expect(screen.queryByText(/görevli gelsin/i)).toBeNull();
    expect(screen.getByRole("img", { name: tr.readback.signLabel })).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("button", { name: /görevli/i })).toBeNull();
    const before = calls.length;
    await userEvent.click(screen.getByRole("button", { name: tr.finish.fixBack }));
    expect(calls.slice(before).filter((c) => c.body !== null)).toHaveLength(0);
    expect(calls.some((c) => c.url.includes("/summary/edits"))).toBe(false);
  });
});

describe("the correction line (owner decisions 162 and 165)", () => {
  const SIGNED = {
    tr: "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz.",
    en: "If there is something in your summary you would like to correct, you can tell your doctor at the examination.",
    ar: "إذا كان في ملخصكم شيء تودّون تصحيحه، فيمكنكم إخبار طبيبكم به أثناء الفحص.",
    ru: "Если в сводке есть что-то, что Вы хотите исправить, Вы можете сказать об этом врачу на приёме.",
  } as const;

  it("every language is signed, byte for byte; a language switched off shows nothing, never the Turkish", async () => {
    const { FIX_DOCTOR_SIGNED, fixDoctorLine } = await import("@/screens/ReadbackScreen");
    expect(FIX_DOCTOR_SIGNED).toEqual({ tr: true, en: true, ar: true, ru: true });
    for (const lang of ["tr", "en", "ar", "ru"] as const) {
      expect(DICTS[lang].finish.fixDoctor).toBe(SIGNED[lang]);
      expect(fixDoctorLine(lang)).toBe(SIGNED[lang]);
      // Unsigned text is refused.
      expect(fixDoctorLine(lang, { ...FIX_DOCTOR_SIGNED, [lang]: false })).toBeNull();
    }
  });

  for (const lang of ["en", "ar", "ru"] as const) {
    it(`a patient in ${lang} sees the line signed for ${lang} (not the Turkish)`, async () => {
      const st = { ...(await stateFixture("readback")), language: lang };
      mockApi(() => st, { "/summary": summary });
      render(<SessionRunner booth={booth} sessionId={sid} />);
      await userEvent.click(await screen.findByRole("button", { name: DICTS[lang].finish.confirmFix }));
      expect(screen.getByText(DICTS[lang].finish.fixBody)).toBeInTheDocument();
      expect(screen.getByText(SIGNED[lang])).toBeInTheDocument();
      expect(screen.queryByText(SIGNED.tr)).toBeNull();
    });
  }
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
