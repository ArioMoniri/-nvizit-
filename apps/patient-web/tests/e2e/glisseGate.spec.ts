import { test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { appendFileSync, mkdirSync } from "node:fs";

/* GATE ONLY (C-UI, Glisse Phase 0, claude/v101-glisse-gate): measures and reports, never fails on a number. */
const OUT = "test-results/gate.jsonl";
const SIZES = { laptop: { width: 1440, height: 900 }, "kiosk-portrait": { width: 1080, height: 1920 } } as const;
const log = (row: object) => {
  mkdirSync("test-results", { recursive: true });
  appendFileSync(OUT, JSON.stringify(row) + "\n");
  console.log("GATE " + JSON.stringify(row));
};

async function open(page: Page, m: string) {
  const outside: string[] = [];
  const csp: string[] = [];
  const errors: string[] = [];
  page.on("request", (r) => { if (!r.url().startsWith("http://localhost") && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) outside.push(r.url()); });
  page.on("console", (c) => { if (/Content.Security.Policy|Refused to/i.test(c.text())) csp.push(c.text().slice(0, 160)); });
  page.on("pageerror", (e) => errors.push(String(e.message).slice(0, 200)));
  await page.goto(`/glisse-gate?m=${m}`);
  await page.locator(".gg-dock").waitFor({ timeout: 30_000 });
  await page.waitForTimeout(800);
  return { outside, csp, errors };
}

async function measure(page: Page, ms = 4000) {
  await page.evaluate((ms) => {
    const w = window as unknown as { __d: number[] };
    w.__d = [];
    let last = performance.now();
    const end = last + ms;
    const tick = (t: number) => { w.__d.push(t - last); last = t; if (t < end) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }, ms);
  const keys = page.locator(".gg-key");
  const n = await keys.count();
  const t0 = Date.now();
  let i = 0;
  while (Date.now() - t0 < ms) {
    const b = await keys.nth(i++ % n).boundingBox();
    if (b) { await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await page.mouse.down(); await page.waitForTimeout(60); await page.mouse.up(); }
    if (i % 4 === 0) await page.locator('[role="switch"]').first().click();
    await page.waitForTimeout(60);
  }
  await page.waitForTimeout(300);
  const d = await page.evaluate(() => (window as unknown as { __d: number[] }).__d.slice(1));
  const sorted = [...d].sort((a, b) => a - b);
  const total = d.reduce((a, b) => a + b, 0);
  return { fps: +(d.length / (total / 1000)).toFixed(1), p95: +(sorted[Math.floor(sorted.length * 0.95)] ?? 0).toFixed(1), long50: d.filter((x) => x > 50).length, frames: d.length };
}

for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(size, () => {
    test.use({ viewport, hasTouch: false, isMobile: false });
    for (const m of ["plain", "glisse", "flat"]) {
      test(`frames ${m} (${size})`, async ({ page, browserName }) => {
        test.setTimeout(120_000);
        const seen = await open(page, m);
        const rates = browserName === "chromium" ? [1, 4, 6] : [1];
        for (const rate of rates) {
          if (browserName === "chromium") {
            const cdp = await page.context().newCDPSession(page);
            await cdp.send("Emulation.setCPUThrottlingRate", { rate });
          }
          const r = await measure(page);
          log({ kind: "frames", browser: browserName, size, mode: m, throttle: rate, ...r });
        }
        await page.screenshot({ path: `test-results/gate-${browserName}-${size}-${m}.png` });
        if (m !== "plain") {
          const tools = page.getByRole("button", { name: "Araçlar" });
          if (await tools.count()) { await tools.click(); await page.waitForTimeout(900); await page.screenshot({ path: `test-results/gate-${browserName}-${size}-${m}-sheet.png` }); }
        }
        log({ kind: "page", browser: browserName, size, mode: m, outside: seen.outside, csp: [...new Set(seen.csp)].slice(0, 5), cspCount: seen.csp.length, errors: seen.errors.slice(0, 5) });
      });
    }
    test(`a11y glisse (${size})`, async ({ page, browserName }) => {
      await open(page, "glisse");
      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      const v = axe.violations.map((x) => ({ id: x.id, n: x.nodes.length, sample: x.nodes.slice(0, 3).map((nd) => nd.target.join(" ")) }));
      const small = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>('button, [role="switch"], [role="radio"], [role="tab"], input')]
          .map((e) => { const r = e.getBoundingClientRect(); return { el: (e.getAttribute("aria-label") || e.textContent || e.tagName).trim().slice(0, 12), w: Math.round(r.width), h: Math.round(r.height) }; })
          .filter((x) => x.w > 0 && (x.w < 64 || x.h < 64)),
      );
      const rings: { el: string; ring: boolean }[] = [];
      for (let k = 0; k < 6; k++) {
        await page.keyboard.press("Tab");
        rings.push(await page.evaluate(() => {
          const e = document.activeElement as HTMLElement | null;
          if (!e || e === document.body) return { el: "body", ring: false };
          const cs = getComputedStyle(e);
          const ring = (cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2) || cs.boxShadow !== "none";
          return { el: (e.getAttribute("aria-label") || e.textContent || e.tagName).trim().slice(0, 12), ring };
        }));
      }
      await page.screenshot({ path: `test-results/gate-${browserName}-${size}-focus.png` });
      log({ kind: "a11y", browser: browserName, size, violations: v, under64: small, focus: rings });
    });
  });
}
