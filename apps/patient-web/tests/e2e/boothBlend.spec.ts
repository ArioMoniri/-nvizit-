import { mkdirSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * Kit 3f.1 (owner report): Viva's clip must melt into the stage, no rectangle at its edge, at every booth size
 * and also where the browser does not multiply the video into the page (Safari colour-manages video apart
 * from the page and may not blend a video layer). Her tone is set by a filter (white to the page's 245), not
 * by blending, and every edge of the clip feathers into the page (stage.css `.sg-actor`), so across each edge
 * of her box the page changes by no visible step (also with blending forced off, as a guard). Frames go to
 * BLEND_SHOTS when it is set.
 */
const SHOTS = process.env.BLEND_SHOTS;
const SIZES = [
  ["portrait", { width: 1080, height: 1920 }],
  ["landscape", { width: 1920, height: 1080 }],
  ["phone", { width: 390, height: 844 }],
] as const;
const BASE = ["health_data_processing", "ai_processing_cross_border"];

async function open(browser: Browser, size: { width: number; height: number }): Promise<Page> {
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true }).install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
  await page.goto("/");
  await expect(page.locator(".sg-viva :is(img, video).is-on")).toHaveCount(1, { timeout: 30_000 });
  await page.waitForTimeout(1200);
  return page;
}

/**
 * The largest step in page brightness between neighbouring pixels across each of her box's left, right and
 * top edges (rows and columns through the clear background beside and above her), on a screenshot decoded
 * in a blank page (the stage's content policy keeps data: images out of it).
 */
/** A rule added to the stage's own stylesheet (its content policy keeps a new style element out). */
const addRule = (page: Page, rule: string) =>
  page.evaluate((rule) => {
    const sheet = [...document.styleSheets].find((s) => {
      try {
        return !!s.cssRules;
      } catch {
        return false;
      }
    })!;
    sheet.insertRule(rule, sheet.cssRules.length);
  }, rule);

async function edgeSteps(page: Page): Promise<{ left: number; right: number; top: number }> {
  const box = (await page.locator(".sg-viva").boundingBox())!;
  const view = page.viewportSize()!;
  const png = (await page.screenshot()).toString("base64");
  const blank = await page.context().newPage();
  const out = await blank.evaluate(
    async ({ png, box, view }) => {
      const img = new Image();
      img.src = `data:image/png;base64,${png}`;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = img.width;
      c.height = img.height;
      const g = c.getContext("2d")!;
      g.drawImage(img, 0, 0);
      const lum = (x: number, y: number) => {
        const d = g.getImageData(Math.round(x), Math.round(y), 1, 1).data;
        return 0.2126 * d[0]! + 0.7152 * d[1]! + 0.0722 * d[2]!;
      };
      const across = (xs: number[], y: number) => {
        let worst = 0;
        for (let i = 1; i < xs.length; i += 1) worst = Math.max(worst, Math.abs(lum(xs[i]!, y) - lum(xs[i - 1]!, y)));
        return worst;
      };
      const span = (a: number, b: number) => Array.from({ length: Math.max(0, Math.floor(b - a)) }, (_, i) => a + i);
      const W = view.width;
      const H = view.height;
      // the clear page beside her: from 30 px outside her box to 10 % of its width inside (her figure starts
      // at about 20 %), at a third and at half her height, where those rows are on the screen
      const rows = [box.y + box.height * 0.33, box.y + box.height * 0.5].filter((y) => y > 2 && y < H - 2);
      const left = Math.max(0, ...rows.map((y) => across(span(Math.max(1, box.x - 30), Math.min(W - 1, box.x + box.width * 0.1)), y)));
      const right = Math.max(0, ...rows.map((y) => across(span(Math.max(1, box.x + box.width * 0.9), Math.min(W - 1, box.x + box.width + 30)), y)));
      // above her head: the top edge, down to 6 % of her height (her hair starts below 8 %), where it is on screen
      let top = 0;
      if (box.y > 2)
        for (const x of [box.x + box.width * 0.3, box.x + box.width * 0.7]) {
          const ys = span(Math.max(1, box.y - 30), Math.min(H - 1, box.y + box.height * 0.06));
          let worst = 0;
          for (let i = 1; i < ys.length; i += 1) worst = Math.max(worst, Math.abs(lum(x, ys[i]!) - lum(x, ys[i - 1]!)));
          top = Math.max(top, worst);
        }
      return { left, right, top };
    },
    { png, box, view },
  );
  await blank.close();
  return out;
}

for (const [name, size] of SIZES) {
  test(`her clip melts into the page, no edge, ${name}`, async ({ browser }) => {
    const page = await open(browser, size);
    // Her tone comes from a filter, never from blending into the page (Safari may not blend a video layer).
    expect(await page.locator(".sg-viva").evaluate((el) => getComputedStyle(el).mixBlendMode)).toBe("normal");
    if (SHOTS) {
      mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: `${SHOTS}/blend-${name}.png` });
    }
    // Measured on her and the page alone: the words and the controls step aside (they would cross the lines).
    await addRule(page, ".stg > :not(.sg-viva):not(.sg-light):not(.sg-rest) { visibility: hidden !important; }");
    await page.waitForTimeout(200);
    const on = await edgeSteps(page);
    // Where the video is not blended into the page (Safari's case): the white of the clip still fades out.
    await addRule(page, ".sg-actor { mix-blend-mode: normal !important; }");
    await page.waitForTimeout(200);
    const off = await edgeSteps(page);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/blend-${name}-noblend.png` });
    // A step of one level is the page's own dither; an edge would be about ten (#f5f5f3 against #fff).
    expect(on, "blended").toEqual({ left: expect.any(Number), right: expect.any(Number), top: expect.any(Number) });
    for (const [k, v] of Object.entries(on)) expect(v, `blended, ${k} edge`).toBeLessThanOrEqual(1.5);
    for (const [k, v] of Object.entries(off)) expect(v, `not blended, ${k} edge`).toBeLessThanOrEqual(1.5);
    await page.context().close();
  });
}

test("the speech-rate sheet names the speed once: the stepper shows the speed, not the title again", async ({ browser }) => {
  const page = await open(browser, { width: 1080, height: 1920 });
  await page.locator(".sg-pace button").click();
  const sheet = page.locator(".sg-sheet");
  await expect(sheet.locator("h2")).toHaveText("Konuşma hızı");
  const now = page.getByTestId("rate-now");
  await expect(now).not.toHaveText("Konuşma hızı");
  const before = await now.textContent();
  await page.getByRole("button", { name: "Daha yavaş konuş" }).click();
  await expect(now).not.toHaveText(before ?? "");
  expect(await sheet.getByText("Konuşma hızı", { exact: true }).count()).toBe(1);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/rate-sheet-portrait.png` });
  await page.context().close();
});
