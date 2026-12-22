import { describe, expect, it } from "vitest";
import { ICON_BOX } from "@/stage/iconBoxes";
import { OPTION_ICON_FILES } from "@/stage/optionIcons";
import { PICTURE_STEP, columnsFor, fitPicture, holes, initialOf, pictureFloor, rowsBox, wholeRows } from "@/stage/optionFit";

describe("the answer cards' layout (RB-68 round 11)", () => {
  it("columns come from the screen and step alone: two on a phone, three on a tablet, kiosk and landscape, never more at a larger step", () => {
    // portrait: two on a phone, three from a tablet's width up, whatever the step or the count
    for (const w of [350, 390]) for (const tz of [1, 1.15, 1.3]) expect(columnsFor(false, w, 16, tz)).toBe(2);
    // the tablet (root 25.5 px) and the portrait kiosk (33.5 px): three at the designed size, two at a larger step
    expect(columnsFor(false, 707, 25.5, 1)).toBe(3);
    expect(columnsFor(false, 926, 33.5, 1)).toBe(3);
    for (const tz of [1.15, 1.3]) {
      expect(columnsFor(false, 707, 25.5, tz)).toBe(2);
      expect(columnsFor(false, 926, 33.5, tz)).toBe(2);
    }
    // landscape 16:9 (the root size follows the height): three at every step
    expect(columnsFor(true, 731, 17.5, 1)).toBe(3);
    expect(columnsFor(true, 1027, 24.6, 1)).toBe(3);
    expect(columnsFor(true, 1027, 24.6, 1.3)).toBe(3);
    // a very wide landscape screen: four at the designed size, three at the largest
    expect(columnsFor(true, 800, 17.5, 1)).toBe(4);
    expect(columnsFor(true, 800, 17.5, 1.3)).toBe(3);
    for (const w of [700, 900, 1100, 1400]) for (const rem of [16, 20, 24]) {
      const at = [1, 1.15, 1.3].map((tz) => columnsFor(true, w, rem, tz));
      expect(at[1]!).toBeLessThanOrEqual(at[0]!);
      expect(at[2]!).toBeLessThanOrEqual(at[1]!);
    }
    // an odd count leaves the end of the last row empty (no centred orphan, no keyboard filler)
    expect(holes(3, 2)).toBe(1);
    expect(holes(5, 3)).toBe(1);
    expect(holes(8, 3)).toBe(1);
  });

  it("the pictures grow with the size step by the text's own factor", () => {
    expect([...PICTURE_STEP]).toEqual([1, 1.15, 1.3]);
  });

  it("the pictures give way before any card is hidden: four answers or fewer always show whole", () => {
    expect(pictureFloor(3)).toBeLessThan(pictureFloor(5));
    expect(pictureFloor(4)).toBeLessThanOrEqual(0.4);
    expect(pictureFloor(8)).toBeGreaterThanOrEqual(0.5);
  });

  it("a box that cannot hold every row shows whole rows only, at least one", () => {
    // 400 px of room, cards 150 tall with a 10 px gap: two whole rows (310)
    expect(wholeRows(400, 150, 10)).toBe(2);
    expect(wholeRows(310, 150, 10)).toBe(2);
    expect(wholeRows(100, 150, 10)).toBe(1);
    expect(rowsBox(2, 150, 10, 8)).toBe(8 + 2 * 150 + 10);
    expect(rowsBox(1, 150, 10, 8)).toBe(158);
  });

  it("brings every picture to one optical size and centre, never blowing a small one up far", () => {
    expect(OPTION_ICON_FILES.every((f) => ICON_BOX[f])).toBe(true);
    const area = (name: string, ratio: number) => {
      const [, , w, h] = ICON_BOX[name]!;
      const f = fitPicture(ICON_BOX[name], ratio);
      return { a: w * h * f.scale * f.scale, w: w * f.scale, h: h * f.scale, f };
    };
    for (const ratio of [1, 4 / 3, 3 / 2, 2, 3]) {
      for (const name of OPTION_ICON_FILES) {
        const { w, h, f } = area(name, ratio);
        expect(w, name).toBeLessThanOrEqual(0.92 * ratio + 1e-3);
        expect(h, name).toBeLessThanOrEqual(0.92 + 1e-3);
        expect(f.scale, name).toBeLessThanOrEqual(1.5);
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
