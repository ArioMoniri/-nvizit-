import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { sentences } from "@/chat/turns";
import { digitsToWords, dropScaleEcho, wordsToDigits } from "@/lib/numbersTr";

/**
 * Owner report (24 Dec): "Safari doesn't work, it crashes, and even numbers can't be entered". A regular
 * expression with a lookbehind is a syntax error in Safari before 16.4: the booth's script never starts, the page
 * stands drawn but nothing answers a tap, not even the T.C. keypad. The booth's code has none, and the three
 * rewritten readers give what the lookbehind versions gave.
 */
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? files(p) : /\.(ts|tsx)$/.test(n) && !/\.test\./.test(n) ? [p] : [];
  });
}

describe("the booth starts in older Safari", () => {
  it("no lookbehind anywhere in the booth's code", () => {
    const hits = files("src").filter((f) => /\(\?<[=!]/.test(readFileSync(f, "utf8")));
    expect(hits).toEqual([]);
  });

  // The lookbehind versions, as they were (Node can run them), to compare against.
  const OLD = {
    sentences: (t: string) => t.trim().split(new RegExp("(?<=[.!?؟…])\\s+", "u")).filter(Boolean),
    digits: (t: string, f: (w: string, fr?: string) => string) => t.replace(new RegExp("(?<![\\p{L}\\p{N},'’])(\\d+)(?:,(\\d+))?(?![\\p{L}\\p{N}'’]|,\\d)", "gu"), (_, w: string, fr?: string) => f(w, fr)),
    scale: (t: string) => t.replace(new RegExp("(?<!\\d)10\\s*(?:'?\\s*(?:üzerinden|uzerinden|üstünden|ustunden)|'?\\s*da|'?\\s*dan)(?=\\s|$)", "giu"), " "),
  };
  const TEXTS = [
    "",
    "Başım ağrıyor. Ne zamandır?",
    "1.5 mg aldım… sonra   ne oldu? Bilmiyorum!",
    "a. . b",
    "Sorun yok.\n\nPeki ağrı nerede؟ Sağda.",
    "3'ten fazla, B12 ve 2,5 tablet; 10 gün 007 kez",
    "x123 12a 1,5x 4, 5 ’7 ,8 9’",
    "on üzerinden yedi 10 üzerinden 7 110 üzerinden 10'da 7 10 dan 10dan",
    "10 da",
    "sıfır ile on arasında 10 Üzerinden 8",
  ];

  it("sentences cut where they always did", () => {
    for (const t of TEXTS) expect(sentences(t), JSON.stringify(t)).toEqual(OLD.sentences(t));
  });

  it("numbers are spelled out where they always were", () => {
    // Spelled forms come from digitsToWords itself: compare which spans changed, on a marker per number.
    for (const t of TEXTS) {
      const mark = OLD.digits(t, (w, fr) => `<${w}${fr ? `,${fr}` : ""}>`);
      const now = digitsToWords(t);
      const want = mark.replace(/<(\d+)(?:,(\d+))?>/g, (_, w: string, fr?: string) => digitsToWords(fr ? ` ${w},${fr} ` : ` ${w} `).trim());
      expect(now, JSON.stringify(t)).toBe(want);
    }
  });

  it("a 0–10 answer loses the scale's own end where it always did", () => {
    const old = (t: string) =>
      OLD.scale(wordsToDigits(t).replace(/\b0\s*(?:ile|ila|-|–)\s*10\s*(?:arasında|arası|arasi)?/giu, " "))
        .replace(/\s+/g, " ")
        .trim();
    for (const t of TEXTS) expect(dropScaleEcho(t), JSON.stringify(t)).toBe(old(t));
    expect(dropScaleEcho("10 üzerinden 7")).toBe("7");
    expect(dropScaleEcho("110 üzerinden 8")).toContain("110");
    expect(dropScaleEcho("10'da 7")).toBe("7");
  });
});
