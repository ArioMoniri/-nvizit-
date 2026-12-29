import { expect, test, type Browser, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * v1.0.1, owner feedback from the demos (bundle 12): proof screenshots and numbers at kiosk and laptop sizes.
 * Item 2: the consent page is never ringed or selected as a whole (a tap on its empty space, a double tap and
 * a long press on its words), while a real control still shows its focus ring.
 * Items 5 and 6: «Anlattıklarınız» readable (a real heading, every line in ink, «Düzelt» an obvious 56 px
 * button) and the fix box growing with its text.
 */
const SIZES = { "kiosk-portrait": { width: 1080, height: 1920 }, laptop: { width: 1440, height: 900 } } as const;
const OUT = "test-results/proof";
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/bundle12.jsonl`, JSON.stringify(row) + "\n");
  console.log("B12 " + JSON.stringify(row));
};

async function open(browser: Browser, viewport: { width: number; height: number }, scenario: Scenario) {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi(scenario).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
  await page.goto("/");
  return { ctx, page };
}

/** What the page shows as focused or selected after a gesture. */
const looked = (page: Page) =>
  page.evaluate(() => {
    const a = document.activeElement as HTMLElement | null;
    const cs = a ? getComputedStyle(a) : null;
    return {
      active: a ? `${a.tagName.toLowerCase()}${a.id ? "#" + a.id : ""}${a.className && typeof a.className === "string" ? "." + a.className.trim().split(/\s+/).join(".") : ""}` : null,
      outline: cs ? `${cs.outlineStyle} ${cs.outlineWidth}` : null,
      ringed: !!cs && cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0,
      big: !!a && a.getBoundingClientRect().width > window.innerWidth * 0.6 && a.getBoundingClientRect().height > window.innerHeight * 0.5,
      selected: (window.getSelection()?.toString() ?? "").length,
    };
  });

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`item 2: the consent page is never ringed or selected as a whole (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(90_000);
    const tag = `${browserName}-${size}`;
    const { ctx, page } = await open(browser, viewport, { resumeAt: "consent", presentation: {} });
    const intro = page.locator(".pw-lead").first();
    await expect(intro).toBeVisible({ timeout: 60_000 });
    const rows: object[] = [];
    // a tap on the page's empty space (beside the panel), then on the intro's words
    const box = (await page.locator(".pw-main").boundingBox())!;
    await page.mouse.click(box.x + 6, box.y + box.height * 0.5);
    rows.push({ gesture: "tap-empty", ...(await looked(page)) });
    await intro.click();
    rows.push({ gesture: "tap-words", ...(await looked(page)) });
    await intro.dblclick();
    rows.push({ gesture: "double-tap", ...(await looked(page)) });
    const ib = (await intro.boundingBox())!;
    await page.mouse.move(ib.x + ib.width / 2, ib.y + ib.height / 2);
    await page.mouse.down();
    await page.waitForTimeout(1100);
    await page.mouse.up();
    rows.push({ gesture: "long-press", ...(await looked(page)) });
    await page.screenshot({ path: `${OUT}/${tag}-b12-consent-after-gestures.png` });
    // a real control, reached by the keyboard, keeps its ring
    await page.keyboard.press("Tab");
    let guard = 0;
    while (guard++ < 12 && !(await page.evaluate(() => (document.activeElement as HTMLInputElement | null)?.type === "checkbox"))) await page.keyboard.press("Tab");
    const control = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement;
      const cs = getComputedStyle(a);
      return { tag: a.tagName.toLowerCase(), type: (a as HTMLInputElement).type, ring: cs.outlineStyle !== "none" || cs.boxShadow !== "none" };
    });
    await page.screenshot({ path: `${OUT}/${tag}-b12-consent-control-focus.png` });
    log({ item: 2, browser: browserName, size, rows, control });
    for (const r of rows as { gesture: string; ringed: boolean; big: boolean; selected: number }[]) {
      expect(r.ringed && r.big, `${r.gesture}: no ring around the page`).toBe(false);
      expect(r.selected, `${r.gesture}: nothing selected`).toBe(0);
    }
    expect(control.ring, "a checkbox reached by the keyboard shows its ring").toBe(true);
    await ctx.close();
  });

  test(`items 5 and 6: «Anlattıklarınız» readable, «Düzelt» obvious, the fix box grows (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(120_000);
    const tag = `${browserName}-${size}`;
    const { ctx, page } = await open(browser, viewport, { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } });
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({ timeout: 30_000 });
    await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${OUT}/${tag}-b12-story.png` });
    const sheet = await page.evaluate(() => {
      const px = (el: Element | null, k: string) => (el ? parseFloat(getComputedStyle(el).getPropertyValue(k)) : 0);
      const h = document.querySelector(".sg-paper .sg-paper__section");
      const li = document.querySelector(".sg-paper .sg-story > li");
      const fix = document.querySelector<HTMLElement>(".sg-paper .sg-storyfix--line, .sg-paper .sg-story .sg-storyfix");
      return {
        heading: { text: h?.textContent?.trim(), size: px(h, "font-size"), transform: h ? getComputedStyle(h).textTransform : null },
        line: { size: px(li, "font-size"), color: li ? getComputedStyle(li).color : null },
        fix: fix ? { h: Math.round(fix.getBoundingClientRect().height), w: Math.round(fix.getBoundingClientRect().width), icon: !!fix.querySelector("svg"), text: fix.textContent?.trim() } : null,
      };
    });
    // the fix box: opened, a long correction typed, the box grows to show it
    await page.locator(".sg-paper .sg-story .sg-storyfix").first().click();
    const area = page.locator(".sg-fix textarea");
    await expect(area).toBeVisible();
    const before = await area.evaluate((el) => el.getBoundingClientRect().height);
    await area.fill(
      "Ağrı iki gün önce sabah başladı, önce göğsümün ortasındaydı, sonra sol koluma ve çeneme yayıldı. Merdiven çıkınca artıyor, oturunca biraz azalıyor. Dün akşam terleme ve bulantı da oldu.",
    );
    await page.waitForTimeout(200);
    const grown = await area.evaluate((el) => ({ h: el.getBoundingClientRect().height, scroll: el.scrollHeight, client: el.clientHeight, max: parseFloat(getComputedStyle(el).maxHeight) || 0, size: parseFloat(getComputedStyle(el).fontSize) }));
    await page.screenshot({ path: `${OUT}/${tag}-b12-story-fix.png` });
    log({ item: "5+6", browser: browserName, size, sheet, fixBox: { before: Math.round(before), ...grown } });
    expect(sheet.heading.size, "the section heading is a real heading").toBeGreaterThanOrEqual(18);
    expect(sheet.heading.transform).toBe("none");
    expect(sheet.line.color, "every line in ink").toBe("rgb(29, 29, 31)");
    expect(sheet.fix?.h ?? 0, "«Düzelt» is 56 px tall or more").toBeGreaterThanOrEqual(56);
    expect(sheet.fix?.icon, "«Düzelt» has its pencil").toBe(true);
    expect(grown.h, "the box grew with its text").toBeGreaterThan(before + 10);
    if (grown.h < grown.max - 2) expect(grown.scroll, "every word in view, no inner scroll").toBeLessThanOrEqual(grown.client + 4);
    await ctx.close();
  });
}
