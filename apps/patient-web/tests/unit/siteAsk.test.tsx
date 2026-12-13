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
 * Live bug 2026-12-12 (draft texts, ONVIZIT_SITE_ASK): a complaint told with no site ("kızarıklık var")
 * is asked where first, by the booth's own question (keys from the api, texts from `siteAsk`); a
 * restatement ("dedim ya gotum agriyo diye basta") is acknowledged with the site's neutral label, never the
 * patient's words, then the same question again.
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
    if (method === "POST" && (url.endsWith("/answers") || url.endsWith("/site"))) i = Math.min(i + 1, states.length - 1);
    return json(states[i]);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);
const bubble = (re: RegExp) => screen.findByText(re, { selector: ".pw-bubble__text" });
const composer = () => screen.getByRole("textbox", { name: "Mesajınız" });

async function question(extra: Record<string, unknown> = {}) {
  return { ...(structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>), ...extra };
}

afterEach(() => vi.restoreAllMocks());

describe("the booth's draft 'where' question", () => {
  it("is asked before the question, and the taps go to POST /site", async () => {
    const where = { ask: "where", options: ["bas_yuz", "kol", "bacak", "diger"], multiple: true };
    const first = await question({ site_ask: where });
    const after = await question({ site_ask: null });
    const calls = mockApi([first, after]);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Bu şikâyetiniz vücudunuzun neresinde\?/);
    await userEvent.click(await screen.findByRole("button", { name: "Kol, omuz ya da el" }));
    await userEvent.click(screen.getByRole("button", { name: "Bacak, diz ya da ayak" }));
    await userEvent.click(screen.getByRole("button", { name: "Tamam" }));
    await waitFor(() => expect(posts(calls, "/site")).toEqual([{ ask: "where", keys: ["kol", "bacak"] }]));
  });

  it("a restatement is acknowledged with the neutral label, then the same question", async () => {
    const q = await question();
    const text = String((q.question as { text_tr: string }).text_tr);
    mockApi([q, q], {
      "/interpret": () =>
        json({ candidates: [], intent: "premise_denied", source: "rules", premise: { skip: false, noted: [], restated: true, site_label: "Makat bölgesi" } }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(new RegExp(text.slice(0, 12).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    await userEvent.type(composer(), "dedim ya gotum agriyo diye basta{Enter}");
    expect(await bubble(/Evet, makat bölgesi olduğunu not almıştım\. Şimdi şu soruyu soruyorum:/)).toBeInTheDocument();
    // Only the patient's own bubble holds their words; the booth never repeats them.
    expect(screen.getAllByText(/got/i, { selector: ".pw-bubble__text" }).map((e) => e.textContent)).toEqual(["dedim ya gotum agriyo diye basta"]);
    expect(screen.queryByText(/tam anlayamadım/i)).toBeNull();
  });

  it("has every question and option in every language", () => {
    for (const d of [en, ar, ru]) {
      for (const [k, q] of Object.entries(tr.siteAsk.questions)) {
        const other = d.siteAsk.questions[k as keyof typeof tr.siteAsk.questions];
        expect(other.text.length).toBeGreaterThan(0);
        expect(Object.keys(other.options).sort()).toEqual(Object.keys(q.options).sort());
      }
    }
  });
});
