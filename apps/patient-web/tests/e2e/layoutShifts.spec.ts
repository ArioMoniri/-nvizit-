import { expect, test, type Browser, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync, renameSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * v1.0.1 (owner, demo bundle 12, item 4): "the UI jumps and breaks" when Viva and Vida share the page, when
 * the big body pictures appear, and when the what-you-told edit opens. Chromium's layout-shift entries (with
 * their sources) on each, unprompted by a tap, logged for the proof; the main column's position before and after.
 */
const OUT = "test-results/proof";
const SIZES = { "kiosk-portrait": { width: 1080, height: 1920 }, laptop: { width: 1440, height: 900 } } as const;
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const SITE = {
  item_id: "site_where",
  kind: "multi_choice",
  label_tr: "Bu şikâyetiniz vücudunuzun neresinde? Birden fazlasını seçebilirsiniz.",
  allow_unknown: false,
  options: [
    { code: "bas_yuz", text_tr: "Baş ya da yüz" },
    { code: "boyun", text_tr: "Boyun" },
    { code: "gogus", text_tr: "Göğüs" },
    { code: "karin", text_tr: "Karın" },
    { code: "sirt_bel", text_tr: "Sırt ya da bel" },
    { code: "kol", text_tr: "Kol, omuz ya da el" },
    { code: "bacak", text_tr: "Bacak, diz ya da ayak" },
  ],
};

async function open(browser: Browser, viewport: { width: number; height: number }, scenario: Scenario) {
  const ctx = await browser.newContext({
    viewport,
    hasTouch: viewport.width < 1200,
    locale: "tr-TR",
    serviceWorkers: "block",
    recordVideo: { dir: `${OUT}/video-tmp`, size: { width: Math.round(viewport.width / 2), height: Math.round(viewport.height / 2) } },
  });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    const w = window as unknown as { __shifts: object[] };
    w.__shifts = [];
    const name = (n: Node | null) => {
      if (!n || !(n instanceof Element)) return n ? n.nodeName : null;
      const c = typeof n.className === "string" ? n.className.trim().split(/\s+/).slice(0, 3).join(".") : "";
      return `${n.tagName.toLowerCase()}${c ? "." + c : ""}${n.getAttribute("data-d") ? `[data-d=${n.getAttribute("data-d")}]` : ""}`;
    };
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as unknown as { value: number; startTime: number; hadRecentInput: boolean; sources?: { node: Node | null; previousRect: DOMRectReadOnly; currentRect: DOMRectReadOnly }[] }[]) {
          w.__shifts.push({
            v: Math.round(e.value * 10000) / 10000,
            t: Math.round(e.startTime),
            input: e.hadRecentInput,
            src: (e.sources ?? []).map((s) => ({ node: name(s.node), from: [Math.round(s.previousRect.x), Math.round(s.previousRect.y), Math.round(s.previousRect.width), Math.round(s.previousRect.height)], to: [Math.round(s.currentRect.x), Math.round(s.currentRect.y), Math.round(s.currentRect.width), Math.round(s.currentRect.height)] })),
          });
        }
      }).observe({ type: "layout-shift", buffered: true });
    } catch {
      // not Chromium: no entries
    }
  });
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
  await page.goto("/");
  return { ctx, page };
}

const take = async (page: Page, from: number) => {
  const all = (await page.evaluate(() => (window as unknown as { __shifts: { v: number; t: number; input: boolean }[] }).__shifts)) as { v: number; t: number; input: boolean; src: unknown[] }[];
  const mine = all.filter((s) => s.t >= from);
  return { cls: Math.round(mine.filter((s) => !s.input).reduce((a, s) => a + s.v, 0) * 1000) / 1000, shifts: mine.filter((s) => s.v >= 0.005) };
};
/** Close the page's context and keep its film as test-results/proof/<browser>-<size>-shift-<screen>.webm. */
const film = async (page: Page, name: string) => {
  const v = page.video();
  await page.context().close();
  if (v) renameSync(await v.path(), `${OUT}/${name}.webm`);
};
const now = (page: Page) => page.evaluate(() => Math.round(performance.now()));
const say = (page: Page) => page.evaluate(() => {
  const r = document.querySelector(".sg-say")?.getBoundingClientRect();
  return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width)] : null;
});

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`layout shifts on the owner's three screens (${size})`, async ({ browser, browserName }) => {
    test.skip(browserName !== "chromium", "layout-shift entries are Chromium's");
    test.setTimeout(180_000);
    mkdirSync(OUT, { recursive: true });
    const rows: object[] = [];
    // A. Viva hands over to Vida and back (his prepared question, his clip)
    {
      const { page } = await open(browser, viewport, { resumeAt: "question_1", vidaAt: "question_1", presentation: { host: { intro_lines: [] } } });
      await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(1500);
      const t0 = await now(page);
      const before = await say(page);
      await page.waitForTimeout(9000);
      await page.screenshot({ path: `${OUT}/${browserName}-${size}-b12-shift-vida.png` });
      rows.push({ screen: "viva-vida", before, after: await say(page), ...(await take(page, t0)), fromLoad: await take(page, 0) });
      await film(page, `${browserName}-${size}-shift-vida`);
    }
    // B. the place ask's cards with their big body pictures (the localisation place ask, body glyphs), and a plain
    //    multi-choice of the same sites for comparison
    for (const [name, scenario] of [
      ["place-cards", { resumeAt: "question_1", localise: "body", presentation: { host: { intro_lines: [] } } }],
      ["site-cards", { resumeAt: "question_1", firstQuestion: SITE, presentation: { host: { intro_lines: [] } } }],
    ] as [string, Scenario][]) {
      const { page } = await open(browser, viewport, scenario);
      await expect(page.locator("button.sg-opt, .sg-dock .bm-map").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(4000);
      await page.screenshot({ path: `${OUT}/${browserName}-${size}-b12-shift-${name}.png` });
      const fonts = await page.evaluate(() => Math.round((performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined)?.domContentLoadedEventEnd ?? 0));
      rows.push({ screen: name, domReady: fonts, map: await page.locator(".sg-dock .bm-map").count(), fromLoad: await take(page, 0) });
      await film(page, `${browserName}-${size}-shift-${name}`);
    }
    // C. the end sheet's «Düzelt» opens its box
    {
      const { page } = await open(browser, viewport, { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } });
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 30_000 });
      await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
      await page.waitForTimeout(800);
      const before = await say(page);
      const t0 = await now(page);
      await page.locator(".sg-paper .sg-story .sg-storyfix").first().click();
      await page.waitForTimeout(1500);
      await page.screenshot({ path: `${OUT}/${browserName}-${size}-b12-shift-fix.png` });
      rows.push({ screen: "story-fix", before, after: await say(page), ...(await take(page, t0)) });
      await film(page, `${browserName}-${size}-shift-fix`);
    }
    // D. during the questions: the history sheet's answer reopened (the "what you told" edit during the visit)
    {
      const { page } = await open(browser, viewport, { resumeAt: "question_2", collected: true, presentation: { host: { intro_lines: [] } } });
      await expect(page.locator(".sg-dock")).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2500);
      try {
        // with the answer list (collected) the journey bar opens her notepad, whose lines carry the fix (#442)
        await page.locator("nav.sg-bar > button").first().click({ timeout: 10_000 });
        await page.waitForTimeout(900);
        const before = await say(page);
        const t0 = await now(page);
        await page.locator(".sg-sheet button.sg-it:not([disabled])").first().click({ timeout: 10_000 });
        await page.waitForTimeout(2500);
        await page.screenshot({ path: `${OUT}/${browserName}-${size}-b12-shift-history-fix.png` });
        rows.push({ screen: "history-fix", before, after: await say(page), ...(await take(page, t0)) });
      } catch (e) {
        rows.push({ screen: "history-fix", error: (e as Error).message.split("\n")[0] });
      }
      await film(page, `${browserName}-${size}-shift-history-fix`);
    }
    for (const r of rows) {
      appendFileSync(`${OUT}/shifts.jsonl`, JSON.stringify({ size, ...r }) + "\n");
      console.log("SHIFT " + JSON.stringify({ size, ...r }).slice(0, 3000));
    }
  });
}
