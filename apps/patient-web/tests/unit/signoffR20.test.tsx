import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, readBack, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { READBACK_OLD_FORM } from "@/chat/readback";
import ctx from "../fixtures/context_session.json";
import redCore from "../fixtures/states/red_core.json";

/**
 * Pack revision 20 (2026-12-19), the booth's part of sign-off items 10 and 11:
 * item 10: a yes/no answer is read back with the item's signed label and the signed ending ("Yani bebek
 * hareketlerinde azalma yok, doğru mu?"); other kinds, and the labels marked as reading badly, keep the old form;
 * item 11: the signed bridging sentence is said once, before the first RED-core question.
 */

const booth = ctx as BoothContext;
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const root = resolve(__dirname, "../../../..");

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};
const texts = (st: ChatState) => shown(st).msgs.map((m) => m.text);

const yesNo = async (item_id: string, label: string | null, kind = "yes_no") => {
  const s = await stateFixture("question_1");
  s.question = { ...(s.question as object), item_id, label_tr: label, kind };
  return SessionState.parse(s);
};
const phrase = (file: string, id: string) => {
  const text = readFileSync(resolve(root, "content/phrases", file), "utf8");
  const at = text.indexOf(`- id: ${id}\n`);
  expect(at).toBeGreaterThan(-1);
  const m = /\n\s+text(?:_tr)?: "([^"]+)"/.exec(text.slice(at));
  return m![1]!;
};

describe("sign-off item 10: the read-back of a yes/no answer", () => {
  it("the two endings are the signed phrases, in every language file", () => {
    expect(tr.chat.phrases.confirm_absent_ending).toBe("yok, doğru mu?");
    expect(tr.chat.phrases.confirm_present_ending).toBe("var, doğru mu?");
    for (const [d, file] of [[tr, "ui_phrases_tr.yaml"], [en, "ui_phrases_en.yaml"], [ar, "ui_phrases_ar.yaml"], [ru, "ui_phrases_ru.yaml"]] as const) {
      for (const id of ["confirm_absent_ending", "confirm_present_ending", "red_core_bridge"] as const) expect(d.chat.phrases[id]).toBe(phrase(file, id));
    }
  });

  const cases: [string, string, string, string, string][] = [
    // Round-23 P8: "Yani: Hayır, doğru mu?" on "… azaldı mı?" could be confirmed with the opposite meaning.
    ["preg_reduced_movements", "Bebek hareketlerinde azalma", "no", "Hayır", "Yani bebek hareketlerinde azalma yok, doğru mu?"],
    ["preg_reduced_movements", "Bebek hareketlerinde azalma", "yes", "Evet", "Yani bebek hareketlerinde azalma var, doğru mu?"],
    ["preg_vaginal_bleeding", "Gebelikte vajinal kanama", "yes", "Evet", "Yani gebelikte vajinal kanama var, doğru mu?"],
    ["drowsy_confused", "Aşırı uyku hâli ya da kafa karışıklığı", "no", "Hayır", "Yani aşırı uyku hâli ya da kafa karışıklığı yok, doğru mu?"],
    ["uro_nausea", "Bulantı ya da kusma", "yes", "Evet", "Yani bulantı ya da kusma var, doğru mu?"],
  ];
  it.each(cases)("%s %s: the label and the signed ending", async (item, label, value, answer, expected) => {
    const s = await yesNo(item, label);
    expect(readBack(s.question!, { value, label: answer }, copy)).toBe(expected);
    const st = run([{ type: "server", state: s, copy }, { type: "whyCheck", q: s.question!, candidate: { value, label: answer }, copy }]);
    expect(texts(st).at(-1)).toBe(expected);
  });

  it("'Bilmiyorum' keeps the old form: neither var nor yok", async () => {
    const s = await yesNo("preg_reduced_movements", "Bebek hareketlerinde azalma");
    expect(readBack(s.question!, { value: "unknown", label: "Bilmiyorum" }, copy)).toBe("Yani bebek hareketlerinde azalma — Bilmiyorum, doğru mu?");
  });

  it("other question kinds keep the current form", async () => {
    const s = await yesNo("onset", "Başlangıç", "single_choice");
    expect(readBack(s.question!, { value: "weeks", label: "1 hafta önce" }, copy)).toBe("Yani 1 hafta önce, doğru mu?");
    const n = await yesNo("severity", "Şikâyetin şiddeti", "scale");
    expect(readBack(n.question!, { value: 9, label: "9" }, copy)).toBe("Yani 9, doğru mu?");
  });

  it("without a signed label the read-back is as before", async () => {
    const s = await yesNo("preg_reduced_movements", null);
    expect(readBack(s.question!, { value: "no", label: "Hayır" }, copy)).toBe("Yani hayır, doğru mu?");
  });

  it("a label marked as reading badly keeps the old form", async () => {
    // "idrar yapamama yok" (a double negative on a red flag), "ateş düşürücü verildi yok" (no sentence).
    const cases: [string, string, string, string][] = [
      ["urinary_retention", "İdrar yapamama", "Hayır", "Yani idrar yapamama — Hayır, doğru mu?"],
      ["antipyretic_given", "Ateş düşürücü verildi", "Evet", "Yani ateş düşürücü verildi — Evet, doğru mu?"],
      ["self_harm_thoughts", "Kendine zarar verme düşüncesi", "Hayır", "Yani kendine zarar verme düşüncesi — Hayır, doğru mu?"],
      ["blood_vomit_stool", "Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı", "Evet", "Yani kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı — Evet, doğru mu?"],
    ];
    for (const [item, label, answer, expected] of cases) {
      const s = await yesNo(item, label);
      expect(READBACK_OLD_FORM.has(item)).toBe(true);
      expect(readBack(s.question!, { value: answer === "Evet" ? "yes" : "no", label: answer }, copy)).toBe(expected);
    }
  });

  it("the labels the build left in the old form are the 28 the sign-off record lists for the owner", () => {
    const record = readFileSync(resolve(root, "docs/review/clinical-signoff-r20-2026-12-19.md"), "utf8");
    const line = record.split("\n").find((l) => l.startsWith("Read-back, old form kept (28):"));
    expect(line).toBeDefined();
    const listed = [...line!.matchAll(/`([a-z0-9_]+)`/g)].map((m) => m[1]!);
    expect(listed).toHaveLength(28);
    expect(new Set(listed)).toEqual(new Set(READBACK_OLD_FORM));
    expect(READBACK_OLD_FORM.size).toBe(28);
  });

  it("the approved frame is Turkish: the other languages keep their read-back", async () => {
    const s = await yesNo("drowsy_confused", "Drowsiness or confusion");
    const c: Copy = { ...copy, t: en, p: en.chat.phrases, lang: "en" };
    expect(readBack(s.question!, { value: "no", label: "No" }, c)).toBe("So drowsiness or confusion — No, is that right?");
  });
});

describe("sign-off item 11: the bridging sentence of the RED core", () => {
  const BRIDGE = "Görevli gelene kadar size birkaç kısa soru soracağım. Cevaplarınız size daha hızlı yardım edilmesini sağlar. İstemezseniz durabilirsiniz.";
  const state = SessionState.parse(redCore);

  it("is the signed phrase", () => {
    expect(tr.chat.phrases.red_core_bridge).toBe(BRIDGE);
    expect(BRIDGE).toHaveLength(137);
  });

  it("is said once, before the first RED-core question", () => {
    const st = run([{ type: "server", state, copy }]);
    const said = texts(st);
    expect(said.filter((t) => t === BRIDGE)).toHaveLength(1);
    expect(said.indexOf(BRIDGE)).toBeLessThan(said.indexOf(state.question!.text_tr));
    expect(said.indexOf(tr.redCore.banner)).toBeLessThan(said.indexOf(BRIDGE));
    // The next core question: no second bridge.
    const next = SessionState.parse({ ...redCore, question: { ...redCore.question, item_id: "current_medicines", text_tr: "Her gün ya da düzenli kullandığınız bir ilaç var mı?" } });
    const after = run([{ type: "server", state: next, copy }], shown(st));
    expect(texts(after).filter((t) => t === BRIDGE)).toHaveLength(1);
    expect(texts(after).at(-1)).toBe("Her gün ya da düzenli kullandığınız bir ilaç var mı?");
  });

  it("is never said in the ordinary questions", async () => {
    const s = SessionState.parse(await stateFixture("question_1"));
    expect(texts(run([{ type: "server", state: s, copy }]))).not.toContain(BRIDGE);
  });

  it("follows the session language", () => {
    const c: Copy = { ...copy, t: en, p: en.chat.phrases, lang: "en" };
    expect(texts(run([{ type: "server", state, copy: c }]))).toContain(en.chat.phrases.red_core_bridge);
  });
});
