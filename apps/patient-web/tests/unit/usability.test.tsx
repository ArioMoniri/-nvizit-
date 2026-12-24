import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";
import summary from "../fixtures/summary.json";

vi.mock("@/lib/reset", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/lib/reset")>();
  return { ...mod, resetBooth: vi.fn(async () => undefined) };
});

const { resetBooth } = await import("@/lib/reset");
const { BoothApp, SessionRunner } = await import("@/booth/BoothApp");
const { useIdle, PATIENT_IDLE_MS, STAFF_IDLE_MS, IDLE_WARN_MS } = await import("@/hooks/useKiosk");
const { IdleWarning } = await import("@/booth/BoothApp");
const { doneAnnouncement, DONE_RESET_S } = await import("@/screens/DoneScreen");
const { normalizeProtocolNo } = await import("@/screens/IdentityScreen");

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

describe("numbers in the patient's own words (tr-TR, range)", () => {
  async function renderNumber(min: number | null, max: number | null) {
    const q2 = await stateFixture("question_2");
    (q2.question as Record<string, unknown>).min = min;
    (q2.question as Record<string, unknown>).max = max;
    const calls = mockApi(q2);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    return calls;
  }
  const say = async (text: string) => userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), `${text}{Enter}`);
  const texts = () => [...document.querySelectorAll(".pw-bubble__text")].map((e) => e.textContent);
  const last = () => texts().at(-1);

  it("reads 1.000 as one thousand and takes it at once (a direct answer), with a receipt", async () => {
    const calls = await renderNumber(0, 5000);
    await say("1.000");
    await vi.waitFor(() => expect(calls.filter((c) => c.url.endsWith("/answers")).map((c) => c.body)).toEqual([expect.objectContaining({ value: 1000 })]));
    expect(screen.queryByText(/Yani 1000/)).toBeNull();
  });

  it("out of range or ambiguous: asked again kindly, never guessed or submitted", async () => {
    const calls = await renderNumber(0, 1000);
    await say("10000");
    await screen.findByText(/1000 miligram arasında bir sayı/, { selector: ".pw-bubble__text" });
    await say("2.5");
    await vi.waitFor(() => expect(texts().some((x) => /tam anlayamadım/.test(x ?? ""))).toBe(true));
    // The question is still on screen: never asked again word for word (sim r4 R4-M1).
    expect(last()).toMatch(/tam anlayamadım/);
    expect(texts().filter((x) => /aspirin/.test(x ?? ""))).toHaveLength(1);
    expect(calls.filter((c) => c.url.endsWith("/answers"))).toHaveLength(0);
  });
});

describe("multi-choice 'Hiçbiri' is exclusive", () => {
  it("choosing it clears the others and choosing another clears it", async () => {
    const calls = mockApi(await stateFixture("question_3"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const group = await screen.findByRole("group", { name: /hangileri/ });
    const btn = (n: string) => within(group).getByRole("button", { name: n });
    await userEvent.click(btn("Terleme"));
    await userEvent.click(btn("Bulantı"));
    await userEvent.click(btn("Hiçbiri"));
    expect(btn("Hiçbiri")).toHaveAttribute("aria-pressed", "true");
    expect(btn("Terleme")).toHaveAttribute("aria-pressed", "false");
    expect(btn("Bulantı")).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(btn("Terleme"));
    expect(btn("Hiçbiri")).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(btn("Hiçbiri"));
    await userEvent.click(screen.getByRole("button", { name: "Tamam" }));
    expect(calls.find((c) => c.url.endsWith("/answers"))?.body).toMatchObject({ value: ["none"] });
  });
});

describe("idle: abandoned session", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  function Harness({ timeout, onTimeout }: { timeout: number; onTimeout: () => void }) {
    const idle = useIdle(true, onTimeout, timeout, IDLE_WARN_MS);
    return (
      <>
        <button type="button">Bir şey</button>
        <IdleWarning idle={idle} />
      </>
    );
  }

  it("warns after about 90 s in the patient phase; stray taps and Escape do not dismiss it", () => {
    const onTimeout = vi.fn();
    render(<Harness timeout={PATIENT_IDLE_MS} onTimeout={onTimeout} />);
    act(() => void vi.advanceTimersByTime(89_000));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    act(() => void vi.advanceTimersByTime(2_000));
    const dlg = screen.getByRole("alertdialog", { name: "Hâlâ burada mısınız?" });
    expect(within(dlg).getByRole("button", { name: "Devam ediyorum" })).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "Ben değilim / yeni hasta" })).toBeInTheDocument();
    // A tap anywhere else (or on the backdrop, i.e. the dialog element) and Escape change nothing.
    fireEvent.pointerDown(screen.getByRole("button", { name: "Bir şey", hidden: true }));
    fireEvent.pointerDown(dlg);
    const cancel = new Event("cancel", { cancelable: true });
    dlg.dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(true);
    fireEvent.keyDown(document, { key: "Escape" });
    act(() => void vi.advanceTimersByTime(1_000));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    // On expiry: the same reset as before.
    act(() => void vi.advanceTimersByTime(30_000));
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it("opens with focus on 'Devam ediyorum', so one Enter or Space keeps the visit (kit 3f.2, C-SIM finding 6)", () => {
    const onTimeout = vi.fn();
    render(<Harness timeout={PATIENT_IDLE_MS} onTimeout={onTimeout} />);
    act(() => void vi.advanceTimersByTime(91_000));
    const dlg = screen.getByRole("alertdialog", { name: "Hâlâ burada mısınız?" });
    expect(within(dlg).getByRole("button", { name: "Devam ediyorum" })).toHaveFocus();
    expect(within(dlg).getByRole("button", { name: "Ben değilim / yeni hasta" })).not.toHaveFocus();
  });

  it("'Devam ediyorum' keeps the session; 'Ben değilim / yeni hasta' ends it like the timeout", () => {
    const onTimeout = vi.fn();
    render(<Harness timeout={PATIENT_IDLE_MS} onTimeout={onTimeout} />);
    act(() => void vi.advanceTimersByTime(91_000));
    fireEvent.click(screen.getByRole("button", { name: "Devam ediyorum" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    act(() => void vi.advanceTimersByTime(60_000));
    expect(onTimeout).not.toHaveBeenCalled();
    act(() => void vi.advanceTimersByTime(31_000));
    fireEvent.click(screen.getByRole("button", { name: "Ben değilim / yeni hasta" }));
    expect(resetBooth).toHaveBeenCalledTimes(1);
  });

  it("the staff identity screen locks back to staff sign-in after about 2 min", async () => {
    expect(STAFF_IDLE_MS).toBeLessThanOrEqual(2 * 60 * 1000);
    mockApi({ ...booth, session_id: null, staff: { display_name: "Görevli" } });
    render(<BoothApp />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(screen.getByRole("heading", { name: "Hasta bilgileri" })).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(STAFF_IDLE_MS + 1_000);
    });
    expect(resetBooth).toHaveBeenCalled();
  });
});

describe("Done screen", () => {
  it("closes after 45 s, announces politely at a few marks, and has Kapat", async () => {
    expect(DONE_RESET_S).toBe(45);
    expect(doneAnnouncement(45)).toBe(45);
    expect(doneAnnouncement(40)).toBe(45);
    expect(doneAnnouncement(30)).toBe(30);
    expect(doneAnnouncement(12)).toBe(15);
    mockApi(await stateFixture("done"), { "/done": { visit_time: null, location_tr: null } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Teşekkür/ });
    const live = document.querySelector('[aria-live="polite"][aria-atomic="true"]');
    expect(live).toHaveTextContent("45 saniye");
    await userEvent.click(screen.getByRole("button", { name: "Kapat" }));
    expect(resetBooth).toHaveBeenCalled();
  });
});

describe("copy", () => {
  it("typed readback asks to read and confirm, not to read aloud", async () => {
    mockApi(await stateFixture("readback"), { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(screen.queryByText(/yüksek sesle/)).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Yukarıdaki metni okudum ve doğru." })).toBeInTheDocument();
  });
});

describe("error toast", () => {
  it("shows one message in one live region", async () => {
    const q1 = await stateFixture("question_1");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).endsWith("/answers")) throw new TypeError("offline");
      return new Response(JSON.stringify(q1), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    const alerts = await screen.findAllByRole("alert");
    expect(alerts).toHaveLength(1);
    expect(alerts[0]!.querySelectorAll('[role="alert"]')).toHaveLength(0);
    expect(alerts[0]!.textContent?.match(/bilgileriniz kaybolmadı/gi)).toHaveLength(1);
  });
});

describe("low vision: Yazıyı büyüt", () => {
  it("toggles a larger text size that persists for the session", async () => {
    mockApi(await stateFixture("question_1"));
    const { container, unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Diğer seçenekler" }));
    const toggle = await screen.findByRole("button", { name: "Yazıyı büyüt" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelector(".pw-shell")).toHaveAttribute("data-text", "large");
    unmount();
    const again = render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Diğer seçenekler" }));
    expect(await screen.findByRole("button", { name: "Yazıyı büyüt" })).toHaveAttribute("aria-pressed", "true");
    expect(again.container.querySelector(".pw-shell")).toHaveAttribute("data-text", "large");
  });

  it("'A− | A+': küçült steps back to the default and never below; each end is aria-disabled", async () => {
    window.sessionStorage.clear();
    mockApi(await stateFixture("question_1"));
    const { container } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Diğer seçenekler" }));
    const group = await screen.findByRole("group", { name: "Yazı boyutu" });
    const less = within(group).getByRole("button", { name: "Yazıyı küçült" });
    const more = within(group).getByRole("button", { name: "Yazıyı büyüt" });
    expect(less).toHaveAttribute("aria-disabled", "true");
    expect(more).toHaveAttribute("aria-disabled", "false");
    await userEvent.click(less);
    expect(container.querySelector(".pw-shell")).not.toHaveAttribute("data-text");
    await userEvent.click(more);
    expect(container.querySelector(".pw-shell")).toHaveAttribute("data-text", "large");
    expect(more).toHaveAttribute("aria-disabled", "true");
    expect(less).toHaveAttribute("aria-disabled", "false");
    await userEvent.click(more);
    expect(container.querySelector(".pw-shell")).toHaveAttribute("data-text", "large");
    await userEvent.click(less);
    expect(container.querySelector(".pw-shell")).not.toHaveAttribute("data-text");
    expect(window.sessionStorage.getItem("onvizit.text_size")).toBeNull();
  });
});

describe("identity", () => {
  it("strips spaces from the protocol number and accepts digits only", async () => {
    expect(normalizeProtocolNo(" 2026 1210 ")).toBe("20261210");
    const calls = mockApi({ ...booth, session_id: null, staff: { display_name: "Görevli" } }, {
      "/booth/sessions": { session_id: sid, resume_until: "2026-12-10T12:00:00Z", state: await stateFixture("consent") },
    });
    render(<BoothApp />);
    await screen.findByRole("heading", { name: "Hasta bilgileri" });
    expect(screen.getByText(/ekranı hastaya verin/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Ad", { exact: true }), "Deniz");
    await userEvent.type(screen.getByLabelText("Soyad"), "Kaya");
    await userEvent.type(screen.getByLabelText("Protokol numarası"), "2026-12");
    expect(screen.getByText("Protokol numarası yalnızca rakamlardan oluşmalı.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Oturumu başlat" }));
    expect(calls.some((c) => c.url.endsWith("/booth/sessions"))).toBe(false);
    await userEvent.clear(screen.getByLabelText("Protokol numarası"));
    await userEvent.type(screen.getByLabelText("Protokol numarası"), "2026 1210");
    await userEvent.click(screen.getByRole("button", { name: "Oturumu başlat" }));
    expect(calls.find((c) => c.url.endsWith("/booth/sessions"))?.body).toMatchObject({ protocol_no: "20261210" });
  });
});
