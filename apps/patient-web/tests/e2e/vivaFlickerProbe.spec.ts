import { mkdirSync, appendFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/** PROBE (C-PAPER): on the pod's base, does Viva flicker (placement flipping to "gone" and back) at rest on the story screen? */
const OUT = "proof-results/viva";
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
for (const [size, viewport] of Object.entries(SIZES)) {
  test(`Viva at rest on the story screen (${size})`, async ({ browser }) => {
    test.setTimeout(90_000);
    const ctx = await browser.newContext({ viewport, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
    const page = await ctx.newPage();
    await new FixtureApi({ resumeAt: "story", language: "tr", research: false, presentation: { research: { enabled: false } } }).install(page);
    await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), ["health_data_processing", "ai_processing_cross_border"]);
    await page.goto("/");
    await expect(page.locator(".sg-dock .sg-key--pri")).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".stg")).not.toHaveAttribute("data-scene", /.*/, { timeout: 15_000 });
    await page.waitForTimeout(800);
    const r = await page.evaluate(
      () =>
        new Promise<{ runs: number; peeks: number; samples: string[] }>((res) => {
          const el = document.querySelector<HTMLElement>(".sg-viva");
          const stg = document.querySelector<HTMLElement>(".stg");
          let runs = 0;
          let peeks = 0;
          el?.addEventListener("transitionrun", () => runs++);
          if (stg) new MutationObserver(() => peeks++).observe(stg, { attributes: true, attributeFilter: ["data-peek"] });
          const samples: string[] = [];
          const t = setInterval(() => {
            if (!el) return;
            const cs = getComputedStyle(el);
            const b = el.getBoundingClientRect();
            samples.push(`${Number(cs.opacity).toFixed(2)}/${cs.visibility}/${Math.round(b.x)},${Math.round(b.y)},${Math.round(b.width)}/peek=${stg?.dataset.peek}`);
          }, 100);
          setTimeout(() => {
            clearInterval(t);
            res({ runs, peeks, samples });
          }, 3000);
        }),
    );
    mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: `${OUT}/${size}-rest.png` });
    const row = { size, transitionRuns3s: r.runs, peekChanges3s: r.peeks, distinct: [...new Set(r.samples)] };
    appendFileSync(`${OUT}/viva.jsonl`, JSON.stringify(row) + "\n");
    console.log("VIVA " + JSON.stringify(row));
    await ctx.close();
  });
}
