import { expect, test, type Browser } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * v1.0.1 Glisse material (owner's pick B), proof screenshots: the T.C. keypad, a question's dock and keys, the
 * Island after an answer, and an open sheet, at laptop and kiosk sizes. Run on the release before and after,
 * the same spec. Also records every CSP violation with its source, and what the frame check decided.
 */
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
const OUT = "test-results/proof";
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/proof.jsonl`, JSON.stringify(row) + "\n");
  console.log("PROOF " + JSON.stringify(row));
};

async function open(browser: Browser, viewport: { width: number; height: number }, fixture: ConstructorParameters<typeof FixtureApi>[0], force?: "on" | "off") {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e.message).slice(0, 200)));
  await new FixtureApi(fixture).install(page);
  await page.addInitScript((force) => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
    if (force) (window as unknown as { __ONVIZIT_BEND__?: string }).__ONVIZIT_BEND__ = force;
    const w = window as unknown as { __csp: object[] };
    w.__csp = [];
    document.addEventListener("securitypolicyviolation", (e) =>
      w.__csp.push({ dir: e.violatedDirective, blocked: e.blockedURI, sample: e.sample?.slice(0, 80), src: e.sourceFile?.split("/").pop(), line: e.lineNumber, col: e.columnNumber }),
    );
  }, force);
  return { ctx, page, errors };
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`material proof (${size})`, async ({ browser, browserName }) => {
    test.setTimeout(150_000);
    const tag = `${browserName}-${size}`;
    // 1. The T.C. keypad: the dock (flat glass) and its keys (the rim).
    {
      const { ctx, page, errors } = await open(browser, viewport, { presentation: {} }, "on");
      await page.goto("/");
      await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(3000);
      await page.screenshot({ path: `${OUT}/${tag}-1-tc.png` });
      // Where an inline style the CSP refuses comes from: the document's line it names, and every <style> now.
      const csp = await page.evaluate(() => (window as unknown as { __csp: { line?: number }[] }).__csp);
      const html = (await (await page.request.get("/")).text()).split("\n");
      const lines = [...new Set(csp.map((c) => c.line ?? 0))].map((n) => ({ n, text: (html[n - 1] ?? "").replace(/nonce="[^"]*"/g, 'nonce="…"').slice(0, 240) }));
      const styles = await page.evaluate(() =>
        [...document.querySelectorAll("style")].map((el) => ({ id: el.id, nonce: el.nonce ? "yes" : el.hasAttribute("nonce") ? "attr" : "no", in: el.parentElement?.tagName, text: (el.textContent ?? "").slice(0, 60) })),
      );
      log({ shot: "tc", browser: browserName, size, csp, lines, styles, errors });
      await ctx.close();
    }
    // 2-4. A question: its dock and Evet/Hayır; the Island after Evet; an open sheet.
    {
      const { ctx, page, errors } = await open(browser, viewport, { resumeAt: "question_1", presentation: { host: { intro_lines: [] } } }, "on");
      await page.goto("/");
      await expect(page.locator(".sg-dock")).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(2500);
      await page.screenshot({ path: `${OUT}/${tag}-2-question.png` });
      const yes = page.locator(".sg-yes").first();
      if (await yes.count()) {
        await yes.click();
        await page.waitForTimeout(650);
        await page.screenshot({ path: `${OUT}/${tag}-3-island.png` });
        await page.screenshot({ path: `${OUT}/${tag}-3-island-zoom.png`, clip: { x: 0, y: 0, width: viewport.width, height: Math.min(360, viewport.height) } });
      }
      const island = await page.evaluate(() => document.querySelector(".sg-notch .mt-layer")?.getAttribute("data-glisse-refraction") ?? "none");
      await page.waitForTimeout(2500);
      const pace = page.locator(".sg-pace button");
      if (await pace.count()) {
        await pace.click();
        await page.waitForTimeout(900);
        await page.screenshot({ path: `${OUT}/${tag}-4-sheet.png` });
      }
      const sheet = await page.evaluate(() => document.querySelector(".sg-sheet .mt-layer")?.getAttribute("data-glisse-refraction") ?? "none");
      log({ shot: "question", browser: browserName, size, island, sheet, csp: await page.evaluate(() => (window as unknown as { __csp: object[] }).__csp), errors });
      await ctx.close();
    }
  });
}

test("the frame check, unforced (kiosk-portrait)", async ({ browser, browserName }) => {
  test.setTimeout(90_000);
  const { ctx, page } = await open(browser, SIZES["kiosk-portrait"], { resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
  await page.goto("/");
  await expect(page.locator(".sg-dock")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(5000);
  const sheet = await page.evaluate(() => [...document.querySelectorAll(".mt-layer")].map((e) => e.getAttribute("data-glisse-refraction")).join(","));
  log({ shot: "probe", browser: browserName, layers: sheet, html: await page.evaluate(() => document.documentElement.getAttribute("data-glisse-refraction")) });
  await ctx.close();
});
