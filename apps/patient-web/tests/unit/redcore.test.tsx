import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { CHAT_SCREENS, ASKING_SCREENS } from "@/chat/model";
import { SessionState, type BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";
import redCore from "../fixtures/states/red_core.json";
import red from "../fixtures/states/red.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockApi(state: Record<string, unknown>, routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);

const entry = (item_id: string, label_tr: string, value_tr: string, status = "answered") => ({ item_id, label_tr, value_tr, status });
const handoff = (core_status: string) => ({
  level: "RED",
  trigger: { rule_id: "r_cp", items: [entry("cp_rest_20", "İstirahatte ağrı", "Evet")] },
  complaint: null,
  medicines: [entry("current_medicines", "Düzenli kullanılan ilaç", "Evet")],
  age: entry("age_years", "Yaş", "Sorulmadı, lütfen hastaya sorun", "not_asked"),
  sex: null,
  told: [],
  narrative_alert: [],
  conflicts: [],
  core: [
    entry("allergies", "Alerji", "Evet"),
    entry("allergy_list", "Alerjiler", "Penisilin"),
    entry("current_medicines", "Düzenli kullanılan ilaç", "Evet"),
    entry("age_years", "Yaş", "Sorulmadı, lütfen hastaya sorun", "not_asked"),
  ],
  core_status,
});

describe("RED core (owner instruction 2026-12-12)", () => {
  it("is a conversation screen that asks one question", () => {
    expect(CHAT_SCREENS.has("red_core")).toBe(true);
    expect(ASKING_SCREENS.has("red_core")).toBe(true);
    expect(SessionState.parse(redCore).red_core?.time_left_s).toBe(118);
  });

  it("every patient language has the banner and the stop button", () => {
    for (const d of [tr, en, ar, ru]) {
      expect(d.redCore.banner.trim()).not.toBe("");
      expect(d.redCore.bannerSub.trim()).not.toBe("");
      expect(d.redCore.stop.trim()).not.toBe("");
    }
    expect(tr.redCore.banner).toBe("Görevli geliyor, bu arada birkaç kısa soru");
  });

  it("shows the calm banner, the core question and no staff-call or tired buttons; answering posts /answers", async () => {
    const calls = mockApi(redCore, { "/answers": () => json({ ...redCore, question: { ...redCore.question, item_id: "current_medicines", text_tr: "Her gün ya da düzenli kullandığınız bir ilaç var mı?" } }) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const banner = await screen.findByTestId("red-core-banner");
    expect(banner).toHaveAttribute("role", "status");
    expect(within(banner).getByText(tr.redCore.banner)).toBeInTheDocument();
    expect(within(banner).getByRole("button", { name: tr.redCore.stop })).toBeInTheDocument();
    expect(within(banner).getByRole("link", { name: tr.staff.redAck })).toHaveAttribute("href", "/bff/auth/login?intent=red_ack");
    await screen.findByText(/alerjiniz var mı/, { selector: ".pw-bubble__text" });
    expect(screen.queryByRole("button", { name: tr.common.tired })).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "allergies", value: "no" })]));
    await screen.findByText(/düzenli kullandığınız bir ilaç/, { selector: ".pw-bubble__text" });
    expect(screen.getByTestId("red-core-banner")).toBeInTheDocument();
  });

  it("'Durdur, görevliyi bekle' posts /red/core/stop and the RED screen follows", async () => {
    const after = { ...red, red: { ...red.red, staff_handoff: handoff("patient_stop") }, red_core: { ...redCore.red_core, closed_reason: "patient_stop", time_left_s: 0 } };
    const calls = mockApi(redCore, { "/red/core/stop": () => json(after) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: tr.redCore.stop }));
    await waitFor(() => expect(posts(calls, "/red/core/stop")).toEqual([{}]));
    const dlg = await screen.findByRole("alertdialog");
    const staff = within(dlg).getByRole("region", { name: tr.staff.handoffTitle });
    expect(within(staff).getByText(tr.staff.handoffCore)).toBeInTheDocument();
    expect(within(staff).getByText(tr.staff.handoffCoreEnded.patient_stop)).toBeInTheDocument();
    expect(within(staff).getByText("Alerjiler: Penisilin")).toBeInTheDocument();
    expect(within(staff).getByText("Yaş: Sorulmadı, lütfen hastaya sorun")).toBeInTheDocument();
    // Core rows are not repeated under medicines or age/sex.
    expect(within(staff).getAllByText("Düzenli kullanılan ilaç: Evet")).toHaveLength(1);
    expect(within(staff).queryByText(tr.staff.handoffAgeSex)).toBeNull();
  });

  it("reads the state again when the api's time for the core is up", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const calls = mockApi({ ...redCore, red_core: { ...redCore.red_core, time_left_s: 2 } });
      render(<SessionRunner booth={booth} sessionId={sid} />);
      await screen.findByTestId("red-core-banner");
      const before = calls.filter((c) => c.url.endsWith("/state")).length;
      await vi.advanceTimersByTimeAsync(3500);
      await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/state")).length).toBeGreaterThan(before));
    } finally {
      vi.useRealTimers();
    }
  });
});
