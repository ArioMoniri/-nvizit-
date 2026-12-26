import { mkdirSync, appendFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/** PROBE (C-PAPER): on the pod's base, does Viva flicker (placement flipping to "gone" and back) at rest on the story screen? */
const OUT = "proof-results/viva";
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
for (const [size, viewport] of Object.entries(SIZES)) {
  test(`Viva at rest on the story screen (${size})`, async ({ browser, browserName }) => {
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
        new Promise<{ runs: number; peeks: number; samples: string[]; dropped: number; frames: number; worst: number }>((res) => {
          const el = document.querySelector<HTMLElement>(".sg-viva");
          const stg = document.querySelector<HTMLElement>(".stg");
          let runs = 0;
          let peeks = 0;
          el?.addEventListener("transitionrun", () => runs++);
          // a flip is a change of value (the stage also rewrites the same value on every layout pass)
          if (stg) new MutationObserver((ms) => ms.forEach((m) => m.oldValue !== stg.dataset.peek && peeks++)).observe(stg, { attributes: true, attributeOldValue: true, attributeFilter: ["data-peek"] });
          const samples: string[] = [];
          const ts: number[] = [];
          const tick = (t: number) => {
            ts.push(t);
            if (ts.length < 1000) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
          const t = setInterval(() => {
            if (!el) return;
            const cs = getComputedStyle(el);
            const b = el.getBoundingClientRect();
            samples.push(`${Number(cs.opacity).toFixed(2)}/${cs.visibility}/${Math.round(b.x)},${Math.round(b.y)},${Math.round(b.width)}/peek=${stg?.dataset.peek}`);
          }, 100);
          setTimeout(() => {
            clearInterval(t);
            const dts = ts.slice(1).map((t, i) => t - (ts[i] ?? t));
            const dropped = dts.reduce((n, d) => n + Math.max(0, Math.round(d / 16.67) - 1), 0);
            res({ runs, peeks, samples, dropped, frames: dts.length, worst: Math.round(Math.max(0, ...dts)) });
          }, 3000);
        }),
    );
    mkdirSync(OUT, { recursive: true });
    await page.screenshot({ path: `${OUT}/${browserName}-${size}-rest.png` });
    const distinct = [...new Set(r.samples)];
    const opacities = [...new Set(r.samples.map((x) => x.split("/")[0]))];
    const row = {
      browser: browserName,
      size,
      transitionRuns3s: r.runs,
      peekFlips3s: r.peeks,
      opacities,
      droppedPct: Math.round((10000 * r.dropped) / (r.frames + r.dropped)) / 100,
      worstFrameMs: r.worst,
      distinct,
    };
    appendFileSync(`${OUT}/viva.jsonl`, JSON.stringify(row) + "\n");
    console.log("VIVA " + JSON.stringify(row));
    expect.soft(r.peeks, "data-peek flips at rest").toBe(0);
    expect.soft(opacities, "her opacity at rest").toEqual(["1.00"]);
    await ctx.close();
  });
}
