import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * PROOF ONLY (C-ICONS, v1.0.1 draft "body-place card → exact spot", owner requirement 2026-12-26). Never merged.
 * Stills for the owner's look before anything is coded: the booth's existing body map, zoomed to the picked card's
 * region with that region filled. The ring marking the exact spot, the heading and the two buttons are a MOCKUP
 * layer drawn by this test (marked "TASLAK"): the app has no spot step yet.
 */
const OUT = "test-results/spot-stills";
const SIZES = { laptop: { width: 1440, height: 900 }, kiosk: { width: 1080, height: 1920 } } as const;
const OPTIONS: [string, string][] = [["bas", "Baş"], ["gogus", "Göğüs"], ["karin", "Karın"], ["sag_yan", "Sağ yan (böğür)"], ["sol_yan", "Sol yan (böğür)"], ["bel", "Bel"], ["sag_kalca", "Sağ kalça"], ["sol_kalca", "Sol kalça"], ["sag_diz", "Sağ diz"], ["diger", "Diğer"]];
const CASES = [
  { code: "sag_yan", label: "Sağ yan (böğür)" },
  { code: "sag_kalca", label: "Sağ kalça" },
  { code: "bel", label: "Bel" },
];
const Q = { item_id: "pain_sites", kind: "multi_choice", label_tr: "Ağrınız nerede? Birden fazlasını seçebilirsiniz.", allow_unknown: false, body_map: { ui: {} }, options: OPTIONS.map(([code, text_tr]) => ({ code, text_tr })) };

async function open(browser: import("@playwright/test").Browser, viewport: { width: number; height: number }) {
  const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  await new FixtureApi({ resumeAt: "question_1", firstQuestion: Q, presentation: { host: { intro_lines: [] } } }).install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".sg-bm")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  return { ctx, page };
}
const has = async (page: Page, code: string) => {
  // The targets appear after the camera lands: poll up to 4 s before deciding the region is not on this face.
  for (let i = 0; i < 20; i++) {
    if (await page.locator(`.bm-t[data-code="${code}"]`).count()) return true;
    await page.waitForTimeout(200);
  }
  return false;
};

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const c of CASES) {
    test(`spot still ${c.code} (${size})`, async ({ browser }) => {
      test.setTimeout(180_000);
      mkdirSync(OUT, { recursive: true });
      let { ctx, page } = await open(browser, viewport);
      const zooms = await page.locator(".bm-t[data-zoom]").evaluateAll((els) => els.map((e) => e.getAttribute("data-zoom")!));
      console.log("ZOOMS " + JSON.stringify(zooms));
      if (c.code === "sag_yan") await page.screenshot({ path: `${OUT}/0-whole-${size}.png` });
      let found = false;
      for (const z of zooms) {
        await page.locator(`.bm-t[data-zoom="${z}"]`).focus();
        await page.keyboard.press("Enter");
        await page.waitForTimeout(900);
        console.log("FRONT " + JSON.stringify({ size, code: c.code, codes: await page.locator(".bm-t[data-code]").evaluateAll((e) => e.map((x) => x.getAttribute("data-code"))) }));
        if (c.code !== "bel" && (await has(page, c.code))) { found = true; break; }
        const back = page.locator('.bm-seg button[role="radio"]').nth(1);
        if (await back.count()) {
          await back.click();
          await page.waitForTimeout(900);
          if (await has(page, c.code)) { found = true; break; }
        }
        await ctx.close();
        ({ ctx, page } = await open(browser, viewport));
      }
      console.log("SPOT " + JSON.stringify({ size, code: c.code, found, view: await page.locator(".sg-bm").getAttribute("data-view"), face: await page.locator(".sg-bm").getAttribute("data-face") }));
      expect(found, `a zoom view offers ${c.code}`).toBe(true);
      const t = page.locator(`.bm-t[data-code="${c.code}"]`).first();
      await t.focus();
      await page.keyboard.press("Enter");
      await page.waitForTimeout(700);
      await page.screenshot({ path: `${OUT}/${c.code}-1-region-${size}.png` });
      const box = (await t.boundingBox())!;
      await page.evaluate(({ x, y, label }) => {
        const ring = document.createElement("div");
        ring.style.cssText = `position:fixed;left:${x - 22}px;top:${y - 22}px;width:44px;height:44px;border-radius:50%;border:5px solid #1a66e0;background:rgba(26,102,224,.18);box-shadow:0 0 0 6px rgba(255,255,255,.85);z-index:99999;pointer-events:none`;
        document.body.appendChild(ring);
        const bm = document.querySelector<HTMLElement>(".sg-bm")!.getBoundingClientRect();
        const cap = document.createElement("div");
        cap.style.cssText = `position:fixed;left:${bm.left}px;width:${bm.width}px;top:${Math.max(8, bm.top - 64)}px;text-align:center;font:600 24px system-ui;color:#1d1d1f;z-index:99999`;
        cap.innerHTML = `${label} · <span style="font-weight:400">Tam olarak neresi? Parmağınızla dokunun.</span> <span style="font:700 12px system-ui;color:#fff;background:#c0392b;border-radius:6px;padding:2px 6px;vertical-align:middle">TASLAK</span>`;
        document.body.appendChild(cap);
        const bar = document.createElement("div");
        bar.style.cssText = `position:fixed;left:${bm.left}px;width:${bm.width}px;top:${Math.min(innerHeight - 76, bm.bottom + 12)}px;display:flex;gap:16px;justify-content:center;z-index:99999`;
        const btn = (t: string, pri: boolean) => `<div style="min-width:220px;padding:16px 24px;border-radius:16px;text-align:center;font:600 20px system-ui;${pri ? "background:#1a66e0;color:#fff" : "background:#fff;color:#1d1d1f;box-shadow:0 1px 4px rgba(0,0,0,.15)"}">${t}</div>`;
        bar.innerHTML = btn("Bilmiyorum / Atla", false) + btn("Devam", true);
        document.body.appendChild(bar);
      }, { x: box.x + box.width / 2, y: box.y + box.height / 2, label: c.label });
      await page.waitForTimeout(200);
      await page.screenshot({ path: `${OUT}/${c.code}-2-spot-mockup-${size}.png` });
      await ctx.close();
    });
  }
}
