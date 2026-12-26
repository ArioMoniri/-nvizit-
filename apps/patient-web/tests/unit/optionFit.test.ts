import { describe, expect, it } from "vitest";
import { ICON_BOX } from "@/stage/iconBoxes";
import { OPTION_ICON_FILES } from "@/stage/optionIcons";
import { PICTURE_STEP, cardCap, columnsFor, sizedRows, stepWells, fitPicture, gridUnits, holes, pictureFloor, spanOf, pictureShare, rowsBox, wholeRows } from "@/stage/optionFit";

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
    // landscape: a narrow column three, the kiosk's column beside her four, at every step (the root size follows the height)
    expect(columnsFor(true, 731, 17.5, 1)).toBe(3);
    for (const tz of [1, 1.15, 1.3]) {
      expect(columnsFor(true, 1012, 17.5, tz)).toBe(4);
      expect(columnsFor(true, 1423, 24.6, tz)).toBe(4);
    }
    for (const w of [700, 900, 1100, 1400]) for (const rem of [16, 20, 24]) {
      const at = [1, 1.15, 1.3].map((tz) => columnsFor(true, w, rem, tz));
      expect(at[1]!).toBeLessThanOrEqual(at[0]!);
      expect(at[2]!).toBeLessThanOrEqual(at[1]!);
    }
    // the places a short last row has before it stretches over them (owner decision 2026-12-26, spanOf below)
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
    // a longer question keeps the screen's card (whole rows and the bar), so the cards of a screen keep one size
    expect(pictureFloor(5)).toBe(1);
    expect(pictureFloor(8)).toBe(1);
  });

  it("one card per screen and step: two whole rows in the reference room, the pictures giving way", () => {
    // four answers: one row of four in landscape, two rows of two or three in portrait
    expect([4, 3, 2].map(sizedRows)).toEqual([1, 2, 2]);
    // 600 px of room and a 10 px gap: a card of at most 295 for two rows; one row keeps the bar's room
    expect(cardCap(600, 10)).toBe(295);
    expect(cardCap(600, 10, 1, 52)).toBe(548);
    // a designed card of 350 (its picture 200) comes down to 295 by its picture alone: share (295 - 150) / 200
    expect(pictureShare(350, 200, 295)).toBe(0.725);
    // one that fits keeps its picture whole; a floor and a smallest well hold
    expect(pictureShare(250, 120, 295)).toBe(1);
    expect(pictureShare(350, 200, 100, 0.35)).toBe(0.35);
    expect(pictureShare(350, 200, 100, 0, 44)).toBe(0.22);
    // the same inputs give the same share (rounded down, so a card never ends a hair over its room)
    const v = pictureShare(347.3, 191.7, 288.9);
    expect(347.3 - 191.7 + 191.7 * v).toBeLessThanOrEqual(288.9);
  });

  it("a larger size step never shows a smaller picture: the normal step gives way, then her figure at a larger one", () => {
    // room enough at every step: each keeps its own
    expect(stepWells([100, 115, 130], [100, 120, 140])).toEqual([100, 115, 130]);
    // the largest step has less room: the steps below come down to it, her figure gives way first (most)
    expect(stepWells([123, 95, 85], [123, 100, 94])).toEqual([94, 94, 94]);
    // her figure giving way brings a larger step up to the normal one
    expect(stepWells([120, 110, 100], [120, 125, 130])).toEqual([120, 120, 120]);
    for (const [fit, most] of [
      [[307, 280, 266], [307, 280, 266]],
      [[88, 94, 90], [88, 96, 99]],
      [[184, 239, 239], [184, 260, 280]],
    ] as const) {
      const w = stepWells(fit, most);
      expect(w[1]!).toBeGreaterThanOrEqual(w[0]!);
      expect(w[2]!).toBeGreaterThanOrEqual(w[1]!);
      w.forEach((x, t) => expect(x).toBeLessThanOrEqual(t === 0 ? fit[0]! : most[t]!));
    }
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
});

describe("owner decision 2026-12-26: a short last row stretches over the full width", () => {
  it("the grid's fine units divide a full row and any short row evenly", () => {
    expect([1, 2, 3, 4].map(gridUnits)).toEqual([1, 2, 6, 12]);
    for (const cols of [2, 3, 4]) for (let short = 1; short < cols; short++) expect(gridUnits(cols) % short, `${cols}/${short}`).toBe(0);
  });
  it("every row, the short last one too, is exactly the grid's width; its cards share it equally", () => {
    for (const cols of [2, 3, 4])
      for (let count = 1; count <= 13; count++) {
        const spans = Array.from({ length: count }, (_, n) => spanOf(n, count, cols));
        const rows: number[][] = [];
        for (let n = 0; n < count; n += cols) rows.push(spans.slice(n, n + cols));
        for (const row of rows) {
          expect(row.reduce((a, b) => a + b, 0), `${cols} cols, ${count} cards`).toBe(gridUnits(cols));
          expect(new Set(row).size, `${cols} cols, ${count} cards: equal widths in a row`).toBe(1);
        }
      }
  });
  it("3 columns: + 1 card spans all three, + 2 cards span 1.5 columns each", () => {
    expect([0, 1, 2, 3].map((n) => spanOf(n, 4, 3))).toEqual([2, 2, 2, 6]);
    expect([0, 1, 2, 3, 4].map((n) => spanOf(n, 5, 3))).toEqual([2, 2, 2, 3, 3]);
    expect(Array.from({ length: 7 }, (_, n) => spanOf(n, 7, 3))).toEqual([2, 2, 2, 2, 2, 2, 6]);
  });
});
