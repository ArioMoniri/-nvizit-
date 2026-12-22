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
    // "Bu soruyu geçeyim" moved to the composer's "+" (P7).
    expect(within(escape).queryByRole("button", { name: tr.chat.skip })).toBeNull();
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
  it("no per-answer check card: loose words are taken with a receipt; the one pair lives on the facts card and the staff sheet", async () => {
    mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "pek sayılmaz" }], needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "pek sayılmaz{Enter}");
    expect(await screen.findByText("Not aldım: Hayır")).toBeInTheDocument();
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Evet, doğru" })).toBeNull();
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

describe("P5 summary and readback as one checklist card", () => {
  const summaryRoute = async () => {
    const s = (await import("../fixtures/summary.json")).default;
    return { "/summary": () => json(s) };
  };

  it("summary: one card, section headers, rows with a mark, the answer and a quiet 'Düzelt'", async () => {
    mockApi(await stateFixture("summary"), await summaryRoute());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Ön görüşme özetiniz/ });
    const card = document.querySelector(".fin-sumcard") as HTMLElement;
    expect(card).not.toBeNull();
    expect(within(card).getByRole("heading", { level: 2, name: "Şikâyetiniz" })).toBeInTheDocument();
    const row = screen.getByRole("button", { name: /^Göğüs ağrısı/ });
    expect(row.querySelector(".fin-checklist__mark.is-ok")).not.toBeNull();
    expect(row.querySelector(".fin-checklist__edit")).toHaveTextContent(tr.summary.edit);
    const skipped = screen.getByRole("button", { name: /^Sigara/ });
    expect(skipped.querySelector(".fin-checklist__mark")).toHaveTextContent("–");
    expect(skipped).toHaveTextContent(tr.finish.skipped);
  });

  it("summary: closes with what happens next, in plain true words (nothing is sent anywhere)", async () => {
    mockApi(await stateFixture("summary"), await summaryRoute());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const next = await screen.findByRole("region", { name: tr.booth2.nextTitle });
    expect(next.querySelectorAll("li")).toHaveLength(tr.booth2.nextSummary.length);
    expect(next.querySelectorAll("strong").length).toBeGreaterThan(0);
    expect(next.textContent).not.toMatch(/doktor|iletil/i);
  });

  it("readback: the same checklist look, without edit buttons", async () => {
    mockApi(await stateFixture("readback"), await summaryRoute());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const list = await screen.findByRole("list", { name: tr.finish.answersTitle });
    expect(list.closest(".fin-sumcard")).not.toBeNull();
    expect(within(list).queryAllByRole("button")).toHaveLength(0);
  });

  it("CSS: question text-2 at 500, answer text at 700, 64 px rows, green-bg mark", () => {
    const sheet = css("src/app/finish.css");
    expect(rule(sheet, ".fin-checklist__q")).toMatch(/500[^;]*var\(--font-sans\)/);
    expect(rule(sheet, ".fin-checklist__q")).toMatch(/color:\s*var\(--c-text-2\)/);
    expect(rule(sheet, ".fin-checklist__a")).toMatch(/700[^;]*var\(--font-sans\)/);
    expect(rule(sheet, ".fin-checklist__row")).toMatch(/min-block-size:\s*64px/);
    expect(rule(sheet, ".fin-checklist__mark.is-ok")).toMatch(/var\(--c-green-bg\)/);
    expect(sheet).not.toMatch(/--c-text-3/);
  });
});

describe("P6 consent as a checklist with an in-place primary state", () => {
  it("shows the short notice lines as checklist rows (same words, so the consent hash is unchanged)", async () => {
    mockApi(await stateFixture("consent"));
    window.sessionStorage.setItem(`onvizit.intro.${sid}`, "1");
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: tr.consent.title });
    const rows = document.querySelectorAll(".pw-terms .fin-checklist__row");
    expect([...rows].map((r) => r.textContent)).toEqual([...tr.legal.cloud.consent.short]);
  });

  it("'Devam et' becomes 'Kaydediliyor…' then '✓ Hazırız' in place, announced politely", async () => {
    let release: (v: Response) => void = () => undefined;
    const st = await stateFixture("consent");
    const next = await stateFixture("department");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).endsWith("/consent")) return new Promise<Response>((r) => (release = r));
      return json(st);
    });
    window.sessionStorage.setItem(`onvizit.intro.${sid}`, "1");
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: /Sağlık bilgilerimin/ }));
    const btn = screen.getByRole("button", { name: tr.consent.accept });
    await userEvent.click(btn);
    await vi.waitFor(() => expect(btn).toHaveAttribute("data-phase", "busy"));
    expect(btn).toHaveAccessibleName(tr.booth2.saving);
    const status = document.querySelector(".pw-statebtn__status") as HTMLElement;
    expect(status).toHaveAttribute("role", "status");
    expect(status).toHaveTextContent(tr.booth2.saving);
    // One grid cell holds every label, so the button keeps its width.
    expect(btn.querySelectorAll(".pw-statebtn__labels > *")).toHaveLength(3);
    release(json(next));
    await vi.waitFor(() => expect(status).toHaveTextContent(tr.booth2.ready));
    expect(btn).toHaveAttribute("data-phase", "done");
  });
});

/** question_1 with its question swapped for another (pack-shaped) item. */
async function withQuestion(q: Record<string, unknown>) {
  const s = await stateFixture("question_1");
  s.question = { ...(s.question as Record<string, unknown>), tier: "T2", red_flag: false, ...q };
  return s;
}
const ONSET = {
  item_id: "onset",
  kind: "single_choice",
  text_tr: "Peki, bu şikâyet ne zaman başladı?",
  options: [
    { code: "today", text_tr: "Bugün" },
    { code: "few_days", text_tr: "Birkaç gün önce" },
    { code: "weeks", text_tr: "Birkaç hafta önce" },
    { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
  ],
};

describe("P2 onset strip (only the pack's own onset options)", () => {
  it("shows the four onset options as one radio strip with today's weekday; a tap answers with the option code", async () => {
    const calls = mockApi(await withQuestion(ONSET));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const strip = await screen.findByRole("radiogroup", { name: ONSET.text_tr });
    const cells = within(strip).getAllByRole("radio");
    expect(cells.map((c) => c.getAttribute("data-code"))).toEqual(["today", "few_days", "weeks", "months"]);
    const weekday = new Intl.DateTimeFormat("tr-TR", { weekday: "long", timeZone: "Europe/Istanbul" }).format(new Date());
    expect(cells[0]).toHaveTextContent(weekday);
    expect(cells[0]).toHaveAccessibleName(`Bugün, ${weekday}`);
    // The options are not repeated as chips; "Bilmiyorum" stays on the escape row.
    expect(screen.getAllByRole("radio", { name: /Birkaç gün önce/ })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Birkaç gün önce" })).toBeNull();
    expect(screen.getByRole("button", { name: "Bilmiyorum" })).toBeInTheDocument();
    await userEvent.click(cells[1]!);
    await vi.waitFor(() => expect(calls.find((c) => c.url.endsWith("/answers"))?.body).toBeTruthy());
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/answers"))!.body))).toMatchObject({ item_id: "onset", value: "few_days" });
  });

  it("arrow keys move the choice without answering; Enter answers", async () => {
    const calls = mockApi(await withQuestion(ONSET));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const strip = await screen.findByRole("radiogroup", { name: ONSET.text_tr });
    const cells = within(strip).getAllByRole("radio");
    expect(cells.map((c) => c.tabIndex)).toEqual([0, -1, -1, -1]);
    cells[0]!.focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}");
    expect(cells[2]).toHaveFocus();
    expect(cells[2]).toHaveAttribute("aria-checked", "true");
    expect(calls.some((c) => c.url.endsWith("/answers"))).toBe(false);
    await userEvent.keyboard("{Enter}");
    await vi.waitFor(() => expect(calls.some((c) => c.url.endsWith("/answers"))).toBe(true));
  });

  it("other single-choice questions keep their chips", async () => {
    mockApi(await withQuestion({ ...ONSET, item_id: "x", options: [{ code: "a", text_tr: "Bir" }, { code: "b", text_tr: "İki" }] }));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("button", { name: "Bir" });
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });
});

describe("P9 yes/no and severity as tray variants", () => {
  it("yes/no: two big cells with an icon and the word; names stay 'Evet' and 'Hayır'", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const yes = await screen.findByRole("button", { name: "Evet" });
    const no = screen.getByRole("button", { name: "Hayır" });
    expect(yes).toHaveClass("chatx-yn__cell");
    expect(no).toHaveClass("chatx-yn__cell");
    expect(yes.querySelector("svg")).not.toBeNull();
    expect(yes.closest(".chatx-yn")!.parentElement).toHaveClass("chatx-answers");
    expect(screen.getByRole("button", { name: "Bilmiyorum" }).closest(".chatx-answers__escape")).not.toBeNull();
  });

  it("severity 0–10: the ramp in the tray, anchor words under the ends, the chosen key marked", async () => {
    const calls = mockApi(await withQuestion({ item_id: "severity", kind: "scale", text_tr: "Şu anda ne kadar şiddetli?", options: [], min: 0, max: 10 }));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const seven = await screen.findByRole("button", { name: "7" });
    expect(seven.closest(".chatx-answers")).not.toBeNull();
    expect(screen.getByRole("button", { name: `0, ${tr.chat.scaleLabels.low}` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `10, ${tr.chat.scaleLabels.high}` })).toBeInTheDocument();
    // A toggle-style key (pressed state exposed); the tray closes once the answer is sent.
    expect(seven).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(seven);
    await vi.waitFor(() => expect(calls.some((c) => c.url.endsWith("/answers"))).toBe(true));
  });

  it("CSS: 80 px yes/no cells, 72 px onset cells, ink when chosen, anchor words ≥ 18 px in text-2", () => {
    const sheet = css("src/app/chat-enhance.css");
    expect(rule(sheet, ".chatx-yn__cell")).toMatch(/min-block-size:\s*80px/);
    expect(rule(sheet, ".chatx-onset__cell")).toMatch(/min-block-size:\s*var\(--hit-booth\)/);
    expect(rule(sheet, '.chatx-onset__cell[aria-checked="true"]')).toMatch(/background:\s*var\(--c-ink\)/);
    const word = rule(sheet, ".chatx-answers .pw-scale__word");
    expect(word).toMatch(/18px/);
    expect(word).toMatch(/var\(--c-text-2\)/);
  });
});

describe("P7 composer: [+] [field] [mic]; header keeps only staff call and 'Yoruldum'", () => {
  it("the header has no text size or speaker; '+' opens text size, read aloud and skip; Escape closes and refocuses '+'", async () => {
    // Read aloud is offered only with the AI / abroad consent (owner decision, G14).
    mockApi({ ...(await stateFixture("question_2")), consents: ["health_data_processing", "ai_processing_cross_border"] });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    const header = document.querySelector("header") as HTMLElement;
    expect(within(header).getByRole("button", { name: "Görevli çağır" })).toBeInTheDocument();
    expect(within(header).queryByRole("button", { name: "Yazıyı büyüt" })).toBeNull();
    expect(within(header).queryByRole("button", { name: tr.chat.speaker })).toBeNull();
    const plus = screen.getByRole("button", { name: tr.booth2.helpers });
    expect(plus).toHaveAttribute("aria-expanded", "false");
    // The "+" is at the inline start of the row (before the text box in DOM order).
    const row = plus.closest(".pw-composer__row") as HTMLElement;
    expect(row.firstElementChild).toBe(plus);
    await userEvent.click(plus);
    expect(plus).toHaveAttribute("aria-expanded", "true");
    const helpers = screen.getByRole("group", { name: tr.booth2.helpers });
    expect(plus).toHaveAttribute("aria-controls", helpers.id);
    expect(within(helpers).getByRole("group", { name: tr.textSize.group })).toBeInTheDocument();
    expect(within(helpers).getByRole("button", { name: tr.chat.speaker })).toBeInTheDocument();
    expect(within(helpers).getByRole("button", { name: tr.chat.skip })).toBeInTheDocument();
    within(helpers).getByRole("button", { name: tr.chat.speaker }).focus();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("group", { name: tr.booth2.helpers })).toBeNull();
    expect(plus).toHaveFocus();
  });

  it("'Bu soruyu geçeyim' from '+' sends a skipped answer and closes the helpers; no skip where the question has none", async () => {
    const calls = mockApi(await stateFixture("question_2"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    await userEvent.click(screen.getByRole("button", { name: tr.booth2.helpers }));
    await userEvent.click(screen.getByRole("button", { name: tr.chat.skip }));
    const answers = calls.filter((c) => c.method === "POST" && c.url.endsWith("/answers"));
    expect(answers).toHaveLength(1);
    expect(JSON.parse(String(answers[0]!.body))).toMatchObject({ item_id: "med_aspirin_dose", skipped: true });
    expect(screen.queryByRole("group", { name: tr.booth2.helpers })).toBeNull();
    vi.restoreAllMocks();
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findAllByText(/kolunuza/, { selector: ".pw-bubble__text" });
    await userEvent.click(screen.getAllByRole("button", { name: tr.booth2.helpers }).at(-1)!);
    const helpers = screen.getAllByRole("group", { name: tr.booth2.helpers }).at(-1)!;
    expect(within(helpers).queryByRole("button", { name: tr.chat.skip })).toBeNull();
  });

  it("with voice consent the mic is visible at rest (ink fill); the field is a quiet pill with a text-2 placeholder", async () => {
    const q = await stateFixture("question_2");
    q.consents = ["health_data_processing", "voice_recording"];
    mockApi(q);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    expect(screen.getByRole("button", { name: tr.chat.composer.mic })).toBeVisible();
    const sheet = css("src/app/chat-enhance.css");
    expect(rule(sheet, ".pw-composer .pw-composer__field::placeholder")).toContain("var(--c-text-2)");
    expect(rule(sheet, ".chatx-morph[data-mode=\"mic\"]")).toContain("var(--c-ink)");
    const field = rule(sheet, ".pw-composer .pw-composer__field");
    expect(field).toContain("var(--c-surface-2)");
    expect(field).toContain("var(--r-pill)");
    expect(rule(sheet, ".pw-plus")).toMatch(/inline-size: 64px/);
    expect(sheet).not.toMatch(/dashed/);
  });
});
