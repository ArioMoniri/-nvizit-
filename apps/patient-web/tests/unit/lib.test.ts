import { describe, expect, it } from "vitest";
import { highlight } from "@/lib/highlight";
import { shortHash } from "@/lib/hash";
import { matchSpoken, spokenNumber, parseDecimal, fmtNumber, toggleMulti } from "@/lib/voiceMatch";
import type { Question } from "@/lib/schemas";

const q = (over: Partial<Question>): Question => ({
  item_id: "x",
  kind: "yes_no",
  text_tr: "Soru",
  help_tr: null,
  options: [],
  unit: null,
  allow_skip: false,
  allow_unknown: true,
  tier: "T1",
  clip_url: null,
  group_id: null,
  min: null,
  max: null,
  ...over,
});

describe("highlight", () => {
  it("marks spans and the active one", () => {
    const runs = highlight("abc def ghi", [{ start: 4, end: 7 }], [{ start: 4, end: 7 }]);
    expect(runs).toEqual([
      { t: "abc ", mark: false, active: false },
      { t: "def", mark: true, active: true },
      { t: " ghi", mark: false, active: false },
    ]);
  });
  it("clamps spans outside the text", () => {
    expect(highlight("ab", [{ start: -3, end: 99 }], []).map((r) => r.t)).toEqual(["ab"]);
  });
});

describe("shortHash", () => {
  it("groups the first 8 hex chars", () => {
    expect(shortHash("9f2c4a7be1d0")).toBe("9F2C-4A7B");
    expect(shortHash("sha256:abcd1234ff")).toBe("ABCD-1234");
  });
});

describe("matchSpoken", () => {
  it("matches Turkish yes/no words with Turkish letters at word ends", () => {
    expect(matchSpoken(q({}), "Hayır, yok")).toBe("no");
    expect(matchSpoken(q({}), "evet var")).toBe("yes");
    expect(matchSpoken(q({}), "anlamadım")).toBe("not_understood");
    expect(matchSpoken(q({}), "bilmiyorum")).toBe("unknown");
  });
  it("refuses ambiguous answers", () => {
    expect(matchSpoken(q({}), "evet hayır")).toBeNull();
    expect(matchSpoken(q({}), "kahvaltı")).toBeNull();
  });
  it("does not offer unknown when the item does not allow it", () => {
    expect(matchSpoken(q({ allow_unknown: false }), "bilmiyorum")).toBeNull();
  });
  it("matches a single option", () => {
    const sc = q({ kind: "single_choice", options: [{ code: "a", text_tr: "Sabah" }, { code: "b", text_tr: "Akşam" }] });
    expect(matchSpoken(sc, "genelde AKŞAM oluyor")).toBe("b");
  });
});

describe("numbers", () => {
  it("parses spoken and typed decimals without grouping", () => {
    expect(spokenNumber("iki buçuk yani 2,5 tane")).toBe("2,5");
    expect(parseDecimal("2,5")).toBe(2.5);
    expect(parseDecimal("")).toBeNull();
    expect(fmtNumber(12500)).toBe("12500");
    expect(fmtNumber(2.5)).toBe("2,5");
  });
  it("reads tr-TR thousands: 1.000 is one thousand, never one", () => {
    expect(spokenNumber("günde 1.000 miligram")).toBe("1.000");
    expect(parseDecimal("1.000")).toBe(1000);
    expect(spokenNumber("1.200,5 ml")).toBe("1.200,5");
    expect(parseDecimal("1.200,5")).toBe(1200.5);
    // A dot that cannot group thousands is ambiguous: no value is guessed.
    expect(parseDecimal("2.5")).toBeNull();
  });
});

describe("multi-choice 'Hiçbiri'", () => {
  it("is exclusive both ways", () => {
    expect(toggleMulti(["sweat", "nausea"], "none")).toEqual(["none"]);
    expect(toggleMulti(["none"], "sweat")).toEqual(["sweat"]);
    expect(toggleMulti(["sweat"], "nausea")).toEqual(["sweat", "nausea"]);
    expect(toggleMulti(["sweat", "nausea"], "sweat")).toEqual(["nausea"]);
    expect(toggleMulti(["none"], "none")).toEqual([]);
  });
});
