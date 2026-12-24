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

/**
 * The notepad turn and its sharp still (owner, desktop Safari): no rectangle where the frame is contained in the
 * screen, and her arms or jacket, cut by the frame, fade out instead of ending in a line. Across every edge of
 * the still that lies on the screen, the largest step between neighbouring pixels stays small (a cut through
 * her jacket was a step of about 190).
 */
for (const [name, size] of [...SIZES, ["wide-desktop", { width: 1600, height: 1200 }] as const, ["tall-desktop", { width: 1000, height: 1200 }] as const]) {
  test(`the notepad's frame melts into the page, no edge, ${name}`, async ({ browser }) => {
    const page = await open(browser, size);
    await page.locator(".sg-bar button").click();
    // (kit 3f.2: the page lies on the clip's own last frame, the clip held on it or its still: one box, one feather)
    await expect(page.locator(".sg-turnpad")).toHaveAttribute("data-phase", "page", { timeout: 15_000 });
    await page.waitForTimeout(800);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/notepad-${name}.png` });
    const still = (await page.locator(".sg-turnpad__cam").boundingBox())!;
    const view = page.viewportSize()!;
    // the written page lies over the still's middle: measured on the frame alone
    await addRule(page, ".sg-turnpad .sg-note, .sg-turnpad button, .sg-note-x { visibility: hidden !important; }");
    await page.waitForTimeout(200);
    const png = (await page.screenshot()).toString("base64");
    const blank = await page.context().newPage();
    const steps = await blank.evaluate(
      async ({ png, b, view }) => {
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
        const worst = (pts: [number, number][]) => {
          let w = 0;
          for (let i = 1; i < pts.length; i += 1) w = Math.max(w, Math.abs(lum(...pts[i]!) - lum(...pts[i - 1]!)));
          return w;
        };
        const out: Record<string, number> = {};
        const band = 40;
        const inX = (x: number) => x > band && x < view.width - band;
        const inY = (y: number) => y > band && y < view.height - band;
        const ys = [0.3, 0.45, 0.6, 0.75].map((f) => b.y + b.height * f).filter((y) => y > 1 && y < view.height - 1);
        const xs = [0.15, 0.25, 0.75, 0.85].map((f) => b.x + b.width * f).filter((x) => x > 1 && x < view.width - 1);
        const line = (from: number, to: number, at: (t: number) => [number, number]) => Array.from({ length: Math.floor(to - from) }, (_, i) => at(from + i));
        if (inX(b.x)) out.left = Math.max(0, ...ys.map((y) => worst(line(b.x - band, b.x + b.width * 0.06, (x) => [x, y]))));
        if (inX(b.x + b.width)) out.right = Math.max(0, ...ys.map((y) => worst(line(b.x + b.width * 0.94, b.x + b.width + band, (x) => [x, y]))));
        if (inY(b.y)) out.top = Math.max(0, ...xs.map((x) => worst(line(b.y - band, b.y + b.height * 0.06, (y) => [x, y]))));
        if (inY(b.y + b.height)) out.bottom = Math.max(0, ...xs.map((x) => worst(line(b.y + b.height * 0.94, b.y + b.height + band, (y) => [x, y]))));
        return out;
      },
      { png, b: still, view },
    );
    await blank.close();
    for (const [k, v] of Object.entries(steps)) expect(v, `${k} edge of the notepad still`).toBeLessThanOrEqual(8);
    await page.context().close();
  });
}
