import { describe, expect, it } from "vitest";
import { cardsOutside, quietLead } from "@/stage/Dock";
import { en } from "@/i18n/en";
import { tr } from "@/i18n/tr";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";

/**
 * Patient safety, hotfix H2 (owner decision 2026-12-26, C-MED gate): «Bilmiyorum» in the first row of every choice
 * grid, and the «Diğer seçenekler» bar names exactly how many cards it hides, in the session's language.
 */
const ROW = 300; // a card's height plus the gap
/** A grid of `count` cards in `cols` columns, `rows` whole rows visible in the box. */
const grid = (count: number, cols: number, rows: number, scrolled = 0) => ({
  box: { top: 0, bottom: rows * ROW - 20 },
  cards: Array.from({ length: count }, (_, i) => ({ top: Math.floor(i / cols) * ROW - scrolled, height: ROW - 20 })),
});

describe("hotfix H2: the choice grid's first row and the bar's count", () => {
  it("«Bilmiyorum» comes after the first row's options: 3 options and «Bilmiyorum» in four columns", () => {
    expect(quietLead(8, 1, 4)).toBe(3);
    expect(quietLead(29, 1, 4)).toBe(3);
    expect(quietLead(9, 1, 3)).toBe(2);
    expect(quietLead(2, 1, 4)).toBe(2); // a short list: «Bilmiyorum» last, as before
    expect(quietLead(5, 2, 4)).toBe(2); // two quiet cards («Hiçbiri», «Bilmiyorum») both in the first row
    expect(quietLead(3, 1, 1)).toBe(0);
  });

  it("the count is every card outside the visible rows: options + «Bilmiyorum» less those shown", () => {
    for (const options of [3, 4, 5, 6, 7, 8, 9, 13, 16, 29]) {
      const count = options + 1;
      for (const [cols, rows] of [
        [4, 1],
        [3, 2],
        [3, 1],
        [4, 2],
      ] as const) {
        const g = grid(count, cols, rows);
        expect(cardsOutside(g.box, g.cards), `${options} options, ${cols}×${rows}`).toBe(Math.max(0, count - cols * rows));
      }
    }
  });

  it("scrolled one row on, the cards above count as hidden too; a card's small entrance lift never counts", () => {
    const g = grid(10, 4, 1, ROW);
    expect(cardsOutside(g.box, g.cards)).toBe(6);
    const lifted = grid(4, 4, 1).cards.map((c) => ({ ...c, top: c.top + 24 }));
    expect(cardsOutside(grid(4, 4, 1).box, lifted)).toBe(0);
  });

  it("the bar's words in each language name the number (signed: C-MED, the owner)", () => {
    expect(tr.chat.moreCount(5)).toBe("Diğer seçenekler: 5 tane daha");
    expect(en.chat.moreCount(5)).toBe("Other options: 5 more");
    expect(ar.chat.moreCount(5)).toBe("خيارات أخرى (+5)");
    expect(ru.chat.moreCount(5)).toBe("Другие варианты: ещё 5");
  });
});
