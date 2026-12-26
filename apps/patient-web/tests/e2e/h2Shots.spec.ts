import { expect, test } from "@playwright/test";
import { readFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { FixtureApi, type Scenario } from "./fixtureApi";

// PROOF ONLY (C-UI, hotfix H2): before/after stills for the owner. Never merged.
type Item = { item_id: string; kind: string; label_tr: string; options: { code: string; text_tr: string }[] };
const ITEMS: Item[] = JSON.parse(readFileSync(resolve(__dirname, "fixtures/choiceQuestions.json"), "utf8")).items;
const SIDE = process.env.SIDE ?? "x";
const SIZES = [
  { w: 1280, h: 800 },
  { w: 1280, h: 900 },
  { w: 1080, h: 1920 },
];
for (const id of ["pain_location", "abd_location", "pain_sites", "cannot_bear_weight"]) {
  for (const s of SIZES) {
    test(`still ${id} ${s.w}x${s.h}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const it = ITEMS.find((x) => x.item_id === id)!;
      const ctx = await browser.newContext({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const api = new FixtureApi({ resumeAt: "question_1", firstQuestion: { item_id: it.item_id, kind: it.kind, label_tr: it.label_tr, tier: "T1", red_flag: false, allow_unknown: true, options: it.options }, presentation: { host: { intro_lines: [] } }, collected: true } as Scenario);
      await api.install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      await expect(page.locator(".sg-dock .sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2500);
      mkdirSync("h2-shots", { recursive: true });
      await page.screenshot({ path: `h2-shots/${SIDE}-${id}-${s.w}x${s.h}.png` });
      const bar = page.locator(".sg-dock .sg-more");
      const info = await page.evaluate(() => ({ bar: document.querySelector(".sg-dock .sg-more")?.textContent?.trim() ?? null, first: Array.from(document.querySelectorAll(".sg-dock .sg-grid > .sg-opt")).slice(0, 6).map((e) => e.textContent?.trim()) }));
      console.log(`SHOT ${SIDE} ${id} ${s.w}x${s.h} ${JSON.stringify(info)}`);
      if (await bar.count()) {
        const b = (await bar.boundingBox())!;
        await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
        await page.waitForTimeout(900);
        await page.screenshot({ path: `h2-shots/${SIDE}-${id}-${s.w}x${s.h}-opened.png` });
      }
      await ctx.close();
    });
  }
}
