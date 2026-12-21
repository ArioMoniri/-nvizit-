import { describe, expect, it } from "vitest";
import { tr } from "@/i18n/tr";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import ctx from "../fixtures/context_session.json";

/**
 * Sim review r27 D1: after a premise denial the server asks the item again; once it marks the question
 * `offer_answers` (a red flag denied twice), the answer buttons are offered (`offer`), never the same plain
 * question a third time. Without the mark the question is asked as before.
 */

const booth = ctx as BoothContext;
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
async function question(extra: Record<string, unknown> = {}) {
  const s = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  s.question = { ...(s.question as object), ...extra };
  return SessionState.parse(s);
}

describe("r27 D1: a red flag denied twice offers its answer buttons", () => {
  it("offers the buttons when the server marks the question", async () => {
    const s = await question({ kind: "yes_no", options: [], offer_answers: true });
    const q = s.question!;
    const st = run([
      { type: "server", state: s, copy },
      { type: "premise", q, noted: [], skip: false, copy },
      { type: "server", state: s, copy },
    ]);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: q.item_id }, offer: true });
  });

  it("asks as before without the mark", async () => {
    const s = await question({ kind: "yes_no", options: [] });
    const q = s.question!;
    const st = run([
      { type: "server", state: s, copy },
      { type: "premise", q, noted: [], skip: false, copy },
      { type: "server", state: s, copy },
    ]);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: q.item_id } });
    expect(st.ask && "offer" in st.ask && st.ask.offer).toBeFalsy();
  });
});
