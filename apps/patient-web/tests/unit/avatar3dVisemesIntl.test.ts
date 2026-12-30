import { describe, expect, it } from "vitest";
import { shapeOf } from "@/stage/avatar3d/liveVisemes";
import { arabicVowels, tokens } from "@/stage/avatar3d/visemes";

describe("Avatar demo: mouth shapes for Russian and Arabic lines, and from live speech", () => {
  it("reads Russian letters as mouth shapes", () => {
    expect(tokens("мама").map((t) => t.v)).toEqual(["PP", "aa", "PP", "aa"]);
    expect(tokens("Ру").map((t) => t.v)).toEqual(["RR", "U"]);
  });

  it("gives unvowelled Arabic an open vowel between consonants, and keeps written vowel marks", () => {
    // كتب (k-t-b, no marks): a vowel is inserted after each consonant that another consonant follows.
    const ktb = "\u0643\u062a\u0628";
    expect(arabicVowels(ktb)).toBe("\u0643\u064e\u062a\u064e\u0628");
    expect(tokens(ktb).map((t) => t.v)).toEqual(["kk", "aa", "DD", "aa", "PP"]);
    const marked = "\u0643\u064f\u062a\u0650\u0628";
    expect(arabicVowels(marked)).toBe(marked);
    expect(tokens(marked).map((t) => t.v)).toEqual(["kk", "U", "DD", "I", "PP"]);
  });

  it("turns live speech bands into a mouth shape that sums to how open the mouth is", () => {
    const sum = (w: Record<string, number | undefined>) => Object.values(w).reduce<number>((a, b) => a + (b ?? 0), 0);
    const vowel = shapeOf({ low: 0.2, mid: 0.6, high: 0.15, hiss: 0.05 }, 0.8);
    expect(vowel.aa).toBeGreaterThan(0.3);
    expect(sum(vowel)).toBeCloseTo(1, 5);
    const hiss = shapeOf({ low: 0.05, mid: 0.1, high: 0.2, hiss: 0.65 }, 0.5);
    expect((hiss.SS ?? 0) + (hiss.CH ?? 0)).toBeGreaterThan(0.3);
    expect(shapeOf({ low: 0.25, mid: 0.25, high: 0.25, hiss: 0.25 }, 0).sil).toBeCloseTo(1, 5);
  });
});
