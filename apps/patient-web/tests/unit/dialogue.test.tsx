import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { initialTurn, phaseOf, plan, turnReducer, type Line, type TurnSettings } from "@/stage/turn";
import ctx from "../fixtures/context_session.json";

/**
 * Owner decisions 98 and 99: the booth answers the patient instead of repeating itself. A side question
 * ("bu ciddi mi?") gets Vela's line (the off-screen voice, never Vida) that guides to the doctor (never an answer), then the same
 * question; an off-topic remark the redirect; a restated complaint the acknowledgement; "why are you
 * asking?" the item's reason or its section's.
 */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};
const texts = (st: ChatState) => shown(st).msgs.map((m) => m.text);
async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(state: Record<string, unknown>, interpret: () => Response) {
  const calls: { url: string; method: string }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, method: init?.method ?? "GET" });
    if (url.includes("/interpret")) return interpret();
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const answers = (calls: { url: string; method: string }[]) => calls.filter((c) => c.method === "POST" && c.url.endsWith("/answers"));
const bubble = (re: RegExp | string) => screen.findByText(re, { selector: ".pw-bubble__text" });
const composer = () => screen.getByRole("textbox", { name: "Mesajınız" });

afterEach(() => vi.restoreAllMocks());

describe("dialogue (reducer)", () => {
  const question = async (extra: Record<string, unknown> = {}) => {
    const s = await stateFixture("question_1");
    s.question = { ...(s.question as object), ...extra };
    return SessionState.parse(s);
  };

  it("a side reply is Vela's, then the return line and the same question again", async () => {
    const s = await question();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "side", q: s.question!, text: tr.dialogue.side_reply_1, copy }]));
    expect(texts(st).slice(-3)).toEqual([tr.dialogue.side_reply_1, tr.dialogue.side_return, s.question!.text_tr]);
    // Sim review r25 M3: after the off-topic redirect (which itself returns to the questions) no second return line.
    const off = shown(run([{ type: "server", state: s, copy }, { type: "side", q: s.question!, text: tr.dialogue.off_topic_redirect, copy, returns: false }]));
    expect(texts(off).slice(-2)).toEqual([tr.dialogue.off_topic_redirect, s.question!.text_tr]);
    expect(texts(off)).not.toContain(tr.dialogue.side_return);
    expect(st.msgs.at(-3)).toMatchObject({ by: "vela" });
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: s.question!.item_id } });
  });

  it("a restated complaint is acknowledged, never 'Sizi tam anlayamadım'", async () => {
    const s = await question();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "restated", q: s.question!, copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.dialogue.restate_ack, s.question!.text_tr]);
    expect(texts(st).some((x) => /anlayamadım/.test(x))).toBe(false);
  });

  it("why asked: the item's reason, else its section's signed reason, else the general line", async () => {
    for (const section of ["safety", "details", "history", "medicines"] as const) {
      const s = await question({ why_tr: null, why_section: section });
      const st = shown(run([{ type: "server", state: s, copy }, { type: "guide", q: s.question!, guide: "why", copy }]));
      expect(texts(st).slice(-2)).toEqual([tr.dialogue.why[section], s.question!.text_tr]);
    }
    const own = await question({ why_tr: "Kendi gerekçesi.", why_section: "history" });
    const st = shown(run([{ type: "server", state: own, copy }, { type: "guide", q: own.question!, guide: "why", copy }]));
    expect(texts(st).at(-2)).toBe("Kendi gerekçesi.");
  });

  it("a denial against the patient's own earlier yes: the apology only, then Vela's check from the server", async () => {
    const s = await question();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "premise", q: s.question!, noted: [], skip: false, copy, confirm: true }]));
    expect(texts(st).at(-1)).toBe(tr.chat.phrases.correction_ack);
    expect(texts(st).some((x) => x === tr.chat.phrases.correction_still_ask)).toBe(false);
  });

  it("every language has every dialogue line", () => {
    for (const dict of [en, ar, ru]) {
      expect(Object.keys(dict.dialogue).sort()).toEqual(Object.keys(tr.dialogue).sort());
      expect(Object.keys(dict.dialogue.why).sort()).toEqual(Object.keys(tr.dialogue.why).sort());
    }
  });
});

describe("dialogue (booth)", () => {
  it("'bu ciddi mi?': the pod's checked variation is said, nothing is answered, the question stays", async () => {
    const variation = "Sorunuzu not ettim; doktorunuz bunu sizinle konuşacak.";
    const calls = mockApi(await stateFixture("question_1"), () =>
      json({ candidates: [], needs_confirmation: true, intent: "side_question", source: "rules", side: { topic: "doctor", phrase_id: "side_reply_1", text: variation, source: "model" } }),
    );
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "bu ciddi mi{Enter}");
    expect(await bubble(variation)).toBeInTheDocument();
    expect(await bubble(tr.dialogue.side_return)).toBeInTheDocument();
    expect(answers(calls)).toHaveLength(0);
  });

  it("the signed line when the server sent none of its own; off-topic gets the redirect", async () => {
    mockApi(await stateFixture("question_1"), () =>
      json({ candidates: [], needs_confirmation: true, intent: "side_question", source: "rules", side: { topic: "wait", phrase_id: "side_reply_wait", text: null, source: "signed" } }),
    );
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "doktor ne zaman bakacak{Enter}");
    expect(await bubble(tr.dialogue.side_reply_wait)).toBeInTheDocument();
    unmount();
    vi.restoreAllMocks();
    const calls = mockApi(await stateFixture("question_1"), () =>
      json({ candidates: [], needs_confirmation: true, intent: "off_topic", source: "rules", side: { topic: "off_topic", phrase_id: "off_topic_redirect", text: null, source: "signed" } }),
    );
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "Fenerbahçe maçı kaç kaç bitti{Enter}");
    expect(await bubble(tr.dialogue.off_topic_redirect)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Sizi tam anlayamadım/)).toBeNull());
    expect(answers(calls)).toHaveLength(0);
  });
});

describe("dialogue (stage)", () => {
  const settings: TurnSettings = { colleagueMode: "voice_only", handoverLine: "Meslektaşımın size bir sorusu var.", returnLine: "Teşekkürler, not aldım. Devam edelim.", bargeIn: true };
  const side: Line = { id: 5, text: tr.dialogue.side_reply_1, source: "side", video: "clip.mp4" };
  const again: Line = { id: 6, text: "Kolunuza ağrı yayılıyor mu?", question: true, source: "signed" };

  it("Vela says the side reply by voice only while Viva listens: no Vida, no hand-over, no video, no return line", () => {
    for (const mode of ["voice_only", "video", "off"] as const) {
      const { steps } = plan([side, again], { ...settings, colleagueMode: mode }, false, -1);
      expect(steps.map((s) => (s.kind === "say" ? `${s.by}:${s.role}` : s.kind))).toEqual(["vela:line", "check", "host:line"]);
      const said = steps[0]!;
      expect(said.kind === "say" ? said.line.video : "x").toBeNull();
    }
    const st = turnReducer(initialTurn, { type: "lines", lines: [side, again], settings });
    expect(st.owesReturn).toBe(false);
    expect(phaseOf(st)).toBe("listening");
  });
});
