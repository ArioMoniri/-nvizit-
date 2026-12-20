import { describe, expect, it } from "vitest";
import { tr } from "@/i18n/tr";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import ctx from "../fixtures/context_session.json";

/**
 * Sim review r25.
 * - U1: after a second unread reply to the same question, the booth offers its answer buttons (the ask
 *   carries `offer`, which the stage dock shows even while typing): Evet/Hayır/Bilmiyorum for yes/no, or
 *   the item's options. The first unread reply keeps the question as it was.
 * - D4: an answer said with a side question: Vela's side line, then the answer read back to confirm
 *   ("Yani …, doğru mu?"), never the same question again and never the answer dropped.
 */

const booth = ctx as BoothContext;
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};
const texts = (st: ChatState) => shown(st).msgs.map((m) => m.text);
async function question(extra: Record<string, unknown> = {}) {
  const s = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  s.question = { ...(s.question as object), ...extra };
  return SessionState.parse(s);
}

describe("r25 U1: answer buttons after a second unread reply", () => {
  it("the first unread reply asks again without the offer; the second offers the buttons", async () => {
    const s = await question({ kind: "yes_no", options: [] });
    const q = s.question!;
    const once = run([{ type: "server", state: s, copy }, { type: "wait" }, { type: "server", state: s, copy }]);
    expect(once.ask).toMatchObject({ kind: "question", q: { item_id: q.item_id } });
    expect(once.ask && "offer" in once.ask && once.ask.offer).toBeFalsy();
    const twice = run([{ type: "wait" }, { type: "server", state: s, copy }], once);
    expect(twice.ask).toMatchObject({ kind: "question", offer: true });
    expect(texts(twice).at(-1)).toBe(tr.booth2.guide.unclearPlain); // "Aşağıdan seçebilir …": the buttons below
  });

  it("a clarify for another question starts the count again", async () => {
    const s = await question({ kind: "yes_no", options: [] });
    const q = s.question!;
    const other = { ...q, item_id: "other_item" };
    const st = run([
      { type: "server", state: s, copy },
      { type: "clarify", q, copy },
      { type: "clarify", q: other, copy },
    ]);
    expect(st.ask && "offer" in st.ask && st.ask.offer).toBeFalsy();
  });
});

describe("r25 D4: an answer said with a side question", () => {
  it("Vela's side line, then the answer read back to confirm", async () => {
    const s = await question({ kind: "yes_no", options: [] });
    const q = s.question!;
    const candidate = { value: "yes", label: "Evet" };
    const st = shown(run([{ type: "server", state: s, copy }, { type: "side", q, text: tr.dialogue.side_reply_1, copy, candidate }]));
    const last = texts(st);
    expect(last).toContain(tr.dialogue.side_reply_1);
    expect(st.msgs.find((m) => m.text === tr.dialogue.side_reply_1)).toMatchObject({ by: "vela" });
    expect(last).not.toContain(tr.dialogue.side_return);
    expect(st.ask).toEqual({ kind: "choose", q, candidates: [candidate], check: true });
  });
});
