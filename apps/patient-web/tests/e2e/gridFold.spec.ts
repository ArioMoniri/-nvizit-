import { expect, test, type Browser, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Patient safety, hotfix H2 (owner decision 2026-12-26, C-MED gate): on a choice grid that does not fit, «Bilmiyorum»
 * is always in the first visible row, never behind the «Diğer seçenekler» bar; the bar names how many cards it hides;
 * and the bar reveals the red-flag-relevant places (pain_location «Kalça», abd_location «Yan taraf, bele doğru»,
 * pain_sites «Bel», «Sağ yan», «Sol yan»), which a touch tap then answers.
 * Every single/multi choice item of the packs (tests/e2e/fixtures/choiceQuestions.json, generated from content/packs).
 */
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(resolve(__dirname, "fixtures/choiceQuestions.json"), "utf8")).items;
const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const SIZES = [
  { name: "landscape kiosk 1280x800", width: 1280, height: 800 },
  { name: "landscape kiosk 1280x900", width: 1280, height: 900 },
  { name: "portrait kiosk 1080x1920", width: 1080, height: 1920 },
];
const UNKNOWN = "Bilmiyorum";

const question = (it: Item) => ({ item_id: it.item_id, kind: it.kind, label_tr: it.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: it.options });

async function openOn(browser: Browser, size: { width: number; height: number }, it: Item): Promise<{ page: Page; api: FixtureApi }> {
  const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: question(it), presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
  // let the grid settle (its fit is measured before paint; fonts can refit it once)
  await expect(async () => {
    const a = await layout(page);
    await page.waitForTimeout(400);
    expect(JSON.stringify(await layout(page))).toBe(JSON.stringify(a));
  }).toPass({ timeout: 20_000 });
  return { page, api };
}

/** The grid as drawn: each card's label, whether its centre is inside the scroll box, the first row's cards, the bar. */
async function layout(page: Page) {
  return page.evaluate(() => {
    const sc = document.querySelector(".sg-dock .sg-scroll");
    const b = sc?.getBoundingClientRect();
    const cards = Array.from(document.querySelectorAll<HTMLElement>(".sg-dock .sg-grid > .sg-opt")).map((el) => {
      const r = el.getBoundingClientRect();
      const mid = r.top + r.height / 2;
      return { label: (el.querySelector(".sg-lb")?.textContent ?? "").trim(), top: Math.round(r.top), inside: !!b && mid >= b.top && mid <= b.bottom && mid >= 0 && mid <= innerHeight };
    });
    const firstTop = cards.length ? Math.min(...cards.map((c) => c.top)) : 0;
    const bar = document.querySelector<HTMLElement>(".sg-dock .sg-more");
    return { cards, firstRow: cards.filter((c) => Math.abs(c.top - firstTop) < 4).map((c) => c.label), bar: bar ? (bar.textContent ?? "").trim() : null };
  });
}

const posts = (api: FixtureApi, from = 0) => api.calls.filter((c) => c.method === "POST" && /answers$/.test(c.path)).map((c) => c.body as { item_id: string; value: unknown }).slice(from);

for (const size of SIZES) {
  test(`(H2) «Bilmiyorum» in the first visible row and the bar's count true, on every choice question: ${size.name}`, async ({ browser }) => {
    test.setTimeout(900_000);
    const report: string[] = [];
    for (const it of ITEMS) {
      const { page } = await openOn(browser, size, it);
      const l = await layout(page);
      const unknown = l.cards.find((c) => c.label === UNKNOWN);
      const hidden = l.cards.filter((c) => !c.inside).length;
      report.push(`${it.item_id}(${it.options.length}): hidden ${hidden}, bar ${l.bar ?? "-"}`);
      expect(unknown, `${it.item_id}: «Bilmiyorum» on the grid`).toBeDefined();
      expect(unknown?.inside, `${it.item_id}: «Bilmiyorum» visible without opening the bar`).toBe(true);
      expect(l.firstRow, `${it.item_id}: «Bilmiyorum» in the first row`).toContain(UNKNOWN);
      if (hidden > 0) expect(l.bar, `${it.item_id}: the bar names the ${hidden} hidden`).toBe(`Diğer seçenekler (+${hidden})`);
      else expect(l.bar === null || l.bar === "Diğer seçenekler", `${it.item_id}: no count when nothing is hidden`).toBe(true);
      await page.context().close();
    }
    test.info().annotations.push({ type: `grid fold ${size.name}`, description: report.join("; ") });
  });

  for (const c of [
    { item: "pain_location", words: ["Kalça"] },
    { item: "abd_location", words: ["Yan taraf, bele doğru"] },
    { item: "pain_sites", words: ["Bel", "Sağ yan (böğür)", "Sol yan (böğür)"] },
  ]) {
    for (const word of [...c.words, UNKNOWN]) {
      test(`(H2) ${c.item}: «${word}» reached (through the bar if hidden) and a touch tap answers it: ${size.name}`, async ({ browser }) => {
        test.setTimeout(150_000);
        const it = ITEMS.find((x) => x.item_id === c.item)!;
        const { page, api } = await openOn(browser, size, it);
        const target = page.locator(".sg-dock .sg-grid > .sg-opt").filter({ has: page.locator(".sg-lb", { hasText: new RegExp(`^${word.replace(/[()]/g, "\\$&")}$`) }) });
        await expect(target).toHaveCount(1);
        for (let i = 0; i < 40; i++) {
          const l = await layout(page);
          if (l.cards.find((x) => x.label === word)?.inside) break;
          expect(l.bar, `«${word}» hidden, so the bar is there`).not.toBeNull();
          const bar = await page.locator(".sg-dock .sg-more").boundingBox();
          await page.touchscreen.tap(bar!.x + bar!.width / 2, bar!.y + bar!.height / 2);
          await page.waitForTimeout(500);
        }
        expect((await layout(page)).cards.find((x) => x.label === word)?.inside, `«${word}» on screen`).toBe(true);
        await page.waitForTimeout(700); // the tap guard: the cards moved with the scroll
        const from = posts(api).length;
        const box = await target.boundingBox();
        await page.touchscreen.tap(box!.x + box!.width / 2, box!.y + box!.height / 2);
        const code = word === UNKNOWN ? "unknown" : it.options.find((o) => o.text_tr === word)!.code;
        if (it.kind === "multi_choice" && word !== UNKNOWN) {
          await expect(target).toHaveAttribute("aria-pressed", "true");
          await page.waitForTimeout(700);
          const done = page.locator(".sg-dock .sg-key--pri").first();
          const d = await done.boundingBox();
          await page.touchscreen.tap(d!.x + d!.width / 2, d!.y + d!.height / 2);
        }
        await expect.poll(() => posts(api, from).length, { timeout: 15_000, message: `«${word}» posted` }).toBeGreaterThanOrEqual(1);
        const p = posts(api, from)[0]!;
        expect(p.item_id).toBe(it.item_id);
        expect(Array.isArray(p.value) ? (p.value as unknown[]).includes(code) : p.value === code, `posted ${JSON.stringify(p.value)} for «${word}»`).toBe(true);
        await page.context().close();
      });
    }
  }
}
