import { expect, test } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * Owner decision 2026-12-26 (supersedes RB-68 round 11's start-aligned short row): "3+1, and the lower part spans
 * the 3 items with the same length instead of a lower width, in the Glisse design language". A short last row
 * stretches over the full grid width, its cards sharing it equally: every row as wide as the grid, the left and
 * right margins equal, one card height. Proof screenshots for 4, 5 and 7 answers at laptop and kiosk sizes.
 */
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
const OUT = "test-results/proof";
const WORDS: [string, string][] = [
  ["penicillin", "Penisilin"],
  ["painkillers", "Ağrı kesici"],
  ["peanuts", "Yer fıstığı"],
  ["pollen", "Polen"],
  ["latex", "Lateks eldiven"],
  ["nickel", "Nikel"],
  ["plaster", "Flaster"],
];

for (const [size, viewport] of Object.entries(SIZES))
  for (const count of [4, 5, 7]) {
    test(`a short last row stretches over the grid (${count} answers, ${size})`, async ({ browser, browserName }) => {
      test.setTimeout(90_000);
      const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const question = { item_id: "allergy_kinds", kind: "multi_choice", label_tr: "Neye alerjiniz var?", allow_unknown: false, options: WORDS.slice(0, count).map(([code, text_tr]) => ({ code, text_tr })) };
      await new FixtureApi({ resumeAt: "question_1", firstQuestion: question, presentation: { host: { intro_lines: [] } } }).install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      await expect(page.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(1500); // the cards' entrance
      await page.screenshot({ path: `${OUT}/${browserName}-${size}-grid-${count}.png` });
      const r = await page.evaluate(() => {
        const grid = document.querySelector<HTMLElement>(".sg-grid")!;
        const g = grid.getBoundingClientRect();
        const box = grid.closest(".sg-optwrap")!.getBoundingClientRect();
        const cards = [...grid.querySelectorAll<HTMLElement>("button.sg-opt")].map((b) => {
          const c = b.getBoundingClientRect();
          return { top: Math.round(c.top), left: c.left, right: c.right, w: c.width, h: c.height, wide: b.hasAttribute("data-wide"), name: b.textContent?.trim() };
        });
        const rows = new Map<number, typeof cards>();
        for (const c of cards) rows.set(c.top, [...(rows.get(c.top) ?? []), c]);
        return {
          cols: Number(grid.dataset.cols),
          grid: { left: g.left, right: g.right },
          margins: { left: g.left - box.left, right: box.right - g.right },
          rows: [...rows.values()].map((row) => ({
            n: row.length,
            left: Math.min(...row.map((c) => c.left)),
            right: Math.max(...row.map((c) => c.right)),
            widths: row.map((c) => Math.round(c.w)),
            heights: row.map((c) => Math.round(c.h)),
            wide: row.map((c) => c.wide),
          })),
        };
      });
      appendFileSync(`${(mkdirSync(OUT, { recursive: true }), OUT)}/grid.jsonl`, JSON.stringify({ browser: browserName, size, count, ...r }) + "\n");
      console.log("GRID " + JSON.stringify({ browser: browserName, size, count, ...r }));
      expect(Math.abs(r.margins.left - r.margins.right), "the grid's left and right margins are equal").toBeLessThanOrEqual(1);
      const heights = r.rows.flatMap((row) => row.heights);
      expect(Math.max(...heights) - Math.min(...heights), "one card height").toBeLessThanOrEqual(1);
      for (const row of r.rows) {
        // every row, the short last one too, spans the grid's whole width
        expect(Math.abs(row.left - r.grid.left), "row starts at the grid's start").toBeLessThanOrEqual(1);
        expect(Math.abs(row.right - r.grid.right), "row ends at the grid's end").toBeLessThanOrEqual(1);
        expect(Math.max(...row.widths) - Math.min(...row.widths), "equal cards in a row").toBeLessThanOrEqual(1);
      }
      if (count % r.cols) expect(r.rows.at(-1)!.wide.every(Boolean), "the short last row's cards are the wide ones").toBe(true);
      await ctx.close();
    });
  }
