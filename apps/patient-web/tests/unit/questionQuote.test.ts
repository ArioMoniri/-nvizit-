import { describe, expect, it } from "vitest";
import { Question } from "@/lib/schemas";
import { tr } from "@/i18n/tr";

describe("v1.0.1: the pregnancy check shows the patient's own words (question.quote_tr)", () => {
  const base = { item_id: "pregnancy_stated_verify", kind: "yes_no", tier: "T1", text_tr: "Hamile olduğunuzu söylediniz; doğru anladım mı?" };
  it("the field is read when sent, and absent or null elsewhere", () => {
    expect(Question.parse({ ...base, quote_tr: "hamileyim" }).quote_tr).toBe("hamileyim");
    expect(Question.parse({ ...base, quote_tr: null }).quote_tr).toBeNull();
    expect(Question.parse(base).quote_tr).toBeUndefined();
  });
  it("the quoted line keeps her words exactly", () => {
    expect(tr.stage.quoteOf("hamileyim")).toBe('Sözleriniz: "hamileyim"');
  });
});
