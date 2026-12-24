import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * Kit 3f.1 (owner, desktop Safari): wheel and trackpad scrolling works on the booth's long pages, the
 * consent page ("Bilgilendirme ve onay", its cards and the sticky "Devam et" bar) and a long question list,
 * at the three sizes, in WebKit as in Chromium. The kiosk keeps its hardening: no ctrl-wheel (pinch) zoom.
 * Run in WebKit with E2E_WEBKIT=1 (project booth-webkit).
 */
const SIZES = [
  { name: "kiosk-portrait", width: 1080, height: 1920 },
  { name: "kiosk-landscape", width: 1920, height: 1080 },
  { name: "phone", width: 390, height: 844 },
] as const;

/** How far everything that can scroll has scrolled: the page itself, and any scrolling box. */
async function scrolled(page: Page): Promise<number> {
  return page.evaluate(() => {
    let n = window.scrollY;
    for (const el of document.querySelectorAll<HTMLElement>("*")) n += el.scrollTop;
    return n;
  });
}

/** Can anything on the screen scroll further down? */
async function canScroll(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const doc = document.scrollingElement!;
    if (doc.scrollHeight - doc.clientHeight > 4) return true;
    return [...document.querySelectorAll<HTMLElement>("*")].some((el) => {
      const s = getComputedStyle(el);
      return /(auto|scroll)/.test(s.overflowY) && el.scrollHeight - el.clientHeight > 4;
    });
  });
}

async function wheelDown(page: Page, x: number, y: number) {
  await page.mouse.move(x, y);
  for (let i = 0; i < 6; i += 1) {
    await page.mouse.wheel(0, 240);
    await page.waitForTimeout(60);
  }
  await page.waitForTimeout(500);
}

const consent: Scenario = { resumeAt: "consent", presentation: { host: { intro_lines: [] } } };
const longList: Scenario = {
  resumeAt: "question_1",
  presentation: { host: { intro_lines: [] } },
  collected: true,
  firstQuestion: { kind: "single_choice", options: Array.from({ length: 24 }, (_, i) => ({ code: `o${i}`, text_tr: `Seçenek ${i + 1}, biraz uzun bir yanıt metni` })) },
};

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height } });

    test(`the consent page scrolls with the wheel (${size.name})`, async ({ page }) => {
      await new FixtureApi(consent).install(page);
      await page.goto("/");
      await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(800);
      test.skip(!(await canScroll(page)), "the page fits this screen");
      const before = await scrolled(page);
      await wheelDown(page, size.width / 2, size.height / 2);
      expect(await scrolled(page)).toBeGreaterThan(before + 40);
    });

    test(`a long question list scrolls with the wheel (${size.name})`, async ({ page }) => {
      await new FixtureApi(longList).install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), ["health_data_processing", "ai_processing_cross_border"]);
      await page.goto("/");
      const opt = page.locator(".sg-dock .sg-opt").first();
      await expect(opt).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(800);
      test.skip(!(await canScroll(page)), "the list fits this screen");
      const box = (await opt.boundingBox())!;
      const before = await scrolled(page);
      await wheelDown(page, box.x + box.width / 2, box.y + box.height / 2);
      expect(await scrolled(page)).toBeGreaterThan(before + 40);
    });

    test(`ctrl-wheel (pinch) never zooms (${size.name})`, async ({ page }) => {
      await new FixtureApi(consent).install(page);
      await page.goto("/");
      await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
      const prevented = await page.evaluate(() => {
        const e = new WheelEvent("wheel", { deltaY: 100, ctrlKey: true, bubbles: true, cancelable: true });
        document.body.dispatchEvent(e);
        return e.defaultPrevented;
      });
      expect(prevented).toBe(true);
    });
  });
}

test("the kiosk keeps no pull-to-refresh: the root's overscroll is none in Chromium, auto only in WebKit; body none in both", async ({ page, browserName }) => {
  await new FixtureApi(consent).install(page);
  await page.goto("/");
  await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
  const v = await page.evaluate(() => ({ root: getComputedStyle(document.documentElement).overscrollBehaviorY, body: getComputedStyle(document.body).overscrollBehaviorY }));
  expect(v.body).toBe("none");
  expect(v.root).toBe(browserName === "webkit" ? "auto" : "none");
});
