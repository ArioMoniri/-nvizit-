import { describe, expect, it } from "vitest";
import { unitWord } from "@/chat/answer";

/** The receipt's unit agrees with the number (the api's `forms`, picked by `Intl.PluralRules`). */
describe("unit words agree with their number", () => {
  const ru = { code: "gun", text_tr: "дней", forms: { one: "день", few: "дня", many: "дней", other: "дня" } };
  const ar = { code: "gun", text_tr: "يوم", forms: { zero: "يوم", one: "يوم", two: "يومان", few: "أيام", many: "يومًا", other: "يوم" } };
  const en = { code: "gun", text_tr: "days", forms: { one: "day", other: "days" } };

  it("Russian one, few, many", () => {
    expect([1, 2, 5, 11, 21, 22].map((n) => unitWord(ru, n, "ru"))).toEqual(["день", "дня", "дней", "дней", "день", "дня"]);
    expect(unitWord(ru, 2.5, "ru")).toBe("дня");
  });

  it("Arabic singular, dual, plural, many", () => {
    expect([1, 2, 3, 11, 100].map((n) => unitWord(ar, n, "ar"))).toEqual(["يوم", "يومان", "أيام", "يومًا", "يوم"]);
  });

  it("English and a word without forms", () => {
    expect([unitWord(en, 1, "en"), unitWord(en, 3, "en")]).toEqual(["day", "days"]);
    expect(unitWord({ code: "gun", text_tr: "gün" }, 3, "tr")).toBe("gün");
  });
});
