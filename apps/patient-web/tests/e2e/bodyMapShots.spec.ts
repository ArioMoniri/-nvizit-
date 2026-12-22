import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang } from "./fixtureApi";

/**
 * Owner decision 135: screenshots of the body map in the booth (scale 2), phone and kiosk, Turkish and Arabic, every
 * view. Runs only with BM_SHOTS_DIR set (the review's pictures); the behaviour is tested in bodyMap.spec.ts and
 * bodyMapCoverage.spec.ts.
 */
const DIR = process.env.BM_SHOTS_DIR;
test.skip(!DIR, "BM_SHOTS_DIR not set");
test.setTimeout(900_000);
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

type Area = NonNullable<NonNullable<ConstructorParameters<typeof FixtureApi>[0]>["localise"]>;
const SIZES = { phone: [390, 844], kiosk: [1080, 1920] } as const;

async function open(browser: Browser, lang: Lang, area: Area, size: keyof typeof SIZES, child?: { age: number; answerer: "parent" | "child" }) {
  const [width, height] = SIZES[size];
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, localise: area, ...(child ? { child } : {}) });
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 180_000 });
  await page.waitForTimeout(1300);
  return page;
}
const go = (page: Page, view: string, face?: string, side?: string) =>
  page.evaluate(([view, face, side]) => {
    const mv = (window as unknown as { __bodyMap: { go: (s: object, o: object) => void } }).__bodyMap;
    mv.go({ view, ...(face ? { face } : {}), ...(side ? { side } : {}) }, { instant: true });
  }, [view, face, side] as const);
const tapAt = async (page: Page, code: string) => {
  const t = page.locator(`.sg-dock .bm-t[data-code="${code}"]`);
  await t.click();
  await page.waitForTimeout(400);
};
const shot = async (page: Page, name: string) => {
  mkdirSync(DIR!, { recursive: true });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${DIR}/${name}.png` });
};

test("the body map, every view (phone, tr)", async ({ browser }) => {
  let page = await open(browser, "tr", "all", "phone");
  await shot(page, "01-phone-tr-whole-front");
  await go(page, "whole", "back");
  await shot(page, "02-phone-tr-whole-back");
  const views: [string, string, string, string, string?][] = [
    ["03-phone-tr-head-front", "head", "front", "sag", "bas_sakak_sag"],
    ["04-phone-tr-head-back", "head", "back", "sag"],
    ["05-phone-tr-chest", "chest", "front", "sag", "gogus_orta"],
    ["06-phone-tr-upper-back", "chest", "back", "sag", "sirt_orta"],
    ["07-phone-tr-abdomen", "abd", "front", "sag", "karin_alt_sag"],
    ["08-phone-tr-low-back", "abd", "back", "sag", "bel_orta"],
    ["09-phone-tr-arm", "arm", "front", "sag", "dirsek_sag"],
    ["10-phone-tr-hand-palm", "hand", "hpalm", "sag", "basparmak_sag"],
    ["11-phone-tr-hand-back", "hand", "hback", "sol"],
    ["12-phone-tr-leg", "leg", "front", "sag", "diz_sag"],
    ["13-phone-tr-foot-top", "foot", "ftop", "sag", "ayak_parmak_sag"],
    ["14-phone-tr-foot-sole", "foot", "fsole", "sag", "taban_sag"],
    ["15-phone-tr-foot-inner", "foot", "fmed", "sag"],
    ["16-phone-tr-foot-outer", "foot", "flat", "sag"],
  ];
  for (const [n, [name, view, face, side, pick]] of views.entries()) {
    if (n % 5 === 4) {
      // a fresh page now and then: a scale-2 renderer on a loaded test machine keeps every view's bitmaps
      await page.context().close();
      page = await open(browser, "tr", "all", "phone");
    }
    await go(page, view, face, side);
    await page.waitForTimeout(300);
    if (pick) await tapAt(page, pick);
    await shot(page, name);
  }
  await go(page, "whole", "front");
  await shot(page, "17-phone-tr-whole-summary");
  await page.context().close();
});

test("the hand with its signed finer names (phone, tr and ar)", async ({ browser }) => {
  for (const lang of ["tr", "ar"] as const) {
    const page = await open(browser, lang, "handsigned", "phone");
    await tapAt(page, "el_parmak3_sag");
    await tapAt(page, "el_tenar_sag");
    await shot(page, `18-phone-${lang}-hand-signed`);
    await page.context().close();
  }
});

test("Arabic, the kiosk, a child, the picker", async ({ browser }) => {
  let page = await open(browser, "ar", "all", "phone");
  await go(page, "head", "back");
  await page.waitForTimeout(300);
  await tapAt(page, "bas_ense");
  await shot(page, "19-phone-ar-head-back");
  await page.context().close();
  page = await open(browser, "tr", "all", "kiosk");
  await shot(page, "20-kiosk-tr-whole-front");
  await go(page, "head", "front");
  await shot(page, "21-kiosk-tr-head-front");
  await go(page, "foot", "fmed", "sol");
  await shot(page, "22-kiosk-tr-foot-inner");
  await page.context().close();
  page = await open(browser, "tr", "abdomen", "phone", { age: 4, answerer: "parent" });
  await shot(page, "23-phone-tr-child-abdomen");
  await go(page, "whole", "front");
  await shot(page, "24-phone-tr-child-whole");
  await page.context().close();
  page = await open(browser, "tr", "face", "phone");
  const pt = await page.evaluate(() => {
    const mv = (window as unknown as { __bodyMap: { candidates: (h: object) => string[]; hitAt: (x: number, y: number) => object | null } }).__bodyMap;
    const z = document.querySelector(".sg-dock .bm-zone")!.getBoundingClientRect();
    for (let y = z.top + 10; y < z.bottom - 10; y += 3)
      for (let x = z.left + 10; x < z.right - 10; x += 3) {
        const h = mv.hitAt(x, y);
        if (h && mv.candidates(h).length > 1) return [x, y];
      }
    return null;
  });
  if (pt) {
    await page.mouse.click(pt[0]!, pt[1]!);
    await shot(page, "25-phone-tr-picker-face");
  }
  await page.context().close();
});
