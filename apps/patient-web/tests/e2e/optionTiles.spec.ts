import { expect, test, type Browser } from "@playwright/test";
import type { Lang } from "../../src/i18n";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Option tiles in every viewport: no name is ever hidden. Each tile, scrolled into view inside the grid,
 * shows its whole square and its whole name within the grid's visible box, and the point at the middle of
 * both is the tile itself (nothing, such as the Devam bar, lies over it: every part of the tile takes the tap).
 * The list is the signed allergy recall words (SIGNOFF.md), eight tiles, the longest names of the packs.
 * Every card is the same size, and the grid fills its rows from the start; an odd count leaves the end of the last
 * row empty, nothing is centred on its own (RB-68 rounds 9 to 11). The columns come from the screen alone: the
 * same in Turkish and Arabic.
 */
const VIEWPORTS = [
  { name: "landscape kiosk", width: 1366, height: 900 },
  { name: "full HD landscape", width: 1920, height: 1080 },
  { name: "portrait kiosk", width: 1080, height: 1920 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "phone", width: 390, height: 844 },
  { name: "small phone", width: 360, height: 640 },
] as const;

const WORDS: Record<"tr" | "ar", { text: string; words: [string, string][] }> = {
  tr: {
    text: "Neye alerjiniz var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz.",
    words: [
      ["penicillin", "Penisilin"],
      ["painkillers", "Ağrı kesici"],
      ["peanuts", "Yer fıstığı"],
      ["pollen", "Polen"],
      ["latex", "Lateks eldiven"],
      ["nickel", "Nikel (takı, kemer tokası)"],
      ["plaster", "Flaster"],
      ["detergent", "Çamaşır deterjanı"],
    ],
  },
  ar: {
    text: "ممّ لديكم حساسية؟ يمكنكم قول ما تتذكرونه أو كتابته.",
    words: [
      ["penicillin", "البنسلين"],
      ["painkillers", "المسكّنات"],
      ["peanuts", "الفول السوداني"],
      ["pollen", "حبوب اللقاح"],
      ["latex", "قفازات اللاتكس"],
      ["nickel", "النيكل (الحُليّ، إبزيم الحزام)"],
      ["plaster", "اللاصق الطبي"],
      ["detergent", "منظّف الغسيل"],
    ],
  },
};

const base = { kind: "multi_choice", tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null };

async function check(browser: Browser, viewport: { width: number; height: number }, language: Lang): Promise<void> {
  const w = WORDS[language as "tr" | "ar"];
  const question = { ...base, item_id: "allergy_kinds", label_tr: "Alerjiler", text_tr: w.text, options: w.words.map(([code, text_tr]) => ({ code, text_tr })) };
  // A pod with her clips (#425: a line whose voice cannot be heard gets a "Dinle" under her words a moment
  // later, and the cards' room shrinks then: a state of its own).
  const api = new FixtureApi({ resumeAt: "question_1", language, firstQuestion: question, presentation: {}, clips: true });
  const ctx = await browser.newContext({ viewport, hasTouch: true, locale: language === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await page.getByRole("button", { name: (language === "ar" ? ar : tr).stage.ready }).click({ timeout: 60_000 });
  await expect(page.locator(".sg-grid .sg-opt:not(.sg-opt--kb)")).toHaveCount(w.words.length, { timeout: 60_000 });
  // let the tiles' entrance and the dock's morph settle
  await page.waitForTimeout(1500);
  for (const [code, label] of w.words) {
    const tile = page.getByRole("button", { name: label });
    await tile.scrollIntoViewIfNeeded();
    await page.waitForTimeout(100);
    const r = await tile.evaluate((b) => {
      const grid = b.closest(".sg-scroll")!.getBoundingClientRect();
      const box = (el: Element) => el.getBoundingClientRect();
      const lb = box(b.querySelector(".sg-lb")!);
      const well = box(b.querySelector(".sg-well")!);
      const inside = (x: DOMRect) => x.top >= grid.top - 0.5 && x.bottom <= grid.bottom + 0.5 && x.left >= grid.left - 0.5 && x.right <= grid.right + 0.5;
      const hit = (x: DOMRect) => b.contains(document.elementFromPoint(x.left + x.width / 2, x.top + x.height / 2));
      const inView = (x: DOMRect) => x.top >= 0 && x.bottom <= window.innerHeight && x.left >= 0 && x.right <= window.innerWidth;
      return { label: inside(lb) && inView(lb), well: inside(well) && inView(well), hitLabel: hit(lb), hitWell: hit(well), wellH: well.height };
    });
    expect(r, `${code}`).toEqual({ label: true, well: true, hitLabel: true, hitWell: true, wellH: r.wellH });
    expect(r.wellH, `${code} target`).toBeGreaterThanOrEqual(48);
  }
  // RB-68 rounds 9 to 11: every card of the question has the same height, the picture area too; owner decision
  // 2026-12-26: a short last row stretches over the grid's width, its cards sharing it equally (optionFit.ts spanOf)
  const cards = await page.locator(".sg-grid .sg-opt").evaluateAll((els) =>
    els.map((e) => {
      const r = e.getBoundingClientRect();
      const w = e.querySelector(".sg-well")!.getBoundingClientRect();
      return { w: Math.round(r.width), h: Math.round(r.height), ww: Math.round(w.width), wh: Math.round(w.height), x: r.left, right: r.right };
    }),
  );
  for (const c of cards) expect({ h: c.h, wh: c.wh }).toEqual({ h: cards[0]!.h, wh: cards[0]!.wh });
  const starts = cards.map((c) => (language === "ar" ? Math.round(c.right) : Math.round(c.x)));
  const columns = [...new Set(starts.filter((_, n) => cards[n]!.w === cards[0]!.w))];
  expect(columns.length, "columns").toBeGreaterThanOrEqual(2);
  // the full rows: one card width; a short last row: equal cards spanning the whole width (its ends on the grid's)
  const full = cards.length - (cards.length % columns.length);
  for (const c of cards.slice(0, full)) expect(c.w).toBe(cards[0]!.w);
  const last = cards.slice(full);
  if (last.length) {
    for (const c of last) expect(Math.abs(c.w - last[0]!.w)).toBeLessThanOrEqual(1);
    expect(Math.round(Math.min(...last.map((c) => c.x))), "the short row starts at the grid's start").toBe(Math.round(Math.min(...cards.map((c) => c.x))));
    expect(Math.round(Math.max(...last.map((c) => c.right))), "the short row ends at the grid's end").toBe(Math.round(Math.max(...cards.map((c) => c.right))));
  }
  // two columns on a phone, three on a tablet and the portrait kiosk, three or four beside her in landscape
  if (viewport.width < viewport.height) expect(columns.length, "portrait columns").toBe(viewport.width >= 700 ? 3 : 2); // at the designed size
  else expect(columns.length, "landscape columns").toBeGreaterThanOrEqual(3);
  // "Yazarak yanıtla" is a key with its name under the grid, never a card
  await expect(page.locator(".sg-grid .sg-opt")).toHaveCount(w.words.length);
  await expect(page.locator(".sg-optfoot .sg-key").filter({ hasText: (language === "ar" ? ar : tr).stage.typeAnswer })).toBeVisible();
  await ctx.close();
}

for (const v of VIEWPORTS) {
  for (const lang of ["tr", "ar"] as const) {
    test(`every option name can be seen and tapped, ${v.name}, ${lang}`, async ({ browser }) => {
      test.setTimeout(120_000);
      await check(browser, { width: v.width, height: v.height }, lang);
    });
  }
}
