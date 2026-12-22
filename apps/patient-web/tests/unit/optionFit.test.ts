import { describe, expect, it } from "vitest";
import { ICON_BOX } from "@/stage/iconBoxes";
import { OPTION_ICON_FILES } from "@/stage/optionIcons";
import { PICTURE_RATIOS, columnChoices, fitPicture, holes, initialOf, keyboardInGrid, scrollBox } from "@/stage/optionFit";

describe("the answer cards' fit (RB-68 round 10)", () => {
  it("never a row with a hole: column counts that leave two or more places empty are not tried, the keyboard fills one", () => {
    for (let n = 2; n <= 12; n++) {
      for (const landscape of [false, true]) {
        const choices = columnChoices(n, landscape);
        expect(choices.length, `${n}`).toBeGreaterThan(0);
        for (const c of choices) {
          expect(c, `${n} ${c}`).toBeLessThanOrEqual(n);
          expect(holes(n, c), `${n} cards in ${c} columns`).toBeLessThanOrEqual(1);
        }
      }
    }
    // portrait: two columns first; landscape: whole rows first (three for 3, 5, 6, 9; four for 4, 8)
    expect(columnChoices(3, false)[0]).toBe(2);
    expect(columnChoices(8, false)[0]).toBe(2);
    expect(columnChoices(3, true)[0]).toBe(3);
    expect(columnChoices(4, true)[0]).toBe(4);
    expect(columnChoices(5, true)[0]).toBe(3);
    expect(columnChoices(8, true)[0]).toBe(4);
    // three answers in two columns: the keyboard is the fourth card; four in two: it stays below
    expect(keyboardInGrid(3, 2, true)).toBe(true);
    expect(keyboardInGrid(4, 2, true)).toBe(false);
    expect(keyboardInGrid(3, 2, false)).toBe(false);
  });

  it("a scrolling grid shows whole rows and a peek of the next, at least one row", () => {
    // 400 px of room, cards 150 tall with a 10 px gap: two whole rows (320) and 42% of the next
    expect(scrollBox(400, 150, 10, 8)).toBe(Math.round(8 + 2 * 160 + 0.42 * 150));
    expect(scrollBox(100, 150, 10, 8)).toBe(Math.round(8 + 160 + 0.42 * 150));
  });

  it("brings every picture to one optical size and centre, never blowing a small one up far", () => {
    expect(OPTION_ICON_FILES.every((f) => ICON_BOX[f])).toBe(true);
    const area = (name: string, ratio: number) => {
      const [, , w, h] = ICON_BOX[name]!;
      const f = fitPicture(ICON_BOX[name], ratio);
      return { a: w * h * f.scale * f.scale, w: w * f.scale, h: h * f.scale, f };
    };
    for (const ratio of PICTURE_RATIOS) {
      for (const name of OPTION_ICON_FILES) {
        const { w, h, f } = area(name, ratio);
        expect(w, name).toBeLessThanOrEqual(0.9 * ratio + 1e-3);
        expect(h, name).toBeLessThanOrEqual(0.88 + 1e-3);
        expect(f.scale, name).toBeLessThanOrEqual(1.4);
      }
    }
    // a wide tray of glasses and a tall bottle read alike: their drawn areas within a third of each other
    const tray = area("glass-3", 4 / 3).a;
    const bottle = area("detergent", 4 / 3).a;
    expect(Math.max(tray, bottle) / Math.min(tray, bottle)).toBeLessThan(1.35);
    expect(fitPicture(undefined, 2)).toEqual({ scale: 1, dx: 0, dy: 0 });
  });

  it("the neutral mark of a card with no picture is the name's first letter, in any script", () => {
    expect(initialOf("düzensiz", "tr")).toBe("D");
    expect(initialOf("ılık", "tr")).toBe("I");
    expect(initialOf("iyi", "tr")).toBe("İ");
    expect(initialOf("  بشكل غير منتظم", "ar")).toBe("ب");
  });
});
