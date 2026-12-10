import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { StaffCall } from "@/components/StaffCall";
import type { BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import ctx from "../fixtures/context_session.json";

/**
 * Designer 2 (agent UI reference): the answer tray inside the question card, muted lead / dark question,
 * one quiet + primary button pair. Pack text is never changed: emphasis comes from the sentence structure.
 */

const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
const sid = booth.session_id ?? "";
const css = (p: string) => readFileSync(resolve(process.cwd(), p), "utf8");

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(state: Record<string, unknown>, routes: Record<string, () => Response> = {}) {
  const calls: { url: string; method: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET", body: init?.body ?? null });
    for (const [k, f] of Object.entries(routes)) if (url.endsWith(k)) return f();
    if (url.endsWith("/interpret") || url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}

/** The rule block for a selector (first match) in a stylesheet. */
function rule(sheet: string, selector: string): string {
  const i = sheet.indexOf(`${selector} {`);
  if (i < 0) throw new Error(`${selector} not found`);
  return sheet.slice(sheet.indexOf("{", i) + 1, sheet.indexOf("}", i));
}

describe("P1 answer tray inside the question card", () => {
  it("puts the answers in the question's own bubble, with no floating 'Örneğin' row", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const no = await screen.findByRole("button", { name: "Hayır" });
    const card = no.closest(".ov-bubble") as HTMLElement;
    expect(card).not.toBeNull();
    expect(card).toHaveClass("pw-bubble--answers");
    expect(within(card).getByText(/kolunuza, çenenize ya da sırtınıza/)).toBeInTheDocument();
    expect(no.closest(".chatx-answers")).not.toBeNull();
    expect(document.querySelector(".pw-chat__item--chips")).toBeNull();
    expect(screen.queryByText(tr.chat.examples)).toBeNull();
  });

  it("names the tray by the question and keeps escape answers on their own row", async () => {
    mockApi(await stateFixture("question_3"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const tray = await screen.findByRole("group", { name: "Ağrıyla birlikte bunlardan hangileri oluyor?" });
    // The multi-choice hint describes the tray (and is visible above it).
    const hint = document.getElementById(tray.getAttribute("aria-describedby") ?? "");
    expect(hint).toHaveTextContent(tr.chat.chooseAll);
    const escape = tray.querySelector(".chatx-answers__escape") as HTMLElement;
    expect(within(escape).getByRole("button", { name: tr.chatx.somethingElse })).toBeInTheDocument();
    expect(within(escape).getByRole("button", { name: tr.chat.skip })).toBeInTheDocument();
    expect(within(escape).queryByRole("button", { name: "Terleme" })).toBeNull();
  });

  it("selected options carry a check icon, not colour alone", async () => {
    mockApi(await stateFixture("question_3"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const opt = await screen.findByRole("button", { name: "Terleme" });
    expect(opt.querySelector("svg")).toBeNull();
    await userEvent.click(opt);
    expect(opt).toHaveAttribute("aria-pressed", "true");
    expect(opt.querySelector("svg")).not.toBeNull();
  });

  it("CSS: solid options (no dashes), ink when chosen, a surface-2 tray", () => {
    const sheet = css("src/app/chat-enhance.css");
    expect(sheet).not.toMatch(/dashed/);
    expect(rule(sheet, ".chatx-answers")).toMatch(/background:\s*var\(--c-surface-2\)/);
    expect(rule(sheet, '.chatx-answers .pw-chip[aria-pressed="true"]')).toMatch(/background:\s*var\(--c-ink\)/);
    expect(rule(sheet, ".chatx-answers .pw-chip")).toMatch(/min-block-size:\s*64px/);
  });
});

describe("P3 emphasis from structure only", () => {
  it("the lead-in is a muted span and the question stays strong", async () => {
    mockApi(await stateFixture("department"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const ask = await screen.findByText("Bugün buraya mı geldiniz?", { selector: "strong" });
    // The lead-in stays a plain text node of the muted span (findable by its text); only the question is strong.
    expect(ask.parentElement).toHaveClass("chatx-mixed");
    expect(ask.parentElement!.firstChild?.textContent).toBe("Randevunuz Kardiyoloji bölümüne görünüyor. ");
  });

  it("CSS: lead in --c-text-2 at 500, question in --c-text at 700; never --c-text-3 for sentences", () => {
    const sheet = css("src/app/chat-enhance.css");
    const lead = rule(sheet, ".pw-bubble__text.chatx-mixed");
    expect(lead).toMatch(/color:\s*var\(--c-text-2\)/);
    expect(lead).toMatch(/font-weight:\s*500/);
    const ask = rule(sheet, ".pw-bubble__text.chatx-ask");
    expect(ask).toMatch(/color:\s*var\(--c-text\)/);
    expect(ask).toMatch(/font-weight:\s*700/);
    expect(sheet).not.toMatch(/--c-text-3/);
    // More contrast: both parts at full text colour; the weight still carries the difference.
    expect(sheet).toMatch(/@media \(prefers-contrast: more\) \{[\s\S]*\.chatx-mixed[\s\S]*color:\s*var\(--c-text\)/);
  });
});

describe("P4 one button pair: quiet + primary", () => {
  it("read-back card: 'Düzelt' quiet first, 'Evet, doğru' primary last", async () => {
    mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "yok" }], needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yok{Enter}");
    const card = await screen.findByRole("group", { name: "Evet, doğru" });
    const [fix, yes] = within(card).getAllByRole("button");
    expect(fix).toHaveAccessibleName("Düzelt");
    expect(fix).toHaveClass("ov-btn--quiet");
    expect(yes).toHaveAccessibleName("Evet, doğru");
    expect(yes).toHaveClass("ov-btn--primary");
    expect(fix!.parentElement).toHaveClass("ov-btnpair");
  });

  it("staff call: a green status tray with a check once staff were told, then one primary", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ status: "accepted", called_at: "2026-12-10T09:00:00Z" }, 202));
    render(<StaffCall sessionId="s1" />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    const confirm = screen.getByRole("dialog");
    const pair = within(confirm).getByRole("button", { name: "Evet, çağır" }).parentElement!;
    expect(pair).toHaveClass("ov-btnpair");
    expect(within(pair).getByRole("button", { name: "Vazgeç" })).toHaveClass("ov-btn--quiet");
    await userEvent.click(within(confirm).getByRole("button", { name: "Evet, çağır" }));
    const dialog = await screen.findByRole("dialog");
    const sign = within(dialog).getByText("Hasta yardım istiyor").closest(".pw-staffcall__sign") as HTMLElement;
    expect(sign).toHaveAttribute("data-tone", "ok");
    expect(sign.querySelector("svg")).not.toBeNull();
    const primaries = dialog.querySelectorAll(".ov-btn--primary");
    expect(primaries).toHaveLength(1);
    expect(primaries[0]).toHaveAccessibleName("Tamam, devam edelim");
  });

  it("staff call without a session: the sign stays a dark 'show this' card, not a success tray", async () => {
    render(<StaffCall />);
    await userEvent.click(screen.getByRole("button", { name: "Görevli çağır" }));
    const sign = screen.getByText("Hasta yardım istiyor").closest(".pw-staffcall__sign");
    expect(sign).toHaveAttribute("data-tone", "ink");
  });

  it("'Yoruldum' dialog uses the pair", async () => {
    mockApi(await stateFixture("question_2"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Yoruldum, bitir" }));
    const dialog = screen.getByRole("dialog", { name: tr.common.tiredConfirmTitle });
    const [no, yes] = within(dialog).getAllByRole("button");
    expect(no).toHaveAccessibleName(tr.common.tiredConfirmNo);
    expect(no).toHaveClass("ov-btn--quiet");
    expect(yes).toHaveClass("ov-btn--primary");
  });

  it("the UI kit ships the pair and the quiet variant", () => {
    const ui = css("../../packages/ui/src/components.css");
    expect(rule(ui, ".ov-btnpair")).toMatch(/grid-template-columns/);
    expect(rule(ui, ".ov-btn--quiet")).toMatch(/background:\s*var\(--c-surface-2\)/);
  });
});
