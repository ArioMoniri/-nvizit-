import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { type BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * Live booth (2026-12-12): "Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun
 * başladı mı?" answered "basim agriyo dedim belim degil". The api reads a correction of the question's
 * premise (`intent: "premise_denied"`); the booth apologises with fixed phrases, never "Sizi tam
 * anlayamadım", posts the words with `premise: true` (the server decides and records) and goes on.
 */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(states: Record<string, unknown>[], routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  let i = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    if (method === "POST" && url.endsWith("/answers")) i = Math.min(i + 1, states.length - 1);
    return json(states[i]);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);
const bubble = (re: RegExp) => screen.findByText(re, { selector: ".pw-bubble__text" });
const composer = () => screen.getByRole("textbox", { name: "Mesajınız" });

const BLADDER = "Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı?";

async function at(item_id: string, text_tr: string, extra: Record<string, unknown> = {}) {
  const s = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  s.question = { ...(s.question as object), item_id, text_tr, red_flag: true, label_tr: "Bel ağrısıyla idrar veya dışkı tutmada yeni sorun", ...extra };
  return s;
}

afterEach(() => vi.restoreAllMocks());

describe("a correction of the question's premise", () => {
  it("the live screenshot: an apology, the red flag asked again, never 'Sizi tam anlayamadım'; the words go with premise: true", async () => {
    const q = await at("bladder_bowel_change", BLADDER);
    const calls = mockApi([q, q], {
      "/interpret": () => json({ candidates: [], intent: "premise_denied", source: "rules", premise: { skip: false, noted: [] } }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Bel ağrınızla birlikte/);
    await userEvent.type(composer(), "basim agriyo dedim belim degil{Enter}");
    expect(await bubble(/Haklısınız, kusura bakmayın\. Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum\./)).toBeInTheDocument();
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toEqual(
      expect.objectContaining({ item_id: "bladder_bowel_change", premise: true, text: "basim agriyo dedim belim degil", skipped: false }),
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Evet" })).toBeInTheDocument());
    expect(screen.queryByText(/tam anlayamadım/i)).toBeNull();
  });

  it("an item passed over: the apology, what was noted (signed labels), 'Bu soruyu geçiyorum', then the next question", async () => {
    const q = await at("fever", "Bel ağrınızla birlikte ateşiniz var mı, ya da son günlerde ateşlendiniz mi?", { red_flag: false });
    const next = structuredClone((await import("../fixtures/states/question_2.json")).default) as Record<string, unknown>;
    const calls = mockApi([q, next], {
      "/interpret": () => json({ candidates: [], intent: "premise_denied", source: "rules", premise: { skip: true, noted: ["Baş ağrısı"] } }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/ateşiniz var mı/);
    await userEvent.type(composer(), "bel ağrım yok, başım ağrıyor{Enter}");
    expect(await bubble(/Haklısınız, kusura bakmayın\. Baş ağrısı olarak not aldım\. Bu soruyu geçiyorum\./)).toBeInTheDocument();
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "fever", premise: true })]));
    const nextText = (next.question as { text_tr: string }).text_tr;
    expect(await bubble(new RegExp(nextText.slice(0, 20).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))).toBeInTheDocument();
    expect(screen.queryByText(/tam anlayamadım/i)).toBeNull();
  });

  it("on the RED core screen: the same apology and the question again; no cheer, no second banner, never 'Sizi tam anlayamadım'", async () => {
    const core = structuredClone((await import("../fixtures/states/red_core.json")).default) as Record<string, unknown>;
    const calls = mockApi([core, core], {
      "/interpret": () => json({ candidates: [], intent: "premise_denied", source: "rules", premise: { skip: false, noted: [] } }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/alerjiniz var mı/);
    const banners = () => screen.queryAllByText(/Görevli geliyor, bu arada birkaç kısa soru/, { selector: ".pw-bubble__text" }).length;
    const shown = banners();
    await userEvent.type(composer(), "alerji değil başım ağrıyor dedim{Enter}");
    expect(await bubble(/Haklısınız, kusura bakmayın\. Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum\./)).toBeInTheDocument();
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "allergies", premise: true })]));
    await waitFor(() => expect(screen.getByRole("button", { name: "Evet" })).toBeInTheDocument());
    expect(banners()).toBe(shown);
    expect(screen.queryByText(/tam anlayamadım/i)).toBeNull();
    for (const c of Object.values(tr.chat.cheer)) expect(screen.queryByText(c)).toBeNull();
  });

  it("the phrases exist in all four languages and carry the {said} slot only where noted", () => {
    for (const d of [tr, en, ar, ru]) {
      const p = d.chat.phrases;
      expect(p.correction_ack.trim()).not.toBe("");
      expect(p.correction_noted).toContain("{said}");
      expect(p.correction_skip).not.toContain("{said}");
      expect(p.correction_still_ask).not.toContain("{said}");
    }
  });
});
