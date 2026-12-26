import { mkdirSync, appendFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi, type Scenario } from "./fixtureApi";

/**
 * v1.0.1, the owner's reference for the printer moment (C-PAPER): no drawn printer. A dark glass pill is the
 * slot: it rises and waits, a fill sweeps across it to its check, a dashed tear line shows on its top edge, the
 * sheet feeds up out of it in steps with a torn top, settles with a small tilt and a soft overshoot, and the pill
 * gives way to the keys. Proof videos at laptop and kiosk sizes in Chromium and WebKit, and under reduced
 * motion (no feed: the sheet only fades in).
 */
const SIZES = {
  laptop: { width: 1440, height: 900 },
  "kiosk-portrait": { width: 1080, height: 1920 },
} as const;
const OUT = "proof-results/feed"; // outside test-results, which each run clears
const BASE = ["health_data_processing", "ai_processing_cross_border"];
const story: Scenario = { resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } };
const log = (row: object) => {
  mkdirSync(OUT, { recursive: true });
  appendFileSync(`${OUT}/feed.jsonl`, JSON.stringify(row) + "\n");
  console.log("FEED " + JSON.stringify(row));
};

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const reduced of [false, true]) {
    test(`the sheet feeds out of the glass pill (${size}${reduced ? ", reduced motion" : ""})`, async ({ browser, browserName }) => {
      test.setTimeout(90_000);
      const tag = `${browserName}-${size}${reduced ? "-reduced" : ""}`;
      const ctx = await browser.newContext({
        viewport,
        hasTouch: true,
        locale: "tr-TR",
        serviceWorkers: "block",
        reducedMotion: reduced ? "reduce" : "no-preference",
        recordVideo: { dir: `${OUT}/${tag}`, size: viewport.width > 1100 ? { width: 1440, height: 900 } : { width: 540, height: 960 } },
      });
      const page = await ctx.newPage();
      // The phases as the stage passes them, with when (ms since the first).
      await page.addInitScript(() => {
        const w = window as unknown as { __feed: { phase: string; at: number }[] };
        w.__feed = [];
        const t0 = performance.now();
        new MutationObserver(() => {
          const p = document.querySelector(".stg")?.getAttribute("data-scene") ?? "";
          const last = w.__feed[w.__feed.length - 1]?.phase;
          if (p !== last) w.__feed.push({ phase: p, at: Math.round(performance.now() - t0) });
        }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-scene"] });
      });
      await new FixtureApi(story).install(page);
      await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), BASE);
      await page.goto("/");
      const root = page.locator(".stg");
      if (!reduced) {
        await expect(root).toHaveAttribute("data-feed", "", { timeout: 20_000 });
        await expect(root).toHaveAttribute("data-scene", "print", { timeout: 20_000 });
        await expect(page.getByTestId("printer")).toBeVisible();
        // the pill is the slot: its frost is ours, Glisse only lights the rim (flat, never bends)
        const pill = await page.evaluate(() => {
          const el = document.querySelector<HTMLElement>(".sg-slot__pill");
          if (!el) return null;
          const cs = getComputedStyle(el);
          return { h: Math.round(el.getBoundingClientRect().height), radius: cs.borderRadius, layers: [...el.querySelectorAll(".mt-layer")].map((e) => e.getAttribute("data-glisse-refraction")) };
        });
        log({ tag, pill });
        expect(pill?.h ?? 0).toBeGreaterThanOrEqual(56);
        expect(pill?.layers).toEqual(["off"]);
        await page.waitForTimeout(350);
        await page.screenshot({ path: `${OUT}/${tag}-1-sweep.png` });
        await page.waitForTimeout(700);
        await page.screenshot({ path: `${OUT}/${tag}-2-feeding.png` });
        // (a big screen's screenshots are slow: the settle may already be under way or past)
        await expect.poll(() => page.evaluate(() => (window as unknown as { __feed: { phase: string }[] }).__feed.map((p) => p.phase)), { timeout: 5000 }).toContain("settle");
        await page.screenshot({ path: `${OUT}/${tag}-3-settle.png` });
      }
      await expect(root).not.toHaveAttribute("data-scene", /.*/, { timeout: 8000 });
      await expect(page.locator(".sg-dock .sg-key--pri")).toBeVisible();
      await expect(page.locator(".sg-printer")).toHaveCount(0);
      await page.waitForTimeout(600);
      await page.screenshot({ path: `${OUT}/${tag}-4-rest.png` });
      const phases = await page.evaluate(() => (window as unknown as { __feed: { phase: string; at: number }[] }).__feed);
      log({ tag, phases });
      if (!reduced) {
        expect(phases.map((p) => p.phase).filter((p) => p)).toEqual(["gather", "print", "settle"]);
        // the moment itself (from the sweep to the rest), about 1.8 to 2.4 s: print + settle, plus the rise
        const at = (p: string) => phases.find((x) => x.phase === p)?.at ?? 0;
        const end = phases.find((x, i) => i > 0 && x.phase === "")?.at ?? 0;
        log({ tag, ms: { rise: at("print") - at("gather"), print: at("settle") - at("print"), settle: end - at("settle") } });
      } else {
        expect(phases.map((p) => p.phase)).not.toContain("print");
      }
      await ctx.close();
    });
  }
}
