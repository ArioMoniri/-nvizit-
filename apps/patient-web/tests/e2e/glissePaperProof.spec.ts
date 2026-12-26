import { mkdirSync, appendFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * v1.0.1 Glisse, C-PAPER's surfaces: glass only around the paper. The printer's body and the end card carry a
 * flat Glisse layer (never a bend); the sheet, the plane and the stamp stay paper (no Glisse layer inside them).
 * Proof screenshots at laptop and kiosk sizes, plus the same under reduced motion (the plain fallback).
 */
const SIZES = {
  laptop: { width: 1440, height: 900 },
  "kiosk-portrait": { width: 1080, height: 1920 },
} as const;
const OUT = "proof-results/paper"; // outside test-results, which each run clears
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const story: Scenario = {
  resumeAt: "story",
  language: "tr",
  research: false,
  presentation: { research: { enabled: false } },
};
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/proof.jsonl`, JSON.stringify(row) + "\n");
  console.log("PROOF " + JSON.stringify(row));
};

async function open(
  browser: Browser,
  viewport: { width: number; height: number },
  reduced = false,
): Promise<Page> {
  const ctx = await browser.newContext({
    viewport,
    hasTouch: true,
    locale: "tr-TR",
    serviceWorkers: "block",
    reducedMotion: reduced ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  await new FixtureApi(story).install(page);
  await page.addInitScript(
    (c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)),
    BASE,
  );
  await page.goto("/");
  return page;
}

/** Glisse layers inside an element, and whether any of them bends. */
const layers = (page: Page, sel: string) =>
  page.evaluate(
    (s) =>
      [...document.querySelectorAll(`${s} .mt-layer`)].map((e) =>
        e.getAttribute("data-glisse-refraction"),
      ),
    sel,
  );

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const reduced of [false, true]) {
    test(`paper surfaces in glass (${size}${reduced ? ", reduced motion" : ""})`, async ({
      browser,
      browserName,
    }) => {
      test.setTimeout(120_000);
      const tag = `${browserName}-${size}${reduced ? "-reduced" : ""}`;
      const page = await open(browser, viewport, reduced);
      if (!reduced) {
        await expect(page.locator(".stg")).toHaveAttribute(
          "data-scene",
          "print",
          { timeout: 20_000 },
        );
        await page.waitForTimeout(500);
        await page.screenshot({ path: `${OUT}/${tag}-1-printing.png` });
        const printer = await layers(page, ".sg-printer__body");
        // v1.0.1 redo: the pill takes the shared Glisse control material (`gm`, C-UI), no layer of its own
        expect(printer).toEqual([]);
        log({ shot: "printing", browser: browserName, size, printer });
      }
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeEnabled({
        timeout: 20_000,
      });
      await expect(page.locator(".stg")).not.toHaveAttribute(
        "data-scene",
        /.*/,
        { timeout: 10_000 },
      );
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${OUT}/${tag}-2-sheet.png` });
      const paper = await layers(page, ".sg-paper");
      expect(paper, "the sheet stays paper").toEqual([]);
      const frame = await page.evaluate(() =>
        [...document.querySelectorAll(".sg-paperwrap > .mt-layer")].map((e) => e.getAttribute("data-glisse-refraction")),
      );
      expect(frame, "the sheet's frame is one glass layer").toHaveLength(1);
      log({ shot: "sheet", browser: browserName, size, reduced, frame });
      await page.locator(".sg-dock .sg-key--pri").click();
      if (!reduced) {
        await expect(page.locator(".sg-plane")).toBeVisible();
        await page.waitForTimeout(900);
        await page.screenshot({ path: `${OUT}/${tag}-3-fold.png` });
        expect(
          await layers(page, ".sg-plane"),
          "the plane stays paper",
        ).toEqual([]);
      }
      await expect(page.locator(".sg-fin h1")).toBeVisible({ timeout: 10_000 });
      await page.waitForTimeout(2200);
      await page.screenshot({ path: `${OUT}/${tag}-4-finish.png` });
      const fin = await layers(page, ".sg-fin");
      expect(fin, "the end card is flat glass").toEqual(["off"]);
      log({ shot: "finish", browser: browserName, size, reduced, paper, fin });
      await page.context().close();
    });
  }
}
