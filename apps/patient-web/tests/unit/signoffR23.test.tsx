import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import ctx from "../fixtures/context_session.json";

/**
 * Pack revision 23 (2026-12-19), extra O-1: the signed bridge line is said once, before the first question of
 * the family block (sisters, brothers, children, family history), never again in the session.
 */

const booth = ctx as BoothContext;
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const root = resolve(__dirname, "../../../..");
const BRIDGE = "Son olarak ailenizle ilgili birkaç kısa soru soracağım.";

const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const texts = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s.msgs.map((m) => m.text);
};
const asking = async (item_id: string, answered: number) => {
  const s = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  s.question = { ...(s.question as object), item_id, label_tr: item_id, kind: "number" };
  s.progress = { ...(s.progress as object), answered };
  return SessionState.parse(s);
};
const phrase = (file: string, id: string) => {
  const text = readFileSync(resolve(root, "content/phrases", file), "utf8");
  const at = text.indexOf(`- id: ${id}\n`);
  expect(at).toBeGreaterThan(-1);
  return /\n\s+text(?:_tr)?: "([^"]+)"/.exec(text.slice(at))![1]!;
};

describe("pack revision 23, extra O-1: the family bridge line", () => {
  it("is the signed phrase in every language file", () => {
    expect(tr.chat.phrases.family_bridge).toBe(BRIDGE);
    for (const [d, file] of [[tr, "ui_phrases_tr.yaml"], [en, "ui_phrases_en.yaml"], [ar, "ui_phrases_ar.yaml"], [ru, "ui_phrases_ru.yaml"]] as const)
      expect(d.chat.phrases.family_bridge).toBe(phrase(file, "family_bridge"));
  });

  it("is said once, before the first question of the family block", async () => {
    const before = await asking("allergies", 7);
    const first = await asking("siblings_sisters", 8);
    const second = await asking("siblings_brothers", 9);
    const st = run([
      { type: "server", state: before, copy },
      { type: "server", state: first, copy },
    ]);
    expect(texts(st).filter((t) => t === BRIDGE)).toHaveLength(1);
    expect(texts(st).indexOf(BRIDGE)).toBeGreaterThan(texts(st).indexOf(before.question!.text_tr));
    const after = run([{ type: "server", state: second, copy }], st);
    expect(texts(after).filter((t) => t === BRIDGE)).toHaveLength(1);
  });

  it("is never said before another question", async () => {
    const st = run([{ type: "server", state: await asking("allergies", 3), copy }]);
    expect(texts(st)).not.toContain(BRIDGE);
  });
});
