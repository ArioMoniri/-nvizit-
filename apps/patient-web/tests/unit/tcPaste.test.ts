import { describe, expect, it } from "vitest";
import { tcDigits } from "@/stage/inputMode";

describe("kit 3f.1: a pasted T.C. number", () => {
  it("keeps the digits only, at most 11", () => {
    expect(tcDigits("123 456 789 01", 11)).toBe("12345678901");
    expect(tcDigits("123-456-789-01", 11)).toBe("12345678901");
    expect(tcDigits(" 1.2.3.4.5.6.7.8.9.0.1 \n", 11)).toBe("12345678901");
    expect(tcDigits("T.C. 12345678901", 11)).toBe("12345678901");
    expect(tcDigits("1234567890123", 11)).toBe("12345678901");
  });
  it("reads Eastern Arabic and Persian digits", () => {
    expect(tcDigits("١٢٣٤٥٦٧٨٩٠١", 11)).toBe("12345678901");
    expect(tcDigits("۱۲۳۴۵۶۷۸۹۰۱", 11)).toBe("12345678901");
  });
  it("leaves a short or empty paste short (never padded)", () => {
    expect(tcDigits("12 34", 11)).toBe("1234");
    expect(tcDigits("abc", 11)).toBe("");
  });
});
